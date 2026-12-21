"""Partner server `.owner` dot commands (V54).

No Partner Owner role/hierarchy: actual guild owner or
Manage Server permission, only in registered ACTIVE partner
guilds, each guild isolated to its own configuration.
Requires Message Content Intent (KAT_MESSAGE_CONTENT_INTENT=1
plus Developer Portal toggle).
"""

import json

import discord
from discord.ext import commands

from kat_market import ui
from kat_market.database.connection import get_pool
from kat_market.services import partner_installer, partner_setup


def _as_dict(value):
    if isinstance(value, str):
        return json.loads(value or "{}")
    return dict(value or {})


class PartnerOwner(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def _guard(self, ctx):
        if ctx.guild is None:
            await ctx.send(embed=ui.error(
                "Server only", "Use this in your partner server."))
            return None
        perms = ctx.author.guild_permissions
        if not (ctx.author.id == ctx.guild.owner_id
                or perms.manage_guild or perms.administrator):
            await ctx.send(embed=ui.error(
                "Access denied",
                "Only the server owner or members with "
                "Manage Server can use `.owner` commands."))
            return None
        config = await partner_setup.get_config(
            get_pool(), guild_id=ctx.guild.id)
        if not config or config["status"] != "ACTIVE":
            await ctx.send(embed=ui.error(
                "Not an active partner server",
                "Apply and activate first: `/kat` → Help → "
                "Apply, then `/set partner-activate`."))
            return None
        return config

    def _status_embed(self, ctx, config):
        channels = _as_dict(config.get("channels"))
        roles = _as_dict(config.get("roles"))
        features = _as_dict(config.get("features"))
        live_channels = sum(
            1 for k in partner_installer.CHANNELS
            if channels.get(k) and ctx.guild.get_channel(
                int(channels[k])))
        live_roles = sum(
            1 for k in partner_installer.ROLES
            if roles.get(k) and ctx.guild.get_role(
                int(roles[k])))
        return ui.card(
            "🐈 KAT MARKET — SERVER STATUS",
            fields=[
                ("Server", ctx.guild.name, True),
                ("Integration",
                 ui.status_indicator(config["status"]), True),
                ("Channels",
                 f"{live_channels}/"
                 f"{len(partner_installer.CHANNELS)}", True),
                ("Roles",
                 f"{live_roles}/{len(partner_installer.ROLES)}",
                 True),
                ("Notifications",
                 "Enabled" if features.get("notifications")
                 else "Disabled", True),
                ("Setup",
                 f"{partner_setup.completion_percent(config)}%",
                 True),
                ("Last Repair",
                 str(config.get("last_repair_at") or "—"),
                 False)])

    async def _install(self, ctx):
        try:
            result = await partner_installer.install(
                get_pool(), guild=ctx.guild,
                actor_id=ctx.author.id)
        except (PermissionError, ValueError) as exc:
            return await ctx.send(
                embed=ui.error("Setup failed", str(exc)))
        await get_pool().execute(
            "UPDATE partner_configurations SET "
            "last_repair_at=NOW() WHERE guild_id=$1",
            str(ctx.guild.id))
        await ctx.send(embed=ui.success(
            "🐈 KAT Market ready",
            f"Setup {result['completion']}% • "
            f"Created {len(result['created'])} • "
            f"Reused {len(result['reused'])}"))

    @commands.group(name="owner", invoke_without_command=True)
    async def owner(self, ctx):
        # Global Creator in root guild keeps private panel.
        creator = self.bot.get_cog("CreatorPanel")
        if creator is not None and await creator._authorised(ctx):
            return await creator._panel(ctx)
        config = await self._guard(ctx)
        if config:
            await ctx.send(embed=self._status_embed(ctx, config))

    @owner.command(name="setup")
    async def setup_cmd(self, ctx):
        if await self._guard(ctx):
            await self._install(ctx)

    @owner.command(name="dashboard")
    async def dashboard(self, ctx):
        config = await self._guard(ctx)
        if config:
            await ctx.send(embed=self._status_embed(ctx, config))

    @owner.command(name="configure")
    async def configure(self, ctx):
        config = await self._guard(ctx)
        if config:
            await ctx.send(embed=ui.card(
                "⚙️ Configure KAT Market",
                "`.owner channels` • `.owner roles` • "
                "`.owner notifications on/off` • "
                "`.owner repair` • `.owner reset`"))

    @owner.command(name="settings")
    async def settings(self, ctx):
        config = await self._guard(ctx)
        if config:
            features = _as_dict(config.get("features"))
            lines = [f"{'🟢' if v else '⚫'} {k}: {v}"
                     for k, v in features.items()]
            await ctx.send(embed=ui.card(
                "⚙️ Partner Settings", "\n".join(lines)))

    @owner.group(name="channels", invoke_without_command=True)
    async def channels(self, ctx):
        config = await self._guard(ctx)
        if not config:
            return
        channels = _as_dict(config.get("channels"))
        lines = []
        for key, name in partner_installer.CHANNELS.items():
            cid = channels.get(key)
            channel = ctx.guild.get_channel(int(cid)) if cid else None
            lines.append(
                f"{'🟢' if channel else '🔴'} {name} "
                f"{channel.mention if channel else 'missing'}")
        await ctx.send(embed=ui.card(
            "📢 Managed Channels", "\n".join(lines)))

    @channels.command(name="create")
    async def channels_create(self, ctx):
        if await self._guard(ctx):
            await self._install(ctx)

    @channels.command(name="repair")
    async def channels_repair(self, ctx):
        if await self._guard(ctx):
            await self._install(ctx)

    @channels.command(name="remove")
    async def channels_remove(self, ctx):
        config = await self._guard(ctx)
        if not config:
            return
        channels = _as_dict(config.get("channels"))

        async def do_remove(interaction):
            removed = 0
            for key in partner_installer.CHANNELS:
                cid = channels.get(key)
                channel = (ctx.guild.get_channel(int(cid))
                           if cid else None)
                if channel is not None:
                    await channel.delete(
                        reason="KAT owner channels remove")
                    removed += 1
            await partner_setup.save_setup(
                get_pool(), guild_id=ctx.guild.id,
                actor_id=ctx.author.id,
                channels={k: None for k in
                          partner_installer.CHANNELS})
            await interaction.response.edit_message(
                embed=ui.success(
                    "Channels removed",
                    f"Removed {removed} managed channel(s). "
                    "Unrelated channels untouched."),
                view=None)

        await ctx.send(
            embed=ui.warning(
                "Remove managed KAT channels?",
                "Only bot-tracked KAT channels are deleted."),
            view=ui.ConfirmView(do_remove))

    @owner.group(name="roles", invoke_without_command=True)
    async def roles(self, ctx):
        config = await self._guard(ctx)
        if not config:
            return
        roles = _as_dict(config.get("roles"))
        lines = []
        for key, name in partner_installer.ROLES.items():
            rid = roles.get(key)
            role = ctx.guild.get_role(int(rid)) if rid else None
            lines.append(
                f"{'🟢' if role else '🔴'} {name} "
                f"{role.mention if role else 'missing'}")
        await ctx.send(embed=ui.card(
            "🎭 Managed Roles", "\n".join(lines)))

    @roles.command(name="create")
    async def roles_create(self, ctx):
        if await self._guard(ctx):
            await self._install(ctx)

    @roles.command(name="repair")
    async def roles_repair(self, ctx):
        if await self._guard(ctx):
            await self._install(ctx)

    @roles.command(name="remove")
    async def roles_remove(self, ctx):
        config = await self._guard(ctx)
        if not config:
            return
        roles = _as_dict(config.get("roles"))

        async def do_remove(interaction):
            removed = 0
            for key in partner_installer.ROLES:
                rid = roles.get(key)
                role = ctx.guild.get_role(int(rid)) if rid else None
                if role is not None:
                    await role.delete(
                        reason="KAT owner roles remove")
                    removed += 1
            await partner_setup.save_setup(
                get_pool(), guild_id=ctx.guild.id,
                actor_id=ctx.author.id,
                roles={k: None for k in partner_installer.ROLES})
            await interaction.response.edit_message(
                embed=ui.success(
                    "Roles removed",
                    f"Removed {removed} managed role(s)."),
                view=None)

        await ctx.send(
            embed=ui.warning(
                "Remove managed KAT roles?",
                "Only bot-tracked KAT roles are deleted."),
            view=ui.ConfirmView(do_remove))

    @owner.group(name="notifications",
                 invoke_without_command=True)
    async def notifications(self, ctx):
        config = await self._guard(ctx)
        if not config:
            return
        features = _as_dict(config.get("features"))
        channels = _as_dict(config.get("channels"))
        cid = channels.get("notifications")
        await ctx.send(embed=ui.card(
            "🔔 Notification Settings",
            f"Enabled: **{bool(features.get('notifications'))}**\n"
            f"Channel: {f'<#{cid}>' if cid else 'not set'}"))

    async def _set_notifications(self, ctx, enabled):
        if not await self._guard(ctx):
            return
        await partner_setup.save_setup(
            get_pool(), guild_id=ctx.guild.id,
            actor_id=ctx.author.id,
            features={"notifications": enabled})
        await ctx.send(embed=ui.success(
            "Notifications " + ("enabled" if enabled
                                 else "disabled")))

    @notifications.command(name="on")
    async def notifications_on(self, ctx):
        await self._set_notifications(ctx, True)

    @notifications.command(name="off")
    async def notifications_off(self, ctx):
        await self._set_notifications(ctx, False)

    @notifications.command(name="channel")
    async def notifications_channel(
            self, ctx, channel: discord.TextChannel):
        if not await self._guard(ctx):
            return
        if channel.guild.id != ctx.guild.id:
            return await ctx.send(embed=ui.error(
                "Wrong server", "Pick a channel in this server."))
        await partner_setup.save_setup(
            get_pool(), guild_id=ctx.guild.id,
            actor_id=ctx.author.id,
            channels={"notifications": str(channel.id)})
        await ctx.send(embed=ui.success(
            "Notification channel set", channel.mention))

    @owner.command(name="status")
    async def status(self, ctx):
        config = await self._guard(ctx)
        if config:
            await ctx.send(embed=self._status_embed(ctx, config))

    @owner.command(name="repair")
    async def repair(self, ctx):
        if await self._guard(ctx):
            await self._install(ctx)

    @owner.command(name="reset")
    async def reset(self, ctx):
        config = await self._guard(ctx)
        if not config:
            return

        async def do_reset(interaction):
            await get_pool().execute(
                "UPDATE partner_configurations SET "
                "channels='{}'::jsonb, roles='{}'::jsonb, "
                "category_id=NULL, updated_at=NOW() "
                "WHERE guild_id=$1", str(ctx.guild.id))
            await interaction.response.edit_message(
                embed=ui.success(
                    "Integration reset",
                    "Configuration cleared. Channels/roles "
                    "not deleted; run `.owner setup` to "
                    "reinstall."),
                view=None)

        await ctx.send(
            embed=ui.warning(
                "Reset KAT integration configuration?",
                "Tracked channel/role IDs are cleared. "
                "Nothing is deleted."),
            view=ui.ConfirmView(do_reset))


async def setup(bot):
    await bot.add_cog(PartnerOwner(bot))
