"""Shared staff audit-log writing.

Uses the exact ``staff_audit_logs`` columns the marketplace cog already
writes. Callers own the transaction: pass the connection that is already
inside the decision transaction so the audit row commits or rolls back
together with the decision it describes.

Never put credentials, tokens, storage keys for private evidence, or
evidence contents into ``details``.
"""

import json
from typing import Any, Mapping, Optional


async def insert_staff_audit(
    connection,
    *,
    guild_id: int | str,
    actor_discord_id: int | str,
    action_key: str,
    target_type: str,
    target_id: int | str,
    reason: Optional[str] = None,
    details: Optional[Mapping[str, Any]] = None,
) -> None:
    await connection.execute(
        """
        INSERT INTO staff_audit_logs (
            guild_id,
            actor_discord_id,
            action_key,
            target_type,
            target_id,
            reason,
            details
        )
        VALUES ($1, $2, $3, $4, $5, $6, $7::jsonb)
        """,
        str(guild_id),
        str(actor_discord_id),
        action_key,
        target_type,
        str(target_id),
        reason,
        json.dumps(dict(details or {})),
    )
