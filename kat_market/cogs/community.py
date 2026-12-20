"""Community Hub cog: /community dashboard and workflows."""

import logging

import discord
from discord import app_commands
from discord.ext import commands

from kat_market.database.connection import get_pool
from kat_market.services import community
from kat_market.services import support as support_service
from kat_market.services.staff_permissions import has_permission
from kat_market.utils.interactions import (
    KATView, safe_defer, safe_edit_original)

logger = logging.getLogger("kat_market.community")

SECTIONS = (
    "💖 Donate to KAT — `/community donate`\n"
    "🆘 Help Center — `/community help`\n"
    "🎫 Create Support Ticket — `/community ticket`\n"
    "📢 Advertise With KAT — `/community advertise`\n"
    "🎉 Events & Competitions — `/event list`\n"
    "🤝 Become a Partner — `/kat-partner setup`\n"
    "🏆 Rewards & Supporter Benefits — `/community my-requests`\n"
    "📜 Rules & Information — `/community help rules`\n"
    "👤 My Requests — `/community my-requests`"
)


class HubView(KATView):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="💖 Donate", style=discord.ButtonStyle.success,
                       custom_id="kat:hub:donate")
    async def donate(self, interaction, button):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        config = await community.get_config(
            get_pool(), guild_id=interaction.guild_id)
        upi = config.get("donation_upi_id")
        text = (
            "💖 **Donate to KAT**\nDonations are voluntary support, "
            "separate from KAT Coins and fees. They do not generate "
            "coins and are not claimed tax-deductible.\n"
            + (f"UPI: `{upi}`\n" if upi else
               "Payment methods are not configured yet.\n")
            + "After paying, submit proof with "
              "`/community donate-submit`.")
        await safe_edit_original(interaction, text)

    @discord.ui.button(label="🆘 Help", style=discord.ButtonStyle.primary,
                       custom_id="kat:hub:help")
    async def help_button(self, interaction, button):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        articles = await community.help_articles(
            get_pool(), guild_id=interaction.guild_id)
        text = "\n".join(
            f"• **{a['title']}** ({a['category']})"
            for a in articles[:14])
        await safe_edit_original(interaction, 
            f"🆘 **Help Center**\n{text}\nUse `/community help "
            "<topic>` for details.")

    @discord.ui.button(label="🎫 Ticket", style=discord.ButtonStyle.primary,
                       custom_id="kat:hub:ticket")
    async def ticket(self, interaction, button):
        await interaction.response.send_message(
            "🎫 Create a ticket with `/community ticket "
            "category title description`.", ephemeral=True)

    @discord.ui.button(label="👤 My Requests",
                       style=discord.ButtonStyle.secondary,
                       custom_id="kat:hub:mine")
    async def mine(self, interaction, button):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        data = await community.my_requests(
            get_pool(), guild_id=interaction.guild_id,
            user_id=interaction.user.id)
        await safe_edit_original(interaction, 
            _format_my_requests(data))


def _format_my_requests(data):
    lines = ["👤 **My Requests**",
             f"🏆 Confirmed donations: {data['confirmed_donations']}"]
    lines.append("🎫 Tickets: " + (", ".join(
        f"#{t['id']} {t['category']} ({t['status']})"
        for t in data["tickets"]) or "none"))
    lines.append("💖 Donations: " + (", ".join(
        f"#{d['id']} ₹{d['amount']:,} ({d['status']})"
        for d in data["donations"]) or "none"))
    lines.append("📢 Advertisements: " + (", ".join(
        f"#{a['id']} {a['title']} ({a['status']})"
        for a in data["advertisements"]) or "none"))
    return "\n".join(lines)


class Community(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.group = app_commands.Group(
            name="community", description="KAT Community Hub.")
        self._register()
        bot.tree.add_command(self.group)

    async def cog_load(self):
        self.bot.add_view(HubView())

    async def _staff(self, interaction, permission):
        user = interaction.user
        role_ids = [r.id for r in (getattr(user, "roles", None) or [])]
        perms = getattr(user, "guild_permissions", None)
        is_admin = bool(perms and perms.administrator) or (
            interaction.guild is not None
            and user.id == interaction.guild.owner_id)
        return await has_permission(
            get_pool(), guild_id=interaction.guild_id,
            user_id=user.id, role_ids=role_ids,
            permission_key=permission, is_administrator=is_admin)

    def _register(self):
        group = self.group

        @group.command(name="hub", description="Open Community Hub.")
        @app_commands.guild_only()
        async def hub(interaction: discord.Interaction):
            embed = discord.Embed(
                title="🐱 KAT COMMUNITY HUB", description=SECTIONS,
                color=discord.Color.gold())
            await interaction.response.send_message(
                embed=embed, view=HubView(), ephemeral=True)

        @group.command(name="donate", description="Donation info.")
        @app_commands.guild_only()
        async def donate(interaction: discord.Interaction):
            await safe_defer(interaction, ephemeral=True, thinking=True)
            config = await community.get_config(
                get_pool(), guild_id=interaction.guild_id)
            upi = config.get("donation_upi_id")
            await safe_edit_original(
                interaction,
                "💖 **Donate to KAT** — voluntary support, separate "
                "from KAT Coins/fees/Guarantee Fund. No coins are "
                "generated. Not claimed tax-deductible.\n"
                + (f"UPI: `{upi}`\n" if upi else
                   "Payment methods not configured yet.\n")
                + "Submit proof: `/community donate-submit`.")

        @group.command(name="donate-submit",
                       description="Submit donation proof.")
        @app_commands.guild_only()
        async def donate_submit(
            interaction: discord.Interaction, amount: int,
            payment_reference: str, anonymous: bool = False,
            proof: discord.Attachment = None,
        ):
            await safe_defer(interaction, ephemeral=True)
            proof_key = None
            if proof is not None:
                try:
                    import uuid
                    from kat_market.services.object_storage import (
                        upload_object,
                    )
                    data = await proof.read()
                    proof_key = (
                        f"donations/{interaction.guild_id}/"
                        f"{interaction.user.id}/"
                        f"{uuid.uuid4().hex}-{proof.filename}")
                    await upload_object(
                        proof_key, data,
                        proof.content_type or "application/octet-stream")
                except Exception:
                    logger.exception("Donation proof upload failed.")
            try:
                row = await community.submit_donation(
                    get_pool(), guild_id=interaction.guild_id,
                    donor_discord_id=interaction.user.id,
                    amount=amount,
                    payment_reference=payment_reference,
                    proof_object_key=proof_key,
                    is_anonymous=anonymous)
            except ValueError as error:
                await interaction.followup.send(
                    f"⚠️ {error}", ephemeral=True)
                return
            await interaction.followup.send(
                f"✅ Donation #{row['id']} submitted "
                "(PENDING_VERIFICATION). Staff will verify.",
                ephemeral=True)

        @group.command(name="donate-review",
                       description="Staff: review a donation.")
        @app_commands.guild_only()
        async def donate_review(
            interaction: discord.Interaction, donation_id: int,
            status: str, note: str = None,
        ):
            await safe_defer(interaction, ephemeral=True)
            if not await self._staff(interaction, "DONATION_REVIEW"):
                await interaction.followup.send(
                    "⛔ DONATION_REVIEW required.", ephemeral=True)
                return
            try:
                row = await community.review_donation(
                    get_pool(), guild_id=interaction.guild_id,
                    donation_id=donation_id,
                    reviewer_discord_id=interaction.user.id,
                    status=status.strip().upper(), note=note)
            except ValueError as error:
                await interaction.followup.send(
                    f"⚠️ {error}", ephemeral=True)
                return
            await interaction.followup.send(
                f"✅ Donation #{donation_id} → {row['status']}.",
                ephemeral=True)

        @group.command(name="help", description="Help Center.")
        @app_commands.guild_only()
        async def help_cmd(
            interaction: discord.Interaction, topic: str = None
        ):
            await safe_defer(interaction, ephemeral=True, thinking=True)
            articles = await community.help_articles(
                get_pool(), guild_id=interaction.guild_id,
                query=topic)
            if not articles:
                await safe_edit_original(
                    interaction, "No help article matched.")
                return
            if topic and len(articles) == 1:
                a = articles[0]
                text = f"🆘 **{a['title']}**\n{a['body']}"
            else:
                text = "🆘 **Help Center**\n" + "\n\n".join(
                    f"**{a['title']}** — {a['body']}"
                    for a in articles[:6])
            await safe_edit_original(interaction, text[:1900])

        @group.command(name="help-set",
                       description="Staff: create/update help article.")
        @app_commands.guild_only()
        async def help_set(
            interaction: discord.Interaction, slug: str, title: str,
            body: str, category: str = "General",
        ):
            await safe_defer(interaction, ephemeral=True)
            if not await self._staff(interaction, "COMMUNITY_CONFIG"):
                await interaction.followup.send(
                    "⛔ COMMUNITY_CONFIG required.", ephemeral=True)
                return
            await community.upsert_help_article(
                get_pool(), guild_id=interaction.guild_id,
                actor_discord_id=interaction.user.id, slug=slug,
                title=title, body=body, category=category)
            await interaction.followup.send(
                "✅ Help article saved.", ephemeral=True)

        @group.command(name="ticket",
                       description="Create a support ticket.")
        @app_commands.guild_only()
        async def ticket(
            interaction: discord.Interaction, category: str,
            title: str, description: str,
        ):
            await safe_defer(interaction, ephemeral=True)
            if category not in community.TICKET_CATEGORIES:
                await interaction.followup.send(
                    "⚠️ Categories: "
                    + ", ".join(community.TICKET_CATEGORIES),
                    ephemeral=True)
                return
            try:
                row = await support_service.submit_report(
                    get_pool(), guild_id=interaction.guild_id,
                    reporter_discord_id=interaction.user.id,
                    title=title, description=description)
            except ValueError as error:
                await interaction.followup.send(
                    f"⚠️ {error}", ephemeral=True)
                return
            async with get_pool().acquire() as connection:
                await connection.execute(
                    "UPDATE support_reports SET category=$2 "
                    "WHERE id=$1", row["id"], category)
            channel_note = ""
            guild = interaction.guild
            overwrites = {
                guild.default_role: discord.PermissionOverwrite(
                    view_channel=False),
                guild.me: discord.PermissionOverwrite(
                    view_channel=True, send_messages=True),
                interaction.user: discord.PermissionOverwrite(
                    view_channel=True, send_messages=True),
            }
            try:
                channel = await guild.create_text_channel(
                    f"ticket-{row['id']}", overwrites=overwrites,
                    reason="KAT support ticket")
                async with get_pool().acquire() as connection:
                    await connection.execute(
                        "UPDATE support_reports SET "
                        "ticket_channel_id=$2 WHERE id=$1",
                        row["id"], str(channel.id))
                await channel.send(
                    f"🎫 **Ticket #{row['id']}** ({category})\n"
                    f"**{title}**\n{description}\n"
                    f"<@{interaction.user.id}> staff will reply here.")
                channel_note = f" Channel: {channel.mention}."
            except Exception:
                logger.exception("Ticket channel creation failed.")
                channel_note = (
                    " Ticket saved; channel creation failed, "
                    "staff can follow up via /support.")
            await interaction.followup.send(
                f"✅ Ticket #{row['id']} created ({category})."
                + channel_note, ephemeral=True)

        @group.command(name="ticket-claim",
                       description="Staff: claim a ticket.")
        @app_commands.guild_only()
        async def ticket_claim(
            interaction: discord.Interaction, ticket_id: int
        ):
            await safe_defer(interaction, ephemeral=True)
            if not await self._staff(interaction, "TICKET_MANAGE"):
                await interaction.followup.send(
                    "⛔ TICKET_MANAGE required.", ephemeral=True)
                return
            async with get_pool().acquire() as connection:
                row = await connection.fetchrow(
                    "UPDATE support_reports SET "
                    "claimed_by_discord_id=$3, status='UNDER_REVIEW' "
                    "WHERE id=$1 AND guild_id=$2 RETURNING *",
                    ticket_id, str(interaction.guild_id),
                    str(interaction.user.id))
            await interaction.followup.send(
                f"✅ Ticket #{ticket_id} claimed."
                if row else "⚠️ Ticket not found.", ephemeral=True)

        @group.command(name="advertise",
                       description="Submit an advertisement.")
        @app_commands.guild_only()
        async def advertise(
            interaction: discord.Interaction, category: str,
            title: str, description: str,
            destination_url: str = None, placement: str = None,
            contact: str = None,
        ):
            await safe_defer(interaction, ephemeral=True)
            try:
                row = await community.submit_advertisement(
                    get_pool(), guild_id=interaction.guild_id,
                    advertiser_discord_id=interaction.user.id,
                    category=category, title=title,
                    description=description,
                    destination_url=destination_url,
                    placement=placement, contact_details=contact)
            except ValueError as error:
                await interaction.followup.send(
                    f"⚠️ {error}", ephemeral=True)
                return
            await interaction.followup.send(
                f"✅ Advertisement #{row['id']} submitted "
                "(PENDING_REVIEW). Staff approval required before "
                "publication.", ephemeral=True)

        @group.command(name="advertise-review",
                       description="Staff: review/publish an ad.")
        @app_commands.guild_only()
        async def advertise_review(
            interaction: discord.Interaction, advertisement_id: int,
            approve: bool, sponsored: bool = False,
        ):
            await safe_defer(interaction, ephemeral=True)
            permission = ("ADVERTISEMENT_PUBLISH" if approve
                          else "ADVERTISEMENT_REVIEW")
            if not await self._staff(interaction, permission):
                await interaction.followup.send(
                    f"⛔ {permission} required.", ephemeral=True)
                return
            try:
                row = await community.review_advertisement(
                    get_pool(), guild_id=interaction.guild_id,
                    advertisement_id=advertisement_id,
                    reviewer_discord_id=interaction.user.id,
                    approve=approve, sponsored=sponsored)
            except ValueError as error:
                await interaction.followup.send(
                    f"⚠️ {error}", ephemeral=True)
                return
            note = ""
            if approve:
                config = await community.get_config(
                    get_pool(), guild_id=interaction.guild_id)
                channel_id = config.get("advertisement_channel_id")
                if channel_id:
                    channel = interaction.guild.get_channel(
                        int(channel_id))
                    if channel is not None:
                        label = ("📢 Sponsored" if sponsored
                                 else "📢 Advertisement")
                        message = await channel.send(
                            f"{label}: **{row['title']}**\n"
                            f"{row['description']}"
                            + (f"\n{row['destination_url']}"
                               if row.get("destination_url")
                               else ""))
                        async with get_pool().acquire() as connection:
                            await connection.execute(
                                "UPDATE advertisements SET "
                                "status='ACTIVE', "
                                "published_message_id=$2 WHERE id=$1",
                                advertisement_id, str(message.id))
                        note = " Published."
                else:
                    note = (" Approved; set advertisement channel "
                            "with /community config to publish.")
            await interaction.followup.send(
                f"✅ Advertisement #{advertisement_id} → "
                f"{row['status']}.{note}", ephemeral=True)

        @group.command(name="my-requests",
                       description="Your tickets/donations/ads.")
        @app_commands.guild_only()
        async def my_requests(interaction: discord.Interaction):
            await safe_defer(interaction, ephemeral=True, thinking=True)
            data = await community.my_requests(
                get_pool(), guild_id=interaction.guild_id,
                user_id=interaction.user.id)
            await safe_edit_original(
                interaction, _format_my_requests(data))

        @group.command(name="config",
                       description="Staff: configure Community Hub.")
        @app_commands.guild_only()
        async def config(
            interaction: discord.Interaction,
            donation_upi_id: str = None,
            advertisement_channel: discord.TextChannel = None,
            event_channel: discord.TextChannel = None,
            supporter_role: discord.Role = None,
        ):
            await safe_defer(interaction, ephemeral=True)
            if not await self._staff(interaction, "COMMUNITY_CONFIG"):
                await interaction.followup.send(
                    "⛔ COMMUNITY_CONFIG required.", ephemeral=True)
                return
            try:
                await community.set_config(
                    get_pool(), guild_id=interaction.guild_id,
                    actor_discord_id=interaction.user.id,
                    donation_upi_id=donation_upi_id,
                    advertisement_channel_id=(
                        advertisement_channel.id
                        if advertisement_channel else None),
                    event_channel_id=(
                        event_channel.id if event_channel else None),
                    supporter_role_id=(
                        supporter_role.id if supporter_role else None))
            except ValueError as error:
                await interaction.followup.send(
                    f"⚠️ {error}", ephemeral=True)
                return
            await interaction.followup.send(
                "✅ Community config saved.", ephemeral=True)


async def setup(bot):
    await bot.add_cog(Community(bot))
