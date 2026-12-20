# Database Deployment Guide (Neon PostgreSQL + Object Storage)

KAT Market stores everything in **Neon PostgreSQL** and listing images in
**Neon Object Storage** (S3-compatible, bucket `kat-market-media`). This is
the same no matter which host runs the bot. Pricing/limits:
https://neon.tech/pricing — check current plans before relying on any tier.

## 1. Create the Neon project

1. Sign up / sign in at https://neon.tech.
2. Create a project (e.g. `panelboard`/`kat-market` — name is your choice;
   pick a region close to your bot host and users).
3. On the project dashboard, copy the **connection string**. It looks like:

   ```text
   postgresql://<user>:<password>@<host>/<database>?sslmode=require
   ```

   This whole string is `DATABASE_URL`. It contains a password — treat it as
   a secret: host env vars / local `.env` only, never git, never chat.

## 2. Object Storage

1. In the Neon project, open **Object Storage** and create/confirm the bucket
   named exactly **`kat-market-media`** (the name is hardcoded in the code;
   there is no bucket env var to change it).
2. Create storage credentials and note these four values:

   | Env var | Value |
   | --- | --- |
   | `AWS_ACCESS_KEY_ID` | Access key ID |
   | `AWS_SECRET_ACCESS_KEY` | Secret access key (shown once — save it safely) |
   | `AWS_ENDPOINT_URL_S3` | S3 endpoint URL from Neon |
   | `AWS_REGION` | Region from Neon |

3. Set all four on the bot host. Without them, image uploads/storage will
   fail even though the bot itself starts.

Private evidence images (e.g. vehicle licence screenshots, business profit
proof) must never be published publicly — the code keeps them out of public
listings. Do not make the bucket public to "fix" an image problem; check
credentials/endpoint first.

## 3. Migrations

Schema changes live in `migrations/0001`–`0021` as SQL files. The runner is:

```bash
python -m kat_market.database.migrate
```

- It applies only pending migrations, in order, and is **idempotent**:
  running it twice is safe; the second run applies nothing.
- It needs `DATABASE_URL` set in the environment (on Windows, from your
  `.env` setup — see [LOCAL_WINDOWS_SETUP.md](LOCAL_WINDOWS_SETUP.md)).

### Auto-migrate on startup (`KAT_AUTO_MIGRATE`)

New in V24: by default the bot runs pending migrations itself on startup.
That preserves the current bot-hosting.net behaviour — push code, restart,
schema is updated.

On Render, Railway, or a VPS we recommend the explicit approach instead:

1. Set `KAT_AUTO_MIGRATE=0` on the bot service.
2. Before deploying a release with new migrations, create a **Neon backup
   branch** (step 4).
3. Run `python -m kat_market.database.migrate` explicitly (host shell /
   one-off job / `docker compose run`).
4. Then start/restart the bot.

This way a migration problem is seen by you, in a terminal, before the bot
tries to serve users — not discovered in boot logs.

## 4. Backup branch before every migration

Neon branches are copy-on-write snapshots of your database — ideal backups.

1. Neon dashboard → your project → **Branches** → **Create branch**.
2. Name it with the date and purpose, e.g. `backup-2026-12-20-before-0022`.
3. Branch from the production branch at the current point in time.
4. Only then run migrations / deploy.

If something goes wrong, you can restore from that branch — see
[BACKUP_RECOVERY.md](BACKUP_RECOVERY.md). Delete old backup branches only
when you are sure you no longer need them (they may count toward plan
limits; check https://neon.tech/pricing).

## 5. Test database

`KAT_TEST_DATABASE_URL` is for the automated test suite only. Point it at a
**disposable Neon branch**, never at production. Never set it on the live
bot host.

## Verification

1. Migrations: run the runner; it should report applied migrations or
   "nothing to do". Run it a second time to confirm idempotency.
2. Start the bot; logs should show a clean startup with no database errors.
3. In Discord: `/help` works, and a test listing with images can be
   submitted (proves DB + storage together).
4. In the Neon dashboard, confirm tables exist and the storage bucket
   receives the test images.

## Common failures

- **`password authentication failed` / connection refused:** wrong
  `DATABASE_URL` (stale password after a reset, missing `?sslmode=require`,
  or the pooled vs direct endpoint mixed up). Copy a fresh connection string
  from Neon.
- **Bot starts but images fail:** one of the four `AWS_*` vars is missing or
  wrong, or the bucket is not named `kat-market-media`.
- **Migration error mid-deploy:** do not keep restarting the bot hoping it
  fixes itself. Read the error, check which migration failed, and restore
  from the backup branch if the schema is half-applied
  ([BACKUP_RECOVERY.md](BACKUP_RECOVERY.md)).
- **"Too many connections":** something is running extra copies (check for a
  second bot instance) or connections are leaking after crashes. Stop extra
  instances first.
- **Accidentally migrated the wrong database:** this is why test and
  production URLs must never be swapped. Rotate credentials if a production
  URL was shared anywhere it should not have been.
