"""Security Center commands (Milestone D).

A report never establishes guilt. Public data = staff-CONFIRMED
cases only. Reporter identity is never shown publicly.
"""

import logging
import secrets
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from kat_market.database.connection import get_pool
from kat_market.services.object_storage import (
    delete_object,
    get_bucket_name,
    upload_object,
)
from kat_market.services.security import (
    SCAM_CATEGORIES,
    decide_appeal,
    my_reports,
    public_scammer_list,
    research_player,
    review_intel,
    staff_transition,
    submit_appeal,
    submit_intel,
    submit_report,
)
from kat_market.services.staff_permissions import has_permission
from kat_market.utils.interactions import (
    KATModal, safe_defer)

logger = logging.getLogger("kat_market.security_cog")
STATUS_LABEL = {
    "REPORTED": "🟡 Reported",
    "UNDER_INVESTIGATION": "🔎 Under Investigation",
    "CONFIRMED": "⛔ Confirmed",
    "REJECTED": "⚪ Rejected",
    "CLEARED": "✅ Cleared",
}


def case_line(row) -> str:
    who = row.get("ingame_name") or row.get("accused_username") or "Unknown"
    ids = []
    if row.get("accused_discord_id"):
        ids.append(f"Discord {row['accused_discord_id']}")
    if row.get("ingame_id"):
        ids.append(f"In-game {row['ingame_id']}")
    return (
        f"**Case #{row['id']} — {who}** · {row.get('category')} · "
        f"{STATUS_LABEL.get(row.get('status'), row.get('status'))}"
        + (f" · {' · '.join(ids)}" if ids else "")
    )


async def _submit_report_with_evidence(interaction, fields, files):
    """Shared upload + submit path for both report modals."""
    from kat_market.cogs.marketplace import read_uploaded_image
    uploaded = []
    evidence = []
    try:
        for index, attachment in enumerate(files or []):
            data, content_type, extension = \
                await read_uploaded_image(attachment)
            key = (
                f"security/{interaction.guild_id}/"
                f"{interaction.user.id}/"
                f"{secrets.token_hex(6)}/{index}.{extension}")
            await upload_object(
                object_key=key, data=data,
                content_type=content_type)
            uploaded.append(key)
            evidence.append({
                "bucket_name": get_bucket_name(),
                "object_key": key,
                "original_filename": attachment.filename,
                "content_type": content_type,
                "file_size_bytes": len(data),
            })
        report = await submit_report(
            get_pool(), guild_id=interaction.guild_id,
            reporter_discord_id=interaction.user.id,
            evidence=evidence, **fields)
    except ValueError as error:
        for key in uploaded:
            try:
                await delete_object(object_key=key)
            except Exception:
                pass
        await interaction.followup.send(
            f"⚠️ {error}", ephemeral=True)
        return
    except Exception:
        logger.exception("Scam report submission failed.")
        for key in uploaded:
            try:
                await delete_object(object_key=key)
            except Exception:
                pass
        await interaction.followup.send(
            "⚠️ Could not submit. Run the migration and try again.",
            ephemeral=True)
        return
    await interaction.followup.send(
        f"🛡️ Report received. **Case #{report['id']}** is now "
        "**Reported**. A report alone does not prove guilt — "
        "staff will investigate privately. Your identity stays "
        "hidden from the accused and the public.",
        ephemeral=True)


class ReportEvidenceModal(KATModal, title="Scam Report Evidence"):
    evidence = discord.ui.Label(
        text="Evidence screenshots (optional, private)",
        component=discord.ui.FileUpload(
            custom_id="kat:security:evidence",
            min_values=0, max_values=5, required=False),
    )

    def __init__(self, cog, fields):
        super().__init__()
        self.cog = cog
        self.fields = fields

    async def on_submit(self, interaction: discord.Interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        await _submit_report_with_evidence(
            interaction, self.fields,
            self.evidence.component.values or [])


class ReportFormModal(KATModal, title="🛡️ Report a Scam"):
    """Dashboard entry (V47): five-command mode removes
    /security, so /kat → Security opens this after a category
    pick. Same fields and private evidence as the old command."""

    description = discord.ui.TextInput(
        label="What happened?",
        style=discord.TextStyle.paragraph, max_length=1000)
    accused = discord.ui.TextInput(
        label="Accused (@mention or Discord ID, optional)",
        required=False, max_length=40)
    ingame_name = discord.ui.TextInput(
        label="Accused in-game name (optional)",
        required=False, max_length=80)
    ingame_id = discord.ui.TextInput(
        label="Accused in-game ID (optional)",
        required=False, max_length=40)
    evidence = discord.ui.Label(
        text="Evidence screenshots (optional, private)",
        component=discord.ui.FileUpload(
            custom_id="kat:security:report-form-evidence",
            min_values=0, max_values=5, required=False),
    )

    def __init__(self, category):
        super().__init__()
        self.category = category

    async def on_submit(self, interaction: discord.Interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        raw = str(self.accused.value or "").strip()
        if raw.startswith("<@") and raw.endswith(">"):
            raw = raw[2:-1].lstrip("!")
        fields = {
            "category": self.category,
            "description": str(self.description.value),
            "accused_discord_id": (
                int(raw) if raw.isdigit() else None),
            "accused_username": (
                raw if raw and not raw.isdigit() else None),
            "ingame_name": (
                str(self.ingame_name.value).strip() or None),
            "ingame_id": (
                str(self.ingame_id.value).strip() or None),
            "related_listing_id": None,
        }
        await _submit_report_with_evidence(
            interaction, fields,
            self.evidence.component.values or [])


class Security(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def _is_staff(self, interaction, permission="SECURITY_MANAGE") -> bool:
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

    group = app_commands.Group(
        name="security", description="KAT Security Center.")

    @group.command(
        name="report", description="Report a suspected scam privately.")
    @app_commands.guild_only()
    @app_commands.choices(category=[
        app_commands.Choice(name=c, value=c) for c in SCAM_CATEGORIES
    ])
    async def report(
        self, interaction: discord.Interaction,
        category: app_commands.Choice[str], description: str,
        accused: Optional[discord.User] = None,
        ingame_name: Optional[str] = None,
        ingame_id: Optional[str] = None,
        related_listing_id: Optional[int] = None,
    ):
        fields = {
            "category": category.value,
            "description": description,
            "accused_discord_id": accused.id if accused else None,
            "accused_username": str(accused) if accused else None,
            "ingame_name": ingame_name,
            "ingame_id": ingame_id,
            "related_listing_id": related_listing_id,
        }
        await interaction.response.send_modal(
            ReportEvidenceModal(self, fields))

    @group.command(
        name="scammers",
        description="Confirmed scammer list (staff-verified only).")
    @app_commands.guild_only()
    async def scammers(self, interaction: discord.Interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        rows = await public_scammer_list(
            get_pool(), guild_id=interaction.guild_id)
        embed = discord.Embed(
            title="⛔ Confirmed Scammers",
            description="\n".join(case_line(r) for r in rows)
            or "No confirmed cases. Reports under investigation are "
               "never listed here.",
            color=discord.Color.red())
        await interaction.followup.send(embed=embed, ephemeral=True)

    @group.command(
        name="research",
        description="Research a player by Discord or in-game identity.")
    @app_commands.guild_only()
    async def research(
        self, interaction: discord.Interaction, query: str
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        staff = await self._is_staff(interaction)
        rows = await research_player(
            get_pool(), guild_id=interaction.guild_id,
            query=query, staff=staff)
        embed = discord.Embed(
            title="🔎 Player Research",
            description="\n".join(case_line(r) for r in rows)
            or "No matching cases. Remember: a report alone never "
               "proves guilt, and similar names do not mean the "
               "same person.",
            color=discord.Color.orange())
        await interaction.followup.send(embed=embed, ephemeral=True)

    @group.command(
        name="my-reports", description="Your submitted reports.")
    @app_commands.guild_only()
    async def my_reports_cmd(self, interaction: discord.Interaction):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        rows = await my_reports(
            get_pool(), guild_id=interaction.guild_id,
            reporter_discord_id=interaction.user.id)
        lines = [
            f"**Case #{r['id']}** · {r['category']} · "
            f"{STATUS_LABEL.get(r['status'], r['status'])}"
            for r in rows
        ]
        embed = discord.Embed(
            title="🛡️ My Reports",
            description="\n".join(lines) or "No reports submitted.",
            color=discord.Color.blue())
        await interaction.followup.send(embed=embed, ephemeral=True)

    @group.command(
        name="appeal", description="Appeal a confirmed case.")
    @app_commands.guild_only()
    async def appeal(
        self, interaction: discord.Interaction, case_id: int,
        reason: str,
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        try:
            appeal = await submit_appeal(
                get_pool(), guild_id=interaction.guild_id,
                report_id=case_id,
                appellant_discord_id=interaction.user.id,
                reason=reason)
        except ValueError as error:
            await interaction.followup.send(
                f"⚠️ {error}", ephemeral=True)
            return
        await interaction.followup.send(
            f"📨 Appeal #{appeal['id']} submitted for case "
            f"#{case_id}. Staff will review it privately.",
            ephemeral=True)

    @group.command(
        name="intel",
        description="Submit KAT Intel (extra evidence/connections).")
    @app_commands.guild_only()
    async def intel(
        self, interaction: discord.Interaction, note: str,
        related_case_id: Optional[int] = None,
        subject: Optional[discord.User] = None,
        ingame_name: Optional[str] = None,
        ingame_id: Optional[str] = None,
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        try:
            row = await submit_intel(
                get_pool(), guild_id=interaction.guild_id,
                submitter_discord_id=interaction.user.id, note=note,
                related_report_id=related_case_id,
                subject_discord_id=subject.id if subject else None,
                subject_ingame_name=ingame_name,
                subject_ingame_id=ingame_id)
        except ValueError as error:
            await interaction.followup.send(
                f"⚠️ {error}", ephemeral=True)
            return
        await interaction.followup.send(
            f"🕵️ Intel #{row['id']} received for staff review. "
            "Rewards, if any, require staff verification.",
            ephemeral=True)

    @group.command(
        name="staff-decide",
        description="Staff: move a case through investigation.")
    @app_commands.guild_only()
    @app_commands.choices(status=[
        app_commands.Choice(name=s.replace("_", " ").title(), value=s)
        for s in ("UNDER_INVESTIGATION", "CONFIRMED",
                  "REJECTED", "CLEARED")
    ])
    async def staff_decide(
        self, interaction: discord.Interaction, case_id: int,
        status: app_commands.Choice[str], reason: str,
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not await self._is_staff(interaction):
            await interaction.followup.send(
                "⛔ Staff only.", ephemeral=True)
            return
        try:
            row = await staff_transition(
                get_pool(), guild_id=interaction.guild_id,
                report_id=case_id,
                staff_discord_id=interaction.user.id,
                new_status=status.value, reason=reason)
        except ValueError as error:
            await interaction.followup.send(
                f"⚠️ {error}", ephemeral=True)
            return
        if status.value == "CONFIRMED":
            try:
                from kat_market.services.partner_staff import (
                    queue_partner_feed,
                )
                await queue_partner_feed(
                    get_pool(),
                    feed_category="CONFIRMED_SCAM_ALERTS",
                    source_type="SCAM_CASE", source_id=case_id,
                    exclude_guild_id=interaction.guild_id)
            except Exception:
                pass
            # Central registry: one entry per confirmed case.
            try:
                await get_pool().execute(
                    "INSERT INTO scammer_registry (case_id, "
                    "accused_discord_id, ingame_name, category, "
                    "public_explanation, status) "
                    "VALUES ($1,$2,$3,$4,$5,'CONFIRMED') "
                    "ON CONFLICT (case_id) DO UPDATE SET "
                    "status='CONFIRMED', updated_at=NOW()",
                    case_id, row.get("accused_discord_id"),
                    row.get("ingame_name"), row.get("category"),
                    reason)
            except Exception:
                pass
            # Scammer alert DMs: reporter + Global Creator(s).
            try:
                from kat_market.services import notifications
                from kat_market.services.access_control import (
                    global_creator_ids)
                alert_title = "🚨 Scammer Alert — Confirmed"
                alert_body = (
                    f"Case KAT-CASE-{case_id:06d} confirmed by "
                    f"staff. Accused: "
                    f"<@{row.get('accused_discord_id')}>. "
                    "Avoid trading with this account. "
                    "Check /kat → Security → Verified Records.")
                recipients = set(global_creator_ids())
                try:
                    subs = await get_pool().fetch(
                        "SELECT user_discord_id FROM "
                        "security_alert_subscribers")
                    recipients.update(
                        r["user_discord_id"] for r in subs)
                except Exception:
                    pass
                if row.get("reporter_discord_id"):
                    recipients.add(str(row["reporter_discord_id"]))
                for recipient in recipients:
                    await notifications.notify(
                        get_pool(),
                        guild_id=interaction.guild_id,
                        recipient_discord_id=int(recipient),
                        category="SECURITY",
                        title=alert_title, body=alert_body,
                        idempotency_key=(
                            f"scam-alert:{case_id}:{recipient}"))
            except Exception:
                pass
        await interaction.followup.send(
            f"✅ Case #{case_id} → "
            f"{STATUS_LABEL.get(row['status'], row['status'])}. "
            "Decision recorded in case history and audit log.",
            ephemeral=True)

    @group.command(
        name="staff-appeal",
        description="Staff: decide a pending appeal.")
    @app_commands.guild_only()
    async def staff_appeal(
        self, interaction: discord.Interaction, appeal_id: int,
        overturn: bool, reason: str,
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not await self._is_staff(interaction):
            await interaction.followup.send(
                "⛔ Staff only.", ephemeral=True)
            return
        try:
            row = await decide_appeal(
                get_pool(), guild_id=interaction.guild_id,
                appeal_id=appeal_id,
                staff_discord_id=interaction.user.id,
                overturn=overturn, reason=reason)
        except ValueError as error:
            await interaction.followup.send(
                f"⚠️ {error}", ephemeral=True)
            return
        await interaction.followup.send(
            f"✅ Appeal #{appeal_id} → {row['status']}.",
            ephemeral=True)

    @group.command(
        name="staff-intel",
        description="Staff: review a KAT Intel submission.")
    @app_commands.guild_only()
    async def staff_intel(
        self, interaction: discord.Interaction, intel_id: int,
        accept: bool, note: str,
    ):
        await safe_defer(interaction, ephemeral=True, thinking=True)
        if not await self._is_staff(interaction):
            await interaction.followup.send(
                "⛔ Staff only.", ephemeral=True)
            return
        try:
            row = await review_intel(
                get_pool(), guild_id=interaction.guild_id,
                intel_id=intel_id,
                staff_discord_id=interaction.user.id,
                accept=accept, note=note)
        except ValueError as error:
            await interaction.followup.send(
                f"⚠️ {error}", ephemeral=True)
            return
        await interaction.followup.send(
            f"✅ Intel #{intel_id} → {row['status']}.",
            ephemeral=True)

    @group.command(
        name="admin",
        description="Security HQ dashboard (authorised staff).")
    @app_commands.guild_only()
    async def security_admin(self, interaction):
        from kat_market.utils.interactions import safe_defer, safe_respond
        from kat_market.services import security_center
        if not await safe_defer(interaction, ephemeral=True):
            return
        if not await self._is_staff(
                interaction, "SECURITY_CASE_MANAGE") and not \
                interaction.user.guild_permissions.administrator:
            return await safe_respond(
                interaction,
                content="Authorised security staff only.")
        counts = await security_center.dashboard_counts(get_pool())
        alerts = await security_center.open_alerts(get_pool(), limit=5)
        lines = [
            f"📂 Open cases: {counts['open_cases']}",
            f"⛔ Confirmed: {counts['confirmed']}",
            f"🚨 Open alerts: {counts['open_alerts']}",
            f"⚖️ Pending appeals: {counts['appeals']}",
        ]
        for alert in alerts:
            lines.append(
                f"• [{alert['severity']}] {alert['alert_type']}")
        await safe_respond(
            interaction,
            content="🛡️ **KAT Security Headquarters**\n"
            + "\n".join(lines)
            + "\nAlerts flag review — never guilt.")

    @group.command(
        name="guide", description="Safety guide.")
    @app_commands.guild_only()
    async def security_guide(self, interaction):
        from kat_market.utils.interactions import safe_respond
        await safe_respond(
            interaction,
            content=(
                "🛡️ **Stay safe on KAT Market**\n"
                "• Never share passwords, OTPs or UPI PINs — "
                "staff will never ask.\n"
                "• Use a verified middleman for big deals.\n"
                "• Check `/security research` before trading.\n"
                "• A report is not proof — only staff-confirmed "
                "cases appear publicly.\n"
                "• Report scams with `/security report`."),
            ephemeral=True)


async def setup(bot):
    await bot.add_cog(Security(bot))
