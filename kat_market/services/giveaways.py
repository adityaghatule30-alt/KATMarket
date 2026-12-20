"""Giveaways with notification workflow (V19)."""

import secrets
from datetime import datetime, timedelta, timezone

from kat_market.services import notifications
from kat_market.services.economy import credit


async def create(pool, *, guild_id, title, prize, prize_coins=0,
                 created_by=None):
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "INSERT INTO giveaways (guild_id, title, prize, "
            "prize_coins, created_by_discord_id) "
            "VALUES ($1,$2,$3,$4,$5) RETURNING *",
            str(guild_id), title, prize, prize_coins,
            str(created_by) if created_by else None)
    return dict(row)


async def enter(pool, *, giveaway_id, user_discord_id):
    async with pool.acquire() as conn:
        giveaway = await conn.fetchrow(
            "SELECT * FROM giveaways WHERE id=$1", giveaway_id)
        if not giveaway or giveaway["status"] != "OPEN":
            raise ValueError("Giveaway is not open.")
        inserted = await conn.fetchrow(
            "INSERT INTO giveaway_entries (giveaway_id, "
            "discord_user_id) VALUES ($1,$2) ON CONFLICT DO "
            "NOTHING RETURNING *",
            giveaway_id, str(user_discord_id))
    if inserted:
        await notifications.notify(
            pool, guild_id=giveaway["guild_id"],
            recipient_discord_id=user_discord_id,
            category="GIVEAWAYS", title="🎉 Giveaway entry confirmed",
            body=f"You're in **{giveaway['title']}**! "
                 f"Prize: {giveaway['prize']}",
            idempotency_key=f"giveaway-enter:{giveaway_id}:"
                            f"{user_discord_id}",
            related_id=giveaway_id)
    return dict(giveaway)


async def end(pool, *, giveaway_id, actor_discord_id=None):
    """Select + record winner atomically, then notify once."""
    async with pool.acquire() as conn:
        async with conn.transaction():
            giveaway = await conn.fetchrow(
                "SELECT * FROM giveaways WHERE id=$1 FOR UPDATE",
                giveaway_id)
            if not giveaway:
                raise ValueError("Giveaway not found.")
            if giveaway["status"] != "OPEN":
                raise ValueError("Giveaway already ended.")
            entries = await conn.fetch(
                "SELECT discord_user_id FROM giveaway_entries "
                "WHERE giveaway_id=$1", giveaway_id)
            if not entries:
                await conn.execute(
                    "UPDATE giveaways SET status='CANCELLED', "
                    "ended_at=NOW() WHERE id=$1", giveaway_id)
                return {"status": "CANCELLED", "winner": None}
            winner = secrets.choice(entries)["discord_user_id"]
            deadline = datetime.now(timezone.utc) + timedelta(days=3)
            await conn.execute(
                "UPDATE giveaways SET status='ENDED', "
                "winner_discord_id=$2, claim_deadline=$3, "
                "ended_at=NOW() WHERE id=$1",
                giveaway_id, winner, deadline)
    await notifications.notify(
        pool, guild_id=giveaway["guild_id"],
        recipient_discord_id=int(winner), category="GIVEAWAYS",
        title="🎉 CONGRATULATIONS! You won!",
        body=(f"You won **{giveaway['title']}**!\n"
              f"Prize: {giveaway['prize']}\n"
              f"Claim within 3 days using `/giveaway-claim "
              f"id:{giveaway_id}`."),
        idempotency_key=f"giveaway-winner:{giveaway_id}",
        related_id=giveaway_id)
    return {"status": "ENDED", "winner": winner,
            "giveaway": dict(giveaway)}


async def claim(pool, *, giveaway_id, user_discord_id):
    async with pool.acquire() as conn:
        async with conn.transaction():
            giveaway = await conn.fetchrow(
                "SELECT * FROM giveaways WHERE id=$1 FOR UPDATE",
                giveaway_id)
            if not giveaway or giveaway["status"] != "ENDED":
                raise ValueError("Giveaway not claimable.")
            if str(giveaway["winner_discord_id"]) != \
                    str(user_discord_id):
                raise ValueError("You are not the recorded winner.")
            if giveaway["claimed_at"]:
                raise ValueError("Prize already claimed.")
            if giveaway["claim_deadline"] and \
                    giveaway["claim_deadline"] < \
                    datetime.now(timezone.utc):
                raise ValueError("Claim deadline passed.")
            await conn.execute(
                "UPDATE giveaways SET claimed_at=NOW(), "
                "status='CLAIMED' WHERE id=$1", giveaway_id)
    if giveaway["prize_coins"]:
        await credit(
            pool, guild_id=int(giveaway["guild_id"]),
            user_discord_id=user_discord_id,
            amount=int(giveaway["prize_coins"]),
            entry_type="GIVEAWAY_PRIZE",
            idempotency_key=f"giveaway-prize:{giveaway_id}")
    await notifications.notify(
        pool, guild_id=giveaway["guild_id"],
        recipient_discord_id=user_discord_id, category="GIVEAWAYS",
        title="✅ Prize delivered",
        body=f"Your prize from **{giveaway['title']}** "
             f"({giveaway['prize']}) has been delivered.",
        idempotency_key=f"giveaway-claimed:{giveaway_id}",
        related_id=giveaway_id)
    return dict(giveaway)
