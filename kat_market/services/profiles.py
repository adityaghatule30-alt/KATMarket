
import secrets
import asyncpg

from discord import User, Member

from kat_market.database.connection import get_pool


async def ensure_member_profile(user: User | Member, guild_id: int | None = None):
    """
    Create a member profile on first use.
    Update existing profile details on later interactions.
    Never create duplicate profiles for the same Discord ID.
    """

    if user.bot:
        return None

    pool = get_pool()

    discord_id = str(user.id)
    username = str(user.name)[:100]
    global_name = getattr(user, "global_name", None)

    avatar = getattr(user, "display_avatar", None)
    avatar_url = str(avatar.url) if avatar else None

    for attempt in range(3):
        member_code = f"KAT-{secrets.token_hex(5).upper()}"

        try:
            async with pool.acquire() as connection:
                async with connection.transaction():

                    profile = await connection.fetchrow(
                        """
                        INSERT INTO member_profiles (
                            discord_user_id,
                            kat_member_code,
                            username,
                            global_name,
                            avatar_url,
                            last_seen_at
                        )
                        VALUES ($1, $2, $3, $4, $5, NOW())

                        ON CONFLICT (discord_user_id)
                        DO UPDATE SET
                            username = EXCLUDED.username,
                            global_name = EXCLUDED.global_name,
                            avatar_url = EXCLUDED.avatar_url,
                            updated_at = NOW(),
                            last_seen_at = NOW()

                        RETURNING
                            discord_user_id,
                            kat_member_code,
                            username,
                            global_name,
                            avatar_url,
                            account_status,
                            reputation_points,
                            created_at
                        """,
                        discord_id,
                        member_code,
                        username,
                        global_name,
                        avatar_url,
                    )

                    await connection.execute(
                        """
                        INSERT INTO member_settings (
                            discord_user_id
                        )
                        VALUES ($1)
                        ON CONFLICT (discord_user_id)
                        DO NOTHING
                        """,
                        discord_id,
                    )

                    if guild_id is not None:
                        await connection.execute(
                            """
                            INSERT INTO member_guilds (
                                guild_id,
                                discord_user_id,
                                first_seen_at,
                                last_seen_at,
                                is_guild_member
                            )
                            VALUES ($1, $2, NOW(), NOW(), TRUE)

                            ON CONFLICT (
                                guild_id,
                                discord_user_id
                            )
                            DO UPDATE SET
                                last_seen_at = NOW(),
                                is_guild_member = TRUE
                            """,
                            str(guild_id),
                            discord_id,
                        )

                    return profile

        except asyncpg.UniqueViolationError:
            if attempt == 2:
                raise

    raise RuntimeError("Could not create KAT Market member profile.")
