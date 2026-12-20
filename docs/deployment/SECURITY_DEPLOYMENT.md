# Security Deployment Guide

KAT Market holds a Discord bot token, a database with user data, storage
credentials, and staff powers. This guide is the minimum security bar for any
deployment. None of it is optional decoration.

## Secrets: where they live

| Secret | Lives in | Never in |
| --- | --- | --- |
| `DISCORD_TOKEN` | Bot host env vars / local `.env` | Git, chat, Netlify, screenshots, the website |
| `DATABASE_URL` (contains password) | Bot + webhook env vars / local `.env` | Git, chat, Netlify |
| `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` | Bot env vars / local `.env` | Git, chat, Netlify |
| `KAT_AI_API_KEY` | Bot env vars / local `.env` | Git, chat, Netlify |
| `WHATSAPP_ACCESS_TOKEN` / `WHATSAPP_APP_SECRET` | Webhook env vars | Git, chat, Netlify |

Rules:

- `.env` and `.env.neon` are git-ignored. Keep them that way; never
  force-add them. Before pushing, `git status` + `git diff` and actually
  read the output.
- `.env.example` contains placeholders only — check it before committing
  changes to it.
- On a VPS, `chmod 600 .env`. In Docker, secrets come from `env_file` at
  runtime; they are never baked into the image (`.dockerignore` excludes
  them — keep it that way).
- The website is public. The only value in it is the public invite URL in
  `website/config.js`. If a secret ever reaches Netlify or the website,
  rotate it immediately.

## If a secret leaks: rotate first, investigate second

A secret pasted in chat, committed to git, or shown in a screenshot is
compromised. Deleting the message/file does not un-leak it.

1. **Discord token:** Developer Portal → Bot → **Reset Token**. Update the
   bot host, restart the bot. The old token dies instantly.
2. **Neon database:** reset the role password in Neon, copy the new
   connection string into `DATABASE_URL` everywhere (bot + webhook), restart.
3. **Storage keys:** create new Neon Object Storage credentials, update the
   four `AWS_*` vars, then delete the old credentials.
4. **AI key / WhatsApp token:** revoke/regenerate in the provider/Meta
   dashboard, update env vars, restart.
5. Then clean up: remove the secret from git history if committed, delete
   stray zip files containing `.env`, and figure out how it leaked so it
   does not happen again.

## Discord permissions: least privilege

- Invite the bot with scopes `bot` + `applications.commands` and only:
  View Channel, Send Messages, Embed Links, Attach Files, Read Message
  History, Add Reactions, Manage Messages, Manage Channels,
  Use Application Commands. **Never Administrator.**
  Details: [DISCORD_SETUP.md](DISCORD_SETUP.md).
- Intents: default only, plus `message_content` solely when
  `KAT_AI_MENTION_MODE=1`. Do not enable Server Members/Presence intents.
- Keep the bot's role as low in the role hierarchy as its job allows.
- Inside KAT Market, staff powers are role-ID based and fail closed.
  Assign staff roles carefully; review them when people leave staff.
  `KAT_OWNER_DISCORD_ID` (global `/kat` owner) should be your account only.

## Private data stays private

- Staff evidence (vehicle licence screenshots, business profit proof,
  WhatsApp phone numbers, report evidence) is private. The code never
  publishes it in public listings or gives it a public URL — do not work
  around that by making the storage bucket public or sharing evidence links.
- The public scammer list contains only staff-confirmed cases with reporter
  identity stripped. Do not publish unconfirmed reports.
- Backups/exports contain user data: store them privately, never in git,
  never on the public website.

## Host hardening checklist

- [ ] Exactly one bot instance running (duplicates are also a security/
      integrity problem: double jobs, double DMs).
- [ ] Host accounts (GitHub, Neon, Render/Railway/Netlify, Discord) protected
      with strong unique passwords + two-factor authentication.
- [ ] VPS: SSH keys only, password login disabled, firewall on (SSH + 80/443
      only if WhatsApp proxy is used), OS and Docker kept updated.
- [ ] `KAT_TEST_DATABASE_URL` never set in production; tests use a disposable
      Neon branch only.
- [ ] Money features remain gated off. Enabling real-cash marketplace,
      middleman fees, guarantee fund, or coin purchase/withdrawal requires
      owner approval plus legal, payment, and game-rule review — a deployment
      change alone must never turn them on.

## Dependency and update hygiene

- `requirements.txt` pins `discord.py 2.7.1`; Python target is 3.13. Update
  dependencies deliberately: test locally first
  ([LOCAL_WINDOWS_SETUP.md](LOCAL_WINDOWS_SETUP.md)), then deploy via
  [UPDATE_GUIDE.md](UPDATE_GUIDE.md).
- Watch for security advisories in discord.py/aiohttp and apply fixes
  promptly through the normal update flow (backup branch → migrate if
  needed → deploy → verify).

## Verification (run after every deployment change)

- [ ] `git status` clean of secret files; latest commit diff contains no
      secrets.
- [ ] Bot responds once to `/help`; no duplicate instance anywhere.
- [ ] Bot role has no Administrator; channel permissions look sane.
- [ ] Website invite button works and shows least-privilege permissions.
- [ ] Old credentials from any rotation no longer work.

## Common failures

- **"I deleted the committed `.env`, so we're fine":** no — git history and
  anyone who cloned still have it. Rotate everything in it.
- **Bot token in a zip shared for support:** same as above. Rotate, and send
  code without `.env` next time (check zip contents before sending).
- **Fixing permission errors with Administrator:** works today, catastrophic
  if the token leaks. Fix the specific channel/role permission instead.
- **Sharing `DATABASE_URL` to "help debug":** it is full database access.
  Debug with logs and error messages, not credentials.
