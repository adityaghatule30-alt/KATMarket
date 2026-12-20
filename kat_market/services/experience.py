"""RPG progression + achievements (V18). Anti-farm: every XP grant
needs a unique idempotency key tied to a real event."""

import math

from kat_market.services.economy import _ensure_wallet

XP_SOURCES = {
    "listing_submitted": 20,
    "verified_sale": 150,
    "event_join": 30,
    "event_win": 200,
    "daily_claim": 10,
    "marketplace_open": 5,
    "shop_purchase": 15,
}


def level_for_xp(xp):
    return int(math.sqrt(max(int(xp), 0) / 100)) + 1


async def award_xp(pool, *, guild_id, user_discord_id, source,
                   idempotency_key):
    xp = XP_SOURCES.get(source)
    if xp is None:
        raise ValueError(f"Unknown XP source: {source}")
    async with pool.acquire() as conn:
        async with conn.transaction():
            inserted = await conn.fetchrow(
                """
                INSERT INTO xp_events (guild_id, discord_user_id,
                    source, xp, idempotency_key)
                VALUES ($1,$2,$3,$4,$5)
                ON CONFLICT (guild_id, idempotency_key) DO NOTHING
                RETURNING *
                """, str(guild_id), str(user_discord_id), source,
                xp, idempotency_key)
            if inserted is None:
                wallet = await conn.fetchrow(
                    "SELECT xp FROM coin_wallets WHERE guild_id=$1 "
                    "AND discord_user_id=$2",
                    str(guild_id), str(user_discord_id))
                total = int(wallet["xp"]) if wallet else 0
                return {"awarded": 0, "total_xp": total,
                        "level": level_for_xp(total),
                        "level_up": False, "duplicate": True}
            await _ensure_wallet(conn, guild_id, user_discord_id)
            before = await conn.fetchval(
                "SELECT xp FROM coin_wallets WHERE guild_id=$1 "
                "AND discord_user_id=$2 FOR UPDATE",
                str(guild_id), str(user_discord_id))
            after = await conn.fetchval(
                "UPDATE coin_wallets SET xp=xp+$3, updated_at=NOW() "
                "WHERE guild_id=$1 AND discord_user_id=$2 "
                "RETURNING xp",
                str(guild_id), str(user_discord_id), xp)
    return {"awarded": xp, "total_xp": int(after),
            "level": level_for_xp(after),
            "level_up": level_for_xp(after) > level_for_xp(before or 0),
            "duplicate": False}


async def check_achievements(pool, *, guild_id, user_discord_id,
                             stats):
    """Unlock achievements whose real criteria are met."""
    checks = {
        "first_listing": stats.get("active_listings", 0) >= 1,
        "first_verified_sale": stats.get("verified_sales", 0) >= 1,
        "wishlist_collector": stats.get("wishlist", 0) >= 5,
        "event_participant": stats.get("events_attended", 0) >= 1,
        "shop_collector": stats.get("inventory_items", 0) >= 3,
    }
    unlocked = []
    async with pool.acquire() as conn:
        for key, met in checks.items():
            if not met:
                continue
            row = await conn.fetchrow(
                """
                INSERT INTO user_achievements (guild_id,
                    discord_user_id, achievement_key)
                VALUES ($1,$2,$3) ON CONFLICT DO NOTHING
                RETURNING *
                """, str(guild_id), str(user_discord_id), key)
            if row:
                unlocked.append(key)
    return unlocked


async def achievements(pool, *, guild_id, user_discord_id):
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT a.*, ua.unlocked_at FROM achievements a
            LEFT JOIN user_achievements ua
              ON ua.achievement_key=a.achievement_key
             AND ua.guild_id=$1 AND ua.discord_user_id=$2
            ORDER BY a.achievement_key
            """, str(guild_id), str(user_discord_id))
    return [dict(r) for r in rows]
