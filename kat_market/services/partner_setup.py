"""Partner Server Setup (V48).

Activation codes are stored only as SHA-256 hashes, bound to
one guild, expire in 24h and are single-use. Configuration is
per-guild; partner admins can never touch another guild.
"""

import hashlib
import json
import secrets

CHANNEL_KEYS = ("announcements", "notifications", "logs",
                "verification")
ROLE_KEYS = ("verified", "member", "notification")


def _hash(code):
    return hashlib.sha256(code.strip().upper().encode()).hexdigest()


async def _log(conn, guild_id, actor_id, action, details=None):
    await conn.execute(
        "INSERT INTO partner_activity_logs (guild_id, "
        "actor_discord_id, action, details) VALUES ($1,$2,$3,$4)",
        str(guild_id), str(actor_id) if actor_id else None,
        action, json.dumps(details or {}))


async def issue_activation_code(pool, *, guild_id, application_id,
                                actor_id, bound_user_id=None):
    """Return plaintext code once; only its hash is stored."""
    code = "KAT-" + "-".join(
        secrets.token_hex(2).upper() for _ in range(3))
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute(
                "UPDATE partner_activation_codes SET "
                "used_at=NOW() WHERE guild_id=$1 AND used_at "
                "IS NULL", str(guild_id))
            await conn.execute(
                "INSERT INTO partner_activation_codes (guild_id, "
                "application_id, code_hash, expires_at, "
                "bound_user_discord_id) VALUES "
                "($1,$2,$3,NOW()+INTERVAL '24 hours',$4)",
                str(guild_id), application_id, _hash(code),
                str(bound_user_id) if bound_user_id else None)
            updated = await conn.execute(
                "UPDATE partner_configurations SET "
                "status='PENDING_ACTIVATION', updated_at=NOW() "
                "WHERE guild_id=$1", str(guild_id))
            if updated.endswith(" 0"):
                await conn.execute(
                    "INSERT INTO partner_configurations "
                    "(guild_id, status) VALUES "
                    "($1,'PENDING_ACTIVATION')",
                    str(guild_id))
            await _log(conn, guild_id, actor_id, "CODE_ISSUED",
                       {"application_id": application_id})
    return code


async def activate(pool, *, guild_id, code, actor_id,
                   guild_name=None):
    async with pool.acquire() as conn:
        async with conn.transaction():
            current = await conn.fetchval(
                "SELECT status FROM partner_configurations "
                "WHERE guild_id=$1", str(guild_id))
            if current == "ACTIVE":
                raise ValueError(
                    "✅ This server is already active and "
                    "online. No activation code needed — "
                    "use /market setup or /administration.")
            row = await conn.fetchrow(
                "SELECT * FROM partner_activation_codes WHERE "
                "code_hash=$1 FOR UPDATE", _hash(code))
            if row is None:
                raise ValueError("Invalid activation code.")
            if row["guild_id"] != str(guild_id):
                raise ValueError(
                    "This code is bound to a different server.")
            bound = row.get("bound_user_discord_id") \
                if hasattr(row, "get") else None
            if bound and str(bound) != str(actor_id):
                raise ValueError(
                    "This code is bound to a different user.")
            if row["used_at"] is not None:
                raise ValueError("This code was already used.")
            expired = await conn.fetchval(
                "SELECT expires_at < NOW() FROM "
                "partner_activation_codes WHERE id=$1", row["id"])
            if expired:
                raise ValueError(
                    "This code expired (24h). Ask KAT admins "
                    "to regenerate it.")
            await conn.execute(
                "UPDATE partner_activation_codes SET "
                "used_at=NOW(), used_by_discord_id=$2 "
                "WHERE id=$1", row["id"], str(actor_id))
            # No ON CONFLICT: legacy production tables may
            # lack a unique constraint on guild_id (V62).
            updated = await conn.execute(
                "UPDATE partner_configurations SET "
                "status='ACTIVE', activated_at=NOW(), "
                "activated_by_discord_id=$2, updated_at=NOW() "
                "WHERE guild_id=$1",
                str(guild_id), str(actor_id))
            if updated.endswith(" 0"):
                await conn.execute(
                    "INSERT INTO partner_configurations "
                    "(guild_id, status, activated_at, "
                    "activated_by_discord_id) VALUES "
                    "($1,'ACTIVE',NOW(),$2)",
                    str(guild_id), str(actor_id))
            exists = await conn.fetchval(
                "SELECT EXISTS (SELECT 1 FROM partner_servers "
                "WHERE guild_id=$1)", str(guild_id))
            if not exists:
                # Legacy schema has partner_guild_id NOT NULL
                # alongside guild_id (V63 schema-aware insert).
                cols = await conn.fetch(
                    "SELECT column_name, data_type, "
                    "is_nullable, column_default, is_identity ""FROM "
                    "information_schema.columns WHERE "
                    "table_name='partner_servers'")
                fields = ["guild_id", "setup_by_discord_id"]
                values = [str(guild_id), str(actor_id)]
                for col in cols:
                    name = col["column_name"]
                    if name in fields:
                        continue
                    if col["is_nullable"] == "YES" or \
                            col["column_default"] is not None or \
                            col.get("is_identity") == "YES" or \
                            name == "id":
                        continue
                    # Required legacy column: fill sensibly.
                    if name in ("partner_guild_id",):
                        value = str(guild_id)
                    elif name in ("display_name", "name",
                                  "server_name", "title"):
                        value = guild_name or "Partner Server"
                    elif name.endswith("_id"):
                        value = str(actor_id)
                    elif col["data_type"] == "boolean":
                        value = False
                    elif col["data_type"] in (
                            "integer", "bigint", "smallint",
                            "numeric", "double precision"):
                        value = 0
                    elif "timestamp" in col["data_type"] or \
                            col["data_type"] == "date":
                        continue  # DB defaults expected
                    else:
                        value = ""
                    fields.append(name)
                    values.append(value)
                placeholders = ",".join(
                    f"${i + 1}" for i in range(len(values)))
                await conn.execute(
                    "INSERT INTO partner_servers ("
                    + ",".join(fields) + ") VALUES ("
                    + placeholders + ")", *values)
            await _log(conn, guild_id, actor_id, "ACTIVATED")
    return True


async def get_config(pool, *, guild_id):
    row = await pool.fetchrow(
        "SELECT * FROM partner_configurations WHERE guild_id=$1",
        str(guild_id))
    return dict(row) if row else None


def _as_dict(value):
    if isinstance(value, str):
        return json.loads(value or "{}")
    return dict(value or {})


def completion_percent(config):
    if not config:
        return 0
    channels = _as_dict(config.get("channels"))
    roles = _as_dict(config.get("roles"))
    done = sum(1 for k in CHANNEL_KEYS[:3] if channels.get(k))
    done += sum(1 for k in ROLE_KEYS if roles.get(k))
    total = 3 + len(ROLE_KEYS)
    if config.get("status") == "ACTIVE":
        done += 1
    return round(done * 100 / (total + 1))


async def save_setup(pool, *, guild_id, actor_id, channels=None,
                     roles=None, features=None):
    config = await get_config(pool, guild_id=guild_id)
    if not config or config["status"] not in ("ACTIVE",):
        raise ValueError(
            "Partner system is not active for this server. "
            "Activate first with /set partner-activate.")
    merged_channels = {**_as_dict(config["channels"]),
                       **(channels or {})}
    merged_roles = {**_as_dict(config["roles"]), **(roles or {})}
    merged_features = {**_as_dict(config["features"]),
                       **(features or {})}
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE partner_configurations SET channels=$2, "
            "roles=$3, features=$4, updated_at=NOW() "
            "WHERE guild_id=$1", str(guild_id),
            json.dumps(merged_channels), json.dumps(merged_roles),
            json.dumps(merged_features))
        if merged_channels.get("announcements"):
            await conn.execute(
                "UPDATE partner_servers SET "
                "announcement_channel_id=$2, updated_at=NOW() "
                "WHERE guild_id=$1", str(guild_id),
                str(merged_channels["announcements"]))
        await _log(conn, guild_id, actor_id, "SETUP_SAVED",
                   {"channels": list(merged_channels),
                    "roles": list(merged_roles)})
    return await get_config(pool, guild_id=guild_id)


async def set_status(pool, *, guild_id, actor_id, status):
    if status not in ("ACTIVE", "SUSPENDED", "REVOKED",
                      "DISABLED"):
        raise ValueError("Unknown partner status.")
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "UPDATE partner_configurations SET status=$2, "
            "updated_at=NOW() WHERE guild_id=$1 RETURNING *",
            str(guild_id), status)
        if row is None:
            raise ValueError("No partner configuration found.")
        await _log(conn, guild_id, actor_id,
                   f"STATUS_{status}")
    return dict(row)


async def reset_all_applications(pool):
    """Owner reset: clear applications/codes, partners back
    to PENDING_ACTIVATION. User/listing data untouched."""
    counts = {}
    async with pool.acquire() as conn:
        async with conn.transaction():
            for table in ("server_applications",
                          "partner_activation_codes"):
                exists = await conn.fetchval(
                    "SELECT to_regclass($1) IS NOT NULL",
                    f"public.{table}")
                if exists:
                    result = await conn.execute(
                        f"DELETE FROM {table}")
                    counts[table] = int(
                        result.rsplit(" ", 1)[-1])
            result = await conn.execute(
                "UPDATE partner_configurations SET "
                "status='PENDING_ACTIVATION', "
                "activated_at=NULL, updated_at=NOW()")
            counts["partner_configurations_reset"] = int(
                result.rsplit(" ", 1)[-1])
    return counts
