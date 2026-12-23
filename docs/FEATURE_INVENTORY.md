# KAT Market Feature Inventory (V13)

Statuses are distinct and honest. Nothing is "production ready"
until disposable Neon migration + live Discord workflow pass.

| Area | Implemented in code | Unit/PG tests | Live Discord | Production |
|---|---|---|---|---|
| Cars + staff approval | Yes | Yes | Pending owner test | No |
| Skins/Properties/Businesses/Other | Yes | Yes | Pending | No |
| Business exactly-10 profit evidence | Yes (V13) | Yes | Pending | No |
| Catalogue + wishlist | Yes | Yes | Pending | No |
| Security Center | Yes | Yes | Pending | No |
| Middleman + transactions | Yes, V13 integrity fixes | Yes | Pending | No |
| KAT Coins economy | Yes | Yes | Pending | No |
| Events + reminder outbox | Yes (V13 outbox) | Yes | Pending | No |
| Partner network + producers/retry | Yes (V13 producers) | Partial | Pending | No |
| Staff Center + granular permissions | Yes (V13) | Yes | Pending | No |
| Community Hub (donate/help/tickets/ads/my-requests) | Yes (V13) | Yes | Pending | No |
| KAT AI | Yes, needs KAT_AI_API_KEY | Partial | Pending | No |
| Support reports + tickets | Yes | Yes | Pending | No |
| WhatsApp Cloud API + webhook server | Yes, inactive w/o credentials | Partial | Not verified | No |
| Ops health/reconcile | Yes | Partial | Pending | No |

## Gated pending owner approval + legal/payment/game-rule review
Real-cash marketplace, middleman fees/deposits, Guarantee Fund,
20% and 10/90 models, KAT Coin pricing/withdrawal, donation
payment provider terms, advertisement pricing/packages.

## Known limitations
- Discord delivery is at-least-once (DMs/reminders may repeat
  once after a crash between delivery and recording).
- Ticket/ad/donation publication needs configured channels.
- AI mention mode needs KAT_AI_MENTION_MODE=1 plus Message
  Content Intent in the Discord Developer Portal.

## V14 Multi-server

Implemented in code, tested on disposable PostgreSQL (50 tests,
incl. 7 three-guild isolation tests): automatic registration
PENDING_SETUP, `/setup` wizard, per-guild settings/channels/features,
granular staff roles per guild, `/server` admin commands, `/kat`
global-owner commands (KAT_OWNER_DISCORD_ID), suspension, maintenance
mode, feature guard in command tree, guild-namespaced storage keys.
Not production-proven until disposable Neon branch + live Discord
multi-guild testing pass. Money features remain gated.

## V15 KAT Network
Implemented in code, 69 tests pass on disposable PostgreSQL incl.
19 three-guild network tests covering the 20 spec checks.
Migration 0015. Not production-proven until disposable Neon branch
+ live Discord distribution test. Money remains gated.

## V17 UI/UX + Shop + Profile (2026-12-20)
Design system kat_market/ui.py (violet identity); premium profile
with sections/stats/privacy/customisation; global starter shop
catalogue seeded idempotently (migration 0016) fixing
"Shop item not found" (guild-scoped, never seeded); atomic
purchases, receipts KAT-COIN-000001, inventory equip/use, refunds
via compensating ledger, ECONOMY_MANAGE shop admin.

## V18 Experience overhaul (2026-12-20)
Home dashboard /home, /daily, /achievements, /staff-center,
RPG XP (idempotent xp_events, anti-farm), 10 seeded achievements,
personality greetings/empty states, DESIGN_SYSTEM.md.

## V19 Notifications (2026-12-20)
Central notification service + DM worker, preferences/history/admin,
giveaway create/enter/end/claim with winner DM + coin prize.

## V20 Central Admin (2026-12-20)
/set dashboard|channels|admin-server|admin-review|status|test|reset
with Discord channel selects; one central Admin Server (global
owner only); vehicle review routing to central when configured,
publication stays local; config audit log.

## V21 Catalogue image (2026-12-20)
/catalogue add requires image attachment; validated (MIME/ext/
magic/size), stored in Neon Object Storage at
catalogue/vehicles/{id}/reference-image.*, metadata + history,
/catalogue view + replace-image. Reference image != ownership
proof; seller licence stays private on listings.

## V22 Button UX (2026-12-20)
/menu main dashboard (Marketplace/Profile/Coins/Shop/Events/
Notifications/Network/Community), Back/Home navigation, shop
product select + confirmation, /catalogue-dashboard with modal
FileUpload (discord.py 2.7 Label+FileUpload) add vehicle.
Existing commands retained as shortcuts; none removed.

## V23 One-click onboarding (2026-12-20)
Welcome DM on join, /setup wizard enhanced: create recommended
channels (preview+confirm, no duplicates), quick test with
friendly permission errors + central review status, publish
welcome guide. Progress persists in Neon per step; resumable.

## V26 Central Registry (2026-12-20)
central_records + deal_registry + central_outbox (migration 0022),
permanent public IDs, /find with visibility rules, /hq dashboard.

## V27 Security Center (2026-12-20)
security_alerts/notes/audit (0023), 9 granular security
permissions, /security admin + guide, anomaly alerts.

## V28 Access Control (2026-12-20)
Applications, authorized_server_owners, delegations, transfers
(0024), /apply /owner /creator-approve /owner-delegate.

## V29 Interactive Experience (2026-12-20)
/menu dashboard: Marketplace/Profile/Coins/Shop/Events/
Notifications/Network/Community/Security/Help, Back/Home,
shop select+confirm purchase, catalogue modal file upload.

## V30 Five-Command Architecture (2026-12-21)
Public commands exactly: /kat /owner /staff /set /guide
(verified from live command tree). KAT_FIVE_COMMAND_MODE=0
restores shortcuts. Global admin group renamed /creator
(only visible when five-mode off; creator uses /owner).

## V31 Creator Dot Panel (2026-12-21)
Hidden .owner/.status/.servers/.audit/.sync prefix commands,
root-guild + Global Creator only, silent denial, DM panel
with per-callback re-check + 15-min session, audit logged.
Requires Message Content Intent in Developer Portal.

## V32 Event Poster Builder (2026-12-21)
/kat Events -> Host an Event modal (title/type/date IST/
location/description/banner upload), poster preview with
KAT-EVENT ID + Discord timestamp, PENDING_REVIEW approval.

## V33 Quality Layer (2026-12-21)
Verified-deal reviews (no duplicates/fabrication), reputation,
price intelligence (verified only + sample/confidence),
emergency controls (creator-only, pause never deletes).

## V34 Visual Identity (2026-12-21)
Extended palette + rarity colours, warning/listing_card
builders, personalised RPG dashboard home.

## V35 Announcement Publisher (2026-12-21)
Creator panel Announcements: channel select -> modal ->
branded preview -> Send Now (duplicate-safe, permission
checked, recorded KAT-ANN ID). No mass mentions by default.

## V36 Announcement Images (2026-12-21)
Optional banner/thumbnail upload, validated (magic bytes),
text-only always works, preview shows image.

## V37 Global Scammer Alerts (2026-12-21)
Opt-in subscribers (/kat Security), confirmed-case DM to
subscribers+reporter+creator, deduped idempotency, reports
never auto-alert.

## V38 Scammer Registry (2026-12-21)
Central scammer_registry auto-added on CONFIRMED (unique
per case), /kat Security -> Scammer List, alert DMs to
subscribers. Cleared entries leave public list via status.

## V39 Game Cash Exchange (2026-12-21, GATED OFF)
1 coin = 100 GC, min 100, atomic debit, staff confirm/refund.
Disabled via GAME_EXCHANGE pause until creator enables +
game-rule confirmation.

## V40 Contribution Rewards (2026-12-21)
100 KAT catalogue contribution, 50 KAT approved car listing
(auto on approval), idempotent ledger keys, no double-pay.

## V41 Dual Donations (2026-12-21)
Dynamic UPI QR (10/50/100, min 10, env-configured UPI),
game-cash donations table, separate INR/GC leaderboards
(confirmed only). Staff verification required.

## V42 Premium Listings (2026-12-21)
Packages Featured/Premium/Network/Spotlight, disabled with
no prices until creator configures; campaigns table with
payment reference uniqueness, sponsored labelling required,
no bulk DM ads.

## V43 Commercial Revenue (2026-12-21)
Plans + revenue_ledger + server_subscriptions (0033),
disabled/no prices until creator configures.

## V44 KAT LIFE (2026-12-21)
Quests/progress/seasons/collections tables (0034), seeded
daily quests, /kat KAT LIFE section. No loot boxes.

## V45 Dashboard buttons work (2026-12-21)
Every /kat section button runs a real in-dashboard handler:
daily claim, transfer modal, coin history, category browse,
search modal, wishlist, my listings, profile, inventory,
achievements, customise modal, notification prefs/history,
network browse/search/inquiries, quests, leaderboards,
guide, find modal, apply modal. No dead command hints.
Verified 17 handlers against disposable PostgreSQL.

## V46 Sell from /kat (2026-12-21)
Marketplace section gained a Sell an Item button opening the
existing category sell panels (MarketView -> CarsMenu /
CategoryMenu). Five-command mode removes /market, so before
this the dashboard could browse but never sell. No new fields;
evidence upload and staff approval unchanged. Regression
tests in tests/test_dashboard_sell.py.

## V47 Orphaned flows + V48 Partner Setup (2026-12-21)
V47: middleman/security-report/catalogue/AI wired into /kat,
staff actions under /staff, guide fixed.
V48: partner activation codes (hashed, guild-bound, 24h,
single-use, migration 0035), /set partner-activate/setup/
dashboard/status/disable, AUTO SETUP creates/reuses channels
+ roles, completion %, activity logs, approval DMs code.

## V49 Universal One-Click Installer (2026-12-21)
Activation auto-installs: category, 5 exact channels, 5 exact
roles, log/read-only permissions, Partner Owner role to
guild.owner_id, progress checklist embed, /set partner-repair
restores missing resources without duplicates.

## V50 Owner Admin Web Auth (2026-12-21)
/admin/login + dashboard + api/stats + rotate + logout
(aiohttp, migration 0036). Only env KAT_OWNER_DISCORD_ID,
hashed codes/sessions, rate limit 5/15min, HttpOnly SameSite
cookie, initial code via tools/generate_admin_code.py only.

## V51 Premium UI/UX (2026-12-21)
Design tokens primary/secondary/background/card/text/muted,
ui.card/status_indicator/PaginationView/ConfirmView, premium
main + partner dashboards, UI guide updated.

## V52 Admin Invitation Code (2026-12-21)
Single-use hashed invitation (0037), /staff admin-redeem
bound to owner ID + main guild, assigns KAT Market Admin
role without Administrator, /staff admin-revoke owner-only.

## V53 Staff & Partner-Owner Cleanup (2026-12-21)
Removed /staff commands, /owner dashboard/delegate, Partner
Owner role. Commands now /kat /admin /set /guide. /admin
redeem/revoke/approve-application. DB data preserved.

## V54 .owner Partner Commands (2026-12-21)
Dot-prefix .owner setup/dashboard/configure/settings/
channels/roles/notifications/status/repair/reset for guild
owner or Manage Server in ACTIVE partner guilds. No partner
owner role. Confirmations for remove/reset.

## V55 Admin Redeem Owner-ID Fix (2026-12-21)
ID normalization (<@id>, quotes), distinct config vs
unauthorized errors with attempted ID, startup owner-ID
diagnostic (masked).

## V56 Backblaze B2 Storage (2026-12-23)
object_storage.py: B2 primary (B2_* env, boto3 S3 API),
legacy Neon fallback, exists/signed-url (never evidence),
size+MIME validation, unique keys, no-overwrite,
migration 0039 stored_files metadata, upload_file().
Live B2 connectivity NOT tested (no credentials used).

## V57 Ecosystem Stage 1 (2026-12-23)
Role panels /administration /realcash /katcontrol,
/applyforbot modal + review buttons, /activatebot,
activation codes bound to user+guild, migration 0040
news/vehicles/AI tables, intelligence review core.
Collectors, Cloudflare AI calls, visual search inference:
Stage 2, config-gated, not live.

## V58 Marketplace Redesign (2026-12-23)
One category select, Sell/Search, Wishlist/My Listings,
Home rows; catalogue via Cars page; search category
filter; Back+Home on subpages only.

## V59 Ownership Settings (2026-12-23)
KAT_MAIN_GUILD_ID + KAT_BOT_OWNER_ID env support;
main guild needs no application/activation; bot owner
full katcontrol + staff-permission bypass. IDs env-only.

## V60 Central Authorization (2026-12-23)
services/permissions.py hierarchy; /set, multi-server,
network checks use it; bot owner bypass; auth diagnostics
logged (IDs only, no secrets).

## V61 Activation + Interaction Fixes (2026-12-23)
Migration 0041 dedupes partner tables + unique guild
indexes; edit_original_response keyword content;
safe_error never raises.

## V62 Activation Without ON CONFLICT (2026-12-23)
partner_setup upserts via UPDATE/INSERT; migration 0042
retries unique indexes. Works on legacy tables.

## V63 Legacy partner_servers Insert (2026-12-23)
Schema-aware insert fills partner_guild_id when present.

## V64 Legacy Required Columns (2026-12-23)
Activation fills any NOT NULL no-default legacy columns
(display_name from guild name, IDs, typed defaults).

## V65 Leave All Servers (2026-12-23)
/admin leave-all-servers bot-owner only, confirm step,
data preserved.

## V66 /market setup+repair (2026-12-23)
Confirmation panel, forum/text channels, duplicate-safe,
IDs saved to partner config, main-server separation.

## V67 /market Group Fix (2026-12-23)
Merged setup/repair/open into existing /market group;
fixes CommandAlreadyRegistered crash.

## V68 Rules Assistant (2026-12-23)
Bundled Grand RP rules, guild-scoped chunks, grounded
answers with rule numbers/punishments, Ask Server Rules
button, Rules Management in administration.

## V73 Market Setup Routing (2026-12-23)
12 channels, per-guild mappings incl legacy listing keys,
private kat-logs, duplicate-safe repair.
