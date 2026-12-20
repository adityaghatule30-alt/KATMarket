"""KAT Coins + Events commands (Milestone F)."""

import logging
import secrets
from datetime import datetime, timezone
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands, tasks

from kat_market.database.connection import get_pool
from kat_market.services import economy, events
from kat_market.services.staff_permissions import has_permission
from kat_market.utils.interactions import (
    safe_defer)

logger = logging.getLogger("kat_market.economy_events")


class EconomyEvents(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        if not self._reminder_loop.is_running():
            self._reminder_loop.start()

    async def cog_unload(self):
        self._reminder_loop.cancel()

    @tasks.loop(minutes=5)
    async def _reminder_loop(self):
        """Durable reminder outbox: claim, deliver, mark/retry.

        At-least-once: a crash after Discord accepts the DM but
        before SENT is recorded can repeat once.
        """
        try:
            await events.queue_due_reminders(get_pool())
            due = await events.claim_reminders(get_pool())
        except Exception:
            logger.exception("[KAT] Event reminders failed.")
            return
        for reminder in due:
            try:
                user = self.bot.get_user(
                    int(reminder["discord_user_id"])) or \
                    await self.bot.fetch_user(
                        int(reminder["discord_user_id"]))
                await user.send(
                    f"🎉 Reminder: **{reminder['title']}** starts "
                    f"in {reminder['reminder_label']} at "
                    f"{reminder.get('location') or 'TBA'}.")
                await events.mark_reminder(
                    get_pool(), reminder_id=reminder["id"],
                    delivered=True)
            except Exception:
                await events.mark_reminder(
                    get_pool(), reminder_id=reminder["id"],
                    delivered=False)

    @_reminder_loop.before_loop
    async def _before_reminders(self):
        await self.bot.wait_until_ready()

    async def _is_staff(self, interaction, permission="ECONOMY_MANAGE") -> bool:
        user = interaction.user
        role_ids = [r.id for r in (getattr(user, "roles", None) or [])]
        perms = getattr(user, "guild_permissions", None)
        is_admin = bool(perms and perms.administrator) or (
            interaction.guild is not None
            and user.id == interaction.guild.owner_id)
        try:
            return await has_permission(
                get_pool(), guild_id=interaction.guild_id,
                user_id=user.id, role_ids=role_ids,
                permission_key=permission,
                is_administrator=is_admin)
        except Exception:
            return False

    coins = app_commands.Group(
        name="coins", description="KAT Coins wallet.")
    event_group = app_commands.Group(
        name="event", description="KAT events.")

    @coins.command(name="wallet", description="Your KAT Coins wallet.")
    @app_commands.guild_only()
    async def wallet(self, interaction: discord.Interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        wallet = await economy.get_wallet(
            get_pool(), guild_id=interaction.guild_id,
            user_discord_id=interaction.user.id)
        history = await economy.ledger_history(
            get_pool(), guild_id=interaction.guild_id,
            user_discord_id=interaction.user.id, limit=8)
        lines = [
            f"{'+' if r['amount'] > 0 else ''}{r['amount']:,} · "
            f"{r['entry_type']} · balance {r['balance_after']:,}"
            for r in history
        ]
        embed = discord.Embed(
            title="🪙 KAT Coins Wallet",
            description=(
                f"**Balance:** {wallet['balance']:,} coins\n"
                f"**XP:** {wallet['xp']:,} · "
                f"**Reputation:** {wallet['reputation']} · "
                f"**Daily streak:** {wallet['daily_streak']}\n"
                + ("⛔ Wallet frozen — contact staff.\n"
                   if wallet["is_frozen"] else "")
                + "\n**Recent activity**\n"
                + ("\n".join(lines) or "No transactions yet.")),
            color=discord.Color.gold())
        await interaction.followup.send(embed=embed, ephemeral=True)

    @coins.command(name="daily", description="Claim daily coins.")
    @app_commands.guild_only()
    async def daily(self, interaction: discord.Interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        try:
            result = await economy.claim_daily(
                get_pool(), guild_id=interaction.guild_id,
                user_discord_id=interaction.user.id)
        except ValueError as error:
            await interaction.followup.send(
                f"⚠️ {error}", ephemeral=True)
            return
        await interaction.followup.send(
            f"🪙 +{result['amount']:,} coins! Streak: "
            f"{result['streak']} day(s).", ephemeral=True)

    @coins.command(name="transfer", description="Send coins to a member.")
    @app_commands.guild_only()
    async def transfer(
        self, interaction: discord.Interaction,
        user: discord.User, amount: int,
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        try:
            await economy.transfer(
                get_pool(), guild_id=interaction.guild_id,
                sender_id=interaction.user.id, receiver_id=user.id,
                amount=amount,
                idempotency_key=f"ui:{secrets.token_hex(10)}")
        except ValueError as error:
            await interaction.followup.send(
                f"⚠️ {error}", ephemeral=True)
            return
        await interaction.followup.send(
            f"✅ Sent {amount:,} coins to {user.mention}.",
            ephemeral=True)

    @coins.command(name="redeem", description="Redeem a KAT code.")
    @app_commands.guild_only()
    async def redeem(
        self, interaction: discord.Interaction, code: str
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        try:
            ledger = await economy.redeem_code(
                get_pool(), guild_id=interaction.guild_id,
                user_discord_id=interaction.user.id, code=code)
        except ValueError as error:
            await interaction.followup.send(
                f"⚠️ {error}", ephemeral=True)
            return
        await interaction.followup.send(
            f"🎁 Redeemed +{ledger['amount']:,} coins!",
            ephemeral=True)

    @coins.command(name="shop", description="Browse the rewards shop.")
    @app_commands.guild_only()
    async def shop(self, interaction: discord.Interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        items = await __import__('kat_market.services.shop', fromlist=['list_products']).list_products(
            get_pool(), guild_id=interaction.guild_id)
        lines = [
            f"**#{i['id']} {i['name']}** — {i['price_coins']:,} coins"
            + (f" · {i['description']}" if i.get("description") else "")
            for i in items
        ]
        embed = discord.Embed(
            title="🛍️ KAT Rewards Shop",
            description="\n".join(lines)
            or "Shop is empty. Staff can add items.",
            color=discord.Color.purple())
        await interaction.followup.send(embed=embed, ephemeral=True)

    @coins.command(name="buy", description="Buy a shop item with coins.")
    @app_commands.guild_only()
    async def buy(
        self, interaction: discord.Interaction, item_id: str
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        try:
            from kat_market.services import shop as _shop
            await _shop.buy(
                get_pool(), guild_id=interaction.guild_id,
                user_discord_id=interaction.user.id,
                identifier=item_id,
                idempotency_key=f"shop:{secrets.token_hex(10)}")
        except ValueError as error:
            await interaction.followup.send(
                f"⚠️ {error}", ephemeral=True)
            return
        await interaction.followup.send(
            "✅ Purchased! Check `/inventory`.", ephemeral=True)

    @coins.command(name="inventory", description="Your inventory.")
    @app_commands.guild_only()
    async def inventory_cmd(self, interaction: discord.Interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        items = await economy.inventory(
            get_pool(), guild_id=interaction.guild_id,
            user_discord_id=interaction.user.id)
        embed = discord.Embed(
            title="🎒 Inventory",
            description="\n".join(
                f"• {i['item_name']}" for i in items)
            or "Inventory is empty.",
            color=discord.Color.teal())
        await interaction.followup.send(embed=embed, ephemeral=True)

    @coins.command(
        name="staff-grant",
        description="Staff: grant/remove coins or create redeem code.")
    @app_commands.guild_only()
    async def staff_grant(
        self, interaction: discord.Interaction, user: discord.User,
        amount: int, reason: str,
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not await self._is_staff(interaction):
            await interaction.followup.send(
                "⛔ Staff only.", ephemeral=True)
            return
        try:
            await economy.admin_adjust(
                get_pool(), guild_id=interaction.guild_id,
                user_discord_id=user.id, amount=amount,
                staff_discord_id=interaction.user.id, reason=reason)
        except ValueError as error:
            await interaction.followup.send(
                f"⚠️ {error}", ephemeral=True)
            return
        await interaction.followup.send(
            f"✅ Adjusted {user.mention} by {amount:+,} coins.",
            ephemeral=True)

    @coins.command(
        name="staff-code",
        description="Staff: create a redeem code.")
    @app_commands.guild_only()
    async def staff_code(
        self, interaction: discord.Interaction, amount: int,
        max_uses: int = 1,
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not await self._is_staff(interaction):
            await interaction.followup.send(
                "⛔ Staff only.", ephemeral=True)
            return
        code = await economy.create_redeem_code(
            get_pool(), guild_id=interaction.guild_id, amount=amount,
            staff_discord_id=interaction.user.id, max_uses=max_uses)
        await interaction.followup.send(
            f"🎁 Code: `{code}` ({amount:,} coins, {max_uses} use(s)).",
            ephemeral=True)

    @coins.command(
        name="staff-freeze",
        description="Staff: freeze/unfreeze a wallet.")
    @app_commands.guild_only()
    async def staff_freeze(
        self, interaction: discord.Interaction, user: discord.User,
        frozen: bool, reason: str,
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not await self._is_staff(interaction):
            await interaction.followup.send(
                "⛔ Staff only.", ephemeral=True)
            return
        await economy.set_frozen(
            get_pool(), guild_id=interaction.guild_id,
            user_discord_id=user.id, frozen=frozen,
            staff_discord_id=interaction.user.id, reason=reason)
        await interaction.followup.send(
            "✅ Wallet frozen." if frozen else "✅ Wallet unfrozen.",
            ephemeral=True)

    @event_group.command(
        name="host", description="Host an event (staff approval).")
    @app_commands.guild_only()
    @app_commands.choices(event_type=[
        app_commands.Choice(name=t.replace("_", " ").title(), value=t)
        for t in events.EVENT_TYPES
    ])
    async def host(
        self, interaction: discord.Interaction,
        event_type: app_commands.Choice[str], title: str,
        starts_at_iso: str, location: Optional[str] = None,
        rewards: Optional[str] = None,
        description: Optional[str] = None,
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        try:
            starts_at = datetime.fromisoformat(
                starts_at_iso.replace("Z", "+00:00"))
            if starts_at.tzinfo is None:
                starts_at = starts_at.replace(tzinfo=timezone.utc)
            event = await events.create_event(
                get_pool(), guild_id=interaction.guild_id,
                host_discord_id=interaction.user.id,
                event_type=event_type.value, title=title,
                starts_at=starts_at, description=description,
                location=location, rewards=rewards)
        except (ValueError, TypeError) as error:
            await interaction.followup.send(
                f"⚠️ {error} Use ISO time like 2026-12-25T18:00:00+05:30.",
                ephemeral=True)
            return
        await interaction.followup.send(
            f"🎉 Event #{event['id']} submitted. Staff must approve "
            "before it is public. Hosts provide prizes by default.",
            ephemeral=True)

    @event_group.command(
        name="list", description="Upcoming approved events.")
    @app_commands.guild_only()
    async def list_cmd(self, interaction: discord.Interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        rows = await events.list_events(
            get_pool(), guild_id=interaction.guild_id)
        lines = [
            f"**#{e['id']} {e['title']}** · {e['event_type']} · "
            f"{str(e['starts_at'])[:16]} · "
            f"{e['registrations']} registered"
            for e in rows
        ]
        embed = discord.Embed(
            title="🎉 KAT Events",
            description="\n".join(lines) or "No upcoming events.",
            color=discord.Color.green())
        await interaction.followup.send(embed=embed, ephemeral=True)

    @event_group.command(
        name="register", description="Register for an event.")
    @app_commands.guild_only()
    async def register(
        self, interaction: discord.Interaction, event_id: int
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        try:
            event = await events.register(
                get_pool(), guild_id=interaction.guild_id,
                event_id=event_id,
                user_discord_id=interaction.user.id)
        except ValueError as error:
            await interaction.followup.send(
                f"⚠️ {error}", ephemeral=True)
            return
        await interaction.followup.send(
            f"✅ Registered for **{event['title']}**. Reminders at "
            "24h, 1h and 10m before.", ephemeral=True)

    @event_group.command(
        name="bid", description="Bid in an auction event.")
    @app_commands.guild_only()
    async def bid(
        self, interaction: discord.Interaction, event_id: int,
        amount: int,
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        try:
            bid = await events.place_bid(
                get_pool(), guild_id=interaction.guild_id,
                event_id=event_id,
                bidder_discord_id=interaction.user.id, amount=amount)
        except ValueError as error:
            await interaction.followup.send(
                f"⚠️ {error}", ephemeral=True)
            return
        await interaction.followup.send(
            f"🔨 Bid placed: {bid['amount']:,}.", ephemeral=True)

    @event_group.command(
        name="staff-decide",
        description="Staff: approve/reject an event.")
    @app_commands.guild_only()
    async def staff_decide(
        self, interaction: discord.Interaction, event_id: int,
        approve: bool,
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not await self._is_staff(interaction, "EVENT_APPROVE"):
            await interaction.followup.send(
                "⛔ Staff only.", ephemeral=True)
            return
        try:
            row = await events.decide_event(
                get_pool(), guild_id=interaction.guild_id,
                event_id=event_id,
                staff_discord_id=interaction.user.id, approve=approve)
        except ValueError as error:
            await interaction.followup.send(
                f"⚠️ {error}", ephemeral=True)
            return
        if approve:
            try:
                from kat_market.services.partner_staff import (
                    queue_partner_feed,
                )
                await queue_partner_feed(
                    get_pool(), feed_category="MARKETPLACE",
                    source_type="EVENT", source_id=event_id,
                    exclude_guild_id=interaction.guild_id)
            except Exception:
                pass
        await interaction.followup.send(
            f"✅ Event #{event_id} → {row['status']}.",
            ephemeral=True)

    @event_group.command(
        name="staff-winner",
        description="Staff: complete event and pick winner.")
    @app_commands.guild_only()
    async def staff_winner(
        self, interaction: discord.Interaction, event_id: int,
        winner: Optional[discord.User] = None,
        result_note: str = "",
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not await self._is_staff(interaction, "EVENT_MANAGE"):
            await interaction.followup.send(
                "⛔ Staff only.", ephemeral=True)
            return
        try:
            row = await events.pick_winner(
                get_pool(), guild_id=interaction.guild_id,
                event_id=event_id,
                staff_discord_id=interaction.user.id,
                winner_discord_id=winner.id if winner else None,
                result_note=result_note)
        except ValueError as error:
            await interaction.followup.send(
                f"⚠️ {error}", ephemeral=True)
            return
        await interaction.followup.send(
            f"🏆 Event #{event_id} completed. Winner: "
            f"<@{row['winner_discord_id']}>.", ephemeral=True)

    @event_group.command(
        name="cancel", description="Cancel your event.")
    @app_commands.guild_only()
    async def cancel(
        self, interaction: discord.Interaction, event_id: int
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        staff = await self._is_staff(interaction)
        try:
            await events.cancel_event(
                get_pool(), guild_id=interaction.guild_id,
                event_id=event_id,
                actor_discord_id=interaction.user.id, staff=staff)
        except ValueError as error:
            await interaction.followup.send(
                f"⚠️ {error}", ephemeral=True)
            return
        notified = 0
        for reg in await events.registrations(
                get_pool(), event_id=event_id):
            try:
                user = self.bot.get_user(
                    int(reg["discord_user_id"])) or \
                    await self.bot.fetch_user(
                        int(reg["discord_user_id"]))
                await user.send(
                    f"🎉 Event #{event_id} has been cancelled.")
                notified += 1
            except Exception:
                pass
        await interaction.followup.send(
            f"✅ Event cancelled. {notified} registered "
            "member(s) notified.", ephemeral=True)


async def setup(bot):
    await bot.add_cog(EconomyEvents(bot))
