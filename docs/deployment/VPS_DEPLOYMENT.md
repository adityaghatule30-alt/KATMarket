# VPS Deployment Guide (Docker Compose)

Run KAT Market on your own Linux server with Docker. You get full control —
and full responsibility: OS updates, firewall, and monitoring are yours.
Docker docs: https://docs.docker.com

Repo facts (V24):

- `Dockerfile` — builds the Python 3.13 image (`pip install -r
  requirements.txt`, start `python bot.py`).
- `.dockerignore` — keeps secrets/junk out of the image.
- `compose.yaml` — services:
  - `bot` — the Discord bot (always).
  - webhook — under Compose profile `whatsapp` (optional).
  - `caddy` reverse proxy — under Compose profile `proxy` (optional, for
    WhatsApp HTTPS).
- `Caddyfile.example` — example reverse-proxy config; copy and edit.

> **One bot instance only.** Stop the bot on bot-hosting.net (or wherever it
> runs) before starting it here.

## 1. Prepare the server

Use a current Ubuntu/Debian LTS image from your VPS provider, then:

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y git curl
```

Install Docker Engine + Compose plugin following the official instructions
for your distro: https://docs.docker.com/engine/install/

Basic hardening (do not skip — see
[SECURITY_DEPLOYMENT.md](SECURITY_DEPLOYMENT.md)):

- SSH key login; disable password SSH login.
- Firewall: allow SSH (22) and, only if using the WhatsApp proxy, 80/443.
  The bot itself needs **no inbound ports**.

```bash
sudo ufw allow OpenSSH
sudo ufw enable
# Only if using WhatsApp + Caddy:
# sudo ufw allow 80/tcp && sudo ufw allow 443/tcp
```

## 2. Get the code

```bash
git clone https://github.com/adityaghatule30-alt/KATMarket.git
cd KATMarket
```

## 3. Configure environment

```bash
cp .env.example .env
nano .env
```

Fill in real values (see the reference in [README.md](README.md)):

```ini
DISCORD_TOKEN=your-bot-token
DATABASE_URL=postgresql://user:pass@host/db?sslmode=require
AWS_ACCESS_KEY_ID=...
AWS_SECRET_ACCESS_KEY=...
AWS_ENDPOINT_URL_S3=...
AWS_REGION=...
KAT_AUTO_MIGRATE=0
KAT_OWNER_DISCORD_ID=your-discord-user-id
```

Lock the file down — it contains secrets:

```bash
chmod 600 .env
```

`.env` is git-ignored and docker-ignored. Never commit it, never copy it into
the image. Compose reads it at runtime via `env_file` (see `compose.yaml`).

## 4. Build and migrate

```bash
docker compose build
```

Create a Neon backup branch first
([DATABASE_DEPLOYMENT.md](DATABASE_DEPLOYMENT.md)), then run migrations
explicitly (because `KAT_AUTO_MIGRATE=0`):

```bash
docker compose run --rm bot python -m kat_market.database.migrate
```

The runner is idempotent; re-running is safe.

## 5. Start the bot

Stop the bot on the old host first and confirm it is offline in Discord.
Then:

```bash
docker compose up -d bot
docker compose logs -f bot
```

Watch for clean startup (connected, commands synced, no tracebacks), then
test `/help` in Discord — exactly one response. `Ctrl+C` exits the log view;
the container keeps running (`restart` policy in `compose.yaml` brings it
back after crashes/reboots — confirm Docker itself starts on boot:
`sudo systemctl enable docker`).

Useful commands:

```bash
docker compose ps            # what is running
docker compose logs -f bot   # follow logs
docker compose restart bot   # restart the bot
docker compose down          # stop everything in this project
```

## 6. Optional: WhatsApp webhook + HTTPS (Caddy)

Only if you use WhatsApp ([WHATSAPP_DEPLOYMENT.md](WHATSAPP_DEPLOYMENT.md)).
Meta requires a public HTTPS URL.

1. Point a DNS record (e.g. `hooks.yourdomain.example`) at the VPS IP.
2. Copy and edit the proxy config:

   ```bash
   cp Caddyfile.example Caddyfile
   nano Caddyfile   # set your domain; proxy to the webhook service
   ```

3. Add the `WHATSAPP_*` variables to `.env` (webhook port default `8080`
   inside the Compose network; Caddy terminates HTTPS on 443).
4. Open the firewall for 80/443 (see step 1), then start with profiles:

   ```bash
   docker compose --profile whatsapp --profile proxy up -d
   docker compose logs -f
   ```

5. Verify `https://hooks.yourdomain.example/healthz` returns healthy, then
   register `https://hooks.yourdomain.example/webhook/whatsapp` in Meta.

Caddy obtains and renews HTTPS certificates automatically once DNS points at
the server and ports 80/443 are reachable.

## 7. Updates

```bash
cd KATMarket
git pull
docker compose build
# If the release adds migrations: Neon backup branch first, then
docker compose run --rm bot python -m kat_market.database.migrate
docker compose up -d bot
docker compose logs -f bot
```

Full procedure and rollback: [UPDATE_GUIDE.md](UPDATE_GUIDE.md).

## Verification

- [ ] `docker compose ps` shows `bot` running (and webhook/caddy if used).
- [ ] Bot online in Discord; `/help` responds once.
- [ ] Test listing with images reaches staff review.
- [ ] Reboot test (optional but wise): after `sudo reboot`, the bot comes
      back on its own.
- [ ] `.env` permissions are `600`; no secrets in `git status`.

## Common failures

- **Container exits immediately:** `docker compose logs bot` — usually a
  missing/wrong env var or `KAT_AI_MENTION_MODE=1` without the portal intent.
- **Duplicate replies:** old host still running the bot. Stop it.
- **Bot doesn't return after reboot:** Docker not enabled at boot, or the
  service lacks a restart policy — check `compose.yaml`.
- **Caddy can't get a certificate:** DNS not pointing at the VPS yet, or
  ports 80/443 blocked by the firewall/provider.
- **Disk full from logs/images:** prune occasionally —
  `docker system df`, then `docker image prune` (never prune volumes you
  have not inspected).
