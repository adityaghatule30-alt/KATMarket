"""Centralised staff permission checks for vehicle review.

Built against the existing Neon schema, whose staff tables are keyed
by ``role_key``:

* ``staff_role_configs`` requires ``guild_id``, ``role_key``,
  ``discord_role_id``, ``display_name`` and ``is_active`` (plus
  ``hierarchy_level``).
* ``staff_role_permissions`` requires ``guild_id``, ``role_key`` and
  ``permission_key``, records ``granted_by_discord_id``, and has a
  foreign key on ``(guild_id, role_key)`` referencing
  ``staff_role_configs``. That relationship is preserved: the config
  row is always written first, in the same transaction.
* ``staff_permission_overrides`` uses the legacy ``effect`` column
  ('ALLOW' / 'DENY') and ``changed_by_discord_id``. The newer
  ``is_allowed`` boolean is kept in sync by the migration and read as
  a fallback, so old records retain their meaning.

Rules (fail closed):

1. The guild owner and members with the Discord Administrator
   permission are authorised administrators.
2. A per-member override for the ``VEHICLE_REVIEW`` key wins over
   role configuration, in both directions.
3. Otherwise the member must hold the Discord role configured with
   ``/market_staff_setup`` under role_key ``VEHICLE_REVIEWER`` and
   granted the ``VEHICLE_REVIEW`` permission.
4. When no review role is configured, ordinary members are denied.
   Role display names are never used for authorisation, only IDs.
5. Any database error denies access instead of allowing it.

Authorised reviewers are recorded in ``staff_members`` when they make
a decision (see ``vehicle_reviews.decide_listing``).
"""

import logging
from typing import Iterable, Optional

from kat_market.services.audit import insert_staff_audit

logger = logging.getLogger("kat_market.staff_permissions")

VEHICLE_REVIEW_PERMISSION = "VEHICLE_REVIEW"
VEHICLE_REVIEWER_ROLE_KEY = "VEHICLE_REVIEWER"
DEFAULT_DISPLAY_NAME = "Vehicle Reviewer"
# Stored on first configuration only; re-running setup preserves the
# existing hierarchy_level so manual adjustments in Neon survive.
DEFAULT_HIERARCHY_LEVEL = 50


def _override_allows(row) -> Optional[bool]:
    """Interpret an override row, legacy ``effect`` first."""
    if row is None:
        return None
    effect = row.get("effect")
    if effect is not None:
        normalized = str(effect).strip().upper()
        if normalized == "ALLOW":
            return True
        if normalized == "DENY":
            return False
    is_allowed = row.get("is_allowed")
    if is_allowed is not None:
        return bool(is_allowed)
    # An override row with no readable effect denies (fail closed).
    return False


async def has_vehicle_review_permission(
    pool,
    *,
    guild_id: int,
    user_id: int,
    role_ids: Iterable[int],
    is_administrator: bool,
) -> bool:
    """Return True only for administrators or configured review staff."""
    if is_administrator:
        return True

    role_id_strings = [str(role_id) for role_id in role_ids]

    try:
        async with pool.acquire() as connection:
            override = await connection.fetchrow(
                """
                SELECT effect, is_allowed
                FROM staff_permission_overrides
                WHERE guild_id = $1
                  AND discord_user_id = $2
                  AND permission_key = $3
                """,
                str(guild_id),
                str(user_id),
                VEHICLE_REVIEW_PERMISSION,
            )
            override_result = _override_allows(
                dict(override) if override is not None else None
            )
            if override_result is not None:
                return override_result

            if not role_id_strings:
                return False

            allowed = await connection.fetchval(
                """
                SELECT EXISTS (
                    SELECT 1
                    FROM staff_role_configs AS config
                    JOIN staff_role_permissions AS permission
                      ON permission.guild_id = config.guild_id
                     AND permission.role_key = config.role_key
                    WHERE config.guild_id = $1
                      AND config.discord_role_id = ANY($2::varchar[])
                      AND config.is_active = TRUE
                      AND permission.permission_key = $3
                      AND permission.is_active = TRUE
                )
                """,
                str(guild_id),
                role_id_strings,
                VEHICLE_REVIEW_PERMISSION,
            )
            return bool(allowed)
    except Exception:
        # Fail closed: a database or schema problem must never turn
        # into permission for an ordinary member.
        logger.exception(
            "[KAT] Vehicle review permission check failed; denying access."
        )
        return False


async def configure_vehicle_review_role(
    pool,
    *,
    guild_id: int,
    role_id: int,
    actor_discord_id: int,
    display_name: Optional[str] = None,
) -> None:
    """Grant VEHICLE_REVIEW to a Discord role ID (administrator setup).

    Writes the legacy-required columns on both tables, config first so
    the ``(guild_id, role_key)`` foreign key is satisfied, plus an
    audit record -- all in one transaction. Re-running setup with a
    different Discord role replaces the role mapped to
    ``VEHICLE_REVIEWER`` for this guild. Raises on database failure so
    the command layer can report it honestly.
    """
    cleaned_display_name = (
        (display_name or "").strip() or DEFAULT_DISPLAY_NAME
    )[:100]

    async with pool.acquire() as connection:
        async with connection.transaction():
            await connection.execute(
                """
                INSERT INTO staff_role_configs (
                    guild_id,
                    role_key,
                    discord_role_id,
                    display_name,
                    hierarchy_level,
                    is_active,
                    configured_by_discord_id,
                    created_by_discord_id
                )
                VALUES ($1, $2, $3, $4, $5, TRUE, $6, $6)
                ON CONFLICT (guild_id, role_key)
                DO UPDATE SET
                    discord_role_id = EXCLUDED.discord_role_id,
                    display_name = EXCLUDED.display_name,
                    is_active = TRUE,
                    configured_by_discord_id =
                        EXCLUDED.configured_by_discord_id,
                    -- Preserve the original creator; only fill it
                    -- when a legacy row never recorded one.
                    created_by_discord_id = COALESCE(
                        staff_role_configs.created_by_discord_id,
                        EXCLUDED.created_by_discord_id
                    ),
                    updated_at = NOW()
                """,
                str(guild_id),
                VEHICLE_REVIEWER_ROLE_KEY,
                str(role_id),
                cleaned_display_name,
                DEFAULT_HIERARCHY_LEVEL,
                str(actor_discord_id),
            )

            await connection.execute(
                """
                INSERT INTO staff_role_permissions (
                    guild_id,
                    role_key,
                    permission_key,
                    granted_by_discord_id,
                    configured_by_discord_id,
                    discord_role_id,
                    is_active
                )
                VALUES ($1, $2, $3, $4, $4, $5, TRUE)
                ON CONFLICT (guild_id, role_key, permission_key)
                DO UPDATE SET
                    granted_by_discord_id =
                        EXCLUDED.granted_by_discord_id,
                    configured_by_discord_id =
                        EXCLUDED.configured_by_discord_id,
                    discord_role_id = EXCLUDED.discord_role_id,
                    is_active = TRUE,
                    updated_at = NOW()
                """,
                str(guild_id),
                VEHICLE_REVIEWER_ROLE_KEY,
                VEHICLE_REVIEW_PERMISSION,
                str(actor_discord_id),
                str(role_id),
            )

            await insert_staff_audit(
                connection,
                guild_id=guild_id,
                actor_discord_id=actor_discord_id,
                action_key="VEHICLE_REVIEW_ROLE_CONFIGURED",
                target_type="DISCORD_ROLE",
                target_id=role_id,
                reason="Administrator configured vehicle review staff role",
                details={
                    "permission_key": VEHICLE_REVIEW_PERMISSION,
                    "role_key": VEHICLE_REVIEWER_ROLE_KEY,
                },
            )


# --- V13 granular permissions -------------------------------------------
PERMISSIONS = [
    "VEHICLE_REVIEW", "MARKETPLACE_REVIEW", "MARKETPLACE_MANAGE",
    "SECURITY_MANAGE", "MIDDLEMAN_MANAGE", "ECONOMY_MANAGE",
    "EVENT_MANAGE", "EVENT_APPROVE", "PARTNER_MANAGE",
    "PARTNER_REVIEW", "STAFF_MANAGE", "SUPPORT_MANAGE",
    "DONATION_REVIEW", "TICKET_MANAGE", "ADVERTISEMENT_REVIEW",
    "ADVERTISEMENT_PUBLISH", "COMMUNITY_CONFIG", "SYSTEM_MANAGE",
    "WHATSAPP_MANAGE", "SUPPORTER_MANAGE", "COMMUNITY_ANALYTICS",
    "NOTIFICATION_MANAGE",
    "SECURITY_REPORT_REVIEW", "SECURITY_CASE_MANAGE",
    "SECURITY_EVIDENCE_VIEW", "SECURITY_REGISTRY_MANAGE",
    "SECURITY_APPEAL_REVIEW", "TRANSACTION_INVESTIGATE",
    "MEMBER_SECURITY_MANAGE", "SECURITY_SETTINGS_MANAGE",
    "SECURITY_AUDIT_VIEW",
]


async def has_permission(pool, *, guild_id, user_id, role_ids,
                         permission_key, is_administrator) -> bool:
    """Granular permission check (V13).

    Owner/administrator bypass is explicit. Per-member DENY wins
    over role grants; ALLOW wins over missing role. Role IDs only,
    never names. Any database error denies access.
    """
    if permission_key not in PERMISSIONS:
        return False
    if is_administrator:
        return True
    from kat_market.services.access_control import (
        is_global_creator)
    if is_global_creator(user_id):
        return True
    role_id_strings = [str(r) for r in role_ids]
    try:
        async with pool.acquire() as connection:
            override = await connection.fetchrow(
                """
                SELECT effect, is_allowed
                FROM staff_permission_overrides
                WHERE guild_id=$1 AND discord_user_id=$2
                  AND permission_key=$3
                """,
                str(guild_id), str(user_id), permission_key)
            result = _override_allows(
                dict(override) if override is not None else None)
            if result is not None:
                return result
            if not role_id_strings:
                return False
            allowed = await connection.fetchval(
                """
                SELECT EXISTS (
                    SELECT 1 FROM staff_role_configs AS config
                    JOIN staff_role_permissions AS permission
                      ON permission.guild_id=config.guild_id
                     AND permission.role_key=config.role_key
                    WHERE config.guild_id=$1
                      AND config.discord_role_id = ANY($2::varchar[])
                      AND config.is_active=TRUE
                      AND permission.permission_key=$3
                      AND permission.is_active=TRUE
                )
                """,
                str(guild_id), role_id_strings, permission_key)
            return bool(allowed)
    except Exception:
        logger.exception("Permission check failed; denying access.")
        return False


async def configure_role_permission(
    pool, *, guild_id, actor_discord_id, actor_hierarchy,
    discord_role_id, role_key, display_name, permission_key,
    hierarchy_level=50, grant=True,
):
    """Grant/revoke a permission for a configured role (audited).

    Hierarchy: actor cannot configure roles at/above own level.
    """
    if permission_key not in PERMISSIONS:
        raise ValueError("Unknown permission key.")
    if hierarchy_level >= actor_hierarchy:
        raise ValueError(
            "You cannot assign permissions at or above your hierarchy.")
    async with pool.acquire() as connection:
        async with connection.transaction():
            await connection.execute(
                """
                INSERT INTO staff_role_configs (
                    guild_id, role_key, discord_role_id, display_name,
                    hierarchy_level, is_active, created_by_discord_id
                ) VALUES ($1,$2,$3,$4,$5,TRUE,$6)
                ON CONFLICT (guild_id, role_key) DO UPDATE SET
                    discord_role_id=EXCLUDED.discord_role_id,
                    display_name=EXCLUDED.display_name,
                    is_active=TRUE
                """,
                str(guild_id), role_key, str(discord_role_id),
                display_name, hierarchy_level,
                str(actor_discord_id))
            if grant:
                await connection.execute(
                    """
                    INSERT INTO staff_role_permissions (
                        guild_id, role_key, permission_key,
                        granted_by_discord_id, is_active
                    ) VALUES ($1,$2,$3,$4,TRUE)
                    ON CONFLICT (guild_id, role_key, permission_key)
                    DO UPDATE SET is_active=TRUE,
                        granted_by_discord_id=EXCLUDED.granted_by_discord_id
                    """,
                    str(guild_id), role_key, permission_key,
                    str(actor_discord_id))
            else:
                await connection.execute(
                    """
                    UPDATE staff_role_permissions SET is_active=FALSE
                    WHERE guild_id=$1 AND role_key=$2
                      AND permission_key=$3
                    """,
                    str(guild_id), role_key, permission_key)
            await insert_staff_audit(
                connection, guild_id=guild_id,
                actor_discord_id=actor_discord_id,
                action_key="PERMISSION_GRANTED" if grant
                else "PERMISSION_REVOKED",
                target_type="STAFF_ROLE", target_id=discord_role_id,
                reason=permission_key,
                details={"role_key": role_key})
    return True


async def set_member_override(
    pool, *, guild_id, actor_discord_id, target_discord_id,
    permission_key, effect,
):
    if permission_key not in PERMISSIONS:
        raise ValueError("Unknown permission key.")
    if effect not in ("ALLOW", "DENY", "CLEAR"):
        raise ValueError("Effect must be ALLOW, DENY or CLEAR.")
    async with pool.acquire() as connection:
        async with connection.transaction():
            if effect == "CLEAR":
                await connection.execute(
                    "DELETE FROM staff_permission_overrides "
                    "WHERE guild_id=$1 AND discord_user_id=$2 "
                    "AND permission_key=$3",
                    str(guild_id), str(target_discord_id),
                    permission_key)
            else:
                await connection.execute(
                    """
                    INSERT INTO staff_permission_overrides (
                        guild_id, discord_user_id, permission_key,
                        effect, is_allowed, changed_by_discord_id,
                        configured_by_discord_id
                    ) VALUES ($1,$2,$3,$4,$5,$6,$6)
                    ON CONFLICT (guild_id, discord_user_id,
                                 permission_key)
                    DO UPDATE SET effect=EXCLUDED.effect,
                        is_allowed=EXCLUDED.is_allowed,
                        changed_by_discord_id=
                            EXCLUDED.changed_by_discord_id
                    """,
                    str(guild_id), str(target_discord_id),
                    permission_key, effect, effect == "ALLOW",
                    str(actor_discord_id))
            await insert_staff_audit(
                connection, guild_id=guild_id,
                actor_discord_id=actor_discord_id,
                action_key=f"PERMISSION_OVERRIDE_{effect}",
                target_type="STAFF_MEMBER",
                target_id=target_discord_id, reason=permission_key,
                details={})
    return True
