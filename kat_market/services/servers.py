
import json
import logging

import discord

from kat_market.database.connection import get_pool

logger = logging.getLogger("kat_market.servers")


async def register_connected_server(
    guild: discord.Guild,
    event_type: str = "SERVER_SYNCED",
) -> None:
    """Register or refresh a Discord server in Neon."""

    allowed_events = {
        "BOT_ADDED",
        "SERVER_SYNCED",
    }

    if event_type not in allowed_events:
        raise ValueError("Invalid server registration event.")

    pool = get_pool()

    guild_id = str(guild.id)
    guild_name = guild.name[:120]
    icon_hash = guild.icon.key if guild.icon else None

    owner_id = (
        str(guild.owner_id)
        if guild.owner_id
        else None
    )

    member_count = guild.member_count

    details = json.dumps({
        "guild_name": guild_name,
        "member_count": member_count,
    })

    async with pool.acquire() as connection:
        async with connection.transaction():

            await connection.execute(
                """
                INSERT INTO connected_servers (
                    guild_id,
                    guild_name,
                    guild_icon_hash,
                    owner_discord_id,
                    approximate_member_count,
                    server_status,
                    last_seen_at
                )
                VALUES ($1, $2, $3, $4, $5, 'PENDING_SETUP', NOW())

                ON CONFLICT (guild_id)
                DO UPDATE SET
                    guild_name = EXCLUDED.guild_name,
                    guild_icon_hash = EXCLUDED.guild_icon_hash,
                    owner_discord_id = EXCLUDED.owner_discord_id,
                    approximate_member_count =
                        EXCLUDED.approximate_member_count,

                    server_status = CASE
                        WHEN connected_servers.server_status
                            IN ('SUSPENDED', 'LIMITED', 'ACTIVE',
                                'PENDING_SETUP')
                        THEN connected_servers.server_status
                        ELSE 'PENDING_SETUP'
                    END,

                    last_seen_at = NOW(),
                    disconnected_at = NULL,
                    updated_at = NOW()
                """,
                guild_id,
                guild_name,
                icon_hash,
                owner_id,
                member_count,
            )

            # Create default access only for new servers.
            await connection.execute(
                """
                INSERT INTO server_access_control (guild_id)
                VALUES ($1)
                ON CONFLICT (guild_id) DO NOTHING
                """,
                guild_id,
            )

            # Create default guild settings without overwriting
            # existing channels, roles or feature settings.
            await connection.execute(
                """
                INSERT INTO guild_settings (
                    guild_id,
                    guild_name,
                    owner_discord_id
                )
                VALUES ($1, $2, $3)

                ON CONFLICT (guild_id)
                DO UPDATE SET
                    guild_name = EXCLUDED.guild_name,
                    owner_discord_id = EXCLUDED.owner_discord_id,
                    updated_at = NOW()
                """,
                guild_id,
                guild_name,
                owner_id,
            )

            await connection.execute(
                """
                INSERT INTO server_install_events (
                    guild_id,
                    event_type,
                    event_details
                )
                VALUES ($1, $2, $3::jsonb)
                """,
                guild_id,
                event_type,
                details,
            )

    logger.info(
        "[KAT] Registered server: %s (%s)",
        guild_name,
        guild_id,
    )


async def sync_connected_servers(guilds) -> None:
    """Synchronise all servers currently visible to the bot."""

    guild_list = list(guilds)
    connected_ids = []

    for guild in guild_list:
        connected_ids.append(str(guild.id))

        await register_connected_server(
            guild,
            event_type="SERVER_SYNCED",
        )

    pool = get_pool()

    async with pool.acquire() as connection:
        await connection.execute(
            """
            UPDATE connected_servers
            SET
                server_status = 'DISCONNECTED',
                disconnected_at = NOW(),
                updated_at = NOW()
            WHERE server_status IN ('ACTIVE','PENDING_SETUP')
              AND NOT (guild_id = ANY($1::varchar[]))
            """,
            connected_ids,
        )

    logger.info(
        "[KAT] Server synchronisation complete: %s servers.",
        len(connected_ids),
    )


async def mark_server_disconnected(
    guild: discord.Guild,
) -> None:
    """Record when the bot leaves a Discord server."""

    pool = get_pool()

    async with pool.acquire() as connection:
        async with connection.transaction():

            await connection.execute(
                """
                UPDATE connected_servers
                SET
                    server_status = 'DISCONNECTED',
                    disconnected_at = NOW(),
                    last_seen_at = NOW(),
                    updated_at = NOW()
                WHERE guild_id = $1
                """,
                str(guild.id),
            )

            await connection.execute(
                """
                INSERT INTO server_install_events (
                    guild_id,
                    event_type,
                    event_details
                )
                VALUES ($1, 'BOT_REMOVED', $2::jsonb)
                """,
                str(guild.id),
                json.dumps({"guild_name": guild.name}),
            )

    logger.info(
        "[KAT] Disconnected from server: %s (%s)",
        guild.name,
        guild.id,
    )
