# KAT Market — Discord Interaction Reliability Audit (V25)

Date: 2026-12-20. Scope: every slash command, button, select, modal
and persistent view in `kat_market/cogs/`, plus the command-tree
guard and central error handling. Trigger: production
`10062 Unknown interaction` errors on `/daily` and `/home`.

## Root causes found

1. **Slow work before first acknowledgement.** `/home`, `/daily` and
   69 other callbacks ran Neon queries (or storage/Discord API
   calls) before `response.send_message`. When that exceeded
   Discord's ~3-second acknowledgement window, the token expired
   (error 10062). Concentrated in the V14–V23 cogs
   (`multi_server`, `network`, `shop_ui`, `experience`,
   `notifications`, `set_config`, `community`, `dashboard`); older
   cogs already deferred first.
2. **Command-tree guard queries.** `KATCommandTree.interaction_check`
   ran three sequential Neon queries (maintenance, suspension,
   feature toggle) before *every* command callback — i.e. before any
   acknowledgement — eating the same 3-second budget system-wide.
3. **No central error handling.** No `CommandTree.on_error`, no
   `View.on_error`/`Modal.on_error`: failures surfaced as raw
   tracebacks in logs and silence (or "interaction failed") for
   members, with no distinction between expired tokens, permission
   errors and real bugs.

## Inventory (actual counts, AST-verified)

| Item | Count |
|---|---|
| Slash commands (incl. group subcommands + nested community commands) | 142 |
| Button callbacks (`@discord.ui.button`) | 51 |
| Item callbacks (selects/dynamic items assigned in code) | 16 |
| Select classes (string/channel/role) | 5 |
| Modal classes / `on_submit` handlers | 12 / 12 |
| View classes | 25 |
| Dynamic items (persistent review buttons) | 4 |
| Autocomplete callbacks | 0 (none exist) |
| Context-menu commands | 0 (none exist) |

Classification of the 243 class-level interaction functions plus 12
nested community commands: 79 already deferred before slow work;
71 functions did slow work before acknowledging (**fixed**, below); 11 open a
modal as the acknowledgement (correctly not deferred); the rest are
fast static replies or delegating wrappers whose target
acknowledges.

## Fixes

### Shared helper — `kat_market/utils/interactions.py` (new)

- `safe_defer`: no-op if already acknowledged (40060 prevention),
  records ack latency, handles 10062 without retrying a dead token.
- `safe_respond` (explicit `auto`/`edit`/`followup`/`initial`
  modes), `safe_edit_original`, `safe_edit_message` (component edit
  whether or not deferred), `safe_followup`, `safe_error` (exactly
  one user-facing error per interaction; edits a deferred thinking
  response, follow-up after a plain component defer).
- Expired interactions are remembered (bounded) and never retried.
  `Forbidden`/`HTTPException`/unexpected errors are logged with
  context and re-raised or reported — never silently swallowed.
- `KATView` / `KATModal` bases: all 25 views and 12 modals now route
  component/modal failures through central handling.
- In-memory diagnostics (deferred count, slow acks >2s, 10062 count,
  duplicate acks prevented, errors by type, top failing callbacks,
  ack-latency buckets; no tokens/PII), surfaced in `/ops health`
  and `/kat diagnose_commands`.

### Callbacks fixed (71 functions: 69 callbacks + 2 ack-helpers)

Defer-first (ephemeral/thinking matching prior visibility; plain
defer for message-editing components), then `edit_original_response`
for the result:

- `experience.py` (4): `/home` (wallet+profile now fetched in
  parallel, `HomeView(owner_id)` with ownership `interaction_check`),
  `/daily`, `/achievements`, `/staff-center`.
- `multi_server.py` (20): setup wizard buttons/selects, `InfoModal`
  submit, `/server *`, `/kat *` (except fast `diagnose_commands`).
- `network.py` (14): interested/report buttons, `/network *`.
- `shop_ui.py` (9): profile section buttons (via `_show`),
  BuyConfirm confirm (plain defer; ownership + idempotency key
  already present), `/shop`, `/shop-buy`, `/inventory *`,
  `/profile-customise`, `/shop-admin`.
- `notifications.py` (7), `set_config.py` (7, incl. channel-picker
  select), `community.py` (6: hub buttons + nested
  `donate`/`help`/`my-requests`), `dashboard.py` (4: coins/shop/
  catalogue buttons + shop select).
- All 85 pre-existing `response.defer(...)` calls converted to
  `safe_defer(...)` for uniform 10062/duplicate handling + metrics.
- `_deny`/`_guard` helpers are now ack-aware via `safe_error`.

Modal-opening callbacks (11) deliberately do **not** defer;
`send_modal` is the acknowledgement. Two of them
(vehicle/marketplace reject) run one permission query before opening
the modal — unavoidable to gate the modal, re-checked on submit,
and now the only pre-ack DB work in the codebase besides fast
static replies. Fast modal submits (`VehicleModal`,
`DetailsModal` — synchronous validation only) reply immediately.

### Command-tree guard

Parallel fetch (`asyncio.gather`), 10-second result cache,
2-second timeout, fail-open on error (unchanged semantics;
maintenance/suspension/feature changes apply within ≤10s).
Guard denials use `safe_error`, so the subsequent `CheckFailure`
cannot produce a second message.

### Central error handling

`KATCommandTree.on_error` + `KATView.on_error` + `KATModal.on_error`
share `handle_interaction_error`: unwraps `CommandInvokeError`;
10062 logged once, no retry, no user message on a dead token;
cooldown/check-failure/transformer/forbidden/429 get friendly
ephemeral messages; unexpected/DB/storage errors get a generic
message + full traceback in logs. Exactly one user-facing error.

### Races / double-clicks (verified, already atomic)

Daily claim (wallet `FOR UPDATE` + same-day check + ledger
idempotency key), shop buy (idempotency key per confirm view),
approve/reject (conditional decision update), middleman accept
(row lock + one-active-deal index), auction bid (event `FOR
UPDATE`), giveaway enter/claim (idempotency keys). No new locks
needed; concurrent daily-claim test added (DB-gated). Workers hold
no `Interaction` objects (grep-verified); delayed notifications use
the durable queues.

### Persistent views (verified)

`MarketView`, `HubView`, `NetworkListingView` (`timeout=None`,
stable `custom_id`s, `add_view` on load), vehicle review
(`add_view` per pending listing + dynamic items), marketplace
review dynamic item. Other views are intentionally timed
(180–900s) session UI. Permission/ownership checks exist on review,
buy, upload and setup callbacks; `HomeView` ownership added in V25.

## Command-level summary

| Area | Acknowledgement strategy | Slow operations | Status |
|---|---|---|---|
| `/home`, `/daily`, `/achievements`, `/staff-center` | Defer ephemeral thinking → edit original | Wallet/profile/XP queries, reward transaction | Fixed + tested |
| `/market`, catalogue, wishlist, security, middleman, economy/events, partner/staff, AI/support, ops/WhatsApp, general profile | Already defer-first → follow-up (now `safe_defer`) | DB, storage uploads, AI API | Verified |
| `/server`, `/kat`, `/setup` wizard | Defer → edit original | Settings/bindings queries, channel creation | Fixed |
| `/network *` | Defer → edit original | Membership/syndication queries | Fixed |
| `/shop`, `/inventory`, `/profile-customise` | Defer → edit original | Wallet/product queries | Fixed |
| `/notifications`, `/giveaway-*` | Defer → edit original | Preference/history queries | Fixed |
| `/set *` | Defer → edit original | Binding/config queries | Fixed |
| `/community *` | Defer → edit original / follow-up | Config/help/ticket queries, proof upload | Fixed |
| Buttons/selects editing a message | Plain defer → edit original | DB lookups before render | Fixed |
| Modal submits (uploads/decisions) | Defer ephemeral thinking → follow-up | Storage upload/download, DB writes | Verified/fixed |
| Modal-opening buttons/commands | `send_modal` is the ack (no defer) | ≤1 permission query (reject flows) | Verified |
| Autocomplete / context menus | — | — | None exist |

## Tests

`tests/test_interactions_v25.py` (19 new): helper ack-state handling,
expired-token no-retry, duplicate-ack prevention, one-error rule,
central error mapping (10062/cooldown/check/forbidden/unexpected),
actual `/home` + `/daily` callbacks with slow mocked queries
(defer-before-query ordering asserted), HomeView ownership,
BuyConfirm button (plain defer, stranger denial), select callback,
modal submit, modal-opening does not defer, view `on_error`, and a
concurrent daily-claim DB test (skipped without
`KAT_TEST_DATABASE_URL`).

Full suite: **62 passed, 55 skipped** (skips = PostgreSQL
integration tests needing a disposable database; baseline before
V25 was 43 passed / 54 skipped). `compileall` clean. Run on
Python 3.12 venv with discord.py 2.7.1 exact (host runs 3.14;
dependencies unchanged).

## Still needs live Discord verification

- `/home` and `/daily` on the hosted bot (the original 10062s).
- Setup wizard, shop buy, review approve/reject/evidence, modal
  uploads — end-to-end clicks in a real guild.
- `/ops health` interaction metrics after some traffic.
- Persistent buttons after a bot restart (market panel, hub,
  pending review messages).

## Pre-existing issues noticed (not changed in V25)

- `marketplace.py` `/market_setup` body contains a copied
  submission flow referencing undefined `pool`/`self.car_name`
  (pyflakes) — it would fail if run; needs its own fix.
- `marketplace_categories.py` defines `cog_load` twice; the second
  (dynamic items) shadows the first, so the hourly listing-expiry
  worker never starts. Left untouched: enabling expiry is a
  behaviour change for the owner to approve.
