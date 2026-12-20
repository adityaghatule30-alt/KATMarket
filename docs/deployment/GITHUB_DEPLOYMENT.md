# GitHub Deployment Guide

The KAT Market code lives in the GitHub repository
**`adityaghatule30-alt/KATMarket`**. bot-hosting.net (current host), Render,
Railway, and Netlify can all deploy from this repo, so GitHub is the single
source of truth for code. Secrets are **never** stored in the repo.

## Golden rule: no secrets in git

Never commit any of these:

- `.env`, `.env.neon` (real values)
- `DISCORD_TOKEN`, `DATABASE_URL` with a real password, AWS/storage keys,
  `KAT_AI_API_KEY`, WhatsApp tokens — in any file, including docs and tests
- Database dumps or backups containing user data

`.env.example` is the only env file that belongs in git, and it must contain
placeholders only. Before every push, check what you are about to commit.

If a secret ever lands in git history: deleting the file is **not** enough.
Rotate the secret immediately (new Discord token, new Neon password/keys —
see [SECURITY_DEPLOYMENT.md](SECURITY_DEPLOYMENT.md)), then clean history if
needed. Treat any committed secret as public forever.

## One-time setup (Windows)

1. Install Git for Windows from https://git-scm.com and sign in to GitHub in
   your browser.
2. Clone the repo (skip if you already have `D:\KATMarket`):

   ```bat
   cd /d D:\
   git clone https://github.com/adityaghatule30-alt/KATMarket.git
   cd KATMarket
   ```

3. Confirm the remote:

   ```bat
   git remote -v
   ```

## Everyday workflow

```bat
cd /d D:\KATMarket
git status
git pull
```

Make your changes, run the tests locally (see
[LOCAL_WINDOWS_SETUP.md](LOCAL_WINDOWS_SETUP.md)), then:

```bat
git status
git diff
git add <files you changed>
git commit -m "Short description of the change"
git push
```

Tips for beginners:

- `git status` before `git add` — every time. If `.env` or `.env.neon`
  appears as a file to add, **stop**: they should be git-ignored; check
  `.gitignore` and do not force-add them.
- Add specific files (`git add bot.py docs\...`) instead of `git add .` when
  you are unsure what changed.
- `git diff` shows exactly what you are about to commit. Read it.
- One logical change per commit, with a message that says what and why.

## How each host uses the repo

| Host | What it deploys | Trigger |
| --- | --- | --- |
| bot-hosting.net (current) | Bot (`python bot.py`) | Pull/redeploy on the host after you push |
| Render | Bot worker (+ optional webhook) via `render.yaml` | Auto-deploy on push to the connected branch (if enabled) |
| Railway | Bot service via `railway.toml` | Auto-deploy on push (if enabled) |
| Netlify | Static website, publish directory `website`, no build command | Auto-deploy on push (if Git-connected) |
| VPS | Bot via Docker | You run `git pull` + rebuild manually |

Auto-deploy is convenient but dangerous if a broken commit goes straight to
the live bot. Safer habit:

1. Push to GitHub.
2. Confirm tests pass locally first (before pushing).
3. If the host auto-deploys, watch its logs immediately after the push and
   test `/help` in Discord.
4. If the release adds migrations, take a Neon backup branch **before**
   pushing/deploying (see [UPDATE_GUIDE.md](UPDATE_GUIDE.md)).

Remember: deploying code to a second host does not mean running it there.
Only one bot instance may run at a time, whichever host it is on.

## Branches (optional but recommended)

- `main` = what is live.
- For risky changes, work on a branch, test, then merge:

  ```bat
  git checkout -b my-change
  :: ... edit, test, commit ...
  git push -u origin my-change
  ```

  Merge into `main` on GitHub (Pull Request) when ready. Hosts connected to
  `main` only deploy after the merge.

## What belongs in the repo (V24)

- Code: `bot.py`, `kat_market/`, `migrations/` (`0001`–`0021`), `tests/`
- Website: `website/` (static), `netlify.toml` (publish = `website`)
- Deployment files: `Dockerfile`, `.dockerignore`, `compose.yaml`,
  `Caddyfile.example`, `render.yaml`, `railway.toml`, `.env.example`
- Docs: `docs/`, including `docs/deployment/`

## What never belongs in the repo

- `.env`, `.env.neon`, real tokens/keys/passwords
- `KATMarket-netlify-site.zip` build artifacts (the drag-and-drop zip is made
  from `website/` when needed; see [NETLIFY_DEPLOYMENT.md](NETLIFY_DEPLOYMENT.md))
- Virtual environments (`.venv/`), `__pycache__/`, local databases, logs

## Verification

After a push:

1. Open the repo on GitHub and confirm the commit is there.
2. Confirm no secret files are in the commit (click the commit, read the diff).
3. On the connected host, confirm the deploy started/finished and check logs.
4. In Discord, run `/help` and confirm the bot responds — once, not twice
   (twice means two instances are running; stop one immediately).

## Common failures

- **`git push` rejected (non-fast-forward):** someone (or another machine)
  pushed first. Run `git pull`, resolve any conflicts, test again, then push.
- **Host didn't deploy:** check the host is connected to the right repo and
  branch (`main`), and that auto-deploy is enabled; otherwise trigger a
  manual deploy/redeploy in the host dashboard.
- **Bot offline after deploy:** read the host logs first — usually a missing
  env var or a syntax error. Roll back by reverting the commit
  (`git revert <commit>` then push) if you cannot fix it quickly.
- **Secret committed:** rotate it now, then remove it from history. Do not
  just delete the file and move on.
