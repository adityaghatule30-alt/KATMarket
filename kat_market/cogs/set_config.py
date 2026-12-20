"""/set configuration dashboard (V20)."""

import discord
from discord import app_commands
from discord.ext import commands

from kat_market import ui
from kat_market.database.connection import get_pool
from kat_market.services import central_admin
from kat_market.services.multi_server import is_global_owner


def _is_admin(interaction):
    return interaction.user.guild_permissions.administrator


class ChannelSelectView(discord.ui.View):
    """Channel picker limited to the current guild by Discord."""

    def __init__(self, channel_key, label):
        super().__init__(timeout=300)
        self.channel_key = channel_key
        self.label = label
        select = discord.ui.ChannelSelect(
            placeholder=f"Select channel for {label}",
            channel_types=[discord.ChannelType.text],
            min_values=1, max_values=1)
        select.callback = self._selected
        self.add_item(select)

    async def _selected(self, interaction):
        if not _is_admin(interaction):
            return await interaction.response.send_message(
                embed=ui.error("Admins only"), ephemeral=True)
        channel = interaction.data["values"][0]
        # Resolve + verify channel belongs to this guild.
        resolved = interaction.guild.get_channel(int(channel))
        if resolved is None:
            return await interaction.response.send_message(
                embed=ui.error(
                    "Channel not in this server",
                    "Pick a channel from this guild."),
                ephemeral=True)
        perms = resolved.permissions_for(interaction.guild.me)
        await central_admin.set_binding(
            get_pool(), guild_id=interaction.guild_id,
            channel_key=self.channel_key, channel_id=resolved.id,
            actor_discord_id=interaction.user.id)
        warning = "" if (perms.send_messages and perms.embed_links) \
            else "\n⚠️ Bot lacks Send/Embed permission there."
        await interaction.response.edit_message(
            embed=ui.success(
                f"{self.label} → {resolved.mention}",
                "Saved." + warning), view=None)


class SetConfig(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    group = app_commands.Group(
        name="set", description="KAT Market configuration")

    async def _guard(self, interaction):
        if not _is_admin(interaction):
            await interaction.response.send_message(
                embed=ui.error("Admins only"), ephemeral=True)
            return False
        return True

    @group.command(name="dashboard",
                   description="Configuration dashboard")
    @app_commands.guild_only()
    async def dashboard(self, interaction):
        if not await self._guard(interaction):
            return
        status = await central_admin.config_status(
            get_pool(), guild_id=interaction.guild_id)
        embed = ui.embed(
            "⚙️ KAT Configuration",
            f"Guild: **{interaction.guild.name}** "
            f"(`{interaction.guild_id}`)\n"
            f"Central Admin Server: "
            f"`{status['central_admin_guild'] or 'not set'}`"
            f"{' (this server)' if status['is_central_admin'] else ''}\n"
            "Use `/set channels`, `/set status`, "
            "`/set admin-review`, `/set test`.")
        await interaction.response.send_message(
            embed=embed, ephemeral=True)

    @group.command(name="channels",
                   description="Configure a channel for a section")
    @app_commands.guild_only()
    @app_commands.describe(
        section="CARS, SKINS, HOUSES, BUSINESSES, OTHER, "
                "SUPPORT, EVENTS, ADVERTISEMENTS, DONATIONS, "
                "SECURITY, PARTNER, NOTIFICATIONS")
    async def channels(self, interaction, section: str):
        if not await self._guard(interaction):
            return
        mapping = {**central_admin.MARKETPLACE_CHANNELS,
                   **central_admin.COMMUNITY_CHANNELS}
        key = mapping.get(section.upper())
        if not key:
            return await interaction.response.send_message(
                embed=ui.error(
                    "Unknown section",
                    "Choose: " + ", ".join(mapping)),
                ephemeral=True)
        current = (await central_admin.bindings(
            get_pool(), interaction.guild_id)).get(key)
        await interaction.response.send_message(
            embed=ui.embed(
                f"⚙️ {section.upper()} channel",
                f"Current: {f'<#{current}>' if current else 'MISSING'}"
                "\nPick a text channel from this server:"),
            view=ChannelSelectView(key, section.upper()),
            ephemeral=True)

    @group.command(
        name="admin-server",
        description="Global owner: set central Admin Server")
    @app_commands.guild_only()
    async def admin_server(self, interaction):
        pool = get_pool()
        if not await is_global_owner(pool, interaction.user.id):
            return await interaction.response.send_message(
                embed=ui.error(
                    "Global KAT owner only",
                    "Partner admins cannot change the central "
                    "Admin Server."), ephemeral=True)
        await central_admin.set_admin_guild(
            pool, guild_id=interaction.guild_id,
            actor_discord_id=interaction.user.id)
        await interaction.response.send_message(
            embed=ui.success(
                "Central Admin Server set",
                f"**{interaction.guild.name}** is now the "
                "central moderation hub. Configure review "
                "channels with `/set admin-review`."),
            ephemeral=True)

    @group.command(
        name="admin-review",
        description="Configure central review channel")
    @app_commands.guild_only()
    @app_commands.describe(
        section="MAIN, CARS, SKINS, PROPERTIES, BUSINESSES, "
                "OTHER, SECURITY, ESCALATION, ADMIN_NOTIFICATIONS")
    async def admin_review(self, interaction, section: str = "MAIN"):
        pool = get_pool()
        admin_guild = await central_admin.get_admin_guild(pool)
        if admin_guild != interaction.guild_id:
            return await interaction.response.send_message(
                embed=ui.error(
                    "Central Admin Server only",
                    "Review channels can only be configured "
                    "inside the designated Admin Server."),
                ephemeral=True)
        if not await self._guard(interaction):
            return
        key = central_admin.REVIEW_CHANNELS.get(section.upper())
        if not key:
            return await interaction.response.send_message(
                embed=ui.error("Unknown review section"),
                ephemeral=True)
        await interaction.response.send_message(
            embed=ui.embed(
                f"🛡️ Review channel: {section.upper()}",
                "Pick a private staff text channel:"),
            view=ChannelSelectView(key, f"Review {section.upper()}"),
            ephemeral=True)

    @group.command(name="status",
                   description="Configuration status summary")
    @app_commands.guild_only()
    async def status(self, interaction):
        if not await self._guard(interaction):
            return
        status = await central_admin.config_status(
            get_pool(), guild_id=interaction.guild_id)
        lines = [
            f"{'✅' if v == 'CONFIGURED' else '❌'} {k}: {v}"
            for k, v in status["channels"].items()]
        embed = ui.embed(
            "⚙️ Configuration Status",
            f"Central Admin: `{status['central_admin_guild'] or 'MISSING'}`\n"
            f"Review routing: "
            f"{'CONFIGURED' if status['review_routing'] else 'MISSING'}\n\n"
            + "\n".join(lines))
        await interaction.response.send_message(
            embed=embed, ephemeral=True)

    @group.command(name="test",
                   description="Test configured channels")
    @app_commands.guild_only()
    async def test(self, interaction):
        if not await self._guard(interaction):
            return
        bindings = await central_admin.bindings(
            get_pool(), interaction.guild_id)
        lines = []
        for key, channel_id in sorted(bindings.items()):
            channel = interaction.guild.get_channel(
                int(channel_id))
            if channel is None:
                lines.append(f"❌ {key}: INVALID (channel gone)")
                continue
            perms = channel.permissions_for(interaction.guild.me)
            ok = perms.send_messages and perms.embed_links
            lines.append(
                f"{'✅' if ok else '⚠️'} {key}: {channel.mention} "
                f"{'CONFIGURED' if ok else 'PERMISSION_ERROR'}")
        await interaction.response.send_message(
            embed=ui.embed("🧪 Channel Test",
                           "\n".join(lines) or "Nothing configured."),
            ephemeral=True)

    @group.command(name="reset",
                   description="Clear a channel binding")
    @app_commands.guild_only()
    async def reset(self, interaction, section: str):
        if not await self._guard(interaction):
            return
        mapping = {**central_admin.MARKETPLACE_CHANNELS,
                   **central_admin.COMMUNITY_CHANNELS,
                   **central_admin.REVIEW_CHANNELS}
        key = mapping.get(section.upper())
        if not key:
            return await interaction.response.send_message(
                embed=ui.error("Unknown section"), ephemeral=True)
        await central_admin.clear_binding(
            get_pool(), guild_id=interaction.guild_id,
            channel_key=key,
            actor_discord_id=interaction.user.id)
        await interaction.response.send_message(
            embed=ui.success(f"{section.upper()} cleared"),
            ephemeral=True)


async def setup(bot):
    await bot.add_cog(SetConfig(bot))
