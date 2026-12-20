# Local Windows Setup Guide

Run and test KAT Market on your Windows PC. The project folder is
**`D:\KATMarket`**. All commands below are for **Command Prompt (CMD)**.

> **Production warning:** your local `.env` may contain the real bot token
> and production `DATABASE_URL`. Running `python bot.py` locally with the
> production token while the live bot runs on bot-hosting.net creates **two
> instances** — duplicate replies and duplicate background jobs. For local
> testing, prefer a separate test bot (its own Discord application/token)
> and a disposable Neon branch. Never run local + live together on one token.

## 1. Install prerequisites

1. **Python 3.13** from https://www.python.org/downloads/ — during install,
   tick "Add python.exe to PATH" (the `py` launcher is what we use below).
2. **Git for Windows** from https://git-scm.com.
3. Verify in CMD:

   ```bat
   py -3.13 --version
   git --version
   ```

## 2. Get the code

If `D:\KATMarket` already exists, update it:

```bat
cd /d D:\KATMarket
git pull
```

Otherwise clone it:

```bat
cd /d D:\
git clone https://github.com/adityaghatule30-alt/KATMarket.git
cd KATMarket
```

## 3. Create the virtual environment and install dependencies

```bat
cd /d D:\KATMarket
py -3.13 -m venv .venv
.venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Notes:

- After activation, your prompt shows `(.venv)`. Activate again in every new
  CMD window before working: `.venv\Scripts\activate.bat`.
- `requirements.txt` pins `discord.py 2.7.1`. Do not casually upgrade it;
  test dependency changes before deploying.
- `.venv\` is local only — never commit it.

## 4. Configure `.env`

```bat
copy .env.example .env
notepad .env
```

Fill in values (reference: [README.md](README.md#environment-variable-reference)):

```ini
DISCORD_TOKEN=<test-bot-token-for-local-use>
DATABASE_URL=<neon-connection-string>
AWS_ACCESS_KEY_ID=
AWS_SECRET_ACCESS_KEY=
AWS_ENDPOINT_URL_S3=
AWS_REGION=
KAT_OWNER_DISCORD_ID=
KAT_AUTO_MIGRATE=
```

Rules:

- `.env` (and `.env.neon`, if you use it) must never be committed, zipped
  for sharing, or pasted in chat. Check `git status` before every commit.
- For tests, set `KAT_TEST_DATABASE_URL` to a **disposable Neon branch**
  connection string. Never point tests at production.
- KAT AI vars (`KAT_AI_*`) and WhatsApp vars are optional locally; leave
  them blank to keep those features inactive. `KAT_AI_MENTION_MODE=1`
  additionally requires the Message Content Intent in the Developer Portal
  ([DISCORD_SETUP.md](DISCORD_SETUP.md)).

## 5. Run migrations (against your chosen database)

With `(.venv)` active and `.env` filled:

```bat
python -m kat_market.database.migrate
```

Idempotent — safe to re-run. Before migrating anything production-like,
create a Neon backup branch ([DATABASE_DEPLOYMENT.md](DATABASE_DEPLOYMENT.md)).

## 6. Run the bot locally

```bat
cd /d D:\KATMarket
.venv\Scripts\activate.bat
python bot.py
```

- Watch the console for clean startup; `Ctrl+C` stops the bot.
- Confirm in Discord that the (test) bot is online and `/help` responds once.
- Remember the production warning at the top: one token = one running
  instance, everywhere.

## 7. Run the tests

```bat
cd /d D:\KATMarket
.venv\Scripts\activate.bat
set KAT_TEST_DATABASE_URL=<disposable-neon-branch-url>
python -m pytest
```

(Use the project's documented test command if it differs; check
[../TEST_CHECKLIST.md](../TEST_CHECKLIST.md).) Tests must never touch the
production database.

## 8. Run the WhatsApp webhook locally (optional)

```bat
cd /d D:\KATMarket
.venv\Scripts\activate.bat
python -m kat_market.services.whatsapp_webhook
```

- Needs `WHATSAPP_ACCESS_TOKEN` etc. in `.env`; without the token it exits /
  stays inactive by design.
- Check `http://localhost:8080/healthz` in a browser (port from
  `WHATSAPP_WEBHOOK_PORT`, default `8080`).
- Meta cannot reach localhost; production webhook hosting is covered in
  [WHATSAPP_DEPLOYMENT.md](WHATSAPP_DEPLOYMENT.md).

## 9. Preview the website locally (optional)

The site is static files in `website/`. Open `website\index.html` in a
browser, or serve it properly:

```bat
cd /d D:\KATMarket\website
python -m http.server 8000
```

Then open `http://localhost:8000`. Check `website\config.js` has the right
`DISCORD_INVITE_URL` before deploying to Netlify
([NETLIFY_DEPLOYMENT.md](NETLIFY_DEPLOYMENT.md)).

## Verification checklist

- [ ] `py -3.13 --version` works; `(.venv)` activates.
- [ ] `pip install -r requirements.txt` completes without errors.
- [ ] Migrations run cleanly against the intended (non-production or
      backed-up) database.
- [ ] Test bot online; `/help` responds once; no live instance sharing the
      token.
- [ ] Tests pass against the disposable branch.
- [ ] `git status` shows no `.env`/`.env.neon`/`.venv` staged.

## Common failures

- **`py` not recognized / wrong Python:** reinstall Python 3.13 with the
  launcher/PATH option, open a fresh CMD, retry `py -3.13 --version`.
- **`ModuleNotFoundError: discord`:** venv not activated, or dependencies
  not installed. Activate, then `pip install -r requirements.txt`.
- **Bot logs in then disconnects / duplicate replies:** another instance is
  running with the same token (live host!). Stop one of them.
- **`LoginFailure`:** wrong/reset token in `.env`. Get a fresh token from
  the Developer Portal — and if the old one was shared anywhere, it is
  compromised; rotation is the fix, not reuse.
- **Database connection errors:** wrong `DATABASE_URL`, or you pointed at
  production by accident. Stop and check which database you are touching
  before running anything else.
