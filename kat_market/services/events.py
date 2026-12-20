"""Events service (Milestone F).

Staff approve before publication. One registration per account,
unlimited by default. Hosts provide prizes; KAT never auto-funds.
Auctions: minimum increment + anti-snipe extension.
"""

import logging
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from kat_market.services.audit import insert_staff_audit

logger = logging.getLogger("kat_market.events")
EVENT_TYPES = ["GIVEAWAY", "CAR_MEET", "AUCTION", "COMPETITION",
               "HOUSE_TOUR", "OTHER"]
AUCTION_MIN_INCREMENT = 100
ANTI_SNIPE_MINUTES = 2


async def create_event(pool, *, guild_id, host_discord_id, event_type,
                       title, starts_at, description=None,
                       location=None, rewards=None):
    if event_type not in EVENT_TYPES:
        raise ValueError("Unknown event type.")
    if starts_at <= datetime.now(timezone.utc):
        raise ValueError("Event must start in the future.")
    async with pool.acquire() as connection:
        row = await connection.fetchrow(
            """
            INSERT INTO events (
                guild_id, host_discord_id, event_type, title,
                description, location, starts_at, rewards
            ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8) RETURNING *
            """,
            str(guild_id), str(host_discord_id), event_type, title,
            description, location, starts_at, rewards)
    return dict(row)


async def decide_event(pool, *, guild_id, event_id, staff_discord_id,
                       approve, reason=""):
    async with pool.acquire() as connection:
        async with connection.transaction():
            row = await connection.fetchrow(
                """
                UPDATE events SET status=$3,
                    approved_by_discord_id=$4, updated_at=NOW()
                WHERE id=$1 AND guild_id=$2 AND status='PENDING'
                RETURNING *
                """,
                event_id, str(guild_id),
                "APPROVED" if approve else "REJECTED",
                str(staff_discord_id))
            if row is None:
                raise ValueError("Event not found or already decided.")
            await insert_staff_audit(
                connection, guild_id=guild_id,
                actor_discord_id=staff_discord_id,
                action_key="EVENT_APPROVED" if approve
                else "EVENT_REJECTED",
                target_type="EVENT", target_id=event_id,
                reason=reason, details={})
    return dict(row)


async def list_events(pool, *, guild_id, status="APPROVED"):
    async with pool.acquire() as connection:
        rows = await connection.fetch(
            """
            SELECT events.*,
                   COUNT(reg.discord_user_id) AS registrations
            FROM events
            LEFT JOIN event_registrations AS reg
              ON reg.event_id=events.id
            WHERE events.guild_id=$1 AND events.status=$2
            GROUP BY events.id ORDER BY events.starts_at LIMIT 20
            """, str(guild_id), status)
    return [dict(r) for r in rows]


async def register(pool, *, guild_id, event_id, user_discord_id):
    async with pool.acquire() as connection:
        async with connection.transaction():
            event = await connection.fetchrow(
                "SELECT * FROM events WHERE id=$1 AND guild_id=$2 "
                "FOR UPDATE", event_id, str(guild_id))
            if event is None:
                raise ValueError("Event not found in this server.")
            if event["status"] != "APPROVED":
                raise ValueError("Event is not open for registration.")
            if event["starts_at"] <= datetime.now(timezone.utc):
                raise ValueError("Event has already started.")
            if event.get("max_participants"):
                count = await connection.fetchval(
                    "SELECT COUNT(*) FROM event_registrations "
                    "WHERE event_id=$1", event_id)
                if int(count or 0) >= int(event["max_participants"]):
                    raise ValueError("Event is full.")
            try:
                await connection.execute(
                    "INSERT INTO event_registrations "
                    "(event_id, discord_user_id) VALUES ($1,$2)",
                    event_id, str(user_discord_id))
            except Exception as error:
                raise ValueError(
                    "You are already registered.") from error
    return dict(event)


async def cancel_event(pool, *, guild_id, event_id, actor_discord_id,
                       staff=False):
    async with pool.acquire() as connection:
        event = await connection.fetchrow(
            "SELECT * FROM events WHERE id=$1 AND guild_id=$2",
            event_id, str(guild_id))
        if event is None:
            raise ValueError("Event not found in this server.")
        if not staff and str(actor_discord_id) != event[
                "host_discord_id"]:
            raise ValueError("Only the host or staff can cancel.")
        row = await connection.fetchrow(
            "UPDATE events SET status='CANCELLED', updated_at=NOW() "
            "WHERE id=$1 AND status IN ('PENDING','APPROVED') "
            "RETURNING *", event_id)
    if row is None:
        raise ValueError("Event is already closed.")
    return dict(row)


async def reschedule_event(pool, *, guild_id, event_id,
                           actor_discord_id, new_starts_at,
                           staff=False):
    if new_starts_at <= datetime.now(timezone.utc):
        raise ValueError("New time must be in the future.")
    async with pool.acquire() as connection:
        event = await connection.fetchrow(
            "SELECT * FROM events WHERE id=$1 AND guild_id=$2",
            event_id, str(guild_id))
        if event is None:
            raise ValueError("Event not found in this server.")
        if not staff and str(actor_discord_id) != event[
                "host_discord_id"]:
            raise ValueError("Only the host or staff can reschedule.")
        row = await connection.fetchrow(
            """
            UPDATE events SET starts_at=$2, updated_at=NOW(),
                reminder_24h_sent=FALSE, reminder_1h_sent=FALSE,
                reminder_10m_sent=FALSE
            WHERE id=$1 AND status='APPROVED' RETURNING *
            """, event_id, new_starts_at)
    if row is None:
        raise ValueError("Only approved events can be rescheduled.")
    return dict(row)


async def due_reminders(pool):
    """Claim due 24h/1h/10m reminders (each sent once)."""
    now = datetime.now(timezone.utc)
    due = []
    async with pool.acquire() as connection:
        for label, column, delta in (
                ("24 hours", "reminder_24h_sent", timedelta(hours=24)),
                ("1 hour", "reminder_1h_sent", timedelta(hours=1)),
                ("10 minutes", "reminder_10m_sent",
                 timedelta(minutes=10))):
            rows = await connection.fetch(
                f"""
                UPDATE events SET {column}=TRUE
                WHERE status='APPROVED' AND {column}=FALSE
                  AND starts_at > $1 AND starts_at <= $2
                RETURNING *
                """, now, now + delta)
            for row in rows:
                due.append((label, dict(row)))
    return due


async def registrations(pool, *, event_id):
    async with pool.acquire() as connection:
        rows = await connection.fetch(
            "SELECT * FROM event_registrations WHERE event_id=$1",
            event_id)
    return [dict(r) for r in rows]


async def pick_winner(pool, *, guild_id, event_id, staff_discord_id,
                      winner_discord_id=None, result_note=""):
    async with pool.acquire() as connection:
        async with connection.transaction():
            event = await connection.fetchrow(
                "SELECT * FROM events WHERE id=$1 AND guild_id=$2 "
                "FOR UPDATE", event_id, str(guild_id))
            if event is None:
                raise ValueError("Event not found in this server.")
            if event["status"] != "APPROVED":
                raise ValueError("Only approved events can complete.")
            if winner_discord_id is None:
                regs = await connection.fetch(
                    "SELECT discord_user_id FROM "
                    "event_registrations WHERE event_id=$1",
                    event_id)
                if not regs:
                    raise ValueError("No registrations to pick from.")
                winner_discord_id = int(secrets.choice(regs)[
                    "discord_user_id"])
            row = await connection.fetchrow(
                """
                UPDATE events SET status='COMPLETED',
                    winner_discord_id=$2, result_note=$3,
                    updated_at=NOW()
                WHERE id=$1 RETURNING *
                """, event_id, str(winner_discord_id), result_note)
            await insert_staff_audit(
                connection, guild_id=guild_id,
                actor_discord_id=staff_discord_id,
                action_key="EVENT_COMPLETED", target_type="EVENT",
                target_id=event_id, reason=result_note,
                details={"winner": str(winner_discord_id)})
    return dict(row)


async def place_bid(pool, *, guild_id, event_id, bidder_discord_id,
                    amount):
    if amount <= 0:
        raise ValueError("Bid must be positive.")
    async with pool.acquire() as connection:
        async with connection.transaction():
            event = await connection.fetchrow(
                "SELECT * FROM events WHERE id=$1 AND guild_id=$2 "
                "FOR UPDATE", event_id, str(guild_id))
            if event is None or event["event_type"] != "AUCTION":
                raise ValueError("Auction not found in this server.")
            if event["status"] != "APPROVED":
                raise ValueError("Auction is not open.")
            now = datetime.now(timezone.utc)
            if event["starts_at"] <= now:
                raise ValueError("Auction has ended.")
            highest = await connection.fetchval(
                "SELECT MAX(amount) FROM auction_bids "
                "WHERE event_id=$1", event_id)
            minimum = (int(highest) + AUCTION_MIN_INCREMENT
                       if highest else AUCTION_MIN_INCREMENT)
            if amount < minimum:
                raise ValueError(
                    f"Minimum bid is {minimum:,} (increment "
                    f"{AUCTION_MIN_INCREMENT:,}).")
            row = await connection.fetchrow(
                """
                INSERT INTO auction_bids (
                    event_id, bidder_discord_id, amount
                ) VALUES ($1,$2,$3) RETURNING *
                """, event_id, str(bidder_discord_id), amount)
            # Anti-snipe: extend end when bidding near close.
            if event["starts_at"] - now <= timedelta(
                    minutes=ANTI_SNIPE_MINUTES):
                await connection.execute(
                    "UPDATE events SET starts_at=starts_at + "
                    "($2 || ' minutes')::interval, updated_at=NOW() "
                    "WHERE id=$1",
                    event_id, str(ANTI_SNIPE_MINUTES))
    return dict(row)


async def highest_bid(pool, *, event_id):
    async with pool.acquire() as connection:
        row = await connection.fetchrow(
            "SELECT * FROM auction_bids WHERE event_id=$1 "
            "ORDER BY amount DESC, id ASC LIMIT 1", event_id)
    return dict(row) if row else None


async def queue_due_reminders(pool):
    """Queue reminder outbox rows (does not mark delivered)."""
    now = datetime.now(timezone.utc)
    queued = 0
    async with pool.acquire() as connection:
        for label, delta in (
                ("24 hours", timedelta(hours=24)),
                ("1 hour", timedelta(hours=1)),
                ("10 minutes", timedelta(minutes=10))):
            events_due = await connection.fetch(
                """
                SELECT id FROM events
                WHERE status='APPROVED' AND starts_at > $1
                  AND starts_at <= $2
                """, now, now + delta)
            for event in events_due:
                regs = await connection.fetch(
                    "SELECT discord_user_id FROM event_registrations "
                    "WHERE event_id=$1", event["id"])
                for reg in regs:
                    inserted = await connection.fetchval(
                        """
                        INSERT INTO event_reminder_outbox (
                            event_id, discord_user_id, reminder_label
                        ) VALUES ($1,$2,$3)
                        ON CONFLICT DO NOTHING RETURNING id
                        """, event["id"], reg["discord_user_id"], label)
                    if inserted is not None:
                        queued += 1
    return queued


async def claim_reminders(pool, *, limit=20):
    async with pool.acquire() as connection:
        rows = await connection.fetch(
            """
            SELECT outbox.*, events.title, events.location,
                   events.guild_id
            FROM event_reminder_outbox AS outbox
            JOIN events ON events.id=outbox.event_id
            WHERE outbox.status IN ('PENDING','FAILED')
              AND outbox.attempts < 5
              AND outbox.next_attempt_at <= NOW()
            ORDER BY outbox.id LIMIT $1
            """, limit)
    return [dict(r) for r in rows]


async def mark_reminder(pool, *, reminder_id, delivered):
    async with pool.acquire() as connection:
        if delivered:
            await connection.execute(
                "UPDATE event_reminder_outbox SET status='SENT', "
                "delivered_at=NOW(), attempts=attempts+1 WHERE id=$1",
                reminder_id)
        else:
            await connection.execute(
                """
                UPDATE event_reminder_outbox SET status='FAILED',
                    attempts=attempts+1,
                    next_attempt_at=NOW() +
                        (POWER(2, attempts) || ' minutes')::interval
                WHERE id=$1
                """, reminder_id)
