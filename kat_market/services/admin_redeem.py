"""Single-use admin invitation redemption (V52).

Bound to env owner ID and main/root guild ID, hash-only
storage, one successful redemption, revocable by owner.
Grants only the configured KAT Market Admin role — never
server ownership or Discord Administrator.
"""

import hashlib
import os

from kat_market.services.access_control import (
    global_creator_ids, is_global_creator,
    normalize_discord_id)


def _hash(code):
    return hashlib.sha256(str(code).strip().encode()).hexdigest()


def main_guild_id():
    raw = ((os.getenv("KAT_MAIN_GUILD_ID") or os.getenv("KAT_ROOT_GUILD_ID"))
           or os.getenv("GUILD_ID") or "").strip()
    return raw or None


async def redeem(pool, *, code, user_id, guild_id):
    if not global_creator_ids():
        raise PermissionError(
            "Owner ID is not configured on the bot host. "
            "Set KAT_OWNER_DISCORD_ID to your Discord user "
            f"ID (yours: {normalize_discord_id(user_id)}) "
            "in bot-hosting Environment, then restart.")
    if not is_global_creator(user_id):
        raise PermissionError(
            "Unauthorized user: this invitation is bound to "
            "the configured KAT owner. Your Discord ID is "
            f"{normalize_discord_id(user_id)} — if that is "
            "you, KAT_OWNER_DISCORD_ID on the host is set to "
            "a different ID; fix it and restart.")
    expected_guild = main_guild_id()
    if expected_guild and str(guild_id) != expected_guild:
        raise PermissionError(
            "This invitation can only be redeemed in the "
            "main KAT Market server.")
    async with pool.acquire() as conn:
        async with conn.transaction():
            row = await conn.fetchrow(
                "SELECT * FROM admin_invitation_codes WHERE "
                "code_hash=$1 FOR UPDATE", _hash(code))
            if row is None:
                raise ValueError("Invalid invitation code.")
            if row["revoked_at"] is not None:
                raise ValueError("This invitation was revoked.")
            if row["redeemed_at"] is not None:
                raise ValueError(
                    "This invitation was already redeemed.")
            await conn.execute(
                "UPDATE admin_invitation_codes SET "
                "redeemed_at=NOW(), redeemed_by_discord_id=$2, "
                "redeemed_guild_id=$3 WHERE id=$1",
                row["id"], str(user_id), str(guild_id))
    return True


async def revoke(pool, *, actor_id):
    if not is_global_creator(actor_id):
        raise PermissionError("Global Creator only.")
    result = await pool.execute(
        "UPDATE admin_invitation_codes SET revoked_at=NOW() "
        "WHERE redeemed_at IS NULL AND revoked_at IS NULL")
    return result
