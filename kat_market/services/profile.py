"""Premium member profile data (V17): real records only."""

from typing import Any, Dict


async def _count(conn, query, *args):
    try:
        return int(await conn.fetchval(query, *args) or 0)
    except Exception:
        return 0


async def profile_data(pool, *, guild_id: int,
                       user_discord_id: int) -> Dict[str, Any]:
    gid, uid = str(guild_id), str(user_discord_id)
    async with pool.acquire() as conn:
        member = await conn.fetchrow(
            "SELECT * FROM member_profiles "
            "WHERE discord_user_id=$1", uid)
        wallet = await conn.fetchrow(
            "SELECT * FROM coin_wallets WHERE guild_id=$1 AND "
            "discord_user_id=$2", gid, uid)
        custom = await conn.fetchrow(
            "SELECT * FROM profile_customisation WHERE "
            "guild_id=$1 AND discord_user_id=$2", gid, uid)
        stats = {
            "active_listings": await _count(conn,
                "SELECT (SELECT COUNT(*) FROM vehicle_listings "
                "WHERE guild_id=$1 AND seller_discord_id=$2 AND "
                "status='ACTIVE') + (SELECT COUNT(*) FROM "
                "marketplace_listings WHERE guild_id=$1 AND "
                "seller_discord_id=$2 AND status='APPROVED')",
                gid, uid),
            "verified_sales": await _count(conn,
                "SELECT COUNT(*) FROM listing_sale_records WHERE "
                "guild_id=$1 AND seller_discord_id=$2 AND "
                "verified=TRUE", gid, uid),
            "verified_purchases": await _count(conn,
                "SELECT COUNT(*) FROM listing_sale_records WHERE "
                "guild_id=$1 AND buyer_discord_id=$2 AND "
                "verified=TRUE", gid, uid),
            "events_attended": await _count(conn,
                "SELECT COUNT(*) FROM event_registrations er "
                "JOIN events e ON e.id=er.event_id WHERE "
                "e.guild_id=$1 AND er.discord_user_id=$2",
                gid, uid),
            "events_hosted": await _count(conn,
                "SELECT COUNT(*) FROM events WHERE guild_id=$1 "
                "AND host_discord_id=$2", gid, uid),
            "wishlist": await _count(conn,
                "SELECT COUNT(*) FROM wishlist_entries WHERE "
                "guild_id=$1 AND user_discord_id=$2 AND "
                "status='ACTIVE'", gid, uid),
            "badges": await _count(conn,
                "SELECT COUNT(*) FROM user_badges WHERE "
                "guild_id=$1 AND discord_user_id=$2", gid, uid),
            "inventory_items": await _count(conn,
                "SELECT COALESCE(SUM(quantity),0) FROM "
                "user_inventory WHERE guild_id=$1 AND "
                "discord_user_id=$2", gid, uid),
        }
        badges = []
        try:
            rows = await conn.fetch(
                "SELECT b.name FROM user_badges ub JOIN badges b "
                "ON b.id=ub.badge_id WHERE ub.guild_id=$1 AND "
                "ub.discord_user_id=$2 ORDER BY ub.awarded_at",
                gid, uid)
            badges = [r["name"] for r in rows]
        except Exception:
            pass
    return {
        "member": dict(member) if member else {},
        "wallet": dict(wallet) if wallet else
        {"balance": 0, "xp": 0, "reputation": 0},
        "custom": dict(custom) if custom else {},
        "stats": stats, "badges": badges,
    }


async def update_customisation(pool, *, guild_id: int,
                               user_discord_id: int, **fields):
    allowed = {"theme", "banner_key", "frame_key", "title",
               "about_me", "accent_colour", "is_public",
               "wallet_visible", "history_visible"}
    updates = {k: v for k, v in fields.items()
               if k in allowed and v is not None}
    if "about_me" in updates and len(updates["about_me"]) > 300:
        raise ValueError("About Me max 300 characters.")
    if "theme" in updates and updates["theme"] not in (
            "violet", "neon", "royal", "dark_elite", "default"):
        raise ValueError("Unknown theme.")
    async with pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO profile_customisation (guild_id, "
            "discord_user_id) VALUES ($1,$2) ON CONFLICT DO NOTHING",
            str(guild_id), str(user_discord_id))
        for field, value in updates.items():
            await conn.execute(
                f"UPDATE profile_customisation SET {field}=$3, "
                "updated_at=NOW() WHERE guild_id=$1 AND "
                "discord_user_id=$2",
                str(guild_id), str(user_discord_id), value)
        row = await conn.fetchrow(
            "SELECT * FROM profile_customisation WHERE "
            "guild_id=$1 AND discord_user_id=$2",
            str(guild_id), str(user_discord_id))
    return dict(row)
