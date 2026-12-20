# KAT Market — All Commands (checked 2026-12-20, V25)

**142 slash commands** across **46 top-level commands/groups**, loaded from **19/19 cogs** with no failures, no duplicate names, all names/descriptions valid for Discord. 111 guild-only, 89 take parameters. No prefix (!) commands, no autocomplete, no context-menu commands.

Checked by actually loading every cog into the bot (mocked database) and reading the live command tree — not by reading docs. Live Discord sync still needs bot-hosting restart + `/kat diagnose_commands`.

Known issue: `/market_setup` registers but its body is broken (undefined variables) — do not use until fixed. `/daily` and `/coins daily` both call the same atomic claim, so double-claiming is blocked.

## /achievements (1)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/achievements` | 🏅 Your achievements | — | Yes | Defer-first |

## /ask (1)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/ask` | Ask KAT AI (AI companion). | question | Yes | Defer-first |

## /catalogue (4)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/catalogue add` | Staff: add catalogue vehicle with reference image. | name, state_price, image, alias | Yes | Defer-first |
| `/catalogue replace-image` | Staff: replace catalogue reference image. | catalogue_id, image | Yes | Defer-first |
| `/catalogue search` | Search the vehicle catalogue. | query | Yes | Defer-first |
| `/catalogue view` | View a catalogue vehicle + image. | query | Yes | Defer-first |

## /catalogue-dashboard (1)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/catalogue-dashboard` | 🚗 Catalogue dashboard | — | Yes | Immediate |

## /coins (10)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/coins buy` | Buy a shop item with coins. | item_id | Yes | Defer-first |
| `/coins daily` | Claim daily coins. | — | Yes | Defer-first |
| `/coins inventory` | Your inventory. | — | Yes | Defer-first |
| `/coins redeem` | Redeem a KAT code. | code | Yes | Defer-first |
| `/coins shop` | Browse the rewards shop. | — | Yes | Defer-first |
| `/coins staff-code` | Staff: create a redeem code. | amount, max_uses | Yes | Defer-first |
| `/coins staff-freeze` | Staff: freeze/unfreeze a wallet. | user, frozen, reason | Yes | Defer-first |
| `/coins staff-grant` | Staff: grant/remove coins or create redeem code. | user, amount, reason | Yes | Defer-first |
| `/coins transfer` | Send coins to a member. | user, amount | Yes | Defer-first |
| `/coins wallet` | Your KAT Coins wallet. | — | Yes | Defer-first |

## /community (12)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/community advertise` | Submit an advertisement. | category, title, description, destination_url, placement, contact | Yes | Defer-first |
| `/community advertise-review` | Staff: review/publish an ad. | advertisement_id, approve, sponsored | Yes | Defer-first |
| `/community config` | Staff: configure Community Hub. | donation_upi_id, advertisement_channel, event_channel, supporter_role | Yes | Defer-first |
| `/community donate` | Donation info. | — | Yes | Defer-first |
| `/community donate-review` | Staff: review a donation. | donation_id, status, note | Yes | Defer-first |
| `/community donate-submit` | Submit donation proof. | amount, payment_reference, anonymous, proof | Yes | Defer-first |
| `/community help` | Help Center. | topic | Yes | Defer-first |
| `/community help-set` | Staff: create/update help article. | slug, title, body, category | Yes | Defer-first |
| `/community hub` | Open Community Hub. | — | Yes | Immediate |
| `/community my-requests` | Your tickets/donations/ads. | — | Yes | Defer-first |
| `/community ticket` | Create a support ticket. | category, title, description | Yes | Defer-first |
| `/community ticket-claim` | Staff: claim a ticket. | ticket_id | Yes | Defer-first |

## /daily (1)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/daily` | 🎁 Claim your daily reward | — | Yes | Defer-first |

## /event (7)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/event bid` | Bid in an auction event. | event_id, amount | Yes | Defer-first |
| `/event cancel` | Cancel your event. | event_id | Yes | Defer-first |
| `/event host` | Host an event (staff approval). | event_type, title, starts_at_iso, location, rewards, description | Yes | Defer-first |
| `/event list` | Upcoming approved events. | — | Yes | Defer-first |
| `/event register` | Register for an event. | event_id | Yes | Defer-first |
| `/event staff-decide` | Staff: approve/reject an event. | event_id, approve | Yes | Defer-first |
| `/event staff-winner` | Staff: complete event and pick winner. | event_id, winner, result_note | Yes | Defer-first |

## /giveaway-claim (1)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/giveaway-claim` | Claim your giveaway prize | id | Yes | Defer-first |

## /giveaway-create (1)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/giveaway-create` | Staff: create/end a giveaway | action, title, prize, prize_coins, id | Yes | Defer-first |

## /giveaway-enter (1)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/giveaway-enter` | Enter a giveaway | id | Yes | Defer-first |

## /guide (1)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/guide` | Getting started with KAT Market. | — | No | Immediate |

## /help (1)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/help` | KAT Market help and command list. | — | No | Defer-first |

## /home (1)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/home` | 🐱 KAT Market home dashboard | — | Yes | Defer-first |

## /inventory (1)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/inventory` | Your KAT inventory | — | Yes | Defer-first |

## /inventory-equip (1)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/inventory-equip` | Equip a cosmetic | id | Yes | Defer-first |

## /inventory-use (1)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/inventory-use` | Use a consumable token | id | Yes | Defer-first |

## /kat (6)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/kat diagnose_commands` | Diagnose slash command registration (admin) | — | Yes | Immediate |
| `/kat maintenance` | Toggle global maintenance (owner) | enabled | No | Defer-first |
| `/kat server-inspect` | Inspect a server (global owner) | guild_id | No | Defer-first |
| `/kat server-reactivate` | Reactivate a server (global owner) | guild_id | No | Defer-first |
| `/kat server-suspend` | Suspend a server (global owner) | guild_id, reason | No | Defer-first |
| `/kat servers` | List registered servers (global owner) | — | No | Defer-first |

## /kat-ai (1)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/kat-ai settings` | Staff: KAT AI mode/budget. | mode, daily_budget, monthly_budget, personality_note | Yes | Defer-first |

## /kat-partner (2)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/kat-partner setup` | Set up partner announcement feeds (admin). | channel, categories, enabled | Yes | Defer-first |
| `/kat-partner status` | Partner feed status. | — | Yes | Defer-first |

## /market (1)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/market` | Open KAT Market. | — | Yes | Immediate |

## /market_reconcile (1)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/market_reconcile` | Retry/repair Discord messages for a vehicle listing. | listing_id | Yes | Defer-first |

## /market_review_repost (1)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/market_review_repost` | Repost a vehicle listing staff review copy. | listing_id | Yes | Defer-first |

## /market_setup (1)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/market_setup` | Configure KAT Market review and listing channels. | review_channel, listings_channel | Yes | Defer-first |

## /market_staff_setup (1)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/market_staff_setup` | Configure which role can approve vehicle listings. | role | Yes | Defer-first |

## /menu (1)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/menu` | 🐱 KAT Market main menu | — | Yes | Immediate |

## /middleman (11)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/middleman accept` | Accept a middleman deal (I'm In). | deal_id | Yes | Defer-first |
| `/middleman apply` | Apply to become a middleman. | — | Yes | Opens modal |
| `/middleman available` | Set your middleman availability. | available | Yes | Defer-first |
| `/middleman cancel` | Cancel a deal. | deal_id, reason | Yes | Defer-first |
| `/middleman confirm` | Confirm your part of a deal. | deal_id, role | Yes | Defer-first |
| `/middleman dispute` | Dispute an active deal. | deal_id, reason | Yes | Defer-first |
| `/middleman offer` | Staff: offer/re-offer a deal. | deal_id | Yes | Defer-first |
| `/middleman request` | Request a middleman for a deal. | seller, amount, listing_id | Yes | Defer-first |
| `/middleman staff-application` | Staff: approve/reject a middleman application. | application_id, approve, reason | Yes | Defer-first |
| `/middleman staff-suspend` | Staff: emergency suspend/unsuspend a middleman. | user, suspended, reason | Yes | Defer-first |
| `/middleman staff-ticket-retry` | Staff: retry creating a deal ticket. | deal_id | Yes | Defer-first |

## /network (16)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/network admin` | Global network administration | action, guild_id | No | Defer-first |
| `/network block` | Block a source server | guild_id, category | No | Defer-first |
| `/network browse` | Browse latest network listings | — | No | Defer-first |
| `/network connections` | Network servers and activity | — | No | Defer-first |
| `/network disconnect` | Disconnect from KAT Network | — | No | Immediate |
| `/network hide` | Hide a syndicated post locally | publication_id | No | Defer-first |
| `/network inquiries` | Your network inquiries | — | No | Defer-first |
| `/network invite` | How to invite another server | — | No | Immediate |
| `/network join` | Request KAT Network membership | accept_terms | No | Defer-first |
| `/network leave` | Leave KAT Network | — | No | Defer-first |
| `/network listing` | View a network listing | public_id | No | Defer-first |
| `/network search` | Search network listings | query, category, min_price, max_price | No | Defer-first |
| `/network settings` | Configure publish/receive modes | publish_mode, receive_mode, publish_categories, receive_categories | No | Defer-first |
| `/network setup` | About joining KAT Network | — | No | Immediate |
| `/network share` | Share/unshare your listing | kind, listing_id, share | No | Defer-first |
| `/network status` | This server's network status | — | No | Defer-first |

## /notifications (4)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/notifications admin` | Staff: notification queue stats | — | Yes | Defer-first |
| `/notifications history` | Your notification history | page | Yes | Defer-first |
| `/notifications preferences` | View notification preferences | — | Yes | Defer-first |
| `/notifications set` | Enable/disable a category | category, enabled | Yes | Defer-first |

## /ops (2)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/ops health` | Staff: system health check. | — | Yes | Defer-first |
| `/ops stuck` | Staff: stuck pending listings. | — | Yes | Defer-first |

## /ping (1)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/ping` | Check KAT Market bot latency. | — | No | Immediate |

## /profile (1)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/profile` | Your premium KAT Market profile. | user | Yes | Defer-first |

## /profile-customise (1)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/profile-customise` | Customise your profile | about_me, theme, is_public, wallet_visible | Yes | Defer-first |

## /security (9)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/security appeal` | Appeal a confirmed case. | case_id, reason | Yes | Defer-first |
| `/security intel` | Submit KAT Intel (extra evidence/connections). | note, related_case_id, subject, ingame_name, ingame_id | Yes | Defer-first |
| `/security my-reports` | Your submitted reports. | — | Yes | Defer-first |
| `/security report` | Report a suspected scam privately. | category, description, accused, ingame_name, ingame_id, related_listing_id | Yes | Defer-first |
| `/security research` | Research a player by Discord or in-game identity. | query | Yes | Defer-first |
| `/security scammers` | Confirmed scammer list (staff-verified only). | — | Yes | Defer-first |
| `/security staff-appeal` | Staff: decide a pending appeal. | appeal_id, overturn, reason | Yes | Defer-first |
| `/security staff-decide` | Staff: move a case through investigation. | case_id, status, reason | Yes | Defer-first |
| `/security staff-intel` | Staff: review a KAT Intel submission. | intel_id, accept, note | Yes | Defer-first |

## /server (6)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/server channels` | Configure this server's channels | — | No | Immediate |
| `/server features` | Toggle this server's features | — | No | Defer-first |
| `/server reset` | Reset configuration (records are preserved) | — | No | Defer-first |
| `/server roles` | Configure this server's staff roles | — | No | Immediate |
| `/server settings` | View this server's settings | — | No | Defer-first |
| `/server status` | This server's connection status | — | No | Defer-first |

## /servers (1)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/servers` | View all KAT Market connected servers. | — | No | Defer-first |

## /set (7)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/set admin-review` | Configure central review channel | section | Yes | Defer-first |
| `/set admin-server` | Global owner: set central Admin Server | — | Yes | Defer-first |
| `/set channels` | Configure a channel for a section | section | Yes | Defer-first |
| `/set dashboard` | Configuration dashboard | — | Yes | Defer-first |
| `/set reset` | Clear a channel binding | section | Yes | Defer-first |
| `/set status` | Configuration status summary | — | Yes | Defer-first |
| `/set test` | Test configured channels | — | Yes | Defer-first |

## /setup (1)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/setup` | Set up KAT Market for this server | — | Yes | Defer-first |

## /shop (1)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/shop` | 🐱 KAT Coins Shop | category | Yes | Defer-first |

## /shop-admin (1)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/shop-admin` | Staff: manage shop products/analytics | action, product, price, purchase_id | Yes | Defer-first |

## /shop-buy (1)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/shop-buy` | Buy a KAT Coins shop product | product | Yes | Defer-first |

## /staff (6)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/staff analytics` | Staff: KAT analytics summary. | — | Yes | Defer-first |
| `/staff appoint` | Staff: appoint a staff member (hierarchy-safe). | user, role | Yes | Defer-first |
| `/staff audit` | Staff: search audit logs. | query | Yes | Defer-first |
| `/staff permission-override` | Staff: ALLOW/DENY/CLEAR member override. | user, permission, effect | Yes | Defer-first |
| `/staff permission-set` | Staff: grant/revoke a role permission. | role, permission, grant | Yes | Defer-first |
| `/staff verify-partner` | Staff: verify a partner server. | guild_id, verified | Yes | Defer-first |

## /staff-center (1)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/staff-center` | Staff control center (admin) | — | Yes | Defer-first |

## /support (5)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/support confirm` | Confirm whether the fix worked. | report_id, worked | Yes | Defer-first |
| `/support my-reports` | Your support reports. | — | Yes | Defer-first |
| `/support reply` | Reply on your support report. | report_id, message | Yes | Defer-first |
| `/support staff-update` | Staff: update a support report. | report_id, status, resolution | Yes | Defer-first |
| `/support submit` | Report an error/issue privately. | title, description | Yes | Defer-first |

## /whatsapp (2)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/whatsapp opt-in` | Opt in to WhatsApp notifications. | phone_number | Yes | Defer-first |
| `/whatsapp opt-out` | Opt out of WhatsApp updates. | — | Yes | Defer-first |

## /wishlist (4)

| Command | Description | Parameters | Guild-only | Ack |
|---|---|---|---|---|
| `/wishlist add` | Add a vehicle to your wishlist (15 days). | vehicle, max_price | Yes | Defer-first |
| `/wishlist list` | Show your wishlist. | — | Yes | Defer-first |
| `/wishlist remove` | Remove a wishlist entry. | entry_id | Yes | Defer-first |
| `/wishlist renew` | Renew a wishlist entry for 15 days. | entry_id | Yes | Defer-first |
