"""Central Security Center additions (V27).

Alerts flag activity for human review — never guilt.
"""

from typing import Any, Dict, List, Optional

SECURITY_PERMISSIONS = (
    "SECURITY_REPORT_REVIEW", "SECURITY_CASE_MANAGE",
    "SECURITY_EVIDENCE_VIEW", "SECURITY_REGISTRY_MANAGE",
    "SECURITY_APPEAL_REVIEW", "TRANSACTION_INVESTIGATE",
    "MEMBER_SECURITY_MANAGE", "SECURITY_SETTINGS_MANAGE",
    "SECURITY_AUDIT_VIEW",
)
REPORT_CATEGORIES = (
    "Fake listing", "Payment scam", "Item not delivered",
    "False seller information", "Impersonation", "Fake middleman",
    "Trade manipulation", "Account theft",
    "Discord server impersonation", "Phishing link",
    "Fake giveaway", "Suspicious advertisement", "Other",
)


async def raise_alert(pool, *, alert_type, severity="MEDIUM",
                      origin_guild_id=None, subject_discord_id=None,
                      related_public_id=None, details=None,
                      dedupe_key=None):
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "INSERT INTO security_alerts (alert_type, severity, "
            "origin_guild_id, subject_discord_id, "
            "related_public_id, details, dedupe_key) "
            "VALUES ($1,$2,$3,$4,$5,$6,$7) "
            "ON CONFLICT (dedupe_key) DO UPDATE "
            "SET details=EXCLUDED.details RETURNING *",
            alert_type, severity,
            str(origin_guild_id) if origin_guild_id else None,
            str(subject_discord_id) if subject_discord_id else None,
            related_public_id, details, dedupe_key)
    return dict(row)


async def open_alerts(pool, *, limit=20) -> List[Dict[str, Any]]:
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT * FROM security_alerts WHERE status='OPEN' "
            "ORDER BY created_at DESC LIMIT $1", limit)
    return [dict(r) for r in rows]


async def audit(pool, *, actor_discord_id, guild_id, action,
                target_type=None, target_id=None, old_state=None,
                new_state=None, reason=None):
    async with pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO security_audit (actor_discord_id, "
            "guild_id, action, target_type, target_id, old_state, "
            "new_state, reason) VALUES ($1,$2,$3,$4,$5,$6,$7,$8)",
            str(actor_discord_id) if actor_discord_id else None,
            str(guild_id) if guild_id else None, action,
            target_type, str(target_id) if target_id else None,
            old_state, new_state, reason)


async def add_case_note(pool, *, report_id, author_discord_id,
                        note):
    if not note or not note.strip():
        raise ValueError("Note cannot be empty.")
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "INSERT INTO security_case_notes (report_id, "
            "author_discord_id, note) VALUES ($1,$2,$3) "
            "RETURNING *", int(report_id),
            str(author_discord_id), note.strip())
    return dict(row)


async def case_notes(pool, *, report_id):
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT * FROM security_case_notes WHERE report_id=$1 "
            "ORDER BY created_at", int(report_id))
    return [dict(r) for r in rows]


async def check_duplicate_deal(pool, *, sale_record_id) -> bool:
    """Anomaly: >1 verified deal for one sale record."""
    async with pool.acquire() as conn:
        try:
            count = await conn.fetchval(
                "SELECT COUNT(*) FROM deal_registry "
                "WHERE sale_record_id=$1", int(sale_record_id))
        except Exception:
            return False
    if count and count > 1:
        await raise_alert(
            pool, alert_type="DUPLICATE_DEAL_COMPLETION",
            severity="HIGH",
            details=f"sale_record_id={sale_record_id} count={count}",
            dedupe_key=f"dup-deal:{sale_record_id}")
        return True
    return False


async def dashboard_counts(pool) -> Dict[str, int]:
    async def count(query):
        try:
            return int(await pool.fetchval(query) or 0)
        except Exception:
            return 0
    return {
        "open_cases": await count(
            "SELECT COUNT(*) FROM scam_reports WHERE status IN "
            "('REPORTED','UNDER_INVESTIGATION')"),
        "confirmed": await count(
            "SELECT COUNT(*) FROM scam_reports "
            "WHERE status='CONFIRMED'"),
        "open_alerts": await count(
            "SELECT COUNT(*) FROM security_alerts "
            "WHERE status='OPEN'"),
        "appeals": await count(
            "SELECT COUNT(*) FROM scam_appeals "
            "WHERE status='PENDING'"),
    }
