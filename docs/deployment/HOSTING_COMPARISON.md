# Hosting Comparison — Where Should the Bot Run?

KAT Market has three kinds of parts, and they belong on different hosts:

- **Website** (`website/`, static) → Netlify. Always. See
  [NETLIFY_DEPLOYMENT.md](NETLIFY_DEPLOYMENT.md).
- **Bot** (`python bot.py`, always-on) → exactly ONE of the hosts below.
- **WhatsApp webhook** (optional, needs public HTTPS) → a second service on
  the same platform as the bot, or behind a reverse proxy on a VPS.
- **Database + storage** → Neon (PostgreSQL + Object Storage), regardless of
  bot host. See [DATABASE_DEPLOYMENT.md](DATABASE_DEPLOYMENT.md).

> **One bot instance only.** Whichever host you pick, make sure the bot is
> stopped everywhere else. Two running copies = duplicate command replies,
> gateway conflicts, and duplicate background jobs.

## The options

### 1. bot-hosting.net (current live host)

This is where KAT Market runs today.

- **Pros:** already set up and working; deploys from the GitHub repo
  `adityaghatule30-alt/KATMarket`; no server administration.
- **Cons:** free tier requires a **renewal click every 4 days** — miss it and
  the bot goes offline until you renew. Limited control over the environment.
- **Migrations:** leave `KAT_AUTO_MIGRATE` unset (default on) so pending
  migrations apply on startup, as today. Still take a Neon backup branch
  before pushing a release that adds migrations.
- **Best for:** staying live right now with zero migration effort.

### 2. Render

Guide: [RENDER_DEPLOYMENT.md](RENDER_DEPLOYMENT.md). The repo's `render.yaml`
defines the bot as a **Background Worker** (`type: worker`) and the optional
WhatsApp webhook as a **Web Service** (`type: web`, health check `/healthz`).

- **Pros:** GitHub-connected deploys, Blueprint (`render.yaml`) setup,
  managed environment variables, logs in the dashboard, no server to patch.
- **Cons:** an always-on worker may require a paid plan — check
  https://render.com/pricing for current plans and limits before deciding.
  Do not use a free web service that sleeps for the bot; a sleeping process
  means the bot is offline and background jobs do not run.
- **Migrations:** set `KAT_AUTO_MIGRATE=0` and run
  `python -m kat_market.database.migrate` explicitly (Render Shell or a
  one-off job) after a Neon backup branch.
- **Best for:** hands-off hosting with a proper worker service.

### 3. Railway

Guide: [RAILWAY_DEPLOYMENT.md](RAILWAY_DEPLOYMENT.md). `railway.toml` in the
repo configures one service (the bot); the optional webhook is a second
service you add in the dashboard.

- **Pros:** GitHub-connected deploys, simple dashboard, per-service variables,
  easy second service for the webhook.
- **Cons:** usage-based billing — check https://railway.com/pricing for
  current plans, credits, and limits. Watch usage so a surprise bill or a
  stopped service does not take the bot down.
- **Migrations:** set `KAT_AUTO_MIGRATE=0`; run migrations explicitly (Railway
  CLI or a one-off command) after a Neon backup branch.
- **Best for:** hands-off hosting if you prefer Railway's dashboard/CLI.

### 4. Your own VPS (Docker)

Guide: [VPS_DEPLOYMENT.md](VPS_DEPLOYMENT.md). The repo ships a `Dockerfile`,
`.dockerignore`, `compose.yaml` (bot service; webhook under profile
`whatsapp`; Caddy reverse proxy under profile `proxy`), and
`Caddyfile.example`.

- **Pros:** full control, predictable flat cost from your VPS provider, bot +
  webhook + HTTPS (Caddy) on one box, no platform sleep/renewal behaviour.
- **Cons:** you are the sysadmin — OS updates, Docker updates, firewall,
  monitoring, and backups are your job. A misconfigured server is a security
  risk (see [SECURITY_DEPLOYMENT.md](SECURITY_DEPLOYMENT.md)).
- **Migrations:** set `KAT_AUTO_MIGRATE=0`; run
  `docker compose run --rm bot python -m kat_market.database.migrate` after a
  Neon backup branch.
- **Best for:** maximum control, or running bot + WhatsApp webhook together
  cheaply once you are comfortable with Linux.

### Not an option: Netlify (for the bot)

Netlify hosts static sites and short-lived functions. It has **no always-on
process**, so it cannot run `python bot.py` or the background `tasks.loop`
jobs. The website goes on Netlify; the bot never does, and `DISCORD_TOKEN`
must never be placed on Netlify.

## Side-by-side

| | bot-hosting.net | Render | Railway | VPS + Docker |
| --- | --- | --- | --- | --- |
| Runs bot 24/7 | Yes (renew every 4 days on free tier) | Yes, as Background Worker | Yes, as a service | Yes, if you keep the box up |
| GitHub deploys | Yes (current setup) | Yes | Yes | Manual `git pull` / rebuild |
| Webhook (HTTPS) | Not suitable | Second Web Service | Second service | Caddy profile in `compose.yaml` |
| Server admin | None | None | None | You |
| Cost model | Free tier with renewal clicks | Check render.com/pricing | Check railway.com/pricing | Your VPS provider's plan |
| `KAT_AUTO_MIGRATE` | Leave unset (on) | `0` + explicit step | `0` + explicit step | `0` + explicit step |
| Guide | — (already live) | [RENDER_DEPLOYMENT.md](RENDER_DEPLOYMENT.md) | [RAILWAY_DEPLOYMENT.md](RAILWAY_DEPLOYMENT.md) | [VPS_DEPLOYMENT.md](VPS_DEPLOYMENT.md) |

No prices are quoted here on purpose: plans change. Check the official
pricing pages (Render, Railway, Netlify, Neon) on the day you decide, and
assume an always-on worker may need a paid plan.

## Recommendation

- **Today:** stay on bot-hosting.net; just don't miss the 4-day renewal.
- **When the renewal clicks get annoying:** move the bot to Render (worker)
  or Railway — both deploy from the same GitHub repo with the config files
  already in V24. Pick based on current pricing and which dashboard you like.
- **If you add WhatsApp:** Render/Railway second service, or a VPS with the
  Caddy profile — either way the webhook needs public HTTPS.
- **VPS** only when you want the control and accept the admin work.

## Moving hosts safely (any direction)

1. Take a Neon backup branch ([BACKUP_RECOVERY.md](BACKUP_RECOVERY.md)).
2. Set up the new host fully (env vars, build) but **do not start the bot**.
3. Run migrations explicitly if the new host uses `KAT_AUTO_MIGRATE=0`.
4. Stop the bot on the old host. Confirm it is offline in Discord.
5. Start the bot on the new host. Watch logs; test `/help` in Discord.
6. Keep the old host stopped. Never run both "just to compare".
