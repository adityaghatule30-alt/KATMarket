"""Tests for the vehicle listing staff approval system.

Covers the 15 required cases with a fake asyncpg pool and mocked
Discord objects. Live Discord, Neon PostgreSQL and Neon Object
Storage are not exercised here and must be verified on the real bot.
"""

import asyncio
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

import discord

from kat_market.cogs import vehicle_review as review_cog_module
from kat_market.cogs.vehicle_review import (
    ApproveVehicleButton,
    RejectVehicleModal,
    VehicleReview,
    VehicleReviewView,
    build_public_embed,
    build_review_embed,
)
from kat_market.services.staff_permissions import (
    configure_vehicle_review_role,
    has_vehicle_review_permission,
)
from kat_market.cogs.marketplace import parse_vehicle_details
from kat_market.services.vehicle_reviews import decide_listing

from tests.fake_db import FakePool

GUILD_ID = 100
SELLER_ID = 200
STAFF_ID = 800
STAFF_ROLE_ID = 700
OWNER_ID = 999


def http_error(status=500):
    response = Mock(status=status, reason="error")
    return discord.HTTPException(response, "simulated Discord failure")


def forbidden_error():
    response = Mock(status=403, reason="forbidden")
    return discord.Forbidden(response, "simulated DM failure")


def make_user(user_id, role_ids=(), administrator=False):
    user = Mock()
    user.id = user_id
    user.roles = [Mock(id=role_id) for role_id in role_ids]
    user.guild_permissions = Mock(administrator=administrator)
    user.send = AsyncMock()
    return user


def make_message(message_id=400, filename="car.png"):
    message = Mock()
    message.id = message_id
    message.attachments = [Mock(filename=filename)]
    message.edit = AsyncMock()
    message.delete = AsyncMock()
    return message


class ApprovalTestCase(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.pool = FakePool()
        self.pool.add_listing()
        self.pool.configure_staff_role()

        self.bot = Mock()
        self.seller = make_user(SELLER_ID)
        self.bot.get_user = Mock(return_value=self.seller)
        self.bot.fetch_user = AsyncMock(return_value=self.seller)
        self.bot.add_view = Mock()
        self.bot.get_guild = Mock(return_value=None)
        self.bot.get_channel = Mock(return_value=None)
        self.bot.fetch_channel = AsyncMock(side_effect=http_error(404))

        self.cog = VehicleReview(self.bot)

        self.review_message = make_message(400)
        self.public_message = make_message(600)
        self.public_channel = Mock()
        self.public_channel.id = 500
        self.public_channel.fetch_message = AsyncMock(
            return_value=self.public_message
        )
        self.public_channel.send = AsyncMock(
            return_value=make_message(601)
        )
        self.review_channel = Mock()
        self.review_channel.id = 300
        self.review_channel.fetch_message = AsyncMock(
            return_value=self.review_message
        )
        self.review_channel.send = AsyncMock(
            return_value=make_message(401)
        )

        async def resolve_channel(guild_id, channel_id):
            if str(channel_id) == "500":
                return self.public_channel
            if str(channel_id) == "300":
                return self.review_channel
            return None

        self.cog._resolve_channel = resolve_channel

        self._patchers = [
            patch.object(
                review_cog_module, "get_pool", return_value=self.pool
            ),
            patch.object(
                review_cog_module,
                "download_object",
                new=AsyncMock(
                    side_effect=lambda key: b"image-bytes:" + key.encode()
                ),
            ),
        ]
        for patcher in self._patchers:
            patcher.start()
            self.addCleanup(patcher.stop)

    def make_interaction(self, user=None):
        interaction = Mock()
        interaction.guild_id = GUILD_ID
        interaction.guild = Mock(owner_id=OWNER_ID)
        interaction.user = user or make_user(
            STAFF_ID, role_ids=[STAFF_ROLE_ID]
        )
        interaction.message = self.review_message
        interaction.response = Mock()
        interaction.response.defer = AsyncMock()
        interaction.response.send_message = AsyncMock()
        interaction.response.send_modal = AsyncMock()
        interaction.followup = Mock()
        interaction.followup.send = AsyncMock()
        interaction.client = self.bot
        return interaction

    # 1 + 8. Successful approval updates the public message.
    async def test_successful_approval(self):
        interaction = self.make_interaction()
        message = await self.cog.handle_decision(
            interaction, 7, "APPROVED"
        )

        self.assertIn("approved", message)
        listing = self.pool.listings[7]
        self.assertEqual(listing["status"], "APPROVED")
        self.assertEqual(listing["reviewed_by_discord_id"], str(STAFF_ID))
        self.assertIsNotNone(listing["reviewed_at"])
        self.assertEqual(len(self.pool.reviews), 1)
        self.assertEqual(self.pool.reviews[0]["decision"], "APPROVED")
        # Legacy staff_discord_id and reviewer_discord_id both set.
        self.assertEqual(
            self.pool.reviews[0]["staff_discord_id"], str(STAFF_ID)
        )
        self.assertEqual(
            self.pool.reviews[0]["reviewer_discord_id"], str(STAFF_ID)
        )

        # Public embed now shows VERIFIED LISTING.
        self.public_message.edit.assert_awaited_once()
        embed = self.public_message.edit.await_args.kwargs["embed"]
        self.assertIn("✅ VERIFIED LISTING", embed.description)

        # Review copy updated with disabled buttons.
        self.review_message.edit.assert_awaited_once()
        view = self.review_message.edit.await_args.kwargs["view"]
        self.assertTrue(all(child.disabled for child in view.children))
        review_embed = self.review_message.edit.await_args.kwargs["embed"]
        self.assertIn(
            "**APPROVED**",
            [field.value for field in review_embed.fields],
        )

        # Seller DM'd.
        self.seller.send.assert_awaited_once()
        self.assertIn("approved", self.seller.send.await_args.args[0])

    # 2 + 9. Successful rejection removes the public message.
    async def test_successful_rejection(self):
        interaction = self.make_interaction()
        message = await self.cog.handle_decision(
            interaction,
            7,
            "REJECTED",
            reason="Licence screenshot is unreadable",
        )

        self.assertIn("rejected", message)
        listing = self.pool.listings[7]
        self.assertEqual(listing["status"], "REJECTED")
        self.assertEqual(
            listing["rejection_reason"],
            "Licence screenshot is unreadable",
        )
        self.public_message.delete.assert_awaited_once()
        self.assertEqual(len(self.pool.reviews), 1)
        self.assertEqual(
            self.pool.reviews[0]["reason"],
            "Licence screenshot is unreadable",
        )
        # Evidence rows are preserved.
        self.assertEqual(len(self.pool.images), 2)
        self.seller.send.assert_awaited_once()
        self.assertIn(
            "Licence screenshot is unreadable",
            self.seller.send.await_args.args[0],
        )

    # 3. Rejection without a reason is refused before any change.
    async def test_rejection_without_reason(self):
        interaction = self.make_interaction()
        for bad_reason in (None, "", "  ", "no"):
            message = await self.cog.handle_decision(
                interaction, 7, "REJECTED", reason=bad_reason
            )
            self.assertIn("rejection reason", message)
        self.assertEqual(self.pool.listings[7]["status"], "PENDING")
        self.assertEqual(self.pool.reviews, [])
        # The modal itself also enforces a reason.
        self.assertTrue(RejectVehicleModal.reason.required)
        self.assertGreaterEqual(RejectVehicleModal.reason.min_length, 3)

    # 4. Ordinary member cannot approve (or reject, or view evidence).
    async def test_ordinary_member_cannot_approve(self):
        interaction = self.make_interaction(
            user=make_user(12345, role_ids=[555])
        )
        message = await self.cog.handle_decision(
            interaction, 7, "APPROVED"
        )
        self.assertIn("Only vehicle review staff", message)
        self.assertEqual(self.pool.listings[7]["status"], "PENDING")
        self.assertEqual(self.pool.reviews, [])
        self.public_message.edit.assert_not_awaited()

        # Reject button does not even open the modal.
        await self.cog.reject_button(interaction, 7)
        interaction.response.send_modal.assert_not_awaited()
        interaction.response.send_message.assert_awaited()

    # 5. Staff role permission validation.
    async def test_staff_role_permission_validation(self):
        async def allowed(**kwargs):
            return await has_vehicle_review_permission(
                self.pool,
                guild_id=GUILD_ID,
                user_id=STAFF_ID,
                **kwargs,
            )

        # Configured role ID passes; other roles do not.
        self.assertTrue(
            await allowed(role_ids=[STAFF_ROLE_ID], is_administrator=False)
        )
        self.assertFalse(
            await allowed(role_ids=[555], is_administrator=False)
        )
        self.assertFalse(await allowed(role_ids=[], is_administrator=False))
        # Administrators always pass.
        self.assertTrue(await allowed(role_ids=[], is_administrator=True))

        # Legacy override effect='DENY' beats a configured staff role,
        # even when is_allowed was never backfilled.
        self.pool.set_override(STAFF_ID, effect="DENY", is_allowed=None)
        self.assertFalse(
            await allowed(role_ids=[STAFF_ROLE_ID], is_administrator=False)
        )
        # Legacy effect='ALLOW' works without the role.
        self.pool.set_override(STAFF_ID, effect="ALLOW", is_allowed=None)
        self.assertTrue(await allowed(role_ids=[], is_administrator=False))
        # effect wins over a stale is_allowed value.
        self.pool.set_override(STAFF_ID, effect="DENY", is_allowed=True)
        self.assertFalse(
            await allowed(role_ids=[STAFF_ROLE_ID], is_administrator=False)
        )
        # is_allowed-only records (no legacy effect) still work.
        self.pool.set_override(STAFF_ID, effect=None, is_allowed=True)
        self.assertTrue(await allowed(role_ids=[], is_administrator=False))
        self.pool.overrides.clear()

        # Fail closed when no review role is configured at all.
        empty_pool = FakePool()
        self.assertFalse(
            await has_vehicle_review_permission(
                empty_pool,
                guild_id=GUILD_ID,
                user_id=STAFF_ID,
                role_ids=[STAFF_ROLE_ID],
                is_administrator=False,
            )
        )

        # /market_staff_setup backing service grants the permission.
        await configure_vehicle_review_role(
            empty_pool,
            guild_id=GUILD_ID,
            role_id=STAFF_ROLE_ID,
            actor_discord_id=OWNER_ID,
            display_name="Market Staff",
        )
        # Every legacy-required column is populated, and the
        # permission row satisfies the (guild_id, role_key) FK.
        config = empty_pool.role_configs[("100", "VEHICLE_REVIEWER")]
        self.assertEqual(config["discord_role_id"], str(STAFF_ROLE_ID))
        self.assertEqual(config["display_name"], "Market Staff")
        self.assertIsNotNone(config["hierarchy_level"])
        self.assertTrue(config["is_active"])
        permission = empty_pool.role_permissions[
            ("100", "VEHICLE_REVIEWER", "VEHICLE_REVIEW")
        ]
        self.assertEqual(
            permission["granted_by_discord_id"], str(OWNER_ID)
        )
        self.assertEqual(
            permission["configured_by_discord_id"], str(OWNER_ID)
        )
        self.assertEqual(
            permission["discord_role_id"], str(STAFF_ROLE_ID)
        )
        self.assertTrue(
            await has_vehicle_review_permission(
                empty_pool,
                guild_id=GUILD_ID,
                user_id=STAFF_ID,
                role_ids=[STAFF_ROLE_ID],
                is_administrator=False,
            )
        )
        self.assertEqual(
            empty_pool.audit_logs[0]["action_key"],
            "VEHICLE_REVIEW_ROLE_CONFIGURED",
        )

    # Legacy production constraints are enforced by the fake DB, and
    # re-running staff setup replaces the mapped Discord role while
    # preserving hierarchy_level.
    async def test_legacy_constraints_and_role_replacement(self):
        pool = FakePool()
        async with pool.acquire() as connection:
            # Permission insert without a config row violates the FK.
            with self.assertRaises(RuntimeError):
                await connection.execute(
                    "INSERT INTO staff_role_permissions "
                    "(guild_id, role_key, permission_key, "
                    "granted_by_discord_id, configured_by_discord_id, "
                    "discord_role_id, is_active) "
                    "VALUES ($1, $2, $3, $4, $4, $5, TRUE)",
                    "100", "VEHICLE_REVIEWER", "VEHICLE_REVIEW",
                    "999", "700",
                )
            # Config insert without display_name violates NOT NULL.
            with self.assertRaises(RuntimeError):
                await connection.execute(
                    "INSERT INTO staff_role_configs "
                    "(guild_id, role_key, discord_role_id, "
                    "display_name, hierarchy_level, is_active, "
                    "configured_by_discord_id) "
                    "VALUES ($1, $2, $3, $4, $5, TRUE, $6)",
                    "100", "VEHICLE_REVIEWER", "700", "", 50, "999",
                )

        await configure_vehicle_review_role(
            pool,
            guild_id=GUILD_ID,
            role_id=STAFF_ROLE_ID,
            actor_discord_id=OWNER_ID,
            display_name="Market Staff",
        )
        pool.role_configs[("100", "VEHICLE_REVIEWER")][
            "hierarchy_level"
        ] = 77
        await configure_vehicle_review_role(
            pool,
            guild_id=GUILD_ID,
            role_id=701,
            actor_discord_id=OWNER_ID,
            display_name="Senior Market Staff",
        )
        config = pool.role_configs[("100", "VEHICLE_REVIEWER")]
        self.assertEqual(config["discord_role_id"], "701")
        self.assertEqual(config["display_name"], "Senior Market Staff")
        self.assertEqual(config["hierarchy_level"], 77)
        permission = pool.role_permissions[
            ("100", "VEHICLE_REVIEWER", "VEHICLE_REVIEW")
        ]
        self.assertEqual(permission["discord_role_id"], "701")
        # Old role no longer passes; new role does.
        self.assertFalse(
            await has_vehicle_review_permission(
                pool,
                guild_id=GUILD_ID,
                user_id=STAFF_ID,
                role_ids=[STAFF_ROLE_ID],
                is_administrator=False,
            )
        )
        self.assertTrue(
            await has_vehicle_review_permission(
                pool,
                guild_id=GUILD_ID,
                user_id=STAFF_ID,
                role_ids=[701],
                is_administrator=False,
            )
        )

    # 6. Duplicate approval clicks create exactly one decision.
    async def test_duplicate_approval_clicks(self):
        first = await self.cog.handle_decision(
            self.make_interaction(), 7, "APPROVED"
        )
        second = await self.cog.handle_decision(
            self.make_interaction(), 7, "APPROVED"
        )
        self.assertIn("approved", first)
        self.assertIn("already **APPROVED**", second)
        self.assertEqual(len(self.pool.reviews), 1)
        decision_audits = [
            row
            for row in self.pool.audit_logs
            if row["action_key"] == "VEHICLE_APPROVED"
        ]
        self.assertEqual(len(decision_audits), 1)
        # Seller is DM'd once, not once per click.
        self.seller.send.assert_awaited_once()

    # 7. Simultaneous approve + reject: exactly one wins.
    async def test_simultaneous_approve_and_reject(self):
        approve, reject = await asyncio.gather(
            decide_listing(
                self.pool,
                listing_id=7,
                guild_id=GUILD_ID,
                reviewer_discord_id=STAFF_ID,
                decision="APPROVED",
            ),
            decide_listing(
                self.pool,
                listing_id=7,
                guild_id=GUILD_ID,
                reviewer_discord_id=STAFF_ID + 1,
                decision="REJECTED",
                reason="Simultaneous rejection attempt",
            ),
        )
        outcomes = [approve.outcome, reject.outcome]
        self.assertEqual(outcomes.count("already_decided"), 1)
        winners = [o for o in outcomes if o != "already_decided"]
        self.assertEqual(len(winners), 1)
        self.assertIn(winners[0], {"approved", "rejected"})
        self.assertEqual(len(self.pool.reviews), 1)
        self.assertEqual(
            self.pool.listings[7]["status"],
            self.pool.reviews[0]["decision"],
        )

    # 10. Licence evidence never reaches the public side.
    async def test_licence_evidence_privacy(self):
        listing = dict(self.pool.listings[7])
        public_embed = build_public_embed(listing, "car.png")
        public_text = str(public_embed.to_dict())
        self.assertNotIn("licence", public_text.lower())
        self.assertNotIn("vehicles/100/abc/licence.png", public_text)

        review_embed = build_review_embed(listing, "car.png")
        field_names = [field.name for field in review_embed.fields]
        for required in (
            "Listing ID",
            "Car Name",
            "State Price",
            "Selling Price",
            "Previous Owners",
            "Seller",
            "Status",
        ):
            self.assertIn(required, field_names)

        # View Evidence sends both files ephemerally to staff only.
        interaction = self.make_interaction()
        await self.cog.evidence_button(interaction, 7)
        interaction.followup.send.assert_awaited_once()
        kwargs = interaction.followup.send.await_args.kwargs
        self.assertTrue(kwargs["ephemeral"])
        filenames = [file.filename for file in kwargs["files"]]
        self.assertEqual(filenames, ["car.png", "licence.png"])

        # Ordinary members get no evidence.
        member_interaction = self.make_interaction(
            user=make_user(12345, role_ids=[555])
        )
        await self.cog.evidence_button(member_interaction, 7)
        member_kwargs = member_interaction.followup.send.await_args.kwargs
        self.assertNotIn("files", member_kwargs)

    # 11. Persistent buttons survive restart.
    async def test_persistent_buttons_after_restart(self):
        view = VehicleReviewView(7)
        self.assertIsNone(view.timeout)
        self.assertEqual(
            [child.custom_id for child in view.children],
            [
                "kat:vehicle:approve:7",
                "kat:vehicle:reject:7",
                "kat:vehicle:evidence:7",
            ],
        )

        # Dynamic item parses the listing ID back out of the custom ID
        # after a restart, with no in-memory state.
        match = ApproveVehicleButton.__discord_ui_compiled_template__.match(
            "kat:vehicle:approve:7"
        )
        self.assertIsNotNone(match)
        item = await ApproveVehicleButton.from_custom_id(
            self.make_interaction(), Mock(), match
        )
        self.assertEqual(item.listing_id, 7)

        # Startup re-registers a view for each pending listing message.
        registered = await self.cog.register_pending_views()
        self.assertEqual(registered, 1)
        self.bot.add_view.assert_called_once()
        args, kwargs = self.bot.add_view.call_args
        self.assertEqual(kwargs["message_id"], 400)
        self.assertEqual(args[0].listing_id, 7)

    # 12. Audit log creation for both decisions.
    async def test_audit_log_creation(self):
        await self.cog.handle_decision(
            self.make_interaction(), 7, "APPROVED"
        )
        self.pool.add_listing(id=8)
        await self.cog.handle_decision(
            self.make_interaction(),
            8,
            "REJECTED",
            reason="Wrong licence for this car",
        )
        actions = [row["action_key"] for row in self.pool.audit_logs]
        self.assertEqual(actions, ["VEHICLE_APPROVED", "VEHICLE_REJECTED"])
        for row in self.pool.audit_logs:
            self.assertEqual(row["actor_discord_id"], str(STAFF_ID))
            self.assertEqual(row["target_type"], "VEHICLE_LISTING")
        self.assertEqual(
            self.pool.audit_logs[1]["reason"],
            "Wrong licence for this car",
        )
        self.assertIn(("100", str(STAFF_ID)), self.pool.staff_members)
        staff_member = self.pool.staff_members[("100", str(STAFF_ID))]
        self.assertEqual(staff_member["status"], "ACTIVE")
        self.assertEqual(staff_member["staff_title"], "Vehicle Reviewer")
        self.assertIsNotNone(staff_member["appointed_at"])

    # 13. Neon database failure: no decision, no Discord side effects.
    async def test_neon_database_failure(self):
        self.pool.fail_on_decide = True
        # Administrator bypasses the permission query so the failure
        # lands on the decision transaction itself.
        interaction = self.make_interaction(
            user=make_user(OWNER_ID, administrator=True)
        )
        message = await self.cog.handle_decision(
            interaction, 7, "APPROVED"
        )
        self.assertIn("could not be saved", message)
        self.assertEqual(self.pool.listings[7]["status"], "PENDING")
        self.assertEqual(self.pool.reviews, [])
        self.public_message.edit.assert_not_awaited()
        self.seller.send.assert_not_awaited()

    # 14. Discord message-edit failure does not roll back the decision.
    async def test_discord_message_edit_failure(self):
        self.public_message.edit = AsyncMock(side_effect=http_error())
        interaction = self.make_interaction()
        message = await self.cog.handle_decision(
            interaction, 7, "APPROVED"
        )
        self.assertIn("approved", message)
        self.assertIn("public listing could not be updated", message)
        self.assertEqual(self.pool.listings[7]["status"], "APPROVED")
        self.assertEqual(len(self.pool.reviews), 1)

    # Deleted public message on approval is reposted as verified.
    async def test_deleted_public_message_reposted_on_approval(self):
        response = Mock(status=404, reason="not found")
        self.public_channel.fetch_message = AsyncMock(
            side_effect=discord.NotFound(response, "deleted")
        )
        interaction = self.make_interaction()
        message = await self.cog.handle_decision(
            interaction, 7, "APPROVED"
        )
        self.assertIn("approved", message)
        self.public_channel.send.assert_awaited_once()
        kwargs = self.public_channel.send.await_args.kwargs
        self.assertIn("✅ VERIFIED LISTING", kwargs["embed"].description)
        self.assertEqual(kwargs["file"].filename, "car.png")
        self.assertEqual(self.pool.listings[7]["public_message_id"], "601")

    # 15. Seller DM failure does not roll back the decision.
    async def test_seller_dm_failure(self):
        self.seller.send = AsyncMock(side_effect=forbidden_error())
        interaction = self.make_interaction()
        message = await self.cog.handle_decision(
            interaction, 7, "APPROVED"
        )
        self.assertIn("approved", message)
        self.assertIn("seller DM could not be delivered", message)
        self.assertEqual(self.pool.listings[7]["status"], "APPROVED")
        self.assertEqual(len(self.pool.reviews), 1)


class VehicleFormValidationTests(unittest.TestCase):
    def test_zero_previous_owners_rejected_to_match_db_check(self):
        # Production: CHECK (number_of_owners >= 1). The form must
        # reject 0 instead of letting Neon fail the insert.
        with self.assertRaisesRegex(ValueError, "at least 1"):
            parse_vehicle_details("BMW 987", "5000000", "6500000", "0")
        self.assertEqual(
            parse_vehicle_details(
                "BMW 987", "5,000,000", "6,500,000", "1"
            ),
            ("BMW 987", 5000000, 6500000, 1),
        )
        with self.assertRaises(ValueError):
            parse_vehicle_details("BMW 987", "5000000", "6500000", "32768")


class MigrationSqlTests(unittest.TestCase):
    def test_migration_is_additive_and_covers_required_tables(self):
        migrations_dir = (
            Path(__file__).resolve().parents[1] / "migrations"
        )
        # 0018 is the documented exception: it widens (drops and
        # re-adds) one legacy status check constraint that rejected
        # PENDING_SETUP in production. No data is dropped.
        # 0041 dedupes duplicate partner rows (keeps newest per
        # guild) before adding unique indexes; no tables dropped.
        sql = "\n".join(
            path.read_text(encoding="utf-8")
            for path in sorted(migrations_dir.glob("*.sql"))
            if not path.name.startswith(
                ("0018_", "0041_", "0042_"))
        )
        upper = sql.upper()
        for table in (
            "VEHICLE_LISTINGS",
            "VEHICLE_LISTING_REVIEWS",
            "STAFF_ROLE_CONFIGS",
            "STAFF_ROLE_PERMISSIONS",
            "STAFF_MEMBERS",
            "STAFF_PERMISSION_OVERRIDES",
            "STAFF_AUDIT_LOGS",
        ):
            self.assertIn(table, upper)
        self.assertIn("REVIEW_MESSAGE_ID", upper)
        # Legacy production columns and backfills are present.
        for legacy in (
            "ROLE_KEY",
            "DISPLAY_NAME",
            "HIERARCHY_LEVEL",
            "GRANTED_BY_DISCORD_ID",
            "STAFF_DISCORD_ID",
            "REVIEWER_DISCORD_ID",
            "EFFECT",
            "CHANGED_BY_DISCORD_ID",
            "IS_ALLOWED",
            "REFERENCES STAFF_ROLE_CONFIGS (GUILD_ID, ROLE_KEY)",
            "STAFF_TITLE",
            "APPOINTED_BY_DISCORD_ID",
            "APPOINTED_AT",
            "HIERARCHY_LEVEL SMALLINT NOT NULL DEFAULT 0",
        ):
            self.assertIn(legacy, upper)
        self.assertNotIn("DROP TABLE", upper)
        self.assertNotIn("DROP COLUMN", upper)
        self.assertNotIn("DROP CONSTRAINT", upper)
        self.assertNotIn("DELETE FROM", upper)

    def test_migration_sql_parses_as_postgres(self):
        try:
            import pglast
        except ImportError:
            self.skipTest("pglast not installed")
        migrations_dir = (
            Path(__file__).resolve().parents[1] / "migrations"
        )
        for sql_path in sorted(migrations_dir.glob("*.sql")):
            statements = pglast.parse_sql(
                sql_path.read_text(encoding="utf-8")
            )
            self.assertGreaterEqual(len(statements), 1, sql_path.name)


if __name__ == "__main__":
    unittest.main()
