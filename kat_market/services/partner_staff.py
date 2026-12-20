"""Partner network + Staff Center services (Milestone G).

Partner feeds: public data only, deduped deliveries, restricted
features stay on the main server. Staff appointments are
hierarchy-safe: nobody grants above their own level. Analytics
never use asking prices as completed-sale metrics.
"""

import json
import logging
from typing import Any, Dict, List, Optional

from kat_market.services.audit import insert_staff_audit

logger = logging.getLogger("kat_market.partner_staff")

FEED_CATEGORIES = [
    "VEHICLE_INFO", "SKIN_INFO", "MARKETPLACE",
    "CONFIRMED_SCAM_ALERTS", "PUBLIC_SCAMMERS",
]
STAFF_ROLES = [
    "OWNER", "ADMINISTRATOR", "MARKETPLACE_STAFF", "SECURITY_STAFF",
    "CASH_DEAL_STAFF", "MIDDLEMAN_STAFF", "EVENT_STAFF",
    "ECONOMY_STAFF", "SUPPORT_STAFF",
]
ROLE_HIERARCHY = {role: 100 - index * 10
                  for index, role in enumerate(STAFF_ROLES)}


async def partner_setup(pool, *, guild_id, channel_id, categories,
                        actor_discord_id, enabled=True):
    invalid = [c for c in categories if c not in FEED_CATEGORIES]
    if invalid:
        raise ValueError(f"Unknown feed categories: {invalid}")
    async with pool.acquire() as connection:
        row = await connection.fetchrow(
            """
            INSERT INTO partner_servers (
                guild_id, announcement_channel_id, feed_categories,
                feeds_enabled, setup_by_discord_id
            ) VALUES ($1,$2,$3::jsonb,$4,$5)
            ON CONFLICT (guild_id) DO UPDATE SET
                announcement_channel_id=EXCLUDED.announcement_channel_id,
                feed_categories=EXCLUDED.feed_categories,
                feeds_enabled=EXCLUDED.feeds_enabled,
                setup_by_discord_id=EXCLUDED.setup_by_discord_id,
                updated_at=NOW()
            RETURNING *
            """,
            str(guild_id), str(channel_id), json.dumps(categories),
            enabled, str(actor_discord_id))
    return dict(row)


async def partner_status(pool, *, guild_id):
    async with pool.acquire() as connection:
        row = await connection.fetchrow(
            "SELECT * FROM partner_servers WHERE guild_id=$1",
            str(guild_id))
    return dict(row) if row else None


async def verify_partner(pool, *, guild_id, staff_discord_id,
                         verified=True):
    async with pool.acquire() as connection:
        async with connection.transaction():
            row = await connection.fetchrow(
                """
                UPDATE partner_servers SET is_verified=$2,
                    verified_by_discord_id=$3, updated_at=NOW()
                WHERE guild_id=$1 RETURNING *
                """, str(guild_id), verified, str(staff_discord_id))
            if row is None:
                raise ValueError("Partner server not set up yet.")
            await insert_staff_audit(
                connection, guild_id=guild_id,
                actor_discord_id=staff_discord_id,
                action_key="PARTNER_VERIFIED" if verified
                else "PARTNER_UNVERIFIED",
                target_type="PARTNER_SERVER", target_id=guild_id,
                reason="", details={})
    return dict(row)


async def queue_partner_feed(pool, *, feed_category, source_type,
                             source_id, exclude_guild_id=None):
    """Queue deduped deliveries to verified, enabled partners."""
    if feed_category not in FEED_CATEGORIES:
        raise ValueError("Unknown feed category.")
    queued = 0
    async with pool.acquire() as connection:
        partners = await connection.fetch(
            """
            SELECT * FROM partner_servers
            WHERE feeds_enabled=TRUE AND is_verified=TRUE
              AND is_suspended=FALSE
              AND announcement_channel_id IS NOT NULL
              AND ($1::varchar IS NULL OR guild_id <> $1)
            """,
            str(exclude_guild_id) if exclude_guild_id else None)
        for partner in partners:
            categories = partner["feed_categories"]
            if isinstance(categories, str):
                categories = json.loads(categories)
            if feed_category not in (categories or []):
                continue
            inserted = await connection.fetchval(
                """
                INSERT INTO partner_feed_deliveries (
                    partner_guild_id, feed_category, source_type,
                    source_id
                ) VALUES ($1,$2,$3,$4)
                ON CONFLICT DO NOTHING RETURNING id
                """,
                partner["guild_id"], feed_category, source_type,
                source_id)
            if inserted is not None:
                queued += 1
    return queued


async def pending_deliveries(pool, *, limit=20):
    async with pool.acquire() as connection:
        rows = await connection.fetch(
            """
            SELECT delivery.*, partner.announcement_channel_id
            FROM partner_feed_deliveries AS delivery
            JOIN partner_servers AS partner
              ON partner.guild_id=delivery.partner_guild_id
            WHERE delivery.status IN ('PENDING','FAILED')
              AND delivery.attempts < 5
              AND delivery.next_attempt_at <= NOW()
              AND partner.is_suspended=FALSE
            ORDER BY delivery.id LIMIT $1
            """, limit)
    return [dict(r) for r in rows]


async def mark_delivery(pool, *, delivery_id, delivered=True):
    async with pool.acquire() as connection:
        await connection.execute(
            """
            UPDATE partner_feed_deliveries SET status=$2,
                attempts=attempts+1,
                next_attempt_at=CASE WHEN $2='FAILED'
                    THEN NOW() + (POWER(2, attempts)
                        || ' minutes')::interval
                    ELSE next_attempt_at END,
                delivered_at=CASE WHEN $2='DELIVERED'
                                  THEN NOW() ELSE delivered_at END
            WHERE id=$1
            """, delivery_id,
            "DELIVERED" if delivered else "FAILED")


async def analytics_summary(pool, *, guild_id):
    """Operational + marketplace analytics. Verified sales only."""
    async with pool.acquire() as connection:
        async def one(sql, *args):
            return await connection.fetchval(sql, *args)

        guild = str(guild_id)
        summary = {
            "vehicle_listings_total": await one(
                "SELECT COUNT(*) FROM vehicle_listings "
                "WHERE guild_id=$1", guild),
            "vehicle_listings_active": await one(
                "SELECT COUNT(*) FROM vehicle_listings "
                "WHERE guild_id=$1 AND status='APPROVED'", guild),
            "marketplace_listings_total": await one(
                "SELECT COUNT(*) FROM marketplace_listings "
                "WHERE guild_id=$1", guild),
            "pending_listings": (await one(
                "SELECT COUNT(*) FROM vehicle_listings "
                "WHERE guild_id=$1 AND status='PENDING'", guild)
                + await one(
                    "SELECT COUNT(*) FROM marketplace_listings "
                    "WHERE guild_id=$1 AND status='PENDING'", guild)),
            "verified_sales": await one(
                "SELECT COUNT(*) FROM listing_sale_records "
                "WHERE guild_id=$1 AND verified=TRUE", guild),
            "verified_avg_sold_price": await one(
                "SELECT AVG(sold_price)::bigint "
                "FROM listing_sale_records "
                "WHERE guild_id=$1 AND verified=TRUE", guild),
            "scam_reports": await one(
                "SELECT COUNT(*) FROM scam_reports WHERE guild_id=$1",
                guild),
            "confirmed_scammers": await one(
                "SELECT COUNT(*) FROM scam_reports WHERE guild_id=$1 "
                "AND status='CONFIRMED'", guild),
            "active_deals": await one(
                "SELECT COUNT(*) FROM deals WHERE guild_id=$1 "
                "AND status='ASSIGNED'", guild),
            "completed_deals": await one(
                "SELECT COUNT(*) FROM deals WHERE guild_id=$1 "
                "AND status='COMPLETED'", guild),
            "coin_circulation": await one(
                "SELECT COALESCE(SUM(balance),0) FROM coin_wallets "
                "WHERE guild_id=$1", guild),
            "event_registrations": await one(
                "SELECT COUNT(*) FROM event_registrations AS reg "
                "JOIN events ON events.id=reg.event_id "
                "WHERE events.guild_id=$1", guild),
            "failed_discord_actions": await one(
                "SELECT COUNT(*) FROM discord_action_queue "
                "WHERE guild_id=$1 AND status='FAILED'", guild),
            "partners_verified": await one(
                "SELECT COUNT(*) FROM partner_servers "
                "WHERE is_verified=TRUE"),
        }
        by_category = await connection.fetch(
            """
            SELECT category, COUNT(*) AS total
            FROM marketplace_listings WHERE guild_id=$1
            GROUP BY category ORDER BY total DESC
            """, guild)
        summary["listings_by_category"] = {
            r["category"]: int(r["total"]) for r in by_category}
        popular = await connection.fetch(
            """
            SELECT car_name, COUNT(*) AS total FROM vehicle_listings
            WHERE guild_id=$1 GROUP BY car_name
            ORDER BY total DESC LIMIT 5
            """, guild)
        summary["popular_vehicles"] = [
            (r["car_name"], int(r["total"])) for r in popular]
    return {k: (int(v) if isinstance(v, (int, float))
                or (v is not None and str(v).isdigit()) else v)
            for k, v in summary.items()}


async def audit_search(pool, *, guild_id, query="", limit=20):
    async with pool.acquire() as connection:
        rows = await connection.fetch(
            """
            SELECT * FROM staff_audit_logs
            WHERE guild_id=$1
              AND ($2='' OR action_key ILIKE '%' || $2 || '%'
                   OR actor_discord_id=$2 OR target_id=$2)
            ORDER BY id DESC LIMIT $3
            """, str(guild_id), query.strip(), limit)
    return [dict(r) for r in rows]


async def appoint_staff(pool, *, guild_id, actor_discord_id,
                        actor_hierarchy, target_discord_id,
                        role_key, display_name=""):
    """Hierarchy-safe appointment into staff_role_configs/members."""
    if role_key not in STAFF_ROLES:
        raise ValueError("Unknown staff role.")
    level = ROLE_HIERARCHY[role_key]
    if level >= actor_hierarchy:
        raise ValueError(
            "You cannot grant a role at or above your own hierarchy.")
    async with pool.acquire() as connection:
        async with connection.transaction():
            await connection.execute(
                """
                INSERT INTO staff_members (
                    guild_id, discord_user_id, is_active, status,
                    staff_title, appointed_by_discord_id, appointed_at
                ) VALUES ($1,$2,TRUE,'ACTIVE',$3,$4,NOW())
                ON CONFLICT (guild_id, discord_user_id) DO UPDATE SET
                    is_active=TRUE, status='ACTIVE',
                    staff_title=EXCLUDED.staff_title,
                    appointed_by_discord_id=
                        EXCLUDED.appointed_by_discord_id,
                    appointed_at=NOW(), updated_at=NOW()
                """,
                str(guild_id), str(target_discord_id),
                display_name or role_key, str(actor_discord_id))
            await insert_staff_audit(
                connection, guild_id=guild_id,
                actor_discord_id=actor_discord_id,
                action_key="STAFF_APPOINTED", target_type="STAFF_MEMBER",
                target_id=target_discord_id, reason=role_key,
                details={"hierarchy_level": level})
    return {"role_key": role_key, "hierarchy_level": level}


async def remove_staff(pool, *, guild_id, actor_discord_id,
                       actor_hierarchy, target_discord_id,
                       target_hierarchy, reason=""):
    if target_hierarchy >= actor_hierarchy:
        raise ValueError(
            "You cannot remove staff at or above your hierarchy.")
    async with pool.acquire() as connection:
        async with connection.transaction():
            row = await connection.fetchrow(
                """
                UPDATE staff_members SET is_active=FALSE,
                    status='REMOVED', updated_at=NOW()
                WHERE guild_id=$1 AND discord_user_id=$2
                RETURNING *
                """, str(guild_id), str(target_discord_id))
            if row is None:
                raise ValueError("Staff member not found.")
            await insert_staff_audit(
                connection, guild_id=guild_id,
                actor_discord_id=actor_discord_id,
                action_key="STAFF_REMOVED", target_type="STAFF_MEMBER",
                target_id=target_discord_id, reason=reason,
                details={})
    return dict(row)
