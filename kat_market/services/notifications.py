"""Central notification service (V19).

One event -> independent deliveries (Discord DM / WhatsApp).
Durable outbox, idempotent, at-least-once (never claimed
exactly-once), per-user rate limit, dead-letter after max attempts.
"""

from datetime import datetime, timedelta, timezone

CATEGORIES = (
    "MARKETPLACE", "BUYER_OFFERS", "SELLER_INQUIRIES",
    "LISTING_STATUS", "AUCTIONS", "GIVEAWAYS", "EVENTS",
    "MIDDLEMAN", "NETWORK", "COINS", "SHOP", "SUPPORT",
    "DONATIONS", "ADVERTISEMENTS", "WISHLIST", "SECURITY",
)
MANDATORY = {"SECURITY"}
PER_USER_HOURLY_LIMIT = 30


async def set_preference(pool, *, guild_id, user_discord_id,
                         category, discord_dm=None, whatsapp=None):
    if category not in CATEGORIES and category != "ALL":
        raise ValueError("Unknown notification category.")
    cats = CATEGORIES if category == "ALL" else (category,)
    async with pool.acquire() as conn:
        for cat in cats:
            if cat in MANDATORY and discord_dm is False:
                continue
            await conn.execute(
                """
                INSERT INTO notification_preferences (guild_id,
                    discord_user_id, category, discord_dm, whatsapp)
                VALUES ($1,$2,$3,COALESCE($4,TRUE),
                        COALESCE($5,FALSE))
                ON CONFLICT (guild_id, discord_user_id, category)
                DO UPDATE SET
                    discord_dm=COALESCE($4,
                        notification_preferences.discord_dm),
                    whatsapp=COALESCE($5,
                        notification_preferences.whatsapp),
                    updated_at=NOW()
                """, str(guild_id) if guild_id else "GLOBAL",
                str(user_discord_id), cat, discord_dm, whatsapp)


async def preferences(pool, *, guild_id, user_discord_id):
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT * FROM notification_preferences WHERE "
            "discord_user_id=$1 AND guild_id IN ('GLOBAL',$2)",
            str(user_discord_id),
            str(guild_id) if guild_id else "GLOBAL")
    result = {c: {"discord_dm": True, "whatsapp": False}
              for c in CATEGORIES}
    for row in rows:  # guild-specific overrides global
        result[row["category"]] = {
            "discord_dm": row["discord_dm"],
            "whatsapp": row["whatsapp"]}
    return result


async def notify(pool, *, guild_id, recipient_discord_id, category,
                 title, body, idempotency_key, related_id=None):
    """Create event + deliveries honouring preferences.
    Returns event dict or None if suppressed/duplicate."""
    if category not in CATEGORIES:
        raise ValueError("Unknown notification category.")
    prefs = await preferences(
        pool, guild_id=guild_id,
        user_discord_id=recipient_discord_id)
    pref = prefs[category]
    async with pool.acquire() as conn:
        async with conn.transaction():
            recent = await conn.fetchval(
                "SELECT COUNT(*) FROM notification_events WHERE "
                "recipient_discord_id=$1 AND created_at > "
                "NOW() - INTERVAL '1 hour'",
                str(recipient_discord_id))
            event = await conn.fetchrow(
                """
                INSERT INTO notification_events (guild_id,
                    recipient_discord_id, category, title, body,
                    related_id, idempotency_key)
                VALUES ($1,$2,$3,$4,$5,$6,$7)
                ON CONFLICT (idempotency_key) DO NOTHING
                RETURNING *
                """, str(guild_id) if guild_id else None,
                str(recipient_discord_id), category, title, body,
                str(related_id) if related_id else None,
                idempotency_key)
            if event is None:
                return None  # duplicate event
            channels = []
            if pref["discord_dm"] or category in MANDATORY:
                channels.append("DISCORD_DM")
            if pref["whatsapp"]:
                channels.append("WHATSAPP")
            if int(recent or 0) >= PER_USER_HOURLY_LIMIT and \
                    category not in MANDATORY:
                channels = []
            if not channels:
                await conn.execute(
                    "INSERT INTO notification_deliveries (event_id,"
                    " channel, status) VALUES ($1,'DISCORD_DM',"
                    "'SUPPRESSED')", event["id"])
            for channel in channels:
                await conn.execute(
                    "INSERT INTO notification_deliveries (event_id,"
                    " channel) VALUES ($1,$2) "
                    "ON CONFLICT (event_id, channel) DO NOTHING",
                    event["id"], channel)
    return dict(event)


async def claim_deliveries(pool, *, limit=20):
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            UPDATE notification_deliveries SET
                status='PROCESSING', locked_at=NOW(),
                attempts=attempts+1
            WHERE id IN (
                SELECT id FROM notification_deliveries
                WHERE (status IN ('PENDING','RETRY_PENDING')
                       AND (next_retry_at IS NULL
                            OR next_retry_at <= NOW()))
                   OR (status='PROCESSING'
                       AND locked_at < NOW() - INTERVAL '5 minutes')
                ORDER BY created_at LIMIT $1
                FOR UPDATE SKIP LOCKED)
            RETURNING *
            """, limit)
        result = []
        for row in rows:
            event = await conn.fetchrow(
                "SELECT * FROM notification_events WHERE id=$1",
                row["event_id"])
            result.append({**dict(row), "event": dict(event)})
    return result


async def mark_delivery(pool, *, delivery_id, success,
                        error=None, permanent=False):
    async with pool.acquire() as conn:
        if success:
            await conn.execute(
                "UPDATE notification_deliveries SET status='SENT',"
                " delivered_at=NOW(), last_error=NULL WHERE id=$1",
                delivery_id)
            return "SENT"
        row = await conn.fetchrow(
            "SELECT attempts, max_attempts FROM "
            "notification_deliveries WHERE id=$1", delivery_id)
        if permanent or row["attempts"] >= row["max_attempts"]:
            await conn.execute(
                "UPDATE notification_deliveries SET status='FAILED',"
                " last_error=$2 WHERE id=$1", delivery_id, error)
            return "FAILED"
        backoff = min(3600, 60 * (2 ** row["attempts"]))
        await conn.execute(
            "UPDATE notification_deliveries SET "
            "status='RETRY_PENDING', last_error=$2, "
            "next_retry_at=NOW() + ($3 || ' seconds')::interval "
            "WHERE id=$1", delivery_id, error, str(backoff))
        return "RETRY_PENDING"


async def history(pool, *, user_discord_id, limit=15, offset=0):
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT e.*, d.status AS delivery_status, d.is_read
            FROM notification_events e
            LEFT JOIN notification_deliveries d
              ON d.event_id=e.id AND d.channel='DISCORD_DM'
            WHERE e.recipient_discord_id=$1
            ORDER BY e.created_at DESC LIMIT $2 OFFSET $3
            """, str(user_discord_id), limit, offset)
    return [dict(r) for r in rows]


async def mark_all_read(pool, *, user_discord_id):
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE notification_deliveries SET is_read=TRUE "
            "WHERE event_id IN (SELECT id FROM notification_events "
            "WHERE recipient_discord_id=$1)",
            str(user_discord_id))


async def stats(pool, *, guild_id=None):
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT COUNT(*) AS deliveries,
              COUNT(*) FILTER (WHERE d.status='SENT') AS sent,
              COUNT(*) FILTER (WHERE d.status='FAILED') AS failed,
              COUNT(*) FILTER (WHERE d.status IN
                ('PENDING','RETRY_PENDING','PROCESSING')) AS pending
            FROM notification_deliveries d
            JOIN notification_events e ON e.id=d.event_id
            WHERE ($1::text IS NULL OR e.guild_id=$1)
            """, str(guild_id) if guild_id else None)
    return dict(row)
