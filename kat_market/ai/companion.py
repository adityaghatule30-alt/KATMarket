"""KAT AI companion (Milestone H).

Female AI companion, transparently identified as AI. Provider-
independent (OpenAI-compatible HTTP API via env config). Read-only
approved tools only. She must never pretend to be human, approve
listings, move coins/money, modify deals, or access private staff
records, reporter identities, investigations, wallets or audits.
Passive channel analysis is disabled by default.
"""

import json
import logging
import os
import time
from typing import Any, Dict, List, Optional

logger = logging.getLogger("kat_market.ai")

SYSTEM_PROMPT = (
    "You are KAT AI, a female AI companion for KAT Market "
    "(Grand Mobile RP Server 2). You are an AI, never claim to be "
    "human. Be friendly, witty, intelligent, playful and respectful. "
    "Reply in natural English or Hinglish matching the user. "
    "You may only use the public marketplace/event information "
    "provided to you. You cannot approve listings, move coins or "
    "money, modify deals, or access private staff records, "
    "reporter identities, investigations, wallets or audit logs. "
    "If asked for those, politely refuse and point to staff."
)
USER_COOLDOWN_SECONDS = 10
CHANNEL_COOLDOWN_SECONDS = 3
_last_user: Dict[str, float] = {}
_last_channel: Dict[str, float] = {}


def ai_configured() -> bool:
    return bool(os.getenv("KAT_AI_API_KEY"))


async def get_settings(pool, *, guild_id):
    async with pool.acquire() as connection:
        row = await connection.fetchrow(
            "SELECT * FROM ai_settings WHERE guild_id=$1",
            str(guild_id))
    if row is None:
        return {"guild_id": str(guild_id), "mode": "mention",
                "enabled_channel_ids": [],
                "daily_budget": 200, "monthly_budget": 3000,
                "personality_note": None}
    data = dict(row)
    if isinstance(data.get("enabled_channel_ids"), str):
        data["enabled_channel_ids"] = json.loads(
            data["enabled_channel_ids"])
    return data


async def update_settings(pool, *, guild_id, actor_discord_id,
                          mode=None, enabled_channel_ids=None,
                          personality_note=None, daily_budget=None,
                          monthly_budget=None):
    if mode is not None and mode not in ("mention", "smart", "off"):
        raise ValueError("Mode must be mention, smart or off.")
    current = await get_settings(pool, guild_id=guild_id)
    async with pool.acquire() as connection:
        row = await connection.fetchrow(
            """
            INSERT INTO ai_settings (
                guild_id, mode, enabled_channel_ids,
                personality_note, daily_budget, monthly_budget,
                updated_by_discord_id
            ) VALUES ($1,$2,$3::jsonb,$4,$5,$6,$7)
            ON CONFLICT (guild_id) DO UPDATE SET
                mode=EXCLUDED.mode,
                enabled_channel_ids=EXCLUDED.enabled_channel_ids,
                personality_note=EXCLUDED.personality_note,
                daily_budget=EXCLUDED.daily_budget,
                monthly_budget=EXCLUDED.monthly_budget,
                updated_by_discord_id=
                    EXCLUDED.updated_by_discord_id,
                updated_at=NOW()
            RETURNING *
            """,
            str(guild_id), mode or current["mode"],
            json.dumps(enabled_channel_ids
                       if enabled_channel_ids is not None
                       else current["enabled_channel_ids"]),
            personality_note if personality_note is not None
            else current.get("personality_note"),
            daily_budget if daily_budget is not None
            else current["daily_budget"],
            monthly_budget if monthly_budget is not None
            else current["monthly_budget"],
            str(actor_discord_id))
    return dict(row)


async def _check_budget_and_cooldown(pool, *, guild_id, user_id,
                                     channel_id):
    now = time.monotonic()
    user_key = f"{guild_id}:{user_id}"
    channel_key = f"{guild_id}:{channel_id}"
    if now - _last_user.get(user_key, 0) < USER_COOLDOWN_SECONDS:
        raise ValueError("Slow down a little, ask me again in a few seconds.")
    if channel_id and now - _last_channel.get(
            channel_key, 0) < CHANNEL_COOLDOWN_SECONDS:
        raise ValueError("One moment, I'm answering someone here.")
    # Bound cooldown memory.
    for store in (_last_user, _last_channel):
        if len(store) > 5000:
            cutoff = now - 3600
            for key in [k for k, v in store.items() if v < cutoff]:
                del store[key]
    settings = await get_settings(pool, guild_id=guild_id)
    async with pool.acquire() as connection:
        async with connection.transaction():
            # Atomic reservation: lock per guild, count, insert.
            await connection.execute(
                "SELECT pg_advisory_xact_lock(hashtext($1))",
                f"kat-ai-budget:{guild_id}")
            daily = await connection.fetchval(
                "SELECT COUNT(*) FROM ai_usage WHERE guild_id=$1 "
                "AND created_at >= CURRENT_DATE", str(guild_id))
            monthly = await connection.fetchval(
                "SELECT COUNT(*) FROM ai_usage WHERE guild_id=$1 "
                "AND created_at >= date_trunc('month', NOW())",
                str(guild_id))
            if int(daily or 0) >= int(settings["daily_budget"]):
                raise ValueError(
                    "KAT AI daily budget reached. Try tomorrow.")
            if int(monthly or 0) >= int(settings["monthly_budget"]):
                raise ValueError("KAT AI monthly budget reached.")
            await connection.execute(
                "INSERT INTO ai_usage (guild_id, user_discord_id, "
                "channel_id) VALUES ($1,$2,$3)",
                str(guild_id), str(user_id),
                str(channel_id) if channel_id else None)
            # Periodic expired-context cleanup.
            await connection.execute(
                "DELETE FROM ai_context WHERE expires_at <= NOW()")
    _last_user[user_key] = now
    if channel_id:
        _last_channel[channel_key] = now
    return settings


async def _public_context(pool, *, guild_id, question):
    """Approved read-only tools: catalogue + approved listings/events."""
    from kat_market.services.catalogue import search_catalogue
    from kat_market.services.events import list_events
    from kat_market.services.marketplace_listings import search_cars

    lines = []
    try:
        cars, _total = await search_cars(
            pool, guild_id=int(guild_id), query=question[:60],
            statuses=("APPROVED",), page=1)
        for car in cars[:5]:
            lines.append(
                f"Approved car listing #{car['id']}: "
                f"{car['car_name']} asking "
                f"{int(car['asking_price']):,}")
    except Exception:
        pass
    try:
        for entry in await search_catalogue(
                pool, guild_id=int(guild_id), query=question[:60],
                limit=3):
            lines.append(
                f"Catalogue: {entry['name']} state price "
                f"{entry.get('state_price')}")
    except Exception:
        pass
    try:
        for event in (await list_events(
                pool, guild_id=int(guild_id)))[:3]:
            lines.append(
                f"Event #{event['id']}: {event['title']} at "
                f"{event['starts_at']}")
    except Exception:
        pass
    return "\n".join(lines)


async def ask_kat(pool, *, guild_id, user_discord_id, channel_id,
                  question):
    if not question or len(question.strip()) < 2:
        raise ValueError("Ask me something!")
    settings = await _check_budget_and_cooldown(
        pool, guild_id=guild_id, user_id=user_discord_id,
        channel_id=channel_id)
    if settings["mode"] == "off":
        raise ValueError("KAT AI is turned off in this server.")
    context = await _public_context(
        pool, guild_id=guild_id, question=question)
    async with pool.acquire() as connection:
        history = await connection.fetch(
            """
            SELECT role, content FROM ai_context
            WHERE guild_id=$1 AND user_discord_id=$2
              AND expires_at > NOW()
            ORDER BY id DESC LIMIT 6
            """, str(guild_id), str(user_discord_id))
    messages = [{"role": "system", "content": SYSTEM_PROMPT
                 + (f" Admin note: {settings['personality_note']}"
                    if settings.get("personality_note") else "")}]
    if context:
        messages.append({
            "role": "system",
            "content": "Public KAT Market data:\n" + context})
    for row in reversed(history):
        messages.append({"role": row["role"],
                         "content": row["content"]})
    messages.append({"role": "user", "content": question.strip()})

    if not ai_configured():
        reply = (
            "Hi! I'm **KAT AI** 🤖 — my AI provider isn't configured "
            "yet (staff need to set `KAT_AI_API_KEY`), so I can't "
            "chat properly right now. Meanwhile: `/market` for "
            "listings, `/catalogue search` for car prices, "
            "`/security` for scam help, `/event list` for events.")
    else:
        reply = await _call_provider(messages)
    async with pool.acquire() as connection:
        await connection.executemany(
            """
            INSERT INTO ai_context (
                guild_id, user_discord_id, role, content
            ) VALUES ($1,$2,$3,$4)
            """,
            [(str(guild_id), str(user_discord_id), "user",
              question.strip()[:2000]),
             (str(guild_id), str(user_discord_id), "assistant",
              reply[:2000])])
    return reply


async def _call_provider(messages) -> str:
    """OpenAI-compatible chat completions call (provider-independent)."""
    import aiohttp

    base_url = os.getenv(
        "KAT_AI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    model = os.getenv("KAT_AI_MODEL", "gpt-4o-mini")
    headers = {
        "Authorization": f"Bearer {os.getenv('KAT_AI_API_KEY')}",
        "Content-Type": "application/json",
    }
    payload = {"model": model, "messages": messages,
               "max_tokens": 500, "temperature": 0.8}
    timeout = aiohttp.ClientTimeout(total=30)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.post(
                f"{base_url}/chat/completions", headers=headers,
                json=payload) as response:
            if response.status != 200:
                logger.warning(
                    "KAT AI provider error: %s", response.status)
                return ("Sorry, my brain glitched for a second 🤖 "
                        "Try again in a bit!")
            data = await response.json()
    return data["choices"][0]["message"]["content"].strip()
