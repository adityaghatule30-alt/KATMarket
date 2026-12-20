# Migration map — website v1 → v2 (buildskills: migration-map)

No Search Console/analytics access exists, so every v1 URL is treated as
**must survive** (stated assumption). Inventory taken from the v1
`website/` tree and `netlify.toml` before the rebuild. Strategy: **keep
every URL identical** — v2 changes content and styling, not addresses —
plus two additive aliases. No URL redirects to the homepage as a fallback.

| Old path | New path | Type | Why |
|---|---|---|---|
| `/` (`index.html`) | `/` | keep | Homepage, rebuilt in place |
| `/docs.html` | `/docs.html` | keep | Docs hub |
| `/docs/index.html` | same | keep | Deployment overview guide |
| `/docs/hosting-comparison.html` | same | keep | Guide |
| `/docs/netlify.html` | same | keep | Guide |
| `/docs/github.html` | same | keep | Guide |
| `/docs/render.html` | same | keep | Guide |
| `/docs/railway.html` | same | keep | Guide |
| `/docs/vps.html` | same | keep | Guide |
| `/docs/discord-setup.html` | same | keep | Guide |
| `/docs/database.html` | same | keep | Guide |
| `/docs/whatsapp.html` | same | keep | Guide |
| `/docs/security.html` | same | keep | Guide |
| `/docs/backup-recovery.html` | same | keep | Guide |
| `/docs/updates.html` | same | keep | Guide |
| `/docs/windows.html` | same | keep | Guide |
| `/404.html` | same | keep | Custom 404, rebuilt |
| `/styles.css`, `/docs.css`, `/app.js`, `/config.js` | same paths | keep | Asset URLs unchanged (cache headers already set) |
| `/docs` | `/docs.html` | 302 (existing) | Short alias, unchanged |
| `/invite` | `/#how` | 302 (existing) | Until real invite URL is set |
| `/commands` | `/#commands` | 302 (new) | Shareable alias for command preview |
| `/setup` | `/#how` | 302 (new) | Shareable alias for onboarding steps |
| `/robots.txt`, `/sitemap.xml`, `/favicon.svg` | new | add | Did not exist in v1 |

Rules honoured: one hop only, no chains (aliases point at final pages),
no bulk-to-homepage, casing/trailing-slash unchanged. Redirects live in
`netlify.toml` (GitHub-connected deploys); the drag-and-drop zip has no
`netlify.toml`, so aliases only work on the GitHub method — internal
links always use real paths, so nothing breaks either way.

Post-launch check (owner, after Netlify deploy): open each URL above,
confirm 200s, confirm `/docs`, `/commands`, `/setup`, `/invite` land in
one hop, submit `sitemap.xml` once the real domain replaces the
placeholder.
