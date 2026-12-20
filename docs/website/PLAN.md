# KAT Market website v2 — plan (buildskills: website-plan)

Assumptions stated (no questionnaire/Figma/Framer inputs exist): audience,
positioning and scope are taken from the shipped product (V26, 142 slash
commands, 19 cogs) and the owner's prior direction. Anything inferred is
marked *(inferred)*; product facts are from code/audit, not marketing.

## Positioning
- **Category:** Discord marketplace bot for Grand Mobile RP communities.
- **Promise:** Staff-approved listings with private evidence and permanent
  record IDs, so a community market runs on verified posts, not screenshots
  and trust-me DMs.
- **Proof:** 142 slash commands across marketplace, security, middleman,
  events, network and economy modules; central HQ registry with permanent
  IDs (e.g. `KAT-VEH-000145`); one-click `/setup` onboarding.
- **What it is not:** not a real-money trading platform (money features are
  gated off), not affiliated with Discord or Grand Mobile, not hosted on
  Netlify (website only — the bot needs an always-on host). The site must
  therefore carry no prices, no earnings claims, no invented user counts.

## Audience & single conversion goal
Primary: Grand Mobile RP server owners/admins deciding whether to add the
bot. Secondary: members checking commands, and the owner deploying it.
**One conversion goal: invite the bot** (primary CTA on every page).
Secondary path, for people not ready: read the setup/deployment docs.
Every section either supports the invite decision or routes to docs.

## Page inventory (one job, one CTA each)
| Page | Job | CTA |
|---|---|---|
| `/` (index.html) | Explain value, prove depth, convert | Add to Discord |
| `/docs.html` + `/docs/*.html` (14 guides) | Deploy/operate without guessing | Add to Discord (header) |
| `/404.html` | Recover lost visitors | Home / Docs |
No CMS, no blog: content is product facts + generated deployment guides.
Guides are generated from `docs/deployment/*.md` by
`tools/build_docs_site.py`; editing HTML directly is a process error.

## Contradictions found in v1 and resolution
1. **Stale product story (WARN):** v1 predates V25/V26 — no central HQ
   registry/permanent IDs, no command count. Resolved: v2 states 142
   commands (verified by loading all 19 cogs) and adds a Central HQ
   section. No version number is claimed as "latest" on the page, so it
   cannot silently go stale again.
2. **Primary button contrast (BLOCK):** white on `#8b5cf6` = 4.23:1,
   fails WCAG AA for normal text. Resolved in style tile: `#7c3aed`
   (5.70:1), hover `#6d28d9` (7.10:1).
3. **Invite CTA with no invite (BLOCK for conversion, owner-owned):**
   `DISCORD_INVITE_URL` is still `"#"`; buttons fall back to `#how`.
   Kept honest — no invented invite link. Owner action in preflight.
4. **No SEO layer (WARN):** no OG/Twitter, robots, sitemap, favicon,
   canonical. Added in v2 with a clearly marked placeholder domain.
5. **Hosting honesty (kept, not a contradiction):** v1 correctly split
   Netlify (site) vs always-on bot host. Retained and sharpened.

## Scope verdict
Static rebuild only: shared tokens/CSS, homepage, 404, docs chrome via
generator, SEO files. No new pages, no framework, no build step on
Netlify — fits the drag-and-drop + GitHub-connect deploy paths already
documented. Content dependency: real invite URL and final domain, both
owner-owned and both flagged NO-GO items in launch preflight, neither
blocks shipping the static build.

## v3 (2026-12-20) — owner template structure
Owner supplied a generic business-site template; filled with real KAT
facts, no placeholders passed off as real. Section order now: header/nav
(Home/Features/About/Docs/Contact + CTA "Add KAT Market to your server")
→ hero → social-proof strip (real product facts only: 142 commands,
5 categories, 19 modules, permanent IDs; no client logos/invented stats)
→ core offerings 3-column (Staff-Approved Marketplace / KAT Network /
Central HQ Registry) + secondary row (coins+shop, security, middleman,
events, KAT AI, dashboards) → about/value proposition (private evidence,
atomic approval, permanent IDs, /setup wizard; HQ + 5-step setup retained)
→ commands preview → hosting honesty → testimonials (3 cards visibly
labelled "Placeholder — replace with a real review", bracketed names)
→ FAQ → contact (Netlify Forms name/email/message + honeypot; delivers
only when hosted on Netlify, local preview says so) → footer.
Style: dark glassmorphic cards over violet/cyan glows, #7c3aed AA accent
retained, system sans, zero external requests (no Tailwind CDN).
All v2 URLs/anchors preserved (#features #how #commands #hosting #faq
#hq; new #home #about #testimonials #contact added).
