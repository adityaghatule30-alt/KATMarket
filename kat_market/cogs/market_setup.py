"""/market setup + /market repair (V66)."""
import discord
from discord import app_commands
from discord.ext import commands

from kat_market import ui
from kat_market.database.connection import get_pool
from kat_market.services import market_setup, partner_setup
from kat_market.services.permissions import (
    check_admin, is_bot_owner, is_main_server)
from kat_market.utils.interactions import safe_defer, safe_respond


class ConfirmView(discord.ui.View):
    def __init__(self, actor_id):
        super().__init__(timeout=300)
        self.actor_id = actor_id

    @discord.ui.button(label="Confirm Setup",
                       style=discord.ButtonStyle.success)
    async def confirm(self, interaction, button):
        if interaction.user.id != self.actor_id:
            return await interaction.response.send_message(
                "⛔ Only the requester can confirm.",
                ephemeral=True)
        await safe_defer(interaction, ephemeral=True,
                         thinking=True)
        try:
            result = await market_setup.run_setup(
                get_pool(), guild=interaction.guild,
                actor_id=interaction.user.id)
        except (PermissionError, ValueError) as exc:
            return await safe_respond(
                interaction, embed=ui.error("Setup failed",
                                            str(exc)))
        await safe_respond(
            interaction, embed=ui.success(
                "🐈 KAT Market Setup Complete!",
                f"Created: {len(result['created'])} "
                f"({', '.join(result['created']) or 'none'})\n"
                f"Reused: {len(result['reused'])}\n"
                f"Category created: "
                f"{'yes' if result['category_created'] else 'no (reused)'}\n"
                f"Mappings configured: {result.get('mapped', 0)}\n"
                "Listing routing: enabled ✅\n"
                f"Failures: "
                f"{', '.join(result['failures']) or 'none'}"))

    @discord.ui.button(label="Cancel",
                       style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction, button):
        await interaction.response.edit_message(
            embed=ui.embed("Setup cancelled", "No changes made."),
            view=None)


async def _guard(interaction) -> bool:
    if not check_admin(interaction, "/market"):
        await safe_respond(
            interaction, embed=ui.error(
                "No access",
                "Server owner / Manage Server / partner "
                "admins only."))
        return False
    if is_main_server(interaction.guild_id):
        if is_bot_owner(interaction.user.id):
            return True
        await safe_respond(
            interaction, embed=ui.error(
                "Main server",
                "Main KAT server setup is bot-owner only; "
                "it is not treated as a partner server."))
        return False
    config = await partner_setup.get_config(
        get_pool(), guild_id=interaction.guild_id)
    if not config or config.get("status") != "ACTIVE":
        await safe_respond(
            interaction, embed=ui.error(
                "Not activated",
                "Server must be an approved, activated "
                "KAT partner first: `/applyforbot` → "
                "`/activatebot`."))
        return False
    return True


async def show_setup_panel(interaction):
    await safe_defer(interaction, ephemeral=True)
    if not await _guard(interaction):
        return
    await safe_respond(
        interaction,
        embed=ui.embed(
            "KAT Market Server Setup",
            "KAT will create and configure its "
            "marketplace section in your server.\n"
            "Existing channels are reused, nothing is "
            "deleted."),
        view=ConfirmView(interaction.user.id))


async def setup(bot):
    pass  # commands live in marketplace cog /market group
