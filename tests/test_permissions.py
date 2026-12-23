"""V60 central authorization — actual /set check path."""
import os
from types import SimpleNamespace
from unittest.mock import MagicMock

os.environ.setdefault("KAT_MAIN_GUILD_ID", "1584242080375513114")
os.environ.setdefault("KAT_BOT_OWNER_ID", "1338043780821159936")

import pytest

@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("KAT_MAIN_GUILD_ID", "1584242080375513114")
    monkeypatch.setenv("KAT_BOT_OWNER_ID", "1338043780821159936")

from kat_market.cogs.set_config import _is_admin
from kat_market.services.permissions import (
    check_admin, has_partner_admin_permission, is_bot_owner,
    is_main_admin, is_main_server, is_partner_owner)

OWNER = 1338043780821159936
MAIN = 1584242080375513114


def fake(user_id, guild_id, admin=False, owner_id=999):
    perms = SimpleNamespace(administrator=admin,
                            manage_guild=False)
    user = SimpleNamespace(id=user_id,
                           guild_permissions=perms, roles=[])
    guild = SimpleNamespace(id=guild_id, owner_id=owner_id)
    return SimpleNamespace(user=user, guild=guild,
                           guild_id=guild_id)


def test_owner_passes_set_dashboard_check():
    # Owner has NO Discord Administrator permission here.
    assert _is_admin(fake(OWNER, MAIN, admin=False))
    assert check_admin(fake(OWNER, MAIN), "/set dashboard")


def test_ordinary_player_rejected():
    assert not _is_admin(fake(12345, MAIN, admin=False))


def test_hierarchy_helpers():
    assert is_bot_owner(str(OWNER))
    assert is_main_server(str(MAIN))
    assert is_main_admin(OWNER, MAIN)
    assert not is_partner_owner(OWNER, MAIN)
    # Partner admin does not cross guilds
    inter = fake(777, 555, admin=True)
    assert has_partner_admin_permission(777, 555, inter)
    assert not has_partner_admin_permission(777, 666, inter)


def test_safe_edit_original_keyword_content():
    import asyncio
    from unittest.mock import AsyncMock, MagicMock
    from kat_market.utils.interactions import (
        safe_edit_original, safe_error)
    interaction = MagicMock()
    interaction.id = 424242001
    interaction.edit_original_response = AsyncMock()
    asyncio.run(safe_edit_original(interaction, "hello"))
    interaction.edit_original_response.assert_awaited_once_with(
        content="hello")
    # safe_error never raises even if respond explodes
    bad = MagicMock()
    bad.id = 424242002
    bad.response.is_done.return_value = True
    bad.edit_original_response = AsyncMock(
        side_effect=RuntimeError("boom"))
    assert asyncio.run(safe_error(bad, "oops")) is False
