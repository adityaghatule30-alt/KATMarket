# KAT Network Guide (V15)
One listing, multiple servers. Joining is explicit: admin runs
`/network join` (accept terms) -> global admin approves with
`/network admin approve <guild_id>` -> admin configures
`/network settings` (publish AUTO/MANUAL/OFF, receive
AUTO/REVIEW/OFF, category lists). Seller opts in per listing with
`/network share kind:CAR listing_id:<id> share:True`.
Approved + consented listings syndicate automatically via a durable
job queue (retry/backoff, restart recovery, idempotent). Mirrors are
read-only; edits/sold/removed/expired sync automatically. Buyers use
I'm Interested on the mirror post or `/network search`.
Private evidence/licence/phone/payment data never leaves origin.
