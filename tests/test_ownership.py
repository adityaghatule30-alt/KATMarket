"""V59 main guild + bot owner authorization."""
import asyncio
import os

os.environ.setdefault("KAT_MAIN_GUILD_ID", "111222333")
os.environ.setdefault("KAT_BOT_OWNER_ID", "444555666")

import pytest

@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("KAT_MAIN_GUILD_ID", "111222333")
    monkeypatch.setenv("KAT_BOT_OWNER_ID", "444555666")

from kat_market.services.access_control import (
    is_global_creator, is_main_guild, main_guild_id)
from kat_market.services.staff_permissions import has_permission


def test_main_guild_recognition():
    assert main_guild_id() == "111222333"
    assert is_main_guild(111222333)
    assert is_main_guild("111222333")
    assert not is_main_guild(999)


def test_bot_owner_authorization():
    assert is_global_creator(444555666)
    assert is_global_creator("444555666")
    assert not is_global_creator(999)


def test_owner_passes_staff_permission_checks():
    async def run():
        # pool unused: owner bypass returns before DB access
        assert await has_permission(
            None, guild_id=111222333, user_id=444555666,
            role_ids=[], permission_key="VEHICLE_REVIEW",
            is_administrator=False)
        assert not await has_permission(
            None, guild_id=111222333, user_id=999,
            role_ids=[], permission_key="VEHICLE_REVIEW",
            is_administrator=False)
    asyncio.run(run())
