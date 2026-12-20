# Launch preflight — website v2 (buildskills: launch-preflight)

Verdict: **GO for the static build; NO-GO for calling it "launched"**
until the two owner-owned blockers below are cleared. Blockers are not
downgraded; they are named with owners.

## Blockers (owner-owned)
- **BLOCK — Invite URL placeholder.** `website/config.js`
  `DISCORD_INVITE_URL: "#"`; invite buttons fall back to `#how`.
  Evidence: grep of config.js. Owner: paste real discord.gg invite,
  redeploy. Until then the conversion goal cannot convert.
- **BLOCK — Placeholder domain.** Canonical, `og:url`, `robots.txt` and
  `sitemap.xml` use `YOUR-DOMAIN.example`. Evidence: grep across
  `website/`. Owner: set Netlify/custom domain, replace placeholder in
  the four places (commented in each file), submit sitemap.
- **UNKNOWN — Live Netlify behaviour.** Not deployed by us. Redirects
  (`/docs`, `/invite`, `/commands`, `/setup`), custom-404 serving,
  headers and TLS can only be verified on Netlify. Local evidence below
  covers everything reachable without the account.

## Passed, with evidence (local, 2026-12-20)
- **Migration:** all 17 v1 pages keep identical URLs (see
  MIGRATION_MAP.md); no bulk-to-homepage redirect; aliases one hop.
- **Serving:** local HTTP server returned 200 for `/`, `/index.html`,
  `/docs.html`, `/docs/index.html`, `/docs/netlify.html`, `/404.html`,
  `/styles.css`, `/docs.css`, `/app.js`, `/config.js`, `/favicon.svg`,
  `/robots.txt`, `/sitemap.xml`; unknown path 404 (Netlify will serve
  the custom `/404.html`; verify live).
- **Internal links:** 0 broken across 17 pages; 0 missing in-page
  anchors on the homepage (scripted check).
- **SEO basics:** unique title + meta description on all 17 pages, OG/
  Twitter on homepage + docs, favicon.svg, robots.txt allowing crawl,
  sitemap.xml with 16 URLs, JSON-LD SoftwareApplication with no ratings
  or prices, 404 page `noindex`.
- **Structure/a11y:** one h1 per page, no skipped heading levels
  (sidebar pseudo-headings demoted, hub cards promoted to h2), `lang`,
  skip link, landmarks, labelled navs, no `<img>` without alt (no
  raster images at all), focus-visible ring, tap targets ≥44px,
  `prefers-reduced-motion` honoured in CSS and JS. Screen-reader and
  real-keyboard walk not performed — UNKNOWN, not PASS.
- **Contrast:** all text pairs ≥4.5:1, recorded in STYLE_TILE.md;
  v1 primary-button failure (4.23:1) fixed to 5.70:1.
- **Media/performance:** 0 raster/video assets; homepage weight
  34,755 B uncompressed (HTML 19,579 + CSS 11,372 + JS 3,095 +
  config 360 + favicon 349), budget ≤120 KB — PASS with headroom.
  Whole site 216,719 B. Zero external requests (no CDN/fonts/scripts);
  only external URLs in homepage are the placeholder canonical/OG and
  schema.org context.
- **Config:** `netlify.toml` parses (tomllib); publish=`website`, no
  build step; security + cache headers retained.
- **Content:** no lorem, no invented stats/testimonials/prices/invite;
  142-command claim verified against the live command tree in V25
  audit; product mock labelled as illustration.

## Warnings
- **WARN — OG image absent.** Cards render text-only until owner adds a
  1200×630 image and `og:image`. Deliberate: no raster asset invented.
- **WARN — Redirects need GitHub-connected deploy.** Drag-and-drop zip
  has no `netlify.toml`, so `/commands` etc. aliases won't exist there;
  internal links use real paths, so nothing breaks.

## Receipt
Checked: every page, asset, link, heading order, contrast pair, weight
and config reachable locally. Could not reach: Netlify account, real
domain/DNS/TLS, Discord invite, screen reader. Open blockers accepted
by: nobody yet — owner clears them at deploy time.

## v3 re-check (2026-12-20)
Verdict unchanged: **GO static build; NO-GO "launched"** until owner
clears invite URL + domain, plus new v3 items: replace 3 placeholder
testimonials with real permissioned reviews; verify Netlify Forms
detection + a test submission in the Netlify dashboard after deploy
(form cannot deliver from local preview, by design, and says so).
Glass contrast: card fill rgba(23,16,43,.72) over #0b0714 composites to
≈#140e25; primary/secondary text remain >10:1, warning badge >11:1,
inputs use solid --surface with --border-strong borders. Evidence for
serving/links/weights/form markup: validation run recorded in the v3
delivery report.
