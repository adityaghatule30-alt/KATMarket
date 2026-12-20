# WhatsApp Deployment Guide (Optional Webhook)

KAT Market's WhatsApp integration uses the **official Meta WhatsApp Cloud
API** only. It is completely optional: without WhatsApp credentials the
feature stays inactive and the bot runs normally.

How it works:

- A **separate process** from the bot:
  `python -m kat_market.services.whatsapp_webhook` (aiohttp server).
- Endpoints: `GET /webhook/whatsapp` (Meta verification),
  `POST /webhook/whatsapp` (incoming events), `GET /healthz` (health check).
- Port: `WHATSAPP_WEBHOOK_PORT`, default `8080`.
- Without `WHATSAPP_ACCESS_TOKEN` the process exits / stays inactive — that
  is by design, not a crash to fix.
- Meta requires a **public HTTPS URL**. A bare `http://` address or a
  localhost URL will not work in production.

Official docs: https://developers.facebook.com/docs/whatsapp — follow Meta's
current setup, template, and policy requirements; they change over time.

## 1. Meta app setup

1. Go to https://developers.facebook.com, create (or open) your app, and add
   the **WhatsApp** product.
2. In WhatsApp → API Setup, note:
   - **Phone number ID** → `WHATSAPP_PHONE_NUMBER_ID`
   - **Access token** → `WHATSAPP_ACCESS_TOKEN` (use a permanent/system-user
     token for production per Meta's docs; temporary tokens expire)
3. In App Settings → Basic, note the **App Secret** →
   `WHATSAPP_APP_SECRET` (used to verify webhook signatures).
4. Invent a long random **verify token** yourself →
   `WHATSAPP_VERIFY_TOKEN`. You will paste the same value into Meta in
   step 3. Example shape: a 32+ character random string. Never reuse your
   Discord token or any password.
5. `WHATSAPP_GRAPH_VERSION` defaults to `v21.0`; change it only if Meta's
   docs/your app require a different version.

Treat the access token and app secret like passwords: host env vars only,
never git, never chat, never Netlify.

## 2. Deploy the webhook process

Pick the option that matches your bot host. The webhook also needs
`DATABASE_URL` (same Neon database).

### Render

`render.yaml` already defines the webhook as a Web Service (`type: web`,
health check `/healthz`). Set `DATABASE_URL` + all `WHATSAPP_*` variables on
that service. Your public URL is the service's `https://…onrender.com`
address (or your custom domain). See
[RENDER_DEPLOYMENT.md](RENDER_DEPLOYMENT.md).

### Railway

Add a second service from the same repo with start command
`python -m kat_market.services.whatsapp_webhook`, set the variables, and
generate a public domain for it. See
[RAILWAY_DEPLOYMENT.md](RAILWAY_DEPLOYMENT.md).

### VPS (Docker Compose + Caddy)

```bash
docker compose --profile whatsapp --profile proxy up -d
```

with `Caddyfile` configured for your domain (from `Caddyfile.example`) and
DNS pointing at the VPS. See [VPS_DEPLOYMENT.md](VPS_DEPLOYMENT.md).

### Local testing only

```bat
cd /d D:\KATMarket
.venv\Scripts\activate.bat
python -m kat_market.services.whatsapp_webhook
```

Then check `http://localhost:8080/healthz`. Localhost is fine for a smoke
test, but Meta cannot reach it — production needs public HTTPS.

## 3. Register the webhook with Meta

1. First confirm the deployed webhook is healthy:
   `https://your-domain/healthz` returns OK in a browser.
2. Meta app → WhatsApp → Configuration → Webhook → Edit:
   - **Callback URL:** `https://your-domain/webhook/whatsapp`
   - **Verify token:** the exact `WHATSAPP_VERIFY_TOKEN` value.
3. Click **Verify and save**. Meta sends a `GET` with a challenge; the
   webhook answers only if the verify token matches.
4. Subscribe to the webhook fields your setup needs (per Meta's docs, e.g.
   `messages`).

## 4. Templates and opt-in

WhatsApp messaging is policy-controlled by Meta: business-initiated messages
generally require approved message templates and user opt-in. KAT Market's
module is built around opt-in + approved templates and stays inactive until
credentials exist. Create/approve templates in Meta's WhatsApp Manager and
follow current policy at https://developers.facebook.com/docs/whatsapp.
Do not use unofficial WhatsApp automation libraries or bulk unsolicited
messaging — that risks the number being banned.

## Environment variables summary

| Variable | Required | Notes |
| --- | --- | --- |
| `WHATSAPP_ACCESS_TOKEN` | Yes | Without it the webhook exits/inactive |
| `WHATSAPP_PHONE_NUMBER_ID` | Yes | From Meta API Setup |
| `WHATSAPP_APP_SECRET` | Yes | Verifies webhook signatures |
| `WHATSAPP_VERIFY_TOKEN` | Yes | You invent it; must match Meta's setting |
| `WHATSAPP_GRAPH_VERSION` | No | Default `v21.0` |
| `WHATSAPP_WEBHOOK_PORT` | No | Default `8080` |
| `DATABASE_URL` | Yes | Same Neon database as the bot |

## Verification

- [ ] `GET /healthz` healthy over HTTPS.
- [ ] Meta webhook verification succeeds ("Verify and save" passes).
- [ ] A test WhatsApp message to the number appears in webhook logs and is
      handled without errors.
- [ ] Bot still runs normally (webhook is independent; stopping it must not
      affect Discord features).

## Common failures

- **Webhook process exits immediately:** `WHATSAPP_ACCESS_TOKEN` is missing —
  by design. Set it (and the rest of the `WHATSAPP_*` set) and restart.
- **Meta verification fails:** callback URL wrong (must end with
  `/webhook/whatsapp`), verify token mismatch, or the URL is not publicly
  reachable over HTTPS. Test `/healthz` from outside your network first.
- **Signature verification errors in logs:** wrong `WHATSAPP_APP_SECRET`
  (must be the app secret of the same Meta app).
- **Messages stop after a day:** temporary access token expired. Create a
  permanent token per Meta's docs and update the env var.
- **Template messages rejected:** template not approved, wrong category, or
  missing opt-in — resolve in WhatsApp Manager per Meta policy.
