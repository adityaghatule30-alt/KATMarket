# Netlify Deployment Guide (Website Only)

The KAT Market website is a **static site** in the `website/` folder. Netlify
serves those files. That is all Netlify does in this project.

> **Netlify cannot run the bot.** There is no always-on process on Netlify,
> so `python bot.py` and its background jobs cannot live there. **Never put
> `DISCORD_TOKEN` — or any secret — on Netlify.** The website needs no
> environment variables at all. Bot hosting options:
> [HOSTING_COMPARISON.md](HOSTING_COMPARISON.md).

Repo facts: `netlify.toml` at the repo root sets the publish directory to
`website`. There is no build command — the files are published as-is.
Pricing: https://netlify.com/pricing (check current plans/limits).

## Before you deploy: set the invite URL

The website's "Add to Discord" button reads `DISCORD_INVITE_URL` from
`website/config.js`.

1. Build the invite URL in the Discord Developer Portal (scopes `bot` +
   `applications.commands`, least-privilege permissions — see
   [DISCORD_SETUP.md](DISCORD_SETUP.md)).
2. Open `website/config.js` and set:

   ```js
   window.KAT_CONFIG = {
     DISCORD_INVITE_URL: "https://discord.com/oauth2/authorize?client_id=...&scope=bot%20applications.commands&permissions=..."
   };
   ```

   (Use the exact URL the portal generated; the value above is a shape, not
   a real link.)
3. Save. Every deploy method below publishes this file as-is, so set the URL
   **before** deploying — and redeploy after changing it.

## Method A: Drag-and-drop zip (simplest, no Git needed)

Use the prepared zip **`KATMarket-netlify-site.zip`**, which contains the
site files with `index.html` at the **root of the zip** (not inside a
`website/` folder inside the zip — Netlify needs `index.html` at the top).

1. Make sure `website/config.js` has the real `DISCORD_INVITE_URL` first.
   If you edit it, rebuild the zip from the *contents* of `website/` so
   `index.html` is at the zip root.
2. Go to https://app.netlify.com and sign in.
3. Drag `KATMarket-netlify-site.zip` onto the deploy drop zone
   ("Want to deploy a new site without connecting to Git? Drag and drop…").
4. Netlify creates the site and gives you a `*.netlify.app` URL.
5. Open the URL and test: page loads, images load, invite button opens the
   Discord authorization page.

To update later: drag a fresh zip onto the site's **Deploys** page.

## Method B: GitHub-connected (auto-deploy on push)

1. Push the repo (including `website/` and `netlify.toml`) to GitHub —
   see [GITHUB_DEPLOYMENT.md](GITHUB_DEPLOYMENT.md).
2. Netlify dashboard → **Add new site → Import an existing project** →
   GitHub → choose `adityaghatule30-alt/KATMarket`.
3. Build settings:
   - **Build command:** leave **empty** (no build step).
   - **Publish directory:** `website` (already set in `netlify.toml`; if the
     UI asks, enter `website`).
4. Deploy. From now on, every push to the connected branch republishes the
   site automatically — including `website/config.js` changes.

Choose one method. If you switch from drag-and-drop to Git, do it as a new
site or reconnect properly so you don't end up updating the wrong site.

## Custom domain + HTTPS

1. Netlify site → **Domain management → Add a domain** → enter your domain.
2. Follow Netlify's DNS instructions at your registrar (either point DNS to
   Netlify or add the records Netlify shows you).
3. Wait for DNS to propagate, then Netlify provisions a free HTTPS
   certificate automatically. Confirm **HTTPS** shows as enabled and the
   site loads over `https://`.
4. Set the primary domain and enable the redirect from the `*.netlify.app`
   subdomain if you want a single canonical address.

## Environment variables: none

Do not add any env vars to the Netlify site. In particular:

- No `DISCORD_TOKEN`, no `DATABASE_URL`, no storage/AI/WhatsApp keys.
- Anything placed in a static site's config can end up visible to visitors.
  The only public value is the invite URL in `website/config.js`, which is
  meant to be public.

## Verification

- [ ] Site loads at the Netlify URL (and custom domain, if set) over HTTPS.
- [ ] All pages/images/styles load (no broken layout = missing files).
- [ ] "Add to Discord" opens Discord's authorization screen for the right
      bot, with the least-privilege permission list (no Administrator).
- [ ] After changing `DISCORD_INVITE_URL` and redeploying, the button uses
      the new link (hard-refresh to bypass cache).

## Common failures

- **404 / "Page not found" at the root:** `index.html` is not at the publish
  root. Drag-and-drop: the zip wrapped files in a folder — rebuild with
  `index.html` at zip root. Git: publish directory is not `website`.
- **Old invite link still used:** you edited `config.js` but didn't redeploy
  (drag-and-drop), or the browser cached the page — redeploy and
  hard-refresh.
- **Site updates but bot doesn't:** expected. Netlify only publishes the
  website. Bot updates go through the bot host
  ([UPDATE_GUIDE.md](UPDATE_GUIDE.md)).
- **Custom domain not working yet:** DNS propagation takes time; check the
  records match exactly what Netlify shows, and wait before changing them
  again.

## Documentation pages on the website

The deployment guides are also browsable on the website itself:
`website/docs.html` is the docs hub and `website/docs/*.html` holds one
static page per guide (sidebar + on-page contents). They are generated
locally from `docs/deployment/*.md` — Netlify still runs no build step:

```bat
python tools\build_docs_site.py
```

Run that after editing any guide, then redeploy (drag-drop zip or git
push). The generated HTML is committed, so what Netlify serves always
matches the markdown in the repo. The `/docs` URL redirects to the hub.
