"""WhatsApp integration — official Business Platform Cloud API only.

Never WhatsApp Web automation. Inactive until credentials and
configuration are supplied via environment. Discord remains the
primary system of record; WhatsApp is notifications only, with
explicit user opt-in and approved templates.
"""

import hashlib
import hmac
import logging
import os
from typing import Optional

logger = logging.getLogger("kat_market.whatsapp")


def whatsapp_configured() -> bool:
    return bool(
        os.getenv("WHATSAPP_ACCESS_TOKEN")
        and os.getenv("WHATSAPP_PHONE_NUMBER_ID"))


def verify_webhook_signature(payload: bytes, signature_header: str,
                             app_secret: Optional[str] = None) -> bool:
    """Verify Meta X-Hub-Signature-256 header."""
    secret = app_secret or os.getenv("WHATSAPP_APP_SECRET", "")
    if not secret or not signature_header:
        return False
    expected = "sha256=" + hmac.new(
        secret.encode(), payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header.strip())


def verify_webhook_challenge(mode: str, token: str,
                             challenge: str) -> Optional[str]:
    expected = os.getenv("WHATSAPP_VERIFY_TOKEN", "")
    if mode == "subscribe" and expected and hmac.compare_digest(
            token or "", expected):
        return challenge
    return None


async def set_optin(pool, *, guild_id, discord_user_id, phone_number,
                    opted_in=True):
    if opted_in and (not phone_number
                     or len(phone_number.strip()) < 7):
        raise ValueError("A valid phone number is required to opt in.")
    async with pool.acquire() as connection:
        row = await connection.fetchrow(
            """
            INSERT INTO whatsapp_optins (
                guild_id, discord_user_id, phone_number, opted_in,
                opted_out_at
            ) VALUES ($1,$2,$3,$4,
                CASE WHEN $4 THEN NULL ELSE NOW() END)
            ON CONFLICT (guild_id, discord_user_id) DO UPDATE SET
                phone_number=EXCLUDED.phone_number,
                opted_in=EXCLUDED.opted_in,
                opted_out_at=EXCLUDED.opted_out_at
            RETURNING *
            """,
            str(guild_id), str(discord_user_id),
            (phone_number or "").strip(), opted_in)
    return dict(row)


async def send_template(pool, *, guild_id, discord_user_id,
                        template_name, parameters=None):
    """Send an approved template to an opted-in user.

    Returns status dict. SKIPPED when unconfigured or not opted in;
    never raises for missing configuration.
    """
    async with pool.acquire() as connection:
        optin = await connection.fetchrow(
            "SELECT * FROM whatsapp_optins WHERE guild_id=$1 "
            "AND discord_user_id=$2 AND opted_in=TRUE",
            str(guild_id), str(discord_user_id))
    if optin is None:
        return {"status": "SKIPPED", "reason": "not opted in"}
    if not whatsapp_configured():
        async with pool.acquire() as connection:
            await connection.execute(
                """
                INSERT INTO whatsapp_messages (
                    guild_id, discord_user_id, phone_number,
                    template_name, status, error
                ) VALUES ($1,$2,$3,$4,'SKIPPED',
                    'WhatsApp not configured')
                """,
                str(guild_id), str(discord_user_id),
                optin["phone_number"], template_name)
        return {"status": "SKIPPED", "reason": "not configured"}
    import aiohttp

    phone_number_id = os.getenv("WHATSAPP_PHONE_NUMBER_ID")
    version = os.getenv("WHATSAPP_GRAPH_VERSION", "v21.0")
    url = (f"https://graph.facebook.com/{version}/"
           f"{phone_number_id}/messages")
    headers = {
        "Authorization": f"Bearer {os.getenv('WHATSAPP_ACCESS_TOKEN')}",
        "Content-Type": "application/json",
    }
    body = {
        "messaging_product": "whatsapp",
        "to": optin["phone_number"].lstrip("+"),
        "type": "template",
        "template": {
            "name": template_name,
            "language": {"code": "en"},
            "components": [{
                "type": "body",
                "parameters": [
                    {"type": "text", "text": str(p)}
                    for p in (parameters or [])],
            }] if parameters else [],
        },
    }
    status, provider_id, error = "FAILED", None, None
    try:
        timeout = aiohttp.ClientTimeout(total=20)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(
                    url, headers=headers, json=body) as response:
                data = await response.json()
                if response.status == 200:
                    status = "SENT"
                    provider_id = data["messages"][0]["id"]
                else:
                    error = str(data)[:500]
    except Exception as exc:  # network/provider failure
        error = str(exc)[:500]
    async with pool.acquire() as connection:
        await connection.execute(
            """
            INSERT INTO whatsapp_messages (
                guild_id, discord_user_id, phone_number,
                template_name, status, provider_message_id, error,
                sent_at
            ) VALUES ($1,$2,$3,$4,$5,$6,$7,
                CASE WHEN $5='SENT' THEN NOW() ELSE NULL END)
            """,
            str(guild_id), str(discord_user_id),
            optin["phone_number"], template_name, status,
            provider_id, error)
    return {"status": status, "provider_message_id": provider_id,
            "error": error}
