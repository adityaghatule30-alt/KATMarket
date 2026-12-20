# KAT Market style tile v2 (buildskills: style-tile)

Direction: dark violet/neon gaming-market identity, kept from v1 and
systematised. Reference decoded *(inferred)*: Discord-adjacent dark UI
density + violet brand accent; "premium" here means space and restraint,
not decoration. One direction only — owner already approved the v1 look.

## Colour roles (tokens in `website/styles.css` `:root`)
Contrast measured with the WCAG relative-luminance formula at the sizes
used. Body text ≥4.5:1, large text/UI ≥3:1.

| Token | Value | Role | Contrast evidence |
|---|---|---|---|
| `--bg` | `#0b0714` | page background | — |
| `--surface` | `#17102b` | cards | — |
| `--surface-2` | `#1e1438` | raised / mock UI | — |
| `--text` | `#f4f0ff` | primary text | 17.78:1 on bg, 16.37:1 on surface |
| `--text-2` | `#c9bde8` | secondary text | 11.31:1 on bg, 10.41:1 on surface |
| `--text-3` | `#b3a6d9` | captions/meta (≥13px) | 8.89:1 on bg |
| `--accent` | `#7c3aed` | primary button bg | white label 5.70:1 |
| `--accent-hover` | `#6d28d9` | primary hover | white label 7.10:1 |
| `--accent-active` | `#5b21b6` | primary active | white label 8.98:1 |
| `--accent-text` | `#c4b5fd` | links/eyebrows on dark | 10.78:1 on bg |
| `--cyan` | `#22d3ee` | focus ring, highlights | 11.02:1 on bg |
| `--pink` | `#f0abfc` | gradient partner, badges | 11.32:1 on bg |
| `--success` | `#34d399` | verified/success | 10.36:1 on bg |
| `--warning` | `#fbbf24` | pending/warning | 11.93:1 on bg |
| `--border` | `#3b2a63` | decorative card borders only | 1.61:1 — never the sole identifier of a control |
| `--border-strong` | `#8a76c2` | control borders (secondary buttons, selects) | 5.17:1 on bg, 4.76:1 on surface |

**BLOCK fixed:** v1 primary `#8b5cf6` with white label = 4.23:1 (AA fail
at button size). `#8b5cf6` remains only inside gradients/decoration.

## Type (system stack, zero webfont weight)
`-apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif`;
mono: `ui-monospace, "Cascadia Mono", Consolas, monospace`.
Ramp: display clamp(2.4rem,6vw,4rem)/1.05/800 · h2 clamp(1.7rem,3.5vw,
2.4rem)/1.15/750 · h3 1.15rem/700 · lead 1.15rem/1.6 · body 1rem/1.65 ·
small .9rem · caption .82rem. Body measure ≤70ch for prose blocks.

## Buttons & controls
Radius: buttons/inputs 12px, cards 18px, chips 999px — consistent.
Primary: accent bg, white label, min-height 48px. Secondary: transparent,
`--border-strong` 1px, `--text` label. States: hover (darker/lift),
`:focus-visible` 3px `--cyan` outline offset 2px (never removed),
active (accent-active / translateY 0), disabled (45% opacity +
`not-allowed`, documented; no disabled buttons ship today). Tap targets
≥44px on nav, buttons, FAQ summaries, docs sidebar links.

## Surfaces & imagery
Cards: `--surface` fill + 1px `--border`; one elevation (soft violet-
tinted shadow on hero mock only). Imagery: none photographic — product
visual is pure CSS/SVG Discord-style mock (listing card + staff approval),
inline SVG icons only, no emoji UI icons, no raster assets at all.

## Motion
Character: quiet. 160ms ease transitions on interactive states only; no
scroll reveals, no counters. `prefers-reduced-motion: reduce` disables
transitions and smooth scrolling (CSS + JS both honour it).
