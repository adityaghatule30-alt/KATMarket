# KAT Market — Master Development Specification

Condensed-complete record of the owner's master spec, provided 2026-12-15.
Every requirement, field list, rule and pending decision from the original
is preserved here. This file is the source of truth for all milestones.

## 1. Project overview

Production-ready, modular Discord marketplace + community platform:
**KAT Market**. Game: Grand Mobile RP, target **Server 2**.
Python, discord.py 2.x, PostgreSQL, SQLAlchemy 2.x, Alembic.
Modular, scalable, asynchronous, Docker-compatible, env-configurable.

Must support: in-game marketplace, vehicle/property listings, real-money
marketplace, middleman services, scammer database + security investigations,
player intelligence + rewards, events/competitions, KAT Coins economy,
wishlist + vehicle catalogue, error reporting/support, partner servers,
staff management, analytics + audit logs, future AI marketplace research.

**Build real, functional features. No fake buttons or placeholder UI.**

## 2. Development rules

Inspect repo first; never overwrite working code without understanding it;
preserve useful functionality; remove duplicates/unneeded deps; clear roadmap;
one module at a time; test every module before the next; maintain docs +
migrations; never hardcode secrets/tokens/payment credentials.
Never claim complete unless implemented and tested.
Never invent payment verification, DB records, or completed transactions.

## 3. Architecture

Modular package `kat_market/` (bot, config, database models/repositories/
session/migrations, cogs per domain, services, ui views/modals/embeds/
components, integrations whatsapp/storage/payments, tests unit/integration/
security, scripts, docs, .env.example, Dockerfile, docker-compose.yml,
alembic.ini, pyproject.toml, README). Adapt to existing repo where sensible.

Async DB, connection pooling, transactions, indexes, FKs/constraints,
idempotency for financial ops, structured logging, centralized error
handling, rate limiting, permission checks, persistent views.
PostgreSQL in production; SQLite allowed for local dev/tests.

## 4. Discord UX

Premium, clean, minimal: dark embeds, consistent typography, clear buttons,
select menus, modals, ephemeral responses, private staff workflows.
Avoid emoji clutter, cluttered embeds, repetition, huge descriptions,
fake HTML. Listing channels read-only for members; only bot + staff publish.
Members interact via commands/buttons/selects/private responses.
Ephemeral wherever possible. Image uploads via supported Discord attachment
workflows — modals do not directly support arbitrary file uploads.

## 5. Phase 1 — Normal marketplace (`/market` panel)

Categories: Cars, Skins, Houses and Apartments, Businesses, Other Items.

**Cars form:** car name, car image, car licence image, state price,
selling price, number of previous owners.
**Do NOT add:** colour, tuning/modifications, vehicle ID, seller in-game name/ID.

**Skins form:** skin name or ID, price, one or more images.

**Houses/Apartments:** first select House or Apartment, then property
number, image, asking price.

**Businesses:** type dropdown — 24/7 Store, Clothing Store, Restaurant,
Gun Store, Gas Station, Parking Lot, Transport Company, Parcel Locker /
Postamat, Pickaxe Store, Notary Agency. Collect location, daily revenue,
asking price, business image, ten days of profit screenshots.
Categories configurable (game updates may change them).

**Other Items** (balloon, tag, skateboard, jetpack, something else):
item type/name, image, price.

**Workflow:** command → form → validation → saved in DB → published in
public marketplace channel → complete evidence in private admin channel →
staff approve/reject/edit/remove per permissions.

Every listing: permanent unique ID. Preserve original details, images,
evidence, history, asking-price changes, sold/expired status, final verified
transaction details. **Never confuse asking price with verified sold price.**
On sale preserve: final sold price, sale date, buyer Discord ID, seller
Discord ID, original state price where applicable, listing ID, transaction
evidence, deal status. DB must support future market analytics.

## 6. Phase 2 — Real-money marketplace

Separate private cash marketplace. Only verified sellers publish.
Verification: apply → staff review → staff manually grants/rejects role.
**Never auto-verify.**

Pricing: configurable rate range **₹1–₹10 per million** (e.g. 100M × ₹5/M =
₹500). Quality via configurable selection; do not hardcode quality
multipliers until admins approve.

**KAT Guarantee Fund:** configurable. Initial concept: seller deposits 100M
collateral, intended coverage up to 100M, claims staff-reviewed, fund
availability checked before payout, deposits tracked as liabilities/
collateral not free revenue. Never promise compensation unless reserves
genuinely available and claim requirements met.

Deal protection: optional middleman, deal records, evidence, disputes,
staff supervision, transaction history. Real-money ops subject to legal,
payment-provider and game-rule review.

## 7. Phase 3 — Middleman system

Dedicated middleman panel. **Application:** three character screenshots,
phone number, in-game deposit amount, deposit proof. Staff manually verifies.

Deposit = max value of one active deal (10M→10M … 500M→500M). Smaller deals
allowed. **One active deal per middleman.**

**Assignment:** buyer+seller request → find eligible available middlemen
whose capacity covers the deal → offer notification with "I'm In" button →
first eligible to accept is assigned via atomic transaction/lock → if nobody
accepts in the response window, offer to next eligible → private ticket
created **only after assignment**. Ticket contains buyer, seller, assigned
middleman, authorized supervising staff. No ticket before acceptance.

**Completion:** confirmations required from buyer, seller, middleman, staff;
all recorded.

**Panel:** Available Deals, Active Deal, My Deposit, Deal Capacity, Deal
History, My Earnings, Contact Staff. DM notifications, persistent deal
state, timeouts, reassignment, emergency suspension, disputes, audit history.

**Fees/deposit accounting — configurable, unresolved until approved:**
custom middleman fee; previously discussed 20% earnings contribution to
KAT; deposit model where KAT retains 10% and 90% is refundable collateral.
Do not combine/activate without final approval.

## 8. Phase 4 — Events (`EVENT` panel)

Categories: Giveaways, Car Meets, Auctions, Competitions, House Tours.
Each event has its own Participate button. Plus **Host an Event**.

Host application: event type, date, time, location, rewards/prizes,
event-specific info → private staff channel; staff approve/reject.
Hosts provide prizes by default; KAT does not auto-fund prizes.

Event fields — Giveaway: prize, winner count, entry requirements,
registration closing time, winner selection. Auction: item/car name,
images, starting bid, minimum increment, duration, host, anti-snipe config.
Car Meet: location, vehicle theme, participant limit, voting method,
prizes. House Tour: property type, location, participant count, judging
criteria, rewards. Competition: type, rules, participant limit, prize pool,
winner selection.

Confirmed: unlimited registration by default, one registration per Discord
account, reminders 24h / 1h / 10min before, cancellation + rescheduling
notifications. Attendance, event history, winner verification.

## 9. Phase 5 — KAT Rewards and Coins

Currency: **KAT Coins**. Earn via events, marketplace, daily activity.
Redeem for in-game prizes, digital/community rewards. Transferable.
Acquisition: earn, purchase, admin rewards.

Wallet: available balance, transaction history, incoming/outgoing transfers,
earned/purchased/admin-granted/redeemed totals. Separate source records even
with one displayed balance. Rewards shop: in-game prizes, badges, profile
perks, featured listings, other approved rewards.

Admin: grant, deduct, freeze wallet, review transactions, approved refunds,
configure rewards, review suspicious activity. Every economy op recorded.

**Pending — do not assume:** cash withdrawal policy (undecided; do not
implement cash conversion by default), daily transfer limits, transfer
cooldown, purchase package pricing, daily reward amount, event reward
amounts, marketplace reward rules, rewards shop prices.

## 10. Phase 6 — Security Center (`/security`)

Sections: Scammer List, Scam Reports, Player Research, KAT Intel,
Errors & Fixes.

**Scammer List:** search by Discord ID, username, in-game name, in-game ID.
Record: identity, scam category, description, evidence, report date, staff
decision, case status, appeal history. Statuses: Under Investigation,
Confirmed, Rejected, Cleared. A report alone never auto-confirms.
Appeals + corrections provided.

**Scam Reports:** player Discord ID, in-game name/ID, category, description,
evidence, approx incident date, related listing/transaction ID. Staff review
privately.

**Player Research:** confirmed scam records, clearly labeled pending
reports, verified marketplace activity, completed deals, case outcomes,
appeals/corrections. Protect reporter identity + private staff info.

**KAT Intel:** members submit info on suspicious players — changed in-game
names, new accounts, possible alt Discord accounts, new evidence, case
connections. Staff verifies. Rewards may be KAT Coins / in-game money /
items; staff decides if and how much. Prevent duplicate/fabricated/
malicious reports. Never assume two accounts are one person from similar
names alone.

## 11. Phase 7 — Errors & Fixes

Everyone can submit; unique Report ID; forwarded to private staff channel;
member gets updates via bot DMs; member can reply to DMs with info +
screenshots; stays open until member confirms fix worked.
Workflow: submit → ID → staff receives → investigate → status updates →
DM member → member replies → staff solution → member confirms → close.
Statuses: Submitted, Under Review, Fix in Progress, Awaiting Member
Confirmation, Reopened, Resolved, Rejected. Duplicate detection, escalation,
follow-up reminders.

## 12. Phase 8 — Wishlist and Vehicle Catalogue

Two distinct systems.

**A. Central Vehicle Catalogue** (e.g. BMW 987): first listing of a new car
saves car name, shared state price, reference image → one catalogue record.
Later sellers of same car: check catalogue, reuse record, no duplicate, no
repeated shared info required — but always a fully independent listing with
its own seller, selling price, car image, licence image, owner count,
evidence, history. Catalogue = shared reference; listings = seller-specific.
Conflicting reference details go to review, never silent overwrite.
Normalized names + aliases handled carefully.

**B. Personal Wishlist:** add car name, licence/reference image where
applicable. Duration **15 days**. Auto-match new listings, notify on match,
expiry reminders with renew/remove, multiple entries. Future: price alerts,
demand analytics, skin/property wishlists.

## 13. Phase 9 — KAT Partner Network

Bot addable to other servers. `/kat-partner setup`; partner admin picks a
channel (e.g. `#kat-alerts`). Partners receive selected free feeds: car
info, skin info, scammer list, verified scam alerts, normal marketplace
announcements. No automatic full access. Restricted: real-money marketplace,
KAT events participation/hosting (require joining KAT Market). Partners
choose categories or use default feeds. Controls: setup, channel selection,
category selection, enable/disable, server verification, suspension,
duplicate-notification prevention, rate limiting. Never expose private
reports, reporter identities, internal staff info.

## 14. Phase 10 — Staff Control Center (`/staff`, private)

Modules: Marketplace Management, Security Investigations, Cash Deal
Management, Middleman Management, Event Management, KAT Economy, Support
Reports, Partner Management, Analytics, Audit Logs, Configuration.
Roles: Owner, Administrator, Marketplace Staff, Security Staff, Cash Deal
Staff, Event Staff, Economy Staff, Support Staff. Permission-based access
via configured role IDs + centralized checks, never role names alone.
High-risk actions need proper permissions and are logged.

## 15. Phase 11 — WhatsApp integration

Optional official WhatsApp Business Platform Cloud API only. Secure
webhooks, env-stored credentials, user opt-in, approved templates where
required. Notifications: middleman deal opportunities/assignments/updates,
event reminders, security notices, support updates. Discord remains main
platform; WhatsApp never source of truth for deals/financial records.
Never unofficial WhatsApp Web automation.

## 16. Audit logs and analytics

Centralized audit log from the beginning. Record: staff actions, listing
approvals/edits/removals, coin grants/deductions, wallet freezes, deal
assignments/confirmations, refunds, dispute outcomes, scammer case
decisions, event approvals, partner config changes. Each record: actor ID,
action, target record, timestamp, previous value, new value, reason,
related transaction/case ID.

Analytics: total/active listings, completed sales, verified sold prices,
popular vehicles, average prices, event participation, coin circulation,
partner activity, scam reports, middleman activity, support resolution.
Never compute completed-sale metrics from asking prices.

## 17. Security and reliability

Secure secrets, permission validation on every sensitive op, DB
transactions, atomic deal assignment, idempotent payments, webhook
signature verification, rate limiting, input validation, safe file handling,
attachment size limits, error handling, backups, recovery, monitoring,
structured logs, data retention, privacy. Never request Discord passwords,
OTPs, banking passwords, payment PINs, unnecessary personal info. Never
store sensitive payment credentials. Never expose private DB records via
commands.

## 18. Testing

Comprehensive tests: every slash command, button, select, modal, permission
checks, DB ops, duplicate listings, catalogue reuse, wishlist matching,
coin transfers, duplicate-reward prevention, middleman assignment races,
deal timeouts, disputes, staff approvals, partner feeds, support lifecycle,
audit logs. Simulate concurrent members. Test Discord API failures + DB
interruptions. Financial ops must not duplicate on retry/webhook replay.
No module complete until tests pass.

## 19. Implementation strategy (milestones)

1. Repository inspection, architecture, configuration, database,
   migrations, Discord connection, logging, permissions, health checks.
2. Marketplace foundation, categories, listing submission, admin review,
   public publication, listing history.
3. Vehicle catalogue, wishlist, duplicate detection.
4. Security Center, scammer list, reports, player research, KAT Intel,
   errors & fixes.
5. Middleman applications, deposits, deal assignment, private tickets,
   disputes.
6. Events, KAT Coins, wallet, rewards shop.
7. Partner network, Staff Control Center, analytics, audit logs.
8. WhatsApp, advanced monitoring, performance, production deployment.

Order adjustable for dependencies; preserve all agreed requirements.

## 20. Agent workflow

Inspect every file → architecture report (existing modules, working/broken/
missing features, dependencies, DB design, security risks) → development
checklist → implement Milestone 1 → run tests, verify bot starts → show
files created/modified, tests + results → wait for review before major
architectural changes. Per milestone: explain, change code, test, fix,
update docs, report complete vs remaining. No snippet dumps when repo access
exists. Name external credentials/user actions honestly.

## Final objective

Reliable, scalable, secure Grand Mobile RP Server 2 marketplace + community
ecosystem. Modular, maintainable, database-driven, expansion-ready.
Correctness, security, real functionality, clean Discord UX over complexity.


---

## Implementation notes (not requirement changes)

- 2026-12-15: discord.py 2.7.1 verified to support modal file uploads
  (`ui.FileUpload` in `ui.Label`). §4's caution stands as a validation
  rule: attachments are always validated server-side, and missing or
  invalid files reject the submission.
- 2026-12-15: Cash marketplace, middleman fees/deposits, guarantee
  payouts, 20% contribution, 10/90 deposit model and cash conversion
  remain **inactive and gated** pending owner approval and legal /
  payment-provider / game-rule review.


---

## 21. KAT AI — AI companion subsystem (added 2026-12-15)

KAT AI is the female AI personality and official conversational
companion of KAT Market. She is a separate subsystem, independent from
marketplace listing submission and all financial operations: she can
talk about the market, she never moves money, approves listings, or
acts on deals.

### Identity and personality

- Female AI identity, **transparently identified as AI** — never claims
  to be human, never hides that she is KAT Market's AI companion.
- Friendly, witty, intelligent, playful, respectful.
- Natural English and Hinglish; mirrors the member's language.
- Consistent personality, configurable by admins (tone, verbosity,
  response mode) within owner-approved bounds.

### Where she participates

- **Explicitly enabled channels only.** Passive message analysis is
  **off by default everywhere**; admins enable channels one by one.
- Mention-based and reply-based conversations in enabled channels.
- `/ask` command anywhere commands are permitted.
- Smart participation in enabled channels: joins when addressed or
  when a conversation clearly invites her, with cooldowns so she never
  dominates a channel.
- Follow-up understanding within a conversation's short-term context.

### Knowledge and tools

- Marketplace and event information only through **approved
  service-layer tools** (read-only): e.g. active listings lookup,
  price ranges from verified sale records, upcoming events, how-to
  guides, scammer-check status that is already public.
- **Never invents** listings, prices, or transaction information. If a
  tool returns nothing, she says so.
- **No access** to private staff records, confidential reports,
  reporter identities, middleman applications, audit logs, or wallet
  internals. Tool layer enforces this; the model never sees raw DB.

### Privacy and context

- Short-term context per channel/conversation with **expiration**
  (configurable, default minutes-to-hours, never permanent memory of
  members without explicit product decision).
- Privacy boundaries: does not repeat private DMs in public, does not
  profile members, does not store personal information beyond the
  expiring context window.
- Members can ask her to forget the current conversation context.

### Controls and limits

- Configurable channel permissions (enable/disable, response mode:
  mention-only / smart participation / off).
- Admin controls for personality, response mode and usage.
- Rate limits and per-user/channel cooldowns.
- **API budget controls:** daily/monthly token or cost caps with
  graceful degradation (polite "resting" message) when exhausted.
- Abuse handling: refuses harassment/scam assistance, redirects
  support issues to tickets/reports.

### Architecture

Modular package `kat_market/ai/`:
- `provider.py` — configurable AI provider interface (provider/model
  chosen by env config; no provider hardcoded into feature code).
- `personality.py` — identity/persona configuration.
- `context.py` — expiring short-term conversation context.
- `tools.py` — approved read-only service-layer tools with permission
  checks; the only path from KAT AI to marketplace data.
- `policy.py` — channel enablement, rate limits, budget enforcement.
- Cog `kat_market/cogs/kat_ai.py` — `/ask`, mention/reply handling.

Discord requirements: reading message content requires the privileged
**Message Content Intent**, which must be enabled in the Discord
developer portal and is requested by the bot client. Even with the
intent, KAT AI only processes messages in explicitly enabled channels
or direct mentions/replies/`/ask`.
