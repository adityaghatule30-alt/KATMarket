# Notification Guide (V19)
Central service kat_market/services/notifications.py: one event,
independent Discord DM / WhatsApp deliveries, durable outbox,
idempotency keys, leases, exponential backoff, dead-letter FAILED,
per-user hourly limit, preferences per guild/category.
Commands: /notifications preferences|set|history|admin,
/giveaway-enter, /giveaway-claim, /giveaway-create (admin).
Delivery is at-least-once with duplicate minimisation, never
claimed exactly-once. Blocked DMs fail permanently; history is
preserved in /notifications history. Security category cannot be
disabled. WhatsApp delivery requires opt-in + credentials and is
independent of Discord DM success/failure.
