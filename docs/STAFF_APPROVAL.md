# KAT Market — Vehicle Staff Approval System

Staff approval for vehicle listings, integrated into the existing bot.
No separate bot, no hardcoded channel or role IDs, no fake buttons.

## How it works

1. A member submits with `/market` → Cars → Sell a Car, then uploads
   the car screenshot and the vehicle licence screenshot. Previous
   owners must be at least 1, matching the production
   `CHECK (number_of_owners >= 1)` constraint, which is preserved
   unchanged; entering 0 is rejected in the form with a clear
   message instead of failing in Neon.
2. Both images go to the private Neon bucket `kat-market-media` and
   the listing is saved in Neon as `PENDING`.
3. Public copy (car screenshot only) shows
   **🟠 Pending Staff Verification**.
4. Private staff copy (car + licence) shows listing ID, car name,
   state price, selling price, previous owners, seller mention + ID
   and status, with three persistent buttons:
   **✅ Approve**, **❌ Reject**, **🔒 View Evidence**.
5. Approve: one atomic database transaction sets `APPROVED`, records
   reviewer + timestamp, inserts a `vehicle_listing_reviews` row and
   a `staff_audit_logs` row. Then the public embed becomes
   **✅ VERIFIED LISTING**, the staff copy shows APPROVED with buttons
   disabled, and the seller gets a DM.
6. Reject: staff must enter a reason (3–500 characters). The same
   atomic transaction sets `REJECTED` with reviewer, timestamp and
   reason. Then the public message is deleted, the staff copy shows
   REJECTED with buttons disabled, and the seller gets a DM with the
   reason. Listing details and evidence are preserved.
7. View Evidence: authorised staff only. Both screenshots are
   downloaded from private storage and sent as an ephemeral message.
   No public or presigned licence URL is ever created.

Duplicate clicks and simultaneous approve/reject attempts are safe:
the decision is a conditional `UPDATE ... WHERE status = 'PENDING'`,
so exactly one staff member wins and everyone else is told the
listing was already decided. Clicking again after a Discord edit or
delete failed reconciles the messages without a second decision or a
second DM.

Buttons survive bot restarts, reconnects and cog reloads: they use
stable custom IDs (`kat:vehicle:approve:<id>` etc.) with dynamic
items, the review message ID is stored in `vehicle_listings`, and on
startup the bot re-registers a persistent view for every pending
listing. If a review copy is deleted, staff can restore it with
`/market_review_repost <listing_id>`. If an approved public post was
deleted, approval reposts it as verified (car screenshot only).

A committed decision is never rolled back because a Discord edit,
deletion or DM failed. Failures are logged (without credentials or
evidence) and reported to the staff member.

## Permissions

- Server owner and Discord administrators can always review.
- Otherwise a member needs a role configured with
  `/market_staff_setup`, which grants that role ID the
  `VEHICLE_REVIEW` permission in `staff_role_configs` /
  `staff_role_permissions`. Role names are never used.
- `staff_permission_overrides` can explicitly allow or deny one
  member; a deny beats a configured staff role. The legacy
  `effect` ('ALLOW'/'DENY') and `changed_by_discord_id` columns are
  authoritative; the migration backfills `is_allowed` /
  `configured_by_discord_id` from them (and vice versa), and the
  checker reads `effect` first so old records keep their meaning.
- Review records populate both legacy `staff_discord_id` and
  `reviewer_discord_id` with the same reviewer ID. Legacy review
  rows (originally no `guild_id`/`reviewer_discord_id`) are
  backfilled from their listing.
- `staff_members` legacy `status`/`staff_title`/
  `appointed_by_discord_id`/`appointed_at` are preserved and synced
  with `is_active`; deciding staff are recorded as
  `status='ACTIVE'`, title `Vehicle Reviewer` when none is set.
- `staff_role_configs.hierarchy_level` is
  `SMALLINT NOT NULL DEFAULT 0` in the legacy schema and migration.
- With no review role configured, ordinary members are denied
  (fail closed). Database errors also deny.
- Reviewers are recorded in `staff_members` when they decide.
- `@everyone` cannot be configured as the review role.

Channel privacy stays manual in Discord, exactly as before: the bot
never creates channels or changes channel/role permissions. Keep the
review channel visible only to staff, because licence screenshots are
attached there.

## One-time setup (Windows CMD)

Stop the bot first. Keep your existing `.env` and `.env.neon` files —
the update does not replace them.

```bat
cd /d D:\KATMarket
.venv\Scripts\activate.bat
python -m pip install -r requirements.txt
python -m kat_market.database.migrate
python -m pytest tests -q
python bot.py
```

Notes:

- `pytest` is only needed for the test step:
  `python -m pip install pytest` if it is not installed.
- The migrations are additive and idempotent (safe to run again).
  `0001` adds decision/message columns to `vehicle_listings`,
  creates the review/staff tables only when missing (with the legacy
  `role_key`/`display_name`/`staff_discord_id`/`effect` schema),
  adds any missing columns, backfills legacy and newer columns from
  each other, preserves/adds the `(guild_id, role_key)` foreign key,
  adds indexes, and backfills review message IDs for listings
  submitted before this update from the existing audit log. `0002`
  repeats the legacy backfills for databases that applied an earlier
  draft of `0001`. They never drop tables, columns or constraints
  and never delete listings, evidence or records. Applied
  migrations are recorded in `schema_migrations`.
- **Test on a temporary Neon branch first.** In the Neon console,
  create a branch from production, point `DATABASE_URL` in
  `.env.neon` at that branch, run the migration and the PostgreSQL
  test below, and only then point it back to production and migrate
  production. Do not test migrations directly on production.
- If the migration stops on
  `uq_vehicle_listing_reviews_final_decision`, duplicate final
  decisions already exist in `vehicle_listing_reviews`. Do not delete
  review history to force it; inspect those rows first.

Then in Discord, as an administrator:

1. `/market_setup` — choose the private review channel and the public
   vehicle listings channel (existing command, unchanged).
2. `/market_staff_setup role:@YourStaffRole` — grant vehicle review
   permission to that role.
3. Make sure the review channel is private to staff in Discord
   channel permissions, and that the bot can view/send messages,
   embed links, attach files and manage messages (for deleting
   rejected public posts) in both channels.

## Testing approval and rejection

Use a test listing you do not mind deleting:

1. Submit a car with `/market` → Cars → Sell a Car.
   - Public channel: pending listing, car image only, no licence.
   - Review channel: staff copy with both images and three buttons.
2. As an ordinary member (no staff role), click Approve.
   - Expected: permission denied, nothing changes.
3. As staff, click **View Evidence**.
   - Expected: ephemeral message with car + licence screenshots.
4. Restart the bot, then click **Approve** on the same staff copy.
   - Expected: buttons still work; public embed becomes
     ✅ VERIFIED LISTING; staff copy shows APPROVED, buttons disabled;
     seller receives a DM.
5. Click Approve again (buttons are disabled, so use a second staff
   account on a fresh test listing if you want the duplicate path).
   - Expected: no second decision, review or audit record.
6. Submit another test car and click **Reject** without a reason,
   then with a reason.
   - Expected: empty reason refused; with a reason, public post is
     deleted, staff copy shows REJECTED + reason, seller DM contains
     the reason, evidence remains in private storage.
7. Optional recovery check: delete a staff copy, run
   `/market_review_repost <listing_id>`, and confirm the copy returns
   with working buttons (disabled if already decided).

## Files

New:

- `kat_market/cogs/vehicle_review.py` — buttons, modal, commands,
  embeds, Discord reconciliation, seller DMs, startup re-register.
- `kat_market/services/vehicle_reviews.py` — atomic decision
  transaction, review/audit/staff records, listing queries.
- `kat_market/services/staff_permissions.py` — centralised
  `VEHICLE_REVIEW` permission checks and role setup.
- `kat_market/services/audit.py` — shared audit-log insert.
- `kat_market/database/migrate.py` — migration runner.
- `migrations/0001_vehicle_staff_approval.sql` — additive migration.
- `migrations/0002_staff_legacy_compatibility.sql` — legacy backfill.
- `tests/test_vehicle_review.py`, `tests/fake_db.py` — unit tests
  whose fake database enforces the legacy production constraints.
- `tests/test_migration_postgres.py` — real-PostgreSQL migration
  test against the legacy schema; runs only when
  `KAT_TEST_DATABASE_URL` is set (use a temporary Neon branch).
- `docs/STAFF_APPROVAL.md` — this file.

Modified:

- `bot.py` — loads the `vehicle_review` cog.
- `kat_market/cogs/marketplace.py` — submission now posts the staff
  copy with approval buttons, stores review + public message IDs,
  inserts listings explicitly as `PENDING`, requires at least 1
  previous owner (matching `CHECK (number_of_owners >= 1)`), and
  reports partial Discord failures accurately.
- `kat_market/services/object_storage.py` — object-key validation on
  download/delete; evidence is downloaded privately, never linked.
- `kat_market/core/config.py` — clear error for a non-numeric
  `GUILD_ID`.
- `.env.example` — variable names only, no values.

Unchanged behaviour: `/market`, `/market_setup`, `/ping`, `/profile`
and `/servers` keep working as before. Search Cars / My Listings
placeholders and the other categories were not touched.

## Verification status

Unit tests (fake asyncpg pool enforcing the legacy constraints +
mocked Discord) cover approval, rejection, missing reason,
ordinary-member denial, staff-role validation including legacy
`effect` overrides, duplicate clicks, simultaneous approve/reject,
public update, public deletion, licence privacy, persistent buttons
after restart, audit creation, Neon failure, Discord edit failure,
deleted public post recovery, seller DM failure, legacy column
population, and migration SQL parsing.

The PostgreSQL integration test builds the legacy Neon schema,
seeds legacy override/audit records, applies both migrations twice,
and exercises staff setup, permission checks and approve/reject
through the real asyncpg services:

```bat
set KAT_TEST_DATABASE_URL=postgresql://<temporary-neon-branch>
python -m pytest tests/test_migration_postgres.py -q
```

Not proven until you run it: live Discord interactions, your actual
Neon production database/branch, and Neon Object Storage with your
credentials. Run the migration on a temporary Neon branch first,
then the Discord test steps above, before calling it
production-ready.


## Milestone A reliability (V4)

- Evidence queries are server-scoped: `get_listing_images` joins on
  `vehicle_listings.guild_id`, and View Evidence verifies the listing
  belongs to `interaction.guild_id` before downloading anything.
  Cross-server listing IDs return "not found in this server".
- `staff_role_configs.created_by_discord_id` is populated on first
  setup and preserved on re-setup (only `configured_by_discord_id`
  changes). Existing role configuration, permissions, overrides,
  audit records and appointment metadata are preserved.
- Discord side effects (public edit/delete, staff copy update,
  seller DM) are queued in `discord_action_queue`
  (migration `0003_milestone_a_reliability.sql`) with dedupe keys,
  atomic claiming and exponential backoff. A background loop retries
  every 60 seconds; `/market_reconcile <listing_id>` lets authorised
  staff repair a listing's Discord state on demand. Retrying a
  failed DM never records another decision, and a delivered DM is
  never sent twice.
- Public/staff message recovery is idempotent: an existing stored
  message is edited in place instead of posting a duplicate, and
  queue claiming prevents concurrent duplicate processing.
- Submission guards run before storage upload: 60-second per-seller
  cooldown, maximum 3 pending vehicle listings per seller, and
  duplicate prevention (same seller/car/asking price already
  pending or approved).
- Public embeds contain only the car screenshot; licence images and
  private storage keys/URLs never appear publicly (unit-tested).
- See `docs/FEATURE_INVENTORY.md` for the full spec inventory and
  Milestones A-H. Milestone A is code-complete pending live Discord
  + disposable Neon branch verification; later milestones are not
  started.


## Delivery guarantees and Milestone B

Seller DMs and Discord edits are **at-least-once, not
exactly-once**: dedupe keys, atomic claiming and DONE state prevent
duplicates in normal operation across restarts, and delivery
message ID/timestamp are recorded, but a crash after Discord
accepts a DM and before the queue row is marked DONE can repeat it
once. Staff `/market_reconcile` can retry exhausted FAILED actions
(attempts reset, `total_attempts` history preserved); DONE actions
are never resent.

Milestone B adds Skins, Houses/Apartments, Businesses (all 10
types, private 10-day profit evidence) and Other Items on shared
marketplace services, plus Cars search/My Listings/edit-price/
mark-sold/renew. Asking price stays separate from sold price; Mark
Sold creates an unverified sale record only. See
`docs/FEATURE_INVENTORY.md` and `docs/MASTER_SPEC.md`.
