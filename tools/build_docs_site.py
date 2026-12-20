#!/usr/bin/env python3
"""Generate static HTML docs pages for the Netlify website.

Reads docs/deployment/*.md, writes website/docs.html (hub) and
website/docs/<slug>.html (one page per guide). Plain static HTML
output — Netlify runs NO build step; run this locally after
editing a guide and commit the regenerated pages:

    python tools/build_docs_site.py

No external libraries (stdlib only), no CDN in the output.
"""
import html
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "docs" / "deployment"
OUT = ROOT / "website" / "docs"
HUB = ROOT / "website" / "docs.html"

# (markdown file, slug, short title, blurb) in reading order.
GUIDES = [
    ("README.md", "index", "Deployment overview",
     "Architecture, environment variables and the golden rules."),
    ("HOSTING_COMPARISON.md", "hosting-comparison", "Hosting comparison",
     "Netlify, Render, Railway, Docker VPS and bot-hosting.net."),
    ("NETLIFY_DEPLOYMENT.md", "netlify", "Netlify website",
     "Publish this website: drag-and-drop or GitHub-connected."),
    ("GITHUB_DEPLOYMENT.md", "github", "GitHub deployment",
     "Private repo, .gitignore, push and connect a host."),
    ("RENDER_DEPLOYMENT.md", "render", "Render",
     "Bot as a Background Worker, optional webhook web service."),
    ("RAILWAY_DEPLOYMENT.md", "railway", "Railway",
     "Persistent bot service plus optional webhook service."),
    ("VPS_DEPLOYMENT.md", "vps", "Docker VPS",
     "Ubuntu + Docker Compose + Caddy HTTPS."),
    ("DISCORD_SETUP.md", "discord-setup", "Discord app setup",
     "Intents, scopes, least-privilege permissions, invites."),
    ("DATABASE_DEPLOYMENT.md", "database", "Database & migrations",
     "Neon, backup branches and safe explicit migrations."),
    ("WHATSAPP_DEPLOYMENT.md", "whatsapp", "WhatsApp",
     "Official Meta Cloud API webhook setup."),
    ("SECURITY_DEPLOYMENT.md", "security", "Security",
     "Secrets, rotation, evidence privacy, incident response."),
    ("BACKUP_RECOVERY.md", "backup-recovery", "Backup & recovery",
     "Neon restore, object storage and disaster recovery."),
    ("UPDATE_GUIDE.md", "updates", "Updates & rollback",
     "Ship a new version safely and roll back if needed."),
    ("LOCAL_WINDOWS_SETUP.md", "windows", "Windows local setup",
     "Run the bot locally on Windows (D:\\KATMarket)."),
]
SLUGS = {g[0]: g[1] for g in GUIDES}

LOGO = """<svg width="38" height="38" viewBox="0 0 48 48" aria-hidden="true" focusable="false">
<defs><linearGradient id="logo-g" x1="0" y1="0" x2="1" y2="1">
<stop offset="0" stop-color="#8b5cf6"/><stop offset="1" stop-color="#d946ef"/>
</linearGradient></defs>
<rect x="2" y="2" width="44" height="44" rx="13" fill="url(#logo-g)"/>
<path d="M13 15l5 4a15 15 0 0 1 12 0l5-4-1.6 8.2A13 13 0 1 1 14.6 23.2L13 15z" fill="#fff"/>
<circle cx="19" cy="27" r="2" fill="#3b1470"/><circle cx="29" cy="27" r="2" fill="#3b1470"/>
<path d="M21.5 32.5q2.5 2 5 0" stroke="#3b1470" stroke-width="2" fill="none" stroke-linecap="round"/>
</svg>"""


def slugify(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "section"


def inline(text, in_docs=True):
    """Inline markdown: code, bold, italic, links. Escape first."""
    text = html.escape(text)
    # links [label](url) — url already escaped; fix &amp; in hrefs
    def link(m):
        label, url = m.group(1), m.group(2).replace("&amp;", "&")
        base = url.split("#")[0].split("/")[-1]
        if base in SLUGS and url.endswith(".md") or base in SLUGS:
            href = f"{SLUGS[base]}.html" if in_docs else f"docs/{SLUGS[base]}.html"
            return f'<a href="{href}">{label}</a>'
        if url.startswith("http://") or url.startswith("https://"):
            return (f'<a href="{html.escape(url, quote=True)}" '
                    f'target="_blank" rel="noopener noreferrer">{label}</a>')
        if url.startswith("#"):
            return f'<a href="{url}">{label}</a>'
        # Repo-relative file (e.g. ../USER_GUIDE.md): show as code text.
        return f"<code>{label}</code>"
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", link, text)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"<em>\1</em>", text)
    return text


def md_to_html(md):
    """Small, predictable markdown subset used by our guides."""
    lines = md.splitlines()
    out, toc = [], []
    i, n = 0, len(lines)
    para, lst = [], None  # lst: (tag, [items])

    def flush_para():
        if para:
            out.append("<p>" + inline(" ".join(para)) + "</p>")
            para.clear()

    def flush_list():
        nonlocal lst
        if lst:
            tag, items = lst
            out.append(f"<{tag}>" + "".join(
                f"<li>{inline(it)}</li>" for it in items) + f"</{tag}>")
            lst = None

    while i < n:
        line = lines[i]
        stripped = line.strip()
        # fenced code
        if stripped.startswith("```"):
            flush_para(); flush_list()
            lang = stripped[3:].strip()
            code = []
            i += 1
            while i < n and not lines[i].strip().startswith("```"):
                code.append(lines[i]); i += 1
            i += 1
            cls = f' class="language-{html.escape(lang)}"' if lang else ""
            out.append(f"<pre><code{cls}>"
                       + html.escape("\n".join(code)) + "</code></pre>")
            continue
        # table
        if stripped.startswith("|") and i + 1 < n and \
                re.match(r"^\|[\s:|-]+\|$", lines[i + 1].strip()):
            flush_para(); flush_list()
            def cells(row):
                return [c.strip() for c in row.strip().strip("|").split("|")]
            head = cells(line); i += 2; rows = []
            while i < n and lines[i].strip().startswith("|"):
                rows.append(cells(lines[i])); i += 1
            thead = "".join(f"<th>{inline(c)}</th>" for c in head)
            body = "".join("<tr>" + "".join(
                f"<td>{inline(c)}</td>" for c in r) + "</tr>" for r in rows)
            out.append(f'<div class="table-wrap"><table><thead><tr>{thead}'
                       f"</tr></thead><tbody>{body}</tbody></table></div>")
            continue
        # heading
        m = re.match(r"^(#{1,4})\s+(.*)$", stripped)
        if m:
            flush_para(); flush_list()
            level, text = len(m.group(1)), m.group(2).strip()
            hid = slugify(re.sub(r"[*`]", "", text))
            if level == 2:
                toc.append((hid, re.sub(r"[*`]", "", text)))
            out.append(f'<h{level} id="{hid}">{inline(text)}</h{level}>')
            i += 1
            continue
        if stripped in ("---", "***", "___"):
            flush_para(); flush_list(); out.append("<hr>"); i += 1; continue
        if stripped.startswith(">"):
            flush_para(); flush_list()
            quote = []
            while i < n and lines[i].strip().startswith(">"):
                quote.append(lines[i].strip().lstrip(">").strip()); i += 1
            out.append("<blockquote><p>"
                       + inline(" ".join(quote)) + "</p></blockquote>")
            continue
        m = re.match(r"^[-*]\s+(.*)$", stripped)
        if m:
            flush_para()
            if not lst or lst[0] != "ul":
                flush_list(); lst = ("ul", [])
            lst[1].append(m.group(1)); i += 1; continue
        m = re.match(r"^\d+[.)]\s+(.*)$", stripped)
        if m:
            flush_para()
            if not lst or lst[0] != "ol":
                flush_list(); lst = ("ol", [])
            lst[1].append(m.group(1)); i += 1; continue
        if not stripped:
            flush_para(); flush_list(); i += 1; continue
        # continuation of a list item (indented wrap)
        if lst and line.startswith(("  ", "\t")):
            lst[1][-1] += " " + stripped; i += 1; continue
        para.append(stripped); i += 1
    flush_para(); flush_list()
    return "\n".join(out), toc


def sidebar(active_slug, prefix):
    items = []
    for _f, slug, title, _b in GUIDES:
        cur = ' aria-current="page" class="active"' if slug == active_slug else ""
        items.append(f'<li><a href="{prefix}{slug}.html"{cur}>{title}</a></li>')
    return ('<nav class="docs-side" aria-label="Documentation">'
            "<p class=\"docs-side-title\">Deployment docs</p><ul>" + "".join(items) + "</ul></nav>")


def page(title, description, body, active_slug, prefix, root_prefix):
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)} — KAT Market Docs</title>
<meta name="description" content="{html.escape(description)}">
<meta name="theme-color" content="#0b0714">
<meta property="og:type" content="article">
<meta property="og:site_name" content="KAT Market">
<meta property="og:title" content="{html.escape(title)} — KAT Market Docs">
<meta property="og:description" content="{html.escape(description)}">
<meta name="twitter:card" content="summary">
<link rel="icon" href="{root_prefix}favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="{root_prefix}styles.css">
<link rel="stylesheet" href="{root_prefix}docs.css">
</head>
<body>
<a class="skip-link" href="#main">Skip to main content</a>
<header class="site-header">
  <div class="wrap nav-bar">
    <a class="logo" href="{root_prefix}index.html" aria-label="KAT Market home">
      {LOGO}<span>KAT <em>Market</em></span>
    </a>
    <button class="nav-toggle" type="button" aria-expanded="false" aria-controls="primary-nav" aria-label="Toggle navigation menu">Menu</button>
    <nav class="primary-nav" id="primary-nav" aria-label="Primary">
      <a href="{root_prefix}index.html#features">Features</a>
      <a href="{root_prefix}index.html#how">How it works</a>
      <a href="{root_prefix}index.html#commands">Commands</a>
      <a href="{root_prefix}index.html#hosting">Hosting</a>
      <a href="{root_prefix}docs.html" aria-current="page">Docs</a>
      <a href="{root_prefix}index.html#faq">FAQ</a>
      <a class="btn btn-primary btn-small js-invite" href="{root_prefix}index.html#how">Add to Discord</a>
    </nav>
  </div>
</header>
<main id="main" class="wrap docs-layout">
{sidebar(active_slug, prefix)}
{body}
</main>
<footer class="docs-footer wrap">
  <p>KAT Market documentation — website on Netlify, bot on an always-on host, data on Neon.
  Not affiliated with Discord or Grand Mobile.</p>
</footer>
<script src="{root_prefix}config.js"></script>
<script src="{root_prefix}app.js"></script>
</body>
</html>
"""


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    written = []
    for fname, slug, title, blurb in GUIDES:
        src = SRC / fname
        if not src.exists():
            print(f"SKIP missing {src}")
            continue
        body_html, toc = md_to_html(src.read_text(encoding="utf-8"))
        toc_html = ""
        if toc:
            toc_html = ('<nav class="docs-toc" aria-label="On this page">'
                        "<p class=\"docs-side-title\">On this page</p><ul>" + "".join(
                            f'<li><a href="#{hid}">{html.escape(t)}</a></li>'
                            for hid, t in toc) + "</ul></nav>")
        body = (f'<article class="docs-article">{body_html}</article>'
                + toc_html)
        doc = page(title, blurb, body, slug, prefix="", root_prefix="../")
        (OUT / f"{slug}.html").write_text(doc, encoding="utf-8")
        written.append(slug)
    cards = "".join(
        f'<a class="card docs-card" href="docs/{slug}.html">'
        f"<h2>{title}</h2><p>{blurb}</p></a>"
        for _f, slug, title, blurb in GUIDES)
    hub_body = (
        '<article class="docs-article"><p class="eyebrow">Documentation</p>'
        "<h1>Hosting &amp; deployment docs</h1>"
        "<p class=\"lead\">Everything needed to host KAT Market: this "
        "website on Netlify, the Discord bot on an always-on host "
        "(Render, Railway, Docker VPS or bot-hosting.net), and data on "
        "Neon. Start with the overview, then follow your host's guide.</p>"
        f'<div class="grid grid-3 docs-grid">{cards}</div></article>')
    HUB.write_text(page("Deployment docs",
                        "KAT Market hosting and deployment documentation.",
                        hub_body, active_slug="", prefix="docs/",
                        root_prefix=""), encoding="utf-8")
    print("wrote docs.html +", ", ".join(written))


if __name__ == "__main__":
    main()
