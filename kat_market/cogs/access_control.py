"""Server applications + owner/creator dashboards (V28)."""

import discord
from discord import app_commands
from discord.ext import commands

from kat_market import ui
from kat_market.database.connection import get_pool
from kat_market.services import access_control as ac
from kat_market.utils.interactions import safe_defer, safe_respond


class AccessControl(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(
        name="apply",
        description="Apply to run KAT Market in your server")
    @app_commands.guild_only()
    @app_commands.describe(
        description="About your server",
        purpose="Why you want KAT Market")
    async def apply(self, interaction, description: str,
                    purpose: str):
        if not await safe_defer(interaction, ephemeral=True):
            return
        app = await ac.apply_for_server(
            get_pool(), applicant_discord_id=interaction.user.id,
            applicant_username=str(interaction.user),
            guild_id=interaction.guild_id,
            guild_name=interaction.guild.name,
            description=description, purpose=purpose,
            community_size=interaction.guild.member_count)
        await safe_respond(
            interaction,
            embed=ui.success(
                "Application submitted 🐱",
                f"Application ID: `{app['public_id']}`\n"
                "Status: PENDING\nThe Global Creator will "
                "review it. A report/application is not "
                "approval until confirmed."))

    @app_commands.command(
        name="creator-approve",
        description="Global Creator: approve/reject application")
    @app_commands.guild_only()
    async def creator_approve(self, interaction,
                              application_id: int,
                              approve: bool = True):
        if not await safe_defer(interaction, ephemeral=True):
            return
        try:
            status = await ac.decide_application(
                get_pool(), application_id=application_id,
                approver_id=interaction.user.id, approve=approve)
        except (PermissionError, ValueError) as exc:
            return await safe_respond(
                interaction, embed=ui.error("Cannot decide",
                                            str(exc)))
        note = ""
        if approve:
            from kat_market.services import partner_setup
            app = await get_pool().fetchrow(
                "SELECT * FROM server_applications WHERE id=$1",
                application_id)
            if app:
                code = await partner_setup.issue_activation_code(
                    get_pool(), guild_id=app["guild_id"],
                    application_id=application_id,
                    actor_id=interaction.user.id)
                try:
                    user = await interaction.client.fetch_user(
                        int(app["applicant_discord_id"]))
                    await user.send(
                        "🎉 Your KAT Market partnership was "
                        "approved!\nActivation code: "
                        f"`{code}`\nRun in your server: "
                        "`/set partner-activate code:" + code +
                        "`\nCode is bound to your server, "
                        "single-use, expires in 24 hours.")
                    note = "\nActivation code DM'd to applicant."
                except Exception:
                    note = ("\n⚠️ Could not DM applicant. "
                            f"Code (share privately): `{code}`")
        await safe_respond(
            interaction,
            embed=ui.success("Application decided",
                             f"KAT-APP-{application_id:06d}: "
                             f"{status}" + note))


async def setup(bot):
    await bot.add_cog(AccessControl(bot))
