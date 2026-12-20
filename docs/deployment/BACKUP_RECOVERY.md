# Backup & Recovery Guide

What needs backing up, in order of importance:

1. **Neon PostgreSQL database** — listings, users, staff actions, audit
   history. This is the crown jewels.
2. **Neon Object Storage bucket `kat-market-media`** — listing/evidence
   images.
3. **Configuration** — env var values (kept in your password manager, not in
   git), Discord server setup, host settings.
4. **Code** — already in GitHub (`adityaghatule30-alt/KATMarket`); that is
   your code backup.

## Database backups: Neon branches

Neon branches are copy-on-write snapshots. Creating one is fast and does not
interrupt the bot.

### Routine

- **Before every migration/deploy with schema changes:** create a branch
  named `backup-YYYY-MM-DD-<purpose>` (Neon dashboard → Branches → Create
  branch, from production, current point in time).
- **Weekly (recommended):** create a dated backup branch even without a
  deploy, so a silent data problem discovered late still has a restore
  point.
- **Retention:** keep at least the last few known-good backups. Delete older
  ones deliberately, aware that branches may count toward plan limits —
  check https://neon.tech/pricing.

Also know Neon's point-in-time restore options for your plan (dashboard →
project → restore/history features). Read Neon's current docs before you
need them in a panic.

### Optional extra: logical dump

For an off-Neon copy, you can take a `pg_dump` from a machine with the
PostgreSQL client tools, using `DATABASE_URL`:

```bash
pg_dump "$DATABASE_URL" -Fc -f katmarket-backup-YYYY-MM-DD.dump
```

Store dumps privately (they contain user data), never in git or on the
website. Test that a dump restores into a disposable branch before trusting
the routine.

## Storage backups

Listing images live in the `kat-market-media` bucket. Options:

- Periodically sync the bucket to private local/cloud storage with an
  S3-compatible tool using the same `AWS_*` credentials/endpoint (read-only
  copy; never sync deletions back without thinking).
- At minimum, know that database rows reference image keys: restoring the
  database without the images gives listings with broken pictures, and
  restoring images without the database gives orphan files. Back up both
  around the same time before risky operations.

Private evidence images are part of the bucket — any backup copy is equally
private. Encrypt/protect it accordingly.

## Configuration backup

Keep a private note (password manager) of:

- Where the bot currently runs (host + service name) and that it must be the
  only instance.
- Which env vars are set where (names and locations; values in the password
  manager, not in a doc).
- Discord application name, invite URL, `KAT_OWNER_DISCORD_ID` value.
- Neon project/branch names, bucket name (`kat-market-media`).
- Domain/DNS records for website and WhatsApp webhook.

If a host dies, this note is how you rebuild in an hour instead of a week.

## Recovery scenarios

### A. Bad migration / bad deploy

1. Stop the bot (prevents writes to a half-migrated schema).
2. In Neon, restore production from the pre-deploy backup branch (promote/
   restore per Neon's current dashboard flow), or point `DATABASE_URL` at
   the backup branch if that is your chosen approach — understand which one
   you are doing before clicking.
3. Roll back code: revert the bad commit (`git revert <commit>` + push) or
   redeploy the previous known-good version on the host.
4. Start the bot (one instance), watch logs, test `/help` and a test listing.
5. Write down what happened before re-attempting the deploy.

### B. Bot host dies / account lost

1. Confirm the old instance is truly stopped (if it might still run, reset
   the Discord token to kill it — see
   [SECURITY_DEPLOYMENT.md](SECURITY_DEPLOYMENT.md)).
2. Deploy to a new host from GitHub using the relevant guide
   ([HOSTING_COMPARISON.md](HOSTING_COMPARISON.md) to choose).
3. Set env vars from your password manager; run migrations if needed
   (idempotent runner); start exactly one instance; verify.

### C. Secret leaked

Rotate first (token/password/keys), then recover:
[SECURITY_DEPLOYMENT.md](SECURITY_DEPLOYMENT.md). If the database may have
been tampered with, compare against a backup branch and restore if needed.

### D. Accidental data deletion inside the app

1. Stop the bot to freeze further changes.
2. Identify the last backup branch from before the deletion.
3. Restore (scenario A steps) or, for a small surgical fix, copy the needed
   rows from the backup branch into production with SQL — only if you are
   confident; otherwise full restore is safer.
4. Restart, verify, and review staff permissions/audit logs.

### E. Website broken

Redeploy the last good version: Netlify keeps previous deploys (Deploys →
restore), or re-drag a known-good `KATMarket-netlify-site.zip`, or revert
the website commit on GitHub. The bot is unaffected.
See [NETLIFY_DEPLOYMENT.md](NETLIFY_DEPLOYMENT.md).

## Restore drill (do this once, calmly)

1. Create a backup branch.
2. Point a **local** test run at a disposable branch (never production) and
   confirm the bot starts against restored data.
3. Confirm you can find every env var value in your password manager.
4. Time it. That is your realistic recovery time.

A backup you have never restored is a hope, not a backup.

## Common failures

- **Backup branch created after the bad migration:** useless for that
  incident. Branch *before* deploying, every time.
- **Restoring DB but not images (or vice versa):** broken listings/orphans.
  Restore both from the same point in time.
- **Two bots after recovery:** old instance came back to life. Stop one;
  reset the token if you cannot control the old host.
- **Backup files in git/website:** they contain user data and possibly
  secrets. Move them to private storage and rotate anything exposed.
