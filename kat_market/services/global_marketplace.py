"""Global listing distribution (V83): one canonical listing,
copies in every active partner + main vehicle review."""
import discord

CAT_KEY = {"CAR": "CARS", "SKIN": "SKINS",
           "PROPERTY": "HOUSES", "BUSINESS": "BUSINESSES",
           "OTHER": "OTHER"}


async def active_partner_guilds(pool):
    try:
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT guild_id FROM partner_configurations "
                "WHERE status='ACTIVE'")
        return [str(r["guild_id"]) for r in rows]
    except Exception:
        return []


async def distribute(bot, pool, *, listing_id, category,
                     source_guild_id, embed_factory,
                     file_bytes=None, filename="image.png"):
    """Publish copies; idempotent via unique publication row."""
    from kat_market.services.central_admin import (
        get_channel_binding)
    from kat_market.cogs.marketplace import send_to_channel
    key = CAT_KEY.get(category, "OTHER")
    targets = await active_partner_guilds(pool)
    # Main KAT server always receives global copies.
    try:
        from kat_market.services.access_control import (
            main_guild_id)
        main_id = main_guild_id()
        if main_id and str(main_id) not in targets:
            targets.append(str(main_id))
    except Exception:
        pass
    if str(source_guild_id) not in targets:
        targets.append(str(source_guild_id))
    print(f"[KAT] global distribute listing={listing_id} "
          f"cat={category} targets={targets}")
    results = {}
    for guild_id in targets:
        if guild_id == str(source_guild_id):
            continue  # source already published locally
        try:
            async with pool.acquire() as conn:
                existing = await conn.fetchval(
                    "SELECT status FROM "
                    "global_listing_publications WHERE "
                    "listing_id=$1 AND category=$2 AND "
                    "destination_guild_id=$3",
                    listing_id, category, guild_id)
            if existing == "PUBLISHED":
                results[guild_id] = "already"
                continue
            channel_id = await get_channel_binding(
                pool, guild_id=int(guild_id), channel_key=key)
            guild = bot.get_guild(int(guild_id))
            channel = (guild.get_channel(int(channel_id))
                       if guild and channel_id else None)
            if channel is None and guild is not None:
                bare = key.lower()
                for cand in guild.channels:
                    if cand.name == bare or \
                            cand.name.endswith("・" + bare):
                        channel = cand
                        break
            if channel is None:
                raise RuntimeError("channel not configured")
            files = []
            if file_bytes:
                import io
                files = [discord.File(
                    io.BytesIO(file_bytes), filename=filename)]
            message = await send_to_channel(
                channel, embed=embed_factory(),
                files=files,
                allowed_mentions=discord.AllowedMentions.none())
            async with pool.acquire() as conn:
                await conn.execute(
                    "INSERT INTO global_listing_publications "
                    "(listing_id, category, "
                    "destination_guild_id, "
                    "destination_channel_id, message_id, "
                    "status) VALUES ($1,$2,$3,$4,$5,"
                    "'PUBLISHED') ON CONFLICT (listing_id, "
                    "category, destination_guild_id) DO "
                    "UPDATE SET status='PUBLISHED', "
                    "message_id=EXCLUDED.message_id, "
                    "updated_at=NOW()",
                    listing_id, category, guild_id,
                    str(channel.id),
                    str(message.id) if message else None)
            results[guild_id] = "published"
        except Exception as exc:
            results[guild_id] = f"failed:{type(exc).__name__}"
            try:
                async with pool.acquire() as conn:
                    await conn.execute(
                        "INSERT INTO "
                        "global_listing_publications "
                        "(listing_id, category, "
                        "destination_guild_id, status, "
                        "last_error) VALUES ($1,$2,$3,"
                        "'FAILED',$4) ON CONFLICT (listing_id,"
                        " category, destination_guild_id) DO "
                        "UPDATE SET status='FAILED', "
                        "last_error=EXCLUDED.last_error, "
                        "updated_at=NOW()",
                        listing_id, category, guild_id,
                        type(exc).__name__)
            except Exception:
                pass
    print(f"[KAT] global results {results}")
    return results
