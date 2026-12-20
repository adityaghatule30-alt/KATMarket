"""Official WhatsApp Cloud API webhook server (optional).

Inactive until credentials are configured. GET /healthz is a
public liveness check with no sensitive data.
Verifies challenge token and X-Hub-Signature-256, persists events,
handles opt-in/opt-out keywords. Run separately:
    python -m kat_market.services.whatsapp_webhook
"""

import asyncio
import json
import logging
import os

from kat_market.services.whatsapp import (
    verify_webhook_challenge,
    verify_webhook_signature,
)

logger = logging.getLogger("kat_market.whatsapp_webhook")


async def handle_payload(pool, payload: dict):
    """Persist event; process opt-in/out; return actions taken."""
    async with pool.acquire() as connection:
        await connection.execute(
            "INSERT INTO whatsapp_webhook_events (event_type, "
            "payload) VALUES ($1,$2::jsonb)",
            payload.get("object", "whatsapp"),
            json.dumps(payload)[:100000])
    actions = []
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            for message in value.get("messages", []):
                phone = message.get("from", "")
                text = (message.get("text", {}).get("body", "")
                        .strip().upper())
                if text in ("STOP", "OPTOUT", "OPT-OUT"):
                    async with pool.acquire() as connection:
                        await connection.execute(
                            "UPDATE whatsapp_optins SET "
                            "opted_in=FALSE, opted_out_at=NOW() "
                            "WHERE phone_number LIKE $1",
                            f"%{phone[-10:]}")
                    actions.append("opt_out")
                elif text in ("START", "OPTIN", "OPT-IN"):
                    # Opt-in needs Discord identity; recorded only.
                    actions.append("opt_in_requested")
            for status in value.get("statuses", []):
                actions.append(f"status:{status.get('status')}")
    return actions


def healthz_payload() -> dict:
    """Public liveness payload. No sensitive data, ever."""
    return {"status": "ok", "service": "kat-whatsapp-webhook"}


def build_app(pool=None):
    """Build the aiohttp app (separated for tests).

    Routes: GET /healthz, GET/POST /webhook/whatsapp.
    ``pool`` may be None in tests that only hit /healthz.
    """
    from aiohttp import web

    async def healthz(request):
        return web.json_response(healthz_payload())

    async def verify(request):
        result = verify_webhook_challenge(
            request.query.get("hub.mode"),
            request.query.get("hub.verify_token"),
            request.query.get("hub.challenge"))
        if result is None:
            return web.Response(status=403, text="Forbidden")
        return web.Response(text=result)

    async def receive(request):
        body = await request.read()
        signature = request.headers.get("X-Hub-Signature-256", "")
        if not verify_webhook_signature(body, signature):
            return web.Response(status=403, text="Bad signature")
        try:
            payload = json.loads(body or b"{}")
        except json.JSONDecodeError:
            return web.Response(status=400, text="Bad JSON")
        await handle_payload(pool, payload)
        return web.Response(text="OK")

    app = web.Application()
    app.router.add_get("/healthz", healthz)
    app.router.add_get("/webhook/whatsapp", verify)
    app.router.add_post("/webhook/whatsapp", receive)
    return app


async def run_server():
    from aiohttp import web

    from kat_market.database.connection import (
        get_pool,
        initialize_database,
    )

    if not os.getenv("WHATSAPP_ACCESS_TOKEN"):
        logger.warning(
            "WhatsApp inactive: credentials not configured.")
        return
    await initialize_database()
    pool = get_pool()
    app = build_app(pool)
    port = int(os.getenv("WHATSAPP_WEBHOOK_PORT", "8080"))
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", port).start()
    logger.info("WhatsApp webhook listening on port %s", port)
    await asyncio.Event().wait()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(run_server())
