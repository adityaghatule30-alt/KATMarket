# KAT Market — Deployment, Backup & Security

## Windows installation (CMD)

```bat
cd /d D:\KATMarket
.venv\Scripts\activate.bat
python -m pip install -r requirements.txt
python -m pip install pytest
```

Extract each update ZIP over `D:\KATMarket`. **Never** overwrite
`.env`, `.env.neon` or `.venv` — update packages never contain them.

## Disposable database testing (always first)

1. Create a temporary Neon branch.
2. `copy .env.neon .env.neon.backup`
3. Point `DATABASE_URL` in `.env.neon` at the temporary branch.
4. Run migrations and tests:

```bat
python -m kat_market.database.migrate
set "KAT_TEST_DATABASE_URL=<temporary branch connection string>"
python -m pytest tests -q
```

5. Only after branch tests pass: restore production `.env.neon`,
   run `python -m kat_market.database.migrate`, then `python bot.py`.
6. In Discord run `/market_setup`, `/market_staff_setup`, and test
   one listing per category before announcing.
7. Delete the temporary Neon branch afterwards.

## Startup

```bat
cd /d D:\KATMarket
.venv\Scripts\activate.bat
python bot.py
```

## Backup & recovery

- Neon: enable point-in-time restore / branch before every
  migration. A pre-migration branch is the rollback plan.
- Migrations are additive and idempotent; never drop production
  tables/columns without an explicit owner-approved plan.
- Object storage: evidence buckets are private. Orphan detection
  (`services/ops.py: orphan_report`) is report-only; deletion is a
  deliberate staff action.
- Discord failures recover through the durable action queue and
  `/market_reconcile <listing_id>`.
- If a migration fails mid-run: stop, restore from the
  pre-migration Neon branch, fix, retest on a disposable branch.

## Security

- Bot token, Neon credentials and API keys live only in `.env` /
  `.env.neon`, never in chat, code or ZIP packages.
- Staff permissions use configured Discord role IDs, fail closed.
- Licence screenshots, profit evidence, scam evidence, phone
  numbers and reporter identities are private and never published.
- A scam report never establishes guilt; only staff-confirmed
  cases are public.
- Money models (real-money trading, fees, Guarantee Fund, 20%,
  10/90, coin purchases/withdrawal) stay gated off in
  `kat_feature_flags` until owner approval plus legal,
  payment-provider and game-rule review. Collateral is a
  liability, never revenue. The bot never holds/transfers real
  money.
- WhatsApp uses only the official Business Platform Cloud API
  with opt-in and approved templates; inactive until credentials
  are configured. Webhook signatures are verified
  (X-Hub-Signature-256).
- KAT AI is transparently AI, read-only tools only, passive
  channel analysis off by default.
- Logs redact secrets and connection strings
  (`services/ops.py: install_redacted_logging`).
- Health: `/ops health`, stuck listings: `/ops stuck`,
  analytics: `/staff analytics`, audit: `/staff audit`.
