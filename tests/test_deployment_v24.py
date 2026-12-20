"""V24 deployment: /healthz + KAT_AUTO_MIGRATE flag. No DB needed."""
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))


def test_auto_migrate_default_on():
    # Import helper without starting the bot. bot.py imports
    # discord; skip gracefully if unavailable in this env.
    try:
        from bot import auto_migrate_enabled
    except ImportError:
        import pytest
        pytest.skip("discord.py not installed")
    assert auto_migrate_enabled({}) is True
    assert auto_migrate_enabled({"KAT_AUTO_MIGRATE": "1"}) is True
    assert auto_migrate_enabled({"KAT_AUTO_MIGRATE": ""}) is True


def test_auto_migrate_off_values():
    try:
        from bot import auto_migrate_enabled
    except ImportError:
        import pytest
        pytest.skip("discord.py not installed")
    for value in ("0", "false", "FALSE", "no", "off", " 0 "):
        assert auto_migrate_enabled(
            {"KAT_AUTO_MIGRATE": value}) is False, value


def test_healthz_payload_has_no_sensitive_data():
    from kat_market.services.whatsapp_webhook import healthz_payload
    payload = healthz_payload()
    assert payload == {"status": "ok",
                       "service": "kat-whatsapp-webhook"}


def test_healthz_route_responds_200():
    try:
        from aiohttp.test_utils import TestClient, TestServer
    except ImportError:
        import pytest
        pytest.skip("aiohttp not installed")
    from kat_market.services.whatsapp_webhook import build_app

    async def run():
        client = TestClient(TestServer(build_app(pool=None)))
        await client.start_server()
        try:
            resp = await client.get("/healthz")
            assert resp.status == 200
            assert await resp.json() == {
                "status": "ok", "service": "kat-whatsapp-webhook"}
            # Webhook verification still rejects bad tokens.
            resp = await client.get("/webhook/whatsapp")
            assert resp.status == 403
        finally:
            await client.close()

    asyncio.run(run())
