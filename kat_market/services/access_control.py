"""Global Creator + authorised server owners (V28).

Authority from env KAT_GLOBAL_OWNER_IDS / KAT_OWNER_DISCORD_ID
and Neon records only — never role names or usernames.
"""

import os
from typing import List, Optional

DELEGATABLE = (
    "LOCAL_MARKETPLACE_MANAGE", "LOCAL_SUPPORT_MANAGE",
    "LOCAL_EVENT_MANAGE", "LOCAL_ADVERTISEMENT_MANAGE",
    "LOCAL_COMMUNITY_MANAGE", "LOCAL_NOTIFICATION_MANAGE",
)


def normalize_discord_id(value) -> str:
    """Extract digits from IDs pasted as <@123>, "123", 123."""
    import re
    digits = re.sub(r"\D", "", str(value or ""))
    return digits


def global_creator_ids() -> set:
    ids = set()
    for raw in (os.getenv("KAT_GLOBAL_OWNER_IDS", ""),
                os.getenv("KAT_OWNER_DISCORD_ID", ""),
                os.getenv("KAT_BOT_OWNER_ID", "")):
        for part in raw.replace(";", ",").split(","):
            normalized = normalize_discord_id(part)
            if normalized:
                ids.add(normalized)
    return ids


def main_guild_id() -> str:
    for name in ("KAT_MAIN_GUILD_ID", "KAT_ROOT_GUILD_ID",
                 "GUILD_ID"):
        value = normalize_discord_id(os.getenv(name, ""))
        if value:
            return value
    return ""


def is_main_guild(guild_id) -> bool:
    main = main_guild_id()
    return bool(main) and \
        normalize_discord_id(guild_id) == main


def is_global_creator(user_discord_id) -> bool:
    return normalize_discord_id(user_discord_id) in \
        global_creator_ids()


async def apply_for_server(pool, *, applicant_discord_id,
                           applicant_username, guild_id,
                           guild_name, description, purpose,
                           community_size=None):
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "INSERT INTO server_applications "
            "(applicant_discord_id, applicant_username, guild_id, "
            "guild_name, description, purpose, community_size) "
            "VALUES ($1,$2,$3,$4,$5,$6,$7) RETURNING *",
            str(applicant_discord_id), applicant_username,
            str(guild_id), guild_name, description, purpose,
            community_size)
    result = dict(row)
    result["public_id"] = f"KAT-APP-{result['id']:06d}"
    return result


async def decide_application(pool, *, application_id, approver_id,
                             approve: bool):
    if not is_global_creator(approver_id):
        raise PermissionError("Global Creator only.")
    async with pool.acquire() as conn:
        async with conn.transaction():
            app = await conn.fetchrow(
                "SELECT * FROM server_applications WHERE id=$1 "
                "FOR UPDATE", int(application_id))
            if not app:
                raise ValueError("Application not found.")
            if app["applicant_discord_id"] == str(approver_id) \
                    and not is_global_creator(approver_id):
                raise PermissionError("Cannot approve your own.")
            if app["status"] not in ("PENDING", "UNDER_REVIEW"):
                raise ValueError("Application already decided.")
            status = "APPROVED" if approve else "REJECTED"
            await conn.execute(
                "UPDATE server_applications SET status=$2, "
                "reviewed_by=$3, updated_at=NOW() WHERE id=$1",
                int(application_id), status, str(approver_id))
            if approve:
                await conn.execute(
                    "INSERT INTO authorized_server_owners "
                    "(guild_id, guild_name, owner_discord_id, "
                    "application_id, approved_by, status) "
                    "VALUES ($1,$2,$3,$4,$5,'ACTIVE') "
                    "ON CONFLICT (guild_id) DO UPDATE SET "
                    "owner_discord_id=EXCLUDED.owner_discord_id, "
                    "status='ACTIVE', approved_by=EXCLUDED.approved_by",
                    app["guild_id"], app["guild_name"],
                    app["applicant_discord_id"],
                    int(application_id), str(approver_id))
    return status


async def get_owner_record(pool, *, guild_id) -> Optional[dict]:
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM authorized_server_owners "
            "WHERE guild_id=$1", str(guild_id))
    return dict(row) if row else None


async def can_manage_server(pool, *, guild_id, user_discord_id,
                            permission=None) -> bool:
    if is_global_creator(user_discord_id):
        return True
    record = await get_owner_record(pool, guild_id=guild_id)
    if not record or record["status"] != "ACTIVE":
        return False
    if record["owner_discord_id"] == str(user_discord_id):
        return True
    if permission and permission in DELEGATABLE:
        async with pool.acquire() as conn:
            granted = await conn.fetchval(
                "SELECT 1 FROM server_delegations WHERE "
                "guild_id=$1 AND user_discord_id=$2 AND "
                "permission=$3", str(guild_id),
                str(user_discord_id), permission)
        return bool(granted)
    return False


async def delegate(pool, *, guild_id, owner_id, user_discord_id,
                   permission):
    if permission not in DELEGATABLE:
        raise ValueError("Permission is not delegatable.")
    if not await can_manage_server(
            pool, guild_id=guild_id, user_discord_id=owner_id):
        raise PermissionError("Registered owner only.")
    async with pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO server_delegations (guild_id, "
            "user_discord_id, permission, granted_by) "
            "VALUES ($1,$2,$3,$4) ON CONFLICT DO NOTHING",
            str(guild_id), str(user_discord_id), permission,
            str(owner_id))


async def request_transfer(pool, *, guild_id, from_id, to_id):
    record = await get_owner_record(pool, guild_id=guild_id)
    if not record or record["owner_discord_id"] != str(from_id):
        raise PermissionError("Registered owner only.")
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "INSERT INTO owner_transfers (guild_id, "
            "from_discord_id, to_discord_id) VALUES ($1,$2,$3) "
            "RETURNING *", str(guild_id), str(from_id), str(to_id))
    return dict(row)


async def approve_transfer(pool, *, transfer_id, approver_id):
    if not is_global_creator(approver_id):
        raise PermissionError("Global Creator only.")
    async with pool.acquire() as conn:
        async with conn.transaction():
            transfer = await conn.fetchrow(
                "SELECT * FROM owner_transfers WHERE id=$1 "
                "FOR UPDATE", int(transfer_id))
            if not transfer or transfer["status"] != "PENDING":
                raise ValueError("Transfer not pending.")
            await conn.execute(
                "UPDATE authorized_server_owners SET "
                "owner_discord_id=$2 WHERE guild_id=$1 AND "
                "owner_discord_id=$3", transfer["guild_id"],
                transfer["to_discord_id"],
                transfer["from_discord_id"])
            await conn.execute(
                "UPDATE owner_transfers SET status='APPROVED', "
                "approved_by=$2 WHERE id=$1", int(transfer_id),
                str(approver_id))
            # Delegations do not carry to new owner silently.
            await conn.execute(
                "DELETE FROM server_delegations WHERE guild_id=$1",
                transfer["guild_id"])
    return True


async def set_server_status(pool, *, guild_id, actor_id, status):
    if not is_global_creator(actor_id):
        raise PermissionError("Global Creator only.")
    if status not in ("ACTIVE", "SUSPENDED", "REMOVED"):
        raise ValueError("Invalid status.")
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE authorized_server_owners SET status=$2 "
            "WHERE guild_id=$1", str(guild_id), status)


async def list_servers(pool) -> List[dict]:
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT * FROM authorized_server_owners "
            "ORDER BY approved_at")
    return [dict(r) for r in rows]


async def pending_applications(pool) -> List[dict]:
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT * FROM server_applications WHERE status IN "
            "('PENDING','UNDER_REVIEW') ORDER BY created_at")
    return [dict(r) for r in rows]
