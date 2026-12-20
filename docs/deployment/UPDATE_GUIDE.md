# Update Guide

How to update a live KAT Market deployment to a new version without downtime
surprises, duplicate bots, or unrecoverable migrations.

Current live setup reminder: bot on **bot-hosting.net** (free tier, renewal
click every 4 days), code in GitHub repo `adityaghatule30-alt/KATMarket`,
database/storage on Neon, website on Netlify. The same procedure adapts to
Render/Railway/VPS — differences are called out.

> Money features stay gated off in every update. An update must never enable
> real-cash marketplace, middleman fees, guarantee fund, or coin
> purchase/withdrawal without owner approval + legal/payment/game-rule
> review.

## Before you start

1. **Know what is in the update.** Does it add migrations (new files in
   `migrations/` beyond `0021`)? New env vars? Website changes? Read the
   release notes/commit list first.
2. **Tests pass locally.** Run the test suite on your PC
   ([LOCAL_WINDOWS_SETUP.md](LOCAL_WINDOWS_SETUP.md)) with
   `KAT_TEST_DATABASE_URL` pointing at a disposable Neon branch — never
   production.
3. **No secrets in the diff.** `git status` + `git diff` before pushing.
4. **Backup.** Create a Neon backup branch
   `backup-YYYY-MM-DD-before-<version>` ([BACKUP_RECOVERY.md](BACKUP_RECOVERY.md)).
   Mandatory if migrations are included; wise always.

## Standard update procedure

### 1. Push code to GitHub

```bat
cd /d D:\KATMarket
git status
git add <changed files>
git commit -m "Describe the update"
git push
```

See [GITHUB_DEPLOYMENT.md](GITHUB_DEPLOYMENT.md) for safe git habits.

### 2. Update env vars (only if the release needs new ones)

Add/change variables on the bot host **before** restarting with new code.
Check the release notes against the reference table in
[README.md](README.md#environment-variable-reference). Remember the code
reads only the variables listed there.

### 3. Migrations

- **bot-hosting.net (current):** `KAT_AUTO_MIGRATE` is unset (default on), so
  pending migrations apply automatically when the bot restarts. Your backup
  branch from "Before you start" is the safety net.
- **Render / Railway / VPS:** `KAT_AUTO_MIGRATE=0`. Run migrations
  explicitly after the backup branch and before starting the new code:
  - Render Shell / Railway CLI: `python -m kat_market.database.migrate`
  - VPS: `docker compose run --rm bot python -m kat_market.database.migrate`

  The runner is idempotent; if unsure whether it ran, run it again.

Order matters: if new code requires new schema, migrate first, then start
new code. If a migration is destructive/irreversible, the backup branch is
your only way back — double-check it exists.

### 4. Deploy / restart the bot (exactly one instance)

- **bot-hosting.net:** pull/redeploy from GitHub in the panel, then restart
  the bot. (And keep up the 4-day renewal clicks.)
- **Render:** auto-deploy on push, or Manual Deploy in the dashboard.
- **Railway:** auto-deploy on push, or redeploy the service.
- **VPS:**

  ```bash
  cd KATMarket
  git pull
  docker compose build
  docker compose up -d bot
  ```

Never start the new version on a second host "to test" with the production
token while the live bot runs — duplicate replies and duplicate background
jobs. Test with a separate test bot token/server, or accept a brief restart
gap on the one live instance.

### 5. Update the website (only if `website/` changed)

- Git-connected Netlify: the push already redeployed it. Verify the site.
- Drag-and-drop: rebuild `KATMarket-netlify-site.zip` from the contents of
  `website/` (`index.html` at zip root, `website/config.js` invite URL
  correct) and drop it on the site's Deploys page.
  See [NETLIFY_DEPLOYMENT.md](NETLIFY_DEPLOYMENT.md).

### 6. Update the WhatsApp webhook (only if it changed)

Redeploy the webhook service/process the same way as its host guide
([WHATSAPP_DEPLOYMENT.md](WHATSAPP_DEPLOYMENT.md)), then confirm
`GET /healthz` is healthy. The bot does not need to restart for webhook-only
changes, and vice versa.

## Verification after every update

- [ ] Host logs show clean startup, no tracebacks, migrations applied (or
      none pending).
- [ ] Bot online in Discord; `/help` responds **once**.
- [ ] Slash commands present (new commands may take up to ~1 hour to
      propagate globally — that alone is not a failure).
- [ ] Core flow works: submit a test listing with images → staff review →
      approve/reject → public listing updates.
- [ ] Background jobs alive (notifications/network/etc. activity in logs
      over the next minutes).
- [ ] Website loads; invite button correct.
- [ ] Webhook `/healthz` healthy (if used).

Keep an eye on logs for the first 15–30 minutes after a significant update.

## Rollback

If the new version is broken and cannot be fixed quickly:

1. **Code:** revert the commit and push, then redeploy/restart:

   ```bat
   git revert <bad-commit>
   git push
   ```

   (Or redeploy the previous known-good deploy on Render/Railway/Netlify.)
2. **Database:** if migrations were applied and the old code cannot run on
   the new schema, stop the bot and restore the pre-update Neon backup
   branch ([BACKUP_RECOVERY.md](BACKUP_RECOVERY.md)).
3. Restart exactly one bot instance; run the verification checklist.
4. Investigate offline (local tests, disposable branch) before re-deploying.

## Common failures

- **Bot crash-loops after update:** read logs; usually a missing new env var
  or a migration that did not run. Fix forward quickly or roll back.
- **Duplicate replies after update:** an old instance is still running
  somewhere. Find and stop it; reset the token if you cannot.
- **Commands missing/old:** global propagation delay, or the deploy did not
  actually happen (check host deploy status and commit SHA).
- **Images broken after update:** check the four `AWS_*` vars and bucket
  name `kat-market-media` before changing code.
- **Forgot the backup branch:** stop, create one now (it still protects
  against further damage), and note the gap before proceeding.
