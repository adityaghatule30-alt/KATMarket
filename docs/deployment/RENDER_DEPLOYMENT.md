# Render Deployment Guide (Bot Worker + Optional Webhook)

Render can run the KAT Market bot as a **Background Worker** — an always-on
process with no public URL, which is exactly what a Discord bot is. The
optional WhatsApp webhook runs as a separate **Web Service**.

Repo facts: `render.yaml` (a Render Blueprint) defines both services:

- Bot: `type: worker`, build `pip install -r requirements.txt`,
  start `python bot.py`.
- Webhook (optional): `type: web`, start
  `python -m kat_market.services.whatsapp_webhook`,
  health check path `/healthz`.

Pricing: https://render.com/pricing. **An always-on worker may require a
paid plan** — check current pricing/limits before committing. Do not run the
bot as a free web service that sleeps: a sleeping process means the bot is
offline and none of the background `tasks.loop` jobs run.

> **One bot instance only.** Before starting the bot on Render, stop it on
> bot-hosting.net (or wherever it currently runs).

## Prerequisites

- Code pushed to GitHub (`adityaghatule30-alt/KATMarket`) —
  [GITHUB_DEPLOYMENT.md](GITHUB_DEPLOYMENT.md).
- Discord app + token — [DISCORD_SETUP.md](DISCORD_SETUP.md).
- Neon `DATABASE_URL` + storage credentials —
  [DATABASE_DEPLOYMENT.md](DATABASE_DEPLOYMENT.md).
- A Render account connected to GitHub.

## Deploy with the Blueprint (recommended)

1. Render dashboard → **New → Blueprint**.
2. Connect the `adityaghatule30-alt/KATMarket` repository.
3. Render reads `render.yaml` and proposes the services. Review them:
   - Bot worker (always create this).
   - Webhook web service (only if you use WhatsApp; otherwise remove/skip it
     — see [WHATSAPP_DEPLOYMENT.md](WHATSAPP_DEPLOYMENT.md)).
4. When prompted for environment variables, fill in the values below.
   Render prompts for variables declared in `render.yaml`; anything missing
   can be added afterwards under each service's **Environment** tab.
5. Click **Apply** / create the services — but if the bot is still running on
   the old host, pause/suspend the new worker immediately after creation
   until you are ready to switch (step "Switch over" below).

## Environment variables (bot worker)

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
Set secrets only in Render's Environment UI — never in `render.yaml` or git.

Webhook service (if created): `DATABASE_URL`, the `WHATSAPP_*` variables,
and `WHATSAPP_WEBHOOK_PORT` if Render requires a specific port binding —
follow Render's current docs for web services and the webhook guide.

## Migrations on Render

With `KAT_AUTO_MIGRATE=0`, you run migrations yourself:

1. Create a Neon backup branch first
   ([DATABASE_DEPLOYMENT.md](DATABASE_DEPLOYMENT.md)).
2. Open the bot worker's **Shell** in the Render dashboard (or use a one-off
   job, per Render's current docs) and run:

   ```bash
   python -m kat_market.database.migrate
   ```

3. Confirm it completes without errors. It is idempotent — safe to re-run.

Do this before first start, and before every release that adds migrations.

## Switch over from the old host

1. Backup branch created; migrations applied.
2. Stop the bot on bot-hosting.net. Confirm it shows offline in Discord.
3. Start/resume the Render worker.
4. Watch **Logs** for clean startup (connected, commands synced, no
   tracebacks).
5. In Discord, run `/help` — it must respond exactly once.

## Updates

If auto-deploy is on, pushing to the connected branch redeploys the worker.
For releases with migrations: backup branch → deploy → run migrations via
Shell → confirm logs. Or temporarily disable auto-deploy and deploy manually
from the dashboard after migrating. See [UPDATE_GUIDE.md](UPDATE_GUIDE.md).

Note: during a redeploy there may be a brief overlap or gap. A short gap is
fine; a long overlap (old + new instance both connected) causes duplicate
replies. If duplicates appear, check for a second running instance.

## Verification

- [ ] Worker status is running; logs show a clean startup.
- [ ] Bot online in Discord; `/help` responds once.
- [ ] Test listing with images reaches staff review (DB + storage OK).
- [ ] Background jobs alive: e.g. notifications/network activity appears in
      logs over the following minutes.
- [ ] If webhook deployed: `GET /healthz` on its URL returns healthy.

## Common failures

- **Worker crashes immediately:** read the logs. Usual causes: missing
  `DISCORD_TOKEN`/`DATABASE_URL`, wrong Python version (target 3.13), or
  `KAT_AI_MENTION_MODE=1` without the portal intent.
- **Bot online but commands missing:** global slash-command propagation can
  take up to ~1 hour after first sync; also confirm the invite included
  `applications.commands`.
- **Duplicate replies:** the old host is still running the bot. Stop it.
- **Service suspended / bot offline after some days:** check your Render
  plan/billing at https://render.com/pricing — always-on workers may need a
  paid plan.
- **Migration errors:** restore from the Neon backup branch if needed
  ([BACKUP_RECOVERY.md](BACKUP_RECOVERY.md)); do not loop-restart the worker.
