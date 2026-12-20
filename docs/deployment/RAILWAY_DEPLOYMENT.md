# Railway Deployment Guide (Bot Service + Optional Webhook)

Railway runs the KAT Market bot as a long-running **service** deployed from
GitHub. The optional WhatsApp webhook is a **second service** in the same
Railway project.

Repo facts: `railway.toml` at the repo root configures one service — the bot
(build `pip install -r requirements.txt`, start `python bot.py`). The webhook
service is added and configured in the Railway dashboard.

Pricing: https://railway.com/pricing. Railway billing is usage-based and
plans/credits change — **check current pricing before committing**, and keep
an eye on usage so the service is not stopped unexpectedly.

> **One bot instance only.** Before starting the bot on Railway, stop it on
> bot-hosting.net (or wherever it currently runs).

## Prerequisites

- Code pushed to GitHub (`adityaghatule30-alt/KATMarket`) —
  [GITHUB_DEPLOYMENT.md](GITHUB_DEPLOYMENT.md).
- Discord app + token — [DISCORD_SETUP.md](DISCORD_SETUP.md).
- Neon `DATABASE_URL` + storage credentials —
  [DATABASE_DEPLOYMENT.md](DATABASE_DEPLOYMENT.md).
- A Railway account connected to GitHub.

## Create the project and bot service

1. Railway dashboard → **New Project → Deploy from GitHub repo** →
   `adityaghatule30-alt/KATMarket`.
2. Railway creates a service from the repo and reads `railway.toml`.
   Confirm the service settings:
   - Build command: `pip install -r requirements.txt`
   - Start command: `python bot.py`
   - Python 3.13 runtime (per Railway's current Python support/docs).
3. The bot service needs **no public domain** — it only makes outbound
   connections to Discord and Neon. Do not generate a domain for it.
4. If the bot is still running on the old host, pause/stop this service (or
   remove the deployment) until switch-over, so two instances never run
   together.

## Environment variables (bot service)

Open the service → **Variables** and add:

| Variable | Value |
| --- | --- |
| `DISCORD_TOKEN` | Bot token from the Discord Developer Portal |
| `DATABASE_URL` | Neon connection string |
| `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` / `AWS_ENDPOINT_URL_S3` / `AWS_REGION` | Neon Object Storage credentials |
| `KAT_AUTO_MIGRATE` | `0` (run migrations explicitly — see below) |
| `KAT_OWNER_DISCORD_ID` | Your Discord user ID (optional, enables `/kat`) |
| `GUILD_ID` | Optional legacy home guild ID; usually leave unset |
| `KAT_AI_API_KEY` / `KAT_AI_BASE_URL` / `KAT_AI_MODEL` | Optional KAT AI settings |
| `KAT_AI_MENTION_MODE` | `1` only if the Message Content Intent is enabled in the portal |

Full reference: [README.md](README.md#environment-variable-reference).
Secrets live only in Railway Variables — never in `railway.toml` or git.
Note: changing variables usually triggers a redeploy/restart; that is fine,
but do it while the old host is already stopped to avoid overlap duplicates.

## Migrations on Railway

With `KAT_AUTO_MIGRATE=0`, run migrations explicitly:

1. Create a Neon backup branch first
   ([DATABASE_DEPLOYMENT.md](DATABASE_DEPLOYMENT.md)).
2. Using the Railway CLI (install per Railway's docs, then `railway login`
   and `railway link` to the project), run the migration inside the service
   environment:

   ```bash
   railway run python -m kat_market.database.migrate
   ```

   Alternatively use a one-off command/shell feature if Railway offers one
   in the dashboard — follow Railway's current docs.
3. Confirm success. The runner is idempotent; re-running is safe.

Do this before first start, and before every release that adds migrations.

## Optional: WhatsApp webhook as a second service

Only if you use WhatsApp ([WHATSAPP_DEPLOYMENT.md](WHATSAPP_DEPLOYMENT.md)):

1. In the same project: **New → GitHub Repo** (same repo) to create a second
   service, e.g. named `whatsapp-webhook`.
2. Set its start command to:

   ```bash
   python -m kat_market.services.whatsapp_webhook
   ```

3. Set its variables: `DATABASE_URL` and the `WHATSAPP_*` set. Set
   `WHATSAPP_WEBHOOK_PORT` to the port Railway expects the service to bind
   (follow Railway's current docs on ports/domains).
4. Generate a public domain for this service (Settings → Networking) — Meta
   needs a public HTTPS URL for `POST /webhook/whatsapp`.
5. Verify `GET /healthz` on that domain returns healthy.

## Switch over from the old host

1. Backup branch created; migrations applied.
2. Stop the bot on bot-hosting.net. Confirm offline in Discord.
3. Deploy/start the Railway bot service.
4. Watch the service **Logs** for clean startup.
5. In Discord, `/help` responds exactly once.

## Updates

Pushing to the connected branch auto-deploys if enabled. For releases with
migrations: backup branch → push/deploy → run migrations → check logs; or
disable auto-deploy and deploy manually after migrating. See
[UPDATE_GUIDE.md](UPDATE_GUIDE.md).

## Verification

- [ ] Bot service running; logs clean.
- [ ] Bot online; `/help` responds once.
- [ ] Test listing with images reaches staff review.
- [ ] Usage/billing page reviewed so the service won't stop unexpectedly.
- [ ] If webhook added: `/healthz` healthy over HTTPS.

## Common failures

- **Crash loop on start:** read logs — missing env vars, wrong start command,
  or `KAT_AI_MENTION_MODE=1` without the portal intent are the usual causes.
- **Duplicate replies:** old host still running, or two Railway deployments
  of the bot service active. Keep exactly one.
- **Bot offline after a while:** check Railway usage/billing and service
  status at https://railway.com/pricing — exhausted credits stop services.
- **Webhook unreachable from Meta:** no public domain generated, wrong port,
  or `WHATSAPP_ACCESS_TOKEN` unset (the webhook exits/inactive without it).
- **Migration errors:** restore from the Neon backup branch if needed
  ([BACKUP_RECOVERY.md](BACKUP_RECOVERY.md)).
