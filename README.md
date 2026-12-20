# KAT Market

Discord marketplace bot for Grand Mobile RP communities: staff-approved
listings (Cars, Skins, Houses, Businesses, Other), private evidence,
KAT Network cross-server syndication, KAT Coins + shop, Security Center,
middleman deals, events/auctions, KAT AI, and button dashboards
(`/menu`, `/home`) with one-click `/setup` onboarding per server.

**One codebase. Website on Netlify, bot on an always-on host, data on Neon.**

## Architecture (short version)

| Piece | Runs where | Process |
|---|---|---|
| Website (`website/`) | Netlify (static) | none — plain HTML/CSS/JS |
| Discord bot | Render worker / Railway / Docker VPS / bot-hosting.net | `python bot.py` — **exactly one instance** |
| WhatsApp webhook (optional) | Render web / Railway 2nd service / VPS + Caddy | `python -m kat_market.services.whatsapp_webhook` |
| Database + images | Neon PostgreSQL + Neon Object Storage | managed |

All background workers (notifications, network sync, queues, reminders)
run **inside** the bot process. There is no separate worker to deploy,
and running two bot instances causes duplicate commands and jobs.

> Netlify hosts the website only. It cannot run the Discord bot, and
> the bot token must never be placed on Netlify.

## Quick start

- **Website (fastest):** drag `KATMarket-netlify-site.zip` onto Netlify,
  or connect this repo — `netlify.toml` already sets publish = `website`.
  Guide: [NETLIFY_DEPLOYMENT.md](docs/deployment/NETLIFY_DEPLOYMENT.md)
- **Bot:** pick a host and follow its guide (below). Set the variables
  from [.env.example](.env.example), run migrations, start `python bot.py`,
  then run `/setup` in Discord as a server admin.
- **Local (Windows):** [LOCAL_WINDOWS_SETUP.md](docs/deployment/LOCAL_WINDOWS_SETUP.md)

## Deployment guides

Start here: [docs/deployment/README.md](docs/deployment/README.md)
(architecture, environment-variable table, golden rules).

- [Hosting comparison](docs/deployment/HOSTING_COMPARISON.md)
- [Netlify website](docs/deployment/NETLIFY_DEPLOYMENT.md)
- [GitHub deployment](docs/deployment/GITHUB_DEPLOYMENT.md)
- [Render](docs/deployment/RENDER_DEPLOYMENT.md) · [Railway](docs/deployment/RAILWAY_DEPLOYMENT.md) · [Docker VPS](docs/deployment/VPS_DEPLOYMENT.md)
- [Discord app setup](docs/deployment/DISCORD_SETUP.md)
- [Database & migrations](docs/deployment/DATABASE_DEPLOYMENT.md)
- [WhatsApp](docs/deployment/WHATSAPP_DEPLOYMENT.md)
- [Security](docs/deployment/SECURITY_DEPLOYMENT.md) · [Backup & recovery](docs/deployment/BACKUP_RECOVERY.md)
- [Updates & rollback](docs/deployment/UPDATE_GUIDE.md)
- [Windows local setup](docs/deployment/LOCAL_WINDOWS_SETUP.md)

Deployment files at repo root: `netlify.toml`, `render.yaml`,
`railway.toml`, `Dockerfile`, `compose.yaml`, `Caddyfile.example`,
`.env.example`.

## Product docs

[User guide](docs/USER_GUIDE.md) · [Admin guide](docs/ADMIN_GUIDE.md) ·
[Staff approval](docs/STAFF_APPROVAL.md) ·
[Feature inventory](docs/FEATURE_INVENTORY.md) ·
[Test checklist](docs/TEST_CHECKLIST.md) ·
[Master spec](docs/MASTER_SPEC.md)

## Notes

- Python 3.13, discord.py 2.7.1 (pinned in `requirements.txt`).
- Migrations: `migrations/0001`–`0021`, runner
  `python -m kat_market.database.migrate` (idempotent). The bot
  auto-applies pending migrations on startup unless
  `KAT_AUTO_MIGRATE=0`.
- Real-money features (cash marketplace, middleman fees, guarantee
  fund, coin purchase/withdrawal) are gated off pending owner
  approval and legal/payment/game-rule review.
- Never commit `.env` / `.env.neon` or paste tokens in chat/issues.
