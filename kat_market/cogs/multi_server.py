"""Multi-server setup wizard + /server + /kat global commands (V14)."""

import discord
from discord import app_commands
from discord.ext import commands

from kat_market.database.connection import get_pool
from kat_market.services import multi_server as ms
from kat_market.services.staff_permissions import (
    PERMISSIONS, configure_role_permission,
)
from kat_market.utils.interactions import (
    KATModal, KATView, metrics_lines, safe_defer, safe_edit_original, safe_error)


def _is_admin(interaction: discord.Interaction) -> bool:
    member = interaction.user
    return bool(
        interaction.guild
        and isinstance(member, discord.Member)
        and (member.guild_permissions.administrator
             or member.guild_permissions.manage_guild
             or member.id == interaction.guild.owner_id))


async def _deny(interaction, message):
    # Ack-aware: edits the deferred thinking response, follow-up
    # after a plain component defer, initial send otherwise.
    await safe_error(interaction, message)


class InfoModal(KATModal, title="Server information"):
    display_name = discord.ui.TextInput(
        label="Server display name", required=False, max_length=120)
    description = discord.ui.TextInput(
        label="Description", required=False, max_length=500,
        style=discord.TextStyle.paragraph)
    language = discord.ui.TextInput(
        label="Main language (e.g. en, hi)", required=False,
        max_length=16)
    timezone = discord.ui.TextInput(
        label="Timezone (e.g. Asia/Kolkata)", required=False,
        max_length=64)

    async def on_submit(self, interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not _is_admin(interaction):
            return await _deny(interaction, "Admins only.")
        await ms.update_settings(
            get_pool(), guild_id=interaction.guild_id,
            display_name=str(self.display_name) or None,
            description=str(self.description) or None,
            language=str(self.language) or None,
            timezone=str(self.timezone) or None)
        await safe_edit_original(interaction, 
            "Server information saved. Continue setup with the "
            "wizard buttons.")


class ChannelKeySelect(discord.ui.Select):
    def __init__(self):
        super().__init__(
            placeholder="1) Choose what this channel is for",
            options=[discord.SelectOption(label=k, value=k)
                     for k in ms.CHANNEL_KEYS[:25]])

    async def callback(self, interaction):
        view = ChannelPickView(self.values[0])
        await interaction.response.send_message(
            f"2) Pick the channel for **{self.values[0]}**:",
            view=view, ephemeral=True)


class ChannelPick(discord.ui.ChannelSelect):
    def __init__(self, key):
        super().__init__(
            placeholder="Choose a text channel",
            channel_types=[discord.ChannelType.text])
        self.key = key

    async def callback(self, interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not _is_admin(interaction):
            return await _deny(interaction, "Admins only.")
        channel = self.values[0]
        # Channel must belong to this guild (select guarantees it,
        # verified again here).
        if channel.guild.id != interaction.guild_id:
            return await _deny(
                interaction, "That channel is not in this server.")
        await ms.set_channel_binding(
            get_pool(), guild_id=interaction.guild_id,
            channel_key=self.key, channel_id=channel.id,
            actor_discord_id=interaction.user.id)
        await safe_edit_original(interaction, 
            f"**{self.key}** → {channel.mention} saved.")


class ChannelPickView(KATView):
    def __init__(self, key):
        super().__init__(timeout=300)
        self.add_item(ChannelPick(key))


class FeatureSelect(discord.ui.Select):
    def __init__(self, current):
        options = []
        for key in ms.FEATURES[:25]:
            state = "ON" if current.get(key) else "OFF"
            options.append(discord.SelectOption(
                label=f"{key} ({state})", value=key,
                description="Select to toggle"))
        super().__init__(
            placeholder="Select features to toggle",
            options=options, min_values=1, max_values=len(options))
        self.current = current

    async def callback(self, interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not _is_admin(interaction):
            return await _deny(interaction, "Admins only.")
        pool = get_pool()
        changed = []
        for key in self.values:
            new_state = not self.current.get(key, True)
            await ms.set_feature(
                pool, guild_id=interaction.guild_id, feature=key,
                enabled=new_state,
                actor_discord_id=interaction.user.id)
            changed.append(f"{key}: {'ON' if new_state else 'OFF'}")
        await safe_edit_original(interaction, 
            "Updated — " + ", ".join(changed))


class StaffPermissionSelect(discord.ui.Select):
    def __init__(self):
        super().__init__(
            placeholder="1) Choose a staff permission",
            options=[discord.SelectOption(label=k, value=k)
                     for k in sorted(PERMISSIONS)[:25]])

    async def callback(self, interaction):
        view = KATView(timeout=300)
        view.add_item(StaffRolePick(self.values[0]))
        await interaction.response.send_message(
            f"2) Pick the role that gets **{self.values[0]}**:",
            view=view, ephemeral=True)


class StaffRolePick(discord.ui.RoleSelect):
    def __init__(self, permission):
        super().__init__(placeholder="Choose a staff role")
        self.permission = permission

    async def callback(self, interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not _is_admin(interaction):
            return await _deny(interaction, "Admins only.")
        role = self.values[0]
        if role.guild.id != interaction.guild_id:
            return await _deny(
                interaction, "That role is not in this server.")
        await configure_role_permission(
            get_pool(), guild_id=interaction.guild_id,
            actor_discord_id=interaction.user.id,
            actor_hierarchy=100, discord_role_id=role.id,
            role_key=f"ROLE_{role.id}", display_name=role.name,
            permission_key=self.permission, hierarchy_level=50)
        await safe_edit_original(interaction, 
            f"{role.mention} now has **{self.permission}** "
            "in this server only.")


class CreateChannelsView(KATView):
    def __init__(self, plan):
        super().__init__(timeout=300)
        self.plan = plan

    @discord.ui.button(label="Create channels",
                       style=discord.ButtonStyle.success)
    async def create(self, interaction, button):
        await safe_defer(interaction, ephemeral=False, thinking=False)
        if not _is_admin(interaction):
            return await _deny(interaction, "Admins only.")
        from kat_market.services import central_admin
        created = []
        for name, key in self.plan:
            if any(c.name == name
                   for c in interaction.guild.text_channels):
                continue
            channel = await interaction.guild.create_text_channel(
                name, reason="KAT Market recommended setup")
            await central_admin.set_binding(
                get_pool(), guild_id=interaction.guild_id,
                channel_key=key, channel_id=channel.id,
                actor_discord_id=interaction.user.id)
            created.append(channel.mention)
        await safe_edit_original(interaction, 
            content="✅ Created: " + (", ".join(created)
                    or "nothing (already existed)"), view=None)

    @discord.ui.button(label="Cancel",
                       style=discord.ButtonStyle.danger)
    async def cancel(self, interaction, button):
        await interaction.response.edit_message(
            content="Cancelled — nothing created.", view=None)


class SetupView(KATView):
    def __init__(self):
        super().__init__(timeout=900)

    @discord.ui.button(label="1. Server Info",
                       style=discord.ButtonStyle.primary)
    async def info(self, interaction, button):
        if not _is_admin(interaction):
            return await _deny(interaction, "Admins only.")
        await interaction.response.send_modal(InfoModal())

    @discord.ui.button(label="2. Channels",
                       style=discord.ButtonStyle.primary)
    async def channels(self, interaction, button):
        if not _is_admin(interaction):
            return await _deny(interaction, "Admins only.")
        view = KATView(timeout=300)
        view.add_item(ChannelKeySelect())
        await interaction.response.send_message(
            "Configure channels for this server:", view=view,
            ephemeral=True)

    @discord.ui.button(label="3. Staff Roles",
                       style=discord.ButtonStyle.primary)
    async def staff(self, interaction, button):
        if not _is_admin(interaction):
            return await _deny(interaction, "Admins only.")
        view = KATView(timeout=300)
        view.add_item(StaffPermissionSelect())
        await interaction.response.send_message(
            "Grant a permission to a role (this server only):",
            view=view, ephemeral=True)

    @discord.ui.button(label="4. Features",
                       style=discord.ButtonStyle.primary)
    async def features(self, interaction, button):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not _is_admin(interaction):
            return await _deny(interaction, "Admins only.")
        current = await ms.list_features(
            get_pool(), interaction.guild_id)
        view = KATView(timeout=300)
        view.add_item(FeatureSelect(current))
        await safe_edit_original(interaction, 
            "Toggle features for this server:", view=view)

    @discord.ui.button(label="✨ Create Recommended Channels",
                       style=discord.ButtonStyle.secondary)
    async def create_channels(self, interaction, button):
        if not _is_admin(interaction):
            return await _deny(interaction, "Admins only.")
        from kat_market.services import central_admin
        existing = [c.name for c in interaction.guild.text_channels]
        plan = central_admin.recommended_plan(existing)
        if not plan:
            return await interaction.response.send_message(
                "Recommended channels already exist — nothing "
                "to create.", ephemeral=True)
        preview = "\n".join(f"• #{name}" for name, _ in plan)
        view = CreateChannelsView(plan)
        await interaction.response.send_message(
            f"Create these channels?\n{preview}\n"
            "Existing channels/permissions won't be touched.",
            view=view, ephemeral=True)

    @discord.ui.button(label="🧪 Quick Test",
                       style=discord.ButtonStyle.secondary)
    async def quick_test(self, interaction, button):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not _is_admin(interaction):
            return await _deny(interaction, "Admins only.")
        from kat_market.services import central_admin
        pool = get_pool()
        bindings = await ms.list_channel_bindings(
            pool, interaction.guild_id)
        lines = ["✅ Bot connected"]
        try:
            await pool.fetchval("SELECT 1")
            lines.append("✅ Database available")
        except Exception:
            lines.append("❌ Database unavailable")
        for key in ("MARKETPLACE_LISTINGS", "SUPPORT_TICKETS",
                    "GENERAL_NOTIFICATIONS"):
            channel_id = bindings.get(key)
            channel = interaction.guild.get_channel(
                int(channel_id)) if channel_id else None
            if channel is None:
                lines.append(
                    f"❌ {key}: not configured — use Channels step")
            else:
                perms = channel.permissions_for(
                    interaction.guild.me)
                lines.append(
                    f"{'✅' if perms.send_messages else '❌'} "
                    f"{key}: {channel.mention}"
                    + ("" if perms.send_messages else
                       " — I cannot send messages there. Please "
                       "give KAT Market permission to view and "
                       "send messages there."))
        route = await central_admin.resolve_review_channel(
            pool, category="CARS")
        lines.append(
            "✅ Central review connected"
            if route and route.get("channel_id") else
            "⚠️ Central review not configured — listings stay "
            "safely pending, never auto-approved")
        await safe_edit_original(interaction, 
            "\n".join(lines))

    @discord.ui.button(label="📚 Publish Welcome Guide",
                       style=discord.ButtonStyle.secondary)
    async def publish_guide(self, interaction, button):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not _is_admin(interaction):
            return await _deny(interaction, "Admins only.")
        bindings = await ms.list_channel_bindings(
            get_pool(), interaction.guild_id)
        channel_id = bindings.get("GENERAL_NOTIFICATIONS") or \
            bindings.get("MARKETPLACE_LISTINGS")
        channel = interaction.guild.get_channel(
            int(channel_id)) if channel_id else None
        if channel is None:
            return await safe_edit_original(interaction, 
                "Configure a notifications/marketplace channel "
                "first (Channels step).")
        embed = discord.Embed(
            title="🐱 Welcome to KAT Market!",
            description=(
                "Tap `/menu` to start — no commands to memorise.\n"
                "🛒 Browse & sell in the Marketplace\n"
                "🚗 Cars are reviewed by the central KAT team; "
                "licence evidence stays private\n"
                "🎫 Need help? Community → Support Ticket\n"
                "🎉 Join events and giveaways\n"
                "🪙 Earn KAT Coins daily with `/daily`"),
            color=discord.Color.violet())
        await channel.send(embed=embed)
        await safe_edit_original(interaction, 
            f"Guide published in {channel.mention}.")

    @discord.ui.button(label="5. Review & Confirm",
                       style=discord.ButtonStyle.success)
    async def confirm(self, interaction, button):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not _is_admin(interaction):
            return await _deny(interaction, "Admins only.")
        pool = get_pool()
        server = await ms.get_server(pool, interaction.guild_id)
        bindings = await ms.list_channel_bindings(
            pool, interaction.guild_id)
        features = await ms.list_features(
            pool, interaction.guild_id)
        enabled = [k for k, v in features.items() if v]
        embed = discord.Embed(
            title="Setup review",
            description=(
                f"Server: **{interaction.guild.name}**\n"
                f"Status: {server['server_status'] if server else '?'}\n"
                f"Channels configured: {len(bindings)}\n"
                f"Features enabled: {len(enabled)}/{len(features)}\n\n"
                "Not every feature/channel is required. "
                "Press Confirm to activate."))
        view = ConfirmView()
        await safe_edit_original(interaction, 
            embed=embed, view=view)


class ConfirmView(KATView):
    def __init__(self):
        super().__init__(timeout=300)

    @discord.ui.button(label="Confirm setup",
                       style=discord.ButtonStyle.success)
    async def confirm(self, interaction, button):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not _is_admin(interaction):
            return await _deny(interaction, "Admins only.")
        await ms.complete_setup(
            get_pool(), guild_id=interaction.guild_id)
        await safe_edit_original(interaction, 
            "✅ Setup complete — this server is now ACTIVE. "
            "Re-run `/setup` anytime to change settings.")


class MultiServer(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(
        name="setup", description="Set up KAT Market for this server")
    @app_commands.guild_only()
    async def setup(self, interaction: discord.Interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not _is_admin(interaction):
            return await _deny(
                interaction,
                "Only server administrators can run setup.")
        # Idempotent registration in case join event was missed.
        await ms.register_guild(
            get_pool(), guild_id=interaction.guild_id,
            guild_name=interaction.guild.name,
            owner_discord_id=interaction.guild.owner_id,
            member_count=interaction.guild.member_count,
            event_type="SERVER_SYNCED")
        embed = discord.Embed(
            title="KAT Market setup",
            description=(
                "Configure this server independently: info, "
                "channels, staff roles, features, then confirm. "
                "Nothing is created or changed in your server "
                "automatically."))
        await safe_edit_original(interaction, 
            embed=embed, view=SetupView())

    server = app_commands.Group(
        name="server", description="This server's KAT configuration",
        guild_only=True)

    @server.command(name="settings",
                    description="View this server's settings")
    async def server_settings(self, interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        server = await ms.get_server(
            get_pool(), interaction.guild_id)
        if not server:
            return await _deny(
                interaction, "Run `/setup` first.")
        embed = discord.Embed(title="Server settings")
        for label, key in (
                ("Name", "display_name"), ("Status", "server_status"),
                ("Language", "language"), ("Timezone", "timezone"),
                ("Currency", "currency_display")):
            embed.add_field(
                name=label, value=str(server.get(key) or "—"),
                inline=True)
        await safe_edit_original(interaction, 
            embed=embed)

    @server.command(name="features",
                    description="Toggle this server's features")
    async def server_features(self, interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not _is_admin(interaction):
            return await _deny(interaction, "Admins only.")
        current = await ms.list_features(
            get_pool(), interaction.guild_id)
        view = KATView(timeout=300)
        view.add_item(FeatureSelect(current))
        await safe_edit_original(interaction, 
            "Toggle features:", view=view)

    @server.command(name="channels",
                    description="Configure this server's channels")
    async def server_channels(self, interaction):
        if not _is_admin(interaction):
            return await _deny(interaction, "Admins only.")
        view = KATView(timeout=300)
        view.add_item(ChannelKeySelect())
        await interaction.response.send_message(
            "Configure channels:", view=view, ephemeral=True)

    @server.command(name="roles",
                    description="Configure this server's staff roles")
    async def server_roles(self, interaction):
        if not _is_admin(interaction):
            return await _deny(interaction, "Admins only.")
        view = KATView(timeout=300)
        view.add_item(StaffPermissionSelect())
        await interaction.response.send_message(
            "Grant permission to a role:", view=view, ephemeral=True)

    @server.command(name="status",
                    description="This server's connection status")
    async def server_status(self, interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        server = await ms.get_server(
            get_pool(), interaction.guild_id)
        if not server:
            return await _deny(interaction, "Not registered yet.")
        await safe_edit_original(interaction, 
            f"**{server['guild_name']}** — status "
            f"**{server['server_status']}**, registered "
            f"{server.get('registered_at')}, last seen "
            f"{server.get('last_seen_at')}.")

    @server.command(
        name="reset",
        description="Reset configuration (records are preserved)")
    async def server_reset(self, interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not _is_admin(interaction):
            return await _deny(interaction, "Admins only.")
        await ms.reset_configuration(
            get_pool(), guild_id=interaction.guild_id)
        await safe_edit_original(interaction, 
            "Configuration reset. Listings, tickets and records "
            "were preserved. Run `/setup` to configure again.")

    kat = app_commands.Group(
        name="creator", description="Global Creator tools")

    async def _global_only(self, interaction) -> bool:
        if await ms.is_global_owner(
                get_pool(), interaction.user.id):
            return True
        await _deny(
            interaction,
            "Global KAT owner only. Server admins manage their "
            "own server with `/server`.")
        return False

    @kat.command(name="servers",
                 description="List registered servers (global owner)")
    async def kat_servers(self, interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not await self._global_only(interaction):
            return
        servers = await ms.list_servers(get_pool())
        lines = [
            f"• **{s['guild_name']}** (`{s['guild_id']}`) — "
            f"{s['server_status']}, "
            f"{s['approximate_member_count'] or '?'} members"
            for s in servers] or ["No servers registered."]
        await safe_edit_original(interaction, 
            "\n".join(lines)[:1900])

    @kat.command(name="server-inspect",
                 description="Inspect a server (global owner)")
    @app_commands.describe(guild_id="Discord server ID")
    async def kat_inspect(self, interaction, guild_id: str):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not await self._global_only(interaction):
            return
        try:
            gid = int(guild_id)
        except ValueError:
            return await _deny(interaction, "Invalid server ID.")
        server = await ms.get_server(get_pool(), gid)
        if not server:
            return await _deny(interaction, "Server not found.")
        # Aggregate/config only — no private member data.
        await safe_edit_original(interaction, 
            f"**{server['guild_name']}** (`{gid}`) — "
            f"{server['server_status']}, "
            f"{server['approximate_member_count'] or '?'} members, "
            f"language {server.get('language')}, "
            f"timezone {server.get('timezone')}.")

    @kat.command(name="server-suspend",
                 description="Suspend a server (global owner)")
    @app_commands.describe(guild_id="Discord server ID",
                           reason="Reason")
    async def kat_suspend(self, interaction, guild_id: str,
                          reason: str):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not await self._global_only(interaction):
            return
        try:
            gid = int(guild_id)
        except ValueError:
            return await _deny(interaction, "Invalid server ID.")
        await ms.suspend_server(
            get_pool(), guild_id=gid,
            actor_discord_id=interaction.user.id, reason=reason)
        await safe_edit_original(interaction, 
            f"Server `{gid}` suspended. Records preserved.")

    @kat.command(name="server-reactivate",
                 description="Reactivate a server (global owner)")
    @app_commands.describe(guild_id="Discord server ID")
    async def kat_reactivate(self, interaction, guild_id: str):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not await self._global_only(interaction):
            return
        try:
            gid = int(guild_id)
        except ValueError:
            return await _deny(interaction, "Invalid server ID.")
        await ms.reactivate_server(get_pool(), guild_id=gid)
        await safe_edit_original(interaction, 
            f"Server `{gid}` reactivated.")

    @kat.command(
        name="diagnose_commands",
        description="Diagnose slash command registration (admin)")
    @app_commands.guild_only()
    async def kat_diagnose(self, interaction):
        if not _is_admin(interaction):
            return await _deny(interaction, "Admins only.")
        bot = interaction.client
        guild = interaction.guild
        me = guild.me if guild else None
        perms = me.guild_permissions if me else None
        def check(name):
            return "yes" if perms and getattr(perms, name) else "NO"
        global_cmds = bot.tree.get_commands()
        guild_cmds = bot.tree.get_commands(guild=guild) \
            if guild else []
        lines = [
            f"Guild ID: `{interaction.guild_id}`",
            f"Bot user ID: `{bot.user.id if bot.user else '?'}`",
            f"Bot in this guild: {'yes' if me else 'NO'}",
            f"Loaded extensions: "
            f"{len(getattr(bot, 'loaded_extensions', []))}",
            f"Loaded application commands (global tree): "
            f"{len(global_cmds)}",
            f"Guild-scoped commands in tree: {len(guild_cmds)} "
            "(expected 0 in production)",
            f"Global sync status: "
            f"{getattr(bot, 'command_sync_status', 'unknown')} "
            f"({getattr(bot, 'command_sync_count', 0)} synced)",
            f"Last sync error: "
            f"{getattr(bot, 'command_sync_error', None) or 'none'}",
            f"This command scope: global",
            "Permissions: view_channel="
            f"{check('view_channel')}, send_messages="
            f"{check('send_messages')}, embed_links="
            f"{check('embed_links')}, manage_channels="
            f"{check('manage_channels')}",
            "",
            "**Interaction reliability (since restart)**",
            *metrics_lines(),
            "",
            "Note: global commands can take up to ~1 hour to "
            "propagate in Discord clients after first sync; the "
            "bot cannot verify client-side propagation.",
            "Troubleshooting: restart bot and check console for "
            "'Globally synchronized N application commands'; "
            "re-invite with bot + applications.commands scopes; "
            "check Server Settings > Integrations > KAT Market "
            "command permissions.",
        ]
        await interaction.response.send_message(
            "\n".join(lines)[:1900], ephemeral=True)

    @kat.command(name="maintenance",
                 description="Toggle global maintenance (owner)")
    @app_commands.describe(enabled="True = maintenance on")
    async def kat_maintenance(self, interaction, enabled: bool):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not await self._global_only(interaction):
            return
        await ms.set_maintenance(
            get_pool(), enabled=enabled,
            actor_discord_id=interaction.user.id)
        await safe_edit_original(interaction, 
            f"Maintenance mode {'ON' if enabled else 'OFF'}.")


async def setup(bot):
    await bot.add_cog(MultiServer(bot))
