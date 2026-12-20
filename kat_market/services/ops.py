"""Production operations (Milestone I).

Health checks, stuck-listing monitoring, storage orphan detection,
secret/private-evidence redacted logging.
"""

import logging
import re
from typing import Any, Dict, List

logger = logging.getLogger("kat_market.ops")

_SECRET_PATTERNS = [
    re.compile(r"(?i)(token|password|secret|api[_-]?key|authorization)"
               r"(\s*[:=]\s*)\S+"),
    re.compile(r"postgres(?:ql)?://[^\s]+"),
    re.compile(r"[\w-]{24,}\.[\w-]{6,}\.[\w-]{20,}"),  # discord-ish
]


def redact(text: str) -> str:
    """Redact secrets/connection strings from log text."""
    result = str(text)
    for pattern in _SECRET_PATTERNS:
        result = pattern.sub(
            lambda m: (m.group(1) + m.group(2) + "[REDACTED]")
            if m.lastindex and m.lastindex >= 2 else "[REDACTED]",
            result)
    return result


class RedactingFilter(logging.Filter):
    def filter(self, record):
        record.msg = redact(record.getMessage())
        record.args = ()
        return True


def install_redacted_logging():
    root = logging.getLogger("kat_market")
    if not any(isinstance(f, RedactingFilter) for f in root.filters):
        root.addFilter(RedactingFilter())


async def health_check(pool) -> Dict[str, Any]:
    """Database + storage + queue health (no secrets exposed)."""
    health: Dict[str, Any] = {}
    try:
        async with pool.acquire() as connection:
            await connection.fetchval("SELECT 1")
            health["database"] = "ok"
            health["failed_discord_actions"] = int(
                await connection.fetchval(
                    "SELECT COUNT(*) FROM discord_action_queue "
                    "WHERE status='FAILED'") or 0)
            health["pending_discord_actions"] = int(
                await connection.fetchval(
                    "SELECT COUNT(*) FROM discord_action_queue "
                    "WHERE status IN ('PENDING','PROCESSING')") or 0)
    except Exception as error:
        health["database"] = f"error: {type(error).__name__}"
    try:
        from kat_market.services.object_storage import (
            test_storage_connection,
        )
        await test_storage_connection()
        health["object_storage"] = "ok"
    except Exception as error:
        health["object_storage"] = f"error: {type(error).__name__}"
    from kat_market.ai.companion import ai_configured
    from kat_market.services.whatsapp import whatsapp_configured
    health["kat_ai_configured"] = ai_configured()
    health["whatsapp_configured"] = whatsapp_configured()
    return health


async def stuck_listings(pool, *, guild_id, older_than_hours=48):
    async with pool.acquire() as connection:
        cars = await connection.fetch(
            """
            SELECT id, car_name, created_at FROM vehicle_listings
            WHERE guild_id=$1 AND status='PENDING'
              AND created_at < NOW() - ($2 || ' hours')::interval
            ORDER BY created_at LIMIT 20
            """, str(guild_id), str(older_than_hours))
        market = await connection.fetch(
            """
            SELECT id, category, title, created_at
            FROM marketplace_listings
            WHERE guild_id=$1 AND status='PENDING'
              AND created_at < NOW() - ($2 || ' hours')::interval
            ORDER BY created_at LIMIT 20
            """, str(guild_id), str(older_than_hours))
    return {"cars": [dict(r) for r in cars],
            "marketplace": [dict(r) for r in market]}


async def referenced_object_keys(pool) -> List[str]:
    """All storage keys referenced by the database."""
    keys: List[str] = []
    async with pool.acquire() as connection:
        for sql in (
            "SELECT object_key FROM vehicle_listing_images",
            "SELECT object_key FROM marketplace_images",
            "SELECT object_key FROM scam_report_evidence",
        ):
            try:
                rows = await connection.fetch(sql)
                keys.extend(r["object_key"] for r in rows)
            except Exception:
                continue
    return keys


async def orphan_report(pool, *, stored_keys: List[str]):
    """Compare stored objects vs DB references (report only).

    Deletion stays a deliberate staff action; this never deletes.
    """
    referenced = set(await referenced_object_keys(pool))
    orphans = [k for k in stored_keys if k not in referenced]
    missing = [k for k in referenced if k not in set(stored_keys)]
    return {"orphan_objects": orphans, "missing_objects": missing,
            "referenced_count": len(referenced)}
