"""V33 quality: reviews, price intelligence, emergency controls.

Reviews only on verified deals. Asking prices never count as
verified sales. Emergency pauses never delete data.
"""

from typing import Any, Dict, List

CONTROLS = ("MARKETPLACE_SUBMISSIONS", "TRANSACTIONS",
            "DEAL_ASSIGNMENTS", "NETWORK_SYNDICATION",
            "NOTIFICATIONS", "MAINTENANCE")


async def submit_review(pool, *, deal_id, reviewer_discord_id,
                        reviewee_discord_id, rating, comment=None):
    if not 1 <= int(rating) <= 5:
        raise ValueError("Rating must be 1-5.")
    async with pool.acquire() as conn:
        deal = await conn.fetchrow(
            "SELECT * FROM deal_registry WHERE deal_id=$1",
            deal_id)
        if not deal:
            raise ValueError("Verified deal not found.")
        participants = {deal["seller_discord_id"],
                        deal["buyer_discord_id"],
                        deal["middleman_discord_id"]}
        if str(reviewer_discord_id) not in participants:
            raise PermissionError(
                "Only deal participants can review.")
        if str(reviewee_discord_id) not in participants or \
                str(reviewee_discord_id) == str(reviewer_discord_id):
            raise ValueError("Reviewee must be another participant.")
        row = await conn.fetchrow(
            "INSERT INTO trade_reviews (deal_id, "
            "reviewer_discord_id, reviewee_discord_id, rating, "
            "comment) VALUES ($1,$2,$3,$4,$5) "
            "ON CONFLICT (deal_id, reviewer_discord_id, "
            "reviewee_discord_id) DO NOTHING RETURNING *",
            deal_id, str(reviewer_discord_id),
            str(reviewee_discord_id), int(rating), comment)
    if not row:
        raise ValueError("You already reviewed this person "
                         "for this deal.")
    return dict(row)


async def reputation(pool, *, user_discord_id) -> Dict[str, Any]:
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT COUNT(*) AS reviews, "
            "COALESCE(AVG(rating),0) AS average "
            "FROM trade_reviews WHERE reviewee_discord_id=$1 "
            "AND status='PUBLISHED'", str(user_discord_id))
        deals = await conn.fetchval(
            "SELECT COUNT(*) FROM deal_registry WHERE "
            "seller_discord_id=$1 OR buyer_discord_id=$1",
            str(user_discord_id))
    return {"reviews": int(row["reviews"]),
            "average_rating": round(float(row["average"]), 2),
            "verified_deals": int(deals or 0),
            "verified_trader": int(deals or 0) >= 5
            and float(row["average"] or 0) >= 4}


async def price_intelligence(pool, *, category=None,
                             item_query=None) -> Dict[str, Any]:
    """Verified sold prices only, with sample size."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT COUNT(*) AS samples, "
            "COALESCE(AVG(final_price),0) AS average, "
            "COALESCE(MIN(final_price),0) AS lowest, "
            "COALESCE(MAX(final_price),0) AS highest "
            "FROM deal_registry WHERE status='VERIFIED' "
            "AND ($1::text IS NULL OR category=$1) "
            "AND ($2::text IS NULL OR item_name ILIKE "
            "'%' || $2 || '%')", category, item_query)
    samples = int(row["samples"])
    return {"samples": samples,
            "average_verified_price": int(row["average"]),
            "lowest": int(row["lowest"]),
            "highest": int(row["highest"]),
            "confidence": "HIGH" if samples >= 10 else
            "MEDIUM" if samples >= 3 else "LOW"}


async def set_emergency(pool, *, control_key, paused, actor_id,
                        reason=None):
    from kat_market.services.access_control import (
        is_global_creator)
    if not is_global_creator(actor_id):
        raise PermissionError("Global Creator only.")
    if control_key not in CONTROLS:
        raise ValueError("Unknown control.")
    async with pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO emergency_controls (control_key, "
            "is_paused, changed_by, reason, updated_at) "
            "VALUES ($1,$2,$3,$4,NOW()) ON CONFLICT (control_key) "
            "DO UPDATE SET is_paused=EXCLUDED.is_paused, "
            "changed_by=EXCLUDED.changed_by, "
            "reason=EXCLUDED.reason, updated_at=NOW()",
            control_key, bool(paused), str(actor_id), reason)


async def is_paused(pool, *, control_key) -> bool:
    async with pool.acquire() as conn:
        value = await conn.fetchval(
            "SELECT is_paused FROM emergency_controls "
            "WHERE control_key=$1", control_key)
    return bool(value)


async def emergency_status(pool) -> List[Dict[str, Any]]:
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT * FROM emergency_controls ORDER BY control_key")
    return [dict(r) for r in rows]
