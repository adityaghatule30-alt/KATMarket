# KAT Market V24 — Deployment Documentation

This folder is the complete deployment guide for KAT Market V24. It covers
where each part runs, how to deploy it, and how to keep it safe. It is written
for a beginner: follow the guide for the host you choose, step by step.

> **Money features stay OFF.** The real-cash marketplace, middleman fees,
> guarantee fund, and KAT Coin purchase/withdrawal are gated off pending owner
> approval plus legal, payment, and game-rule review. Nothing in these guides
> tells you to enable them. Do not enable them.

## Architecture

```text
                         ┌──────────────────────────────┐
   Visitors ───────────► │  Netlify (static website/)   │
                         │  HTML/CSS/JS only. No bot.   │
                         └──────────────┬───────────────┘
                                        │ "Add to Discord" invite link
                                        ▼
                         ┌──────────────────────────────┐
   Discord users ──────► │  Discord                     │
                         │  Slash commands, DMs, embeds │
                         └──────────────┬───────────────┘
                                        │ gateway connection
                                        ▼
                         ┌──────────────────────────────┐
                         │  ONE bot instance            │
                         │  python bot.py               │
                         │  (bot-hosting.net today, or  │
                         │   Render / Railway / VPS)    │
                         │                              │
                         │  All background workers run  │
                         │  INSIDE this process as      │
                         │  discord.ext tasks.loop:     │
                         │   notifications 30s          │
                         │   network 60s                │
                         │   vehicle review/queue 60s   │
                         │   middleman 60s              │
                         │   partner/staff 2m           │
                         │   economy/events 5m          │
                         │   marketplace categories 1h  │
                         │   catalogue 6h               │
                         └──────┬───────────────┬───────┘
                                │               │
                                ▼               ▼
                    ┌──────────────────┐ ┌──────────────────────┐
                    │ Neon PostgreSQL  │ │ Neon Object Storage  │
                    │ DATABASE_URL     │ │ bucket:              │
                    │ migrations       │ │ kat-market-media     │
                    │ 0001–0021        │ │ (hardcoded name)     │
                    └──────────────────┘ └──────────────────────┘

   OPTIONAL, only if you use WhatsApp:
                         ┌──────────────────────────────┐
   Meta WhatsApp ──────► │  WhatsApp webhook process    │
   Cloud API (HTTPS)     │  python -m kat_market.       │
                         │    services.whatsapp_webhook │
                         │  GET/POST /webhook/whatsapp  │
                         │  GET /healthz, port 8080     │
                         └──────────────┬───────────────┘
                                        ▼
                                 Neon PostgreSQL
```

There is **no separate worker process** to deploy. Every background job is a
`discord.ext.tasks.loop` inside the single bot process. If the bot is running,
the jobs are running.

## What runs where

| Part | What it is | Where it runs | Start command |
| --- | --- | --- | --- |
| Website | Static files in `website/` | Netlify (publish dir `website`) | — (no build command) |
| Bot | Discord bot, entry point `bot.py` | Exactly **one** of: bot-hosting.net (current), Render worker, Railway service, or a VPS | `python bot.py` |
| Background jobs | `tasks.loop` jobs listed above | Inside the bot process | — (automatic) |
| WhatsApp webhook | Optional aiohttp server | Separate process/service with public HTTPS, only if WhatsApp is used | `python -m kat_market.services.whatsapp_webhook` |
| Database | PostgreSQL, migrations `0001`–`0021` | Neon | `python -m kat_market.database.migrate` |
| File storage | Listing images etc. | Neon Object Storage, bucket `kat-market-media` | — |

Build/install command everywhere: `pip install -r requirements.txt`.
Target runtime: **Python 3.13**, `discord.py 2.7.1` (pinned in
`requirements.txt`).

## Golden rules

1. **Run exactly ONE bot instance.** Two instances with the same token cause
   duplicate slash-command responses, gateway conflicts, and duplicate
   background jobs (double DMs, double network posts). Before starting the bot
   on a new host, stop it on the old host.
2. **Secrets never go in git.** `DISCORD_TOKEN`, `DATABASE_URL`, storage keys,
   AI keys, and WhatsApp tokens live only in the host's environment-variable
   settings (or a local `.env` that is git-ignored). Never commit `.env` or
   `.env.neon`. If a secret is ever committed or pasted in chat, rotate it
   immediately (see [SECURITY_DEPLOYMENT.md](SECURITY_DEPLOYMENT.md)).
3. **Back up before migrating.** Create a Neon backup branch before running
   migrations on production (see [DATABASE_DEPLOYMENT.md](DATABASE_DEPLOYMENT.md)
   and [BACKUP_RECOVERY.md](BACKUP_RECOVERY.md)).
4. **Netlify is not a bot host.** Netlify serves static files only; it cannot
   run an always-on Python process. Never put `DISCORD_TOKEN` (or any secret)
   on Netlify. See [NETLIFY_DEPLOYMENT.md](NETLIFY_DEPLOYMENT.md).
5. **Money features stay gated off** (see the note at the top).

## Environment variable reference

These are **all** the variables the code actually reads. If a variable is not
in this table, the code does not use it — do not bother setting it.

| Variable | Required? | Purpose | Set on | Placeholder | Where to get it |
| --- | --- | --- | --- | --- | --- |
| `DISCORD_TOKEN` | **Yes** (bot) | Bot login token | Bot host only | `your-bot-token` | Discord Developer Portal → your app → Bot → Reset Token ([DISCORD_SETUP.md](DISCORD_SETUP.md)) |
| `DATABASE_URL` | **Yes** | Neon PostgreSQL connection string | Bot + webhook | `postgresql://user:pass@host/db?sslmode=require` | Neon dashboard → project → Connection string |
| `GUILD_ID` | No | Optional legacy home guild; only used to clean up stale duplicate guild commands | Bot | `123456789012345678` | Discord: right-click server icon → Copy Server ID (Developer Mode on) |
| `AWS_ACCESS_KEY_ID` | Yes for storage | Neon Object Storage access key | Bot | `your-access-key-id` | Neon dashboard → Object Storage credentials |
| `AWS_SECRET_ACCESS_KEY` | Yes for storage | Neon Object Storage secret key | Bot | `your-secret-access-key` | Same as above (shown once — store safely) |
| `AWS_ENDPOINT_URL_S3` | Yes for storage | S3-compatible endpoint URL | Bot | `https://…` | Neon Object Storage settings |
| `AWS_REGION` | Yes for storage | Storage region | Bot | `your-region` | Neon Object Storage settings |
| `KAT_OWNER_DISCORD_ID` | No | Global owner user ID allowed to use `/kat` commands | Bot | `123456789012345678` | Discord: right-click your name → Copy User ID |
| `KAT_AUTO_MIGRATE` | No | New in V24. Default (unset/`1`): bot applies pending migrations on startup. Set `0` to disable and run migrations explicitly | Bot | `0` | You choose; see below |
| `KAT_AI_API_KEY` | No | API key for KAT AI (`/ask`); leave unset to keep AI unconfigured | Bot | `your-ai-api-key` | Your AI provider's dashboard |
| `KAT_AI_BASE_URL` | No | AI API base URL. Default `https://api.openai.com/v1` | Bot | `https://api.openai.com/v1` | Your AI provider's docs |
| `KAT_AI_MODEL` | No | AI model name. Default `gpt-4o-mini` | Bot | `gpt-4o-mini` | Your AI provider's docs |
| `KAT_AI_MENTION_MODE` | No | Set `1` to enable the privileged `message_content` intent + mention replies. `/ask` works without it | Bot | `1` | You choose; also enable the intent in the Developer Portal |
| `WHATSAPP_ACCESS_TOKEN` | Only for WhatsApp | Meta WhatsApp Cloud API access token. Webhook exits/inactive without it | Webhook (+ bot if used there) | `your-whatsapp-token` | Meta for Developers → WhatsApp setup |
| `WHATSAPP_PHONE_NUMBER_ID` | Only for WhatsApp | WhatsApp phone number ID | Webhook | `1234567890` | Meta for Developers → WhatsApp → API Setup |
| `WHATSAPP_APP_SECRET` | Only for WhatsApp | App secret used to verify webhook signatures | Webhook | `your-app-secret` | Meta app → Settings → Basic |
| `WHATSAPP_VERIFY_TOKEN` | Only for WhatsApp | Token you invent; Meta sends it back during webhook verification | Webhook | `choose-a-long-random-string` | You make it up; paste the same value into Meta |
| `WHATSAPP_GRAPH_VERSION` | No | Graph API version. Default `v21.0` | Webhook | `v21.0` | Meta docs |
| `WHATSAPP_WEBHOOK_PORT` | No | Webhook listen port. Default `8080` | Webhook | `8080` | You choose (host may dictate) |
| `KAT_TEST_DATABASE_URL` | Tests only | Disposable database for the test suite. **Never set in production** | Local/CI only | — | A throwaway Neon branch |

Notes:

- The storage bucket name `kat-market-media` is **hardcoded** in the code.
  There is no bucket environment variable.
- `KAT_AUTO_MIGRATE`: leaving it unset preserves the current bot-hosting.net
  behaviour (migrations run on startup). On Render, Railway, or a VPS we
  recommend `KAT_AUTO_MIGRATE=0` plus an explicit migration step after taking
  a Neon backup branch, so a bad migration never surprises you at boot.
- The website needs **no** environment variables at all.

## Which guide do I read?

| Guide | Read it when… |
| --- | --- |
| [HOSTING_COMPARISON.md](HOSTING_COMPARISON.md) | Choosing where to run the bot |
| [DISCORD_SETUP.md](DISCORD_SETUP.md) | Creating the Discord app/bot, intents, invite link (do this first) |
| [DATABASE_DEPLOYMENT.md](DATABASE_DEPLOYMENT.md) | Setting up Neon PostgreSQL + Object Storage, running migrations |
| [GITHUB_DEPLOYMENT.md](GITHUB_DEPLOYMENT.md) | Pushing code to GitHub safely (no secrets) |
| [NETLIFY_DEPLOYMENT.md](NETLIFY_DEPLOYMENT.md) | Publishing the static website |
| [RENDER_DEPLOYMENT.md](RENDER_DEPLOYMENT.md) | Running the bot (+ optional webhook) on Render |
| [RAILWAY_DEPLOYMENT.md](RAILWAY_DEPLOYMENT.md) | Running the bot (+ optional webhook) on Railway |
| [VPS_DEPLOYMENT.md](VPS_DEPLOYMENT.md) | Running the bot on your own Linux server with Docker |
| [WHATSAPP_DEPLOYMENT.md](WHATSAPP_DEPLOYMENT.md) | Enabling the optional WhatsApp webhook |
| [SECURITY_DEPLOYMENT.md](SECURITY_DEPLOYMENT.md) | Secrets, permissions, rotation, least privilege |
| [BACKUP_RECOVERY.md](BACKUP_RECOVERY.md) | Backups and restoring after a mistake |
| [UPDATE_GUIDE.md](UPDATE_GUIDE.md) | Updating a live deployment to a new version |
| [LOCAL_WINDOWS_SETUP.md](LOCAL_WINDOWS_SETUP.md) | Running/testing on your Windows PC (`D:\KATMarket`) |

Suggested order for a first deployment: Discord setup → Database → GitHub →
pick ONE bot host (comparison first) → Netlify website → Security checklist →
Backup routine. WhatsApp only if you actually need it.

## Existing docs (not duplicated here)

These live one folder up in `docs/` and remain the source of truth for their
topics:

- [../DEPLOYMENT.md](../DEPLOYMENT.md) — earlier deployment notes
- [../STAFF_APPROVAL.md](../STAFF_APPROVAL.md) — staff approval system
- [../USER_GUIDE.md](../USER_GUIDE.md) — member-facing guide
- [../ADMIN_GUIDE.md](../ADMIN_GUIDE.md) — admin guide
- [../TEST_CHECKLIST.md](../TEST_CHECKLIST.md) — live test checklist
- [../FEATURE_INVENTORY.md](../FEATURE_INVENTORY.md) — feature inventory
- [../MASTER_SPEC.md](../MASTER_SPEC.md) — master specification
- [../CHANNEL_CONFIGURATION_GUIDE.md](../CHANNEL_CONFIGURATION_GUIDE.md)
- [../NETWORK_GUIDE.md](../NETWORK_GUIDE.md)
- [../NOTIFICATION_GUIDE.md](../NOTIFICATION_GUIDE.md)
- [../SHOP_GUIDE.md](../SHOP_GUIDE.md)
- [../DESIGN_SYSTEM.md](../DESIGN_SYSTEM.md)

## Official references

- Discord developer docs: https://discord.com/developers/docs
- Render pricing: https://render.com/pricing
- Railway pricing: https://railway.com/pricing
- Netlify pricing: https://netlify.com/pricing
- Neon pricing: https://neon.tech/pricing
- Docker docs: https://docs.docker.com
- WhatsApp docs: https://developers.facebook.com/docs/whatsapp

Prices and free-tier limits change often. Always check the official pricing
page before committing; an always-on bot worker may require a paid plan.
