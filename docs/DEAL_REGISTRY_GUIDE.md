# Deal Registry Guide (V26)
Permanent IDs from DB primary keys: KAT-VEH/SKIN/PROP/BIZ/ITEM/
DEAL/TXN/TICKET/CASE/EVENT/AD/DON-000001. Neon is authoritative;
Discord announcements via central_outbox (failure never deletes
records). Verified deals: one deal_registry row per verified
sale record, asking vs final price separate, public summary
hides identities, participants/staff see details.
Search anywhere with /find record_id:KAT-DEAL-000184.
HQ dashboard: /hq (admin).
