# Channel Configuration Guide (V20)
## Central Admin Server (global owner)
1. In the admin server: `/set admin-server`
2. `/set admin-review section:MAIN` pick private staff channel.
   Optional per-category: CARS/SKINS/PROPERTIES/BUSINESSES/OTHER/
   SECURITY/ESCALATION. MAIN is the fallback for all.
## Each partner server (local admin)
1. `/set channels section:CARS` pick publication channel.
   Repeat SKINS/HOUSES/BUSINESSES/OTHER + community sections.
2. `/set status` check CONFIGURED/MISSING.
3. `/set test` verify bot permissions (never auto-modified).
Listings submitted locally are reviewed centrally; approved
listings publish in the origin server's configured channel.
Private evidence only ever goes to central review.
