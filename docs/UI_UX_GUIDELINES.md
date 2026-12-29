# Ephor UI/UX Design System & Guidelines

This document defines the official visual identity, component grammar, and UX standards for **Ephor** — covering both the **100% Offline Self-Hosted SPA** (`frontend/`) and the **Public Documentation & Live Demo Portal** (`site/`).

Every new feature, tab, modal, or visual change **must** adhere to these guidelines before being approved in Pull Requests.

---

## 1. Core Pillars

1. **Modernity:** Refined, industry-standard *Liquid Glass* aesthetic crafted for modern engineering platforms — never flat unstyled boxes, never noisy neon clutter.
2. **Elegance:** *Less, but better.* Every border, shadow, and highlight must earn its place. Reserve bright color strictly for primary calls-to-action and semantic states.
3. **Cohesion:** Identical geometry, spacing, elevation, and typographic rhythm across every tab, table, button, input, and code block.

---

## 2. Typography

| Surface | Sans-Serif Stack | Monospace Stack |
| :--- | :--- | :--- |
| **Offline SPA (`frontend/`)** | `-apple-system, BlinkMacSystemFont, "SF Pro Text", "SF Pro Display", "Inter", "Segoe UI", Roboto, sans-serif` *(Zero External CDN)* | `ui-monospace, "SF Mono", "JetBrains Mono", SFMono-Regular, Menlo, Monaco, Consolas, monospace` |
| **GitHub Pages (`site/`)** | `"Inter"` (weights `400, 500, 600, 700`) + system fallback | `"JetBrains Mono"` (weights `400, 500`) + system fallback |

### Typographic Rules
- Enable clean optical alternates: `font-feature-settings: "cv02", "cv03", "cv04", "cv11";` and `-webkit-font-smoothing: antialiased;`.
- **Headings (`h1`, `h2`, `.card-title`):** `font-weight: 600–700`, tight negative tracking (`-0.02em` to `-0.035em`).
- **Body & Controls:** `13px–13.5px`, `line-height: 1.55`, `font-weight: 400` (prose) / `500` (labels, buttons, inactive tabs).
- **Table Headers (`th`):** `11px`, `uppercase`, `letter-spacing: 0.055em`, `font-weight: 600`, `--fg-muted`.
- **Technical Identifiers (`code`, `.badge`, UIDs, slugs, YAML/JSON):** Always monospace (`11px–12px`).

---

## 3. Liquid Glass Surface Hierarchy & Tokens

Glassmorphism only works when **translucent surfaces sit over a subtle, organic ambient light field** and use **specular top highlights** to separate layers cleanly.

### Surface Layers
- **Layer 0 — Ambient Canvas (`body`):** Deep slate/obsidian (`#070b13` dark) or airy pearl (`#eef2f7` light) with soft, fixed multi-point radial gradients (`blue` + `sky` only — **no purple/violet on dark**).
- **Layer 1 — Liquid Glass Card (`.card`, `.hero`):**
  - Subtle directional glass sheen (`--glass-bg`: `linear-gradient(165deg, ...)`).
  - `backdrop-filter: blur(28px) saturate(180%)` (with `-webkit-backdrop-filter`).
  - Crisp `1px` glass border (`--border-glass`) + top specular rim (`inset 0 1px 0 ...`).
- **Layer 2 — Recessed Glass Tracks (`.tabs-bar`, `.subtab-bar`, `.nav-links`):**
  - Slightly darker recessed well (`--track-bg`) holding elevated active glass blades (`--track-active` + `--shadow-seg`).
- **Layer 3 — Smoked Obsidian Code Panes (`pre.code-out`, `pre.code-block`, `textarea.code`):**
  - High-contrast dark translucent slate (`rgba(11, 16, 28, 0.90)`) with subtle hairline border and thin translucent scrollbars.

### Geometry & Motion Tokens

| Element | Border Radius | Height / Padding |
| :--- | :--- | :--- |
| Cards (`.card`) | `16px` (`--radius-card`) | `20px 22px` |
| Hero (`.hero`) | `20px` | `40px 34px` |
| Buttons, Inputs, Selects | `10px` (`--radius-control`) | `36px` (`31–32px` for `.btn-sm`) |
| Segmented Active Blade | `8px` (`--radius-seg`) | `6px–7px` vertical |
| Technical Micro-Chips (`.badge`) | `6px` (`--radius-chip`) | `2px 8px` |
| Transition Curve | — | `cubic-bezier(0.22, 1, 0.36, 1)` (`160–220ms`) |

---

## 4. Navigation & Visual Hierarchy (Anti-"Pill Soup" Rule)

Never put competing bright blue buttons across multiple navigation tiers. Ephor enforces a strict **3-tier visual hierarchy**:

1. **Topbar (`.topbar`):** Frosted glass bar with a clean `1px` hairline bottom border (**no thick colored bottom stripe**). Active nav links use a neutral elevated glass blade inside a recessed track.
2. **Primary Module Tabs (`.nav-tabs` / `.tabs-bar`):** Industry-standard segmented control — inactive items are muted text; the active module is a neutral elevated frosted blade (`--track-active`) with crisp text.
3. **Sub-Mode Bar (`.subtab-bar` / `.subtabs-bar`):** Compact secondary track; active sub-mode uses a subtle tonal tint (`--primary-soft`) instead of a solid saturated fill.
4. **Primary Action Button (`.btn-primary`):** The **only** element in a card/section with a solid sapphire gradient (`#3b82f6` → `#2563eb`). Secondary actions (`.btn`) must use translucent glass surfaces.

---

## 5. Component Standards

### Buttons
- All buttons in a toolbar must share the exact same height (`36px` default, `31–32px` `.btn-sm`) and `white-space: nowrap`.
- Hover applies a subtle `-0.5px` lift and elevated specular border; disabled state uses `opacity: 0.42` + `cursor: not-allowed`.

### Inputs, Selects & File Pickers
- Inputs and `<select>` fields must match button heights (`min-height: 36px`) and use a soft `3px` blue focus ring (`rgba(59, 130, 246, 0.16)`).
- **Mandatory File Picker Styling:** Raw unstyled browser `<input type="file">` buttons are strictly forbidden. Always style `input[type="file"]::file-selector-button` to match the frosted glass button grammar.

### Technical Micro-Chips (`.badge`)
- Use `6px` radius, `11px` monospace font, `white-space: nowrap`, and subtle semantic tint + `1px` matching border (`badge-ok`, `badge-warn`, `badge-err`, `badge-info`/`badge-primary`, `badge-neutral`).
- When stacking multiple chips in a table cell (e.g., `Dash:` + `Pack:`), wrap them in `display: flex; flex-direction: column; align-items: flex-start; gap: 4px;` so chips never wrap into awkward multi-line blocks.

### Scrollbars
- Always style scrollbars with thin translucent thumbs (`scrollbar-width: thin` + `::-webkit-scrollbar` `7px` rounded translucent trackless thumb) so dark code blocks never display harsh default OS scrollbars.

---

## 6. Hard Anti-Patterns (Reject in Code Review)

- **No "Pill Soup":** Never stack multiple rows of saturated `999px` blue pills.
- **No Purple/Violet on Dark:** Keep ambient gradients and accents in sapphire blue, ice cyan, and slate.
- **No Neon/Glowing Borders:** Use `1px` hairline translucent borders + subtle top specular inset highlights only.
- **No Native Unstyled Controls:** Never leave default white file-upload buttons or thick gray OS scrollbars visible.
- **No External CDNs in `frontend/`:** The self-hosted SPA (`frontend/`) must remain **100% offline / air-gap compatible** (Google Fonts are allowed only in `site/` for GitHub Pages).
- **No Stale Asset Caching:** Whenever `frontend/css/app.min.css`, `frontend/js/app.js`, or `site/assets/style.css` changes, increment the cache-busting query string (`?v=N`) in the referencing HTML files.

---

## 7. Performance & Fluid Motion Standards (60/120fps Glass)

Liquid Glass interfaces become sluggish if CSS blur passes or full-viewport repaints are triggered during scroll. Every UI change **must** follow these rules:

- **Fixed GPU Backdrop Layer (`body::before`):** Never use `background-attachment: fixed` on `body` (forces full-viewport repaints on scroll). Render the ambient mesh gradient on a dedicated `body::before { position: fixed; inset: 0; z-index: -1; transform: translateZ(0); }` compositor layer.
- **Single-Pass Blur Only (No Nested `backdrop-filter`):** Apply `backdrop-filter: blur(16px–18px) saturate(155–165%)` strictly on primary glass shells (`.topbar`, `.nav-tabs`, `.hero`, `.card`, `.sticky-pr-bar`, `.toast`). Never add redundant `backdrop-filter` to inner children (`.btn`, `.badge`, `pre.code-block`, `.tabs-bar`) inside a glass card.
- **Layout Containment & Compositor-Only Hover:** Add `contain: layout style;` on `.card` and `.hero`. Never animate `box-shadow` on card `:hover` — animate only GPU-composited properties (`transform`, `opacity`, `border-color`, `background-color`).
- **Fluid Panel & Control Motion:**
  - Use the spring-like deceleration curve `--ease-spring: cubic-bezier(0.16, 1, 0.3, 1)` (`180–280ms`).
  - Tab/panel switches must enter via `@keyframes ephorPanelIn` (`translate3d(0, 8px, 0) scale(0.996)` → identity) instead of hard 0ms `display: none` cuts.
  - Buttons and segmented tabs provide subtle tactile press feedback (`:active { transform: scale(0.97); }`).
  - Respect `@media (prefers-reduced-motion: reduce)` and `@media (prefers-reduced-transparency: reduce)`.

---

## 8. Accessibility & PR Checklist

Before requesting review on any UI/UX PR:
- [ ] Contrast meets WCAG AA in both Light and Dark modes (where applicable).
- [ ] `@media (prefers-reduced-transparency: reduce)` and `@media (prefers-reduced-motion: reduce)` fallbacks remain intact.
- [ ] No `background-attachment: fixed` and no nested `backdrop-filter` inside cards.
- [ ] Tested at desktop (`1440×900`) and narrow/mobile (`< 920px`) breakpoints with zero horizontal page overflow.
- [ ] All dynamic strings inserted into DOM are escaped via `esc()`.
- [ ] Both `frontend/` (offline SPA) and `site/demo.html` (GitHub Pages Live UI Demo) remain visually and functionally in sync.
- [ ] Cache-busting `?v=N` query param incremented on updated CSS/JS assets.
