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
