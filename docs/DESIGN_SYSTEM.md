# FootRealm — Design System (v6 "Playmaker" direction)

This is the locked visual direction for FootRealm's web frontend. It replaces any earlier lime/pink version. Paste this whole file into Claude Code (or reference it in `CLAUDE.md`) before asking it to build or restyle any screen — it removes the guesswork that produces generic-looking UI.

Reference mockups: desktop web only (1440×960 frames), not mobile.

---

## 1. Color tokens

Define these as CSS custom properties on the app root and never hardcode hex values in components.

```css
:root {
  --ink: #FFFFFF;              /* primary text */
  --ink-soft: #8FA08B;         /* secondary text, labels, muted body copy */
  --ink-faint: #565F53;        /* tertiary text, timestamps, disabled */

  --bg: #0D120D;               /* app background — near-black, green-tinted */
  --surface: #151B14;          /* cards, panels, nav bar surfaces */
  --surface-2: #1B221A;        /* nested surfaces — input fields, track backgrounds, hover */
  --line: #262E24;             /* all borders/dividers */

  --green: #3ECF8E;            /* primary accent — mint green */
  --green-soft: rgba(62, 207, 142, 0.14);   /* tinted backgrounds/badges */
  --gold: #C9A227;             /* secondary accent — amber/gold */
  --gold-soft: rgba(201, 162, 39, 0.14);

  --blue: #3B9EFF;             /* tertiary accent, sparingly — used for a factor icon, a DM avatar */
}
```

Rules:
- The top nav bar is pure `#000` (not `--bg`), giving one darker band above the green-tinted body — every screen does this.
- `--green` = primary action color, "yours"/"home"/positive. `--gold` = secondary/away/highlight-ring color. Never swap their roles.
- Text on a filled `--green` surface (active pills, chat bubbles, buttons) is `#06110B`, not white — the near-black background color, for contrast.
- Loss/negative states use a distinct red `#C0392B` (reserved — gold is never used for "bad").
- Draws / neutral states use `--ink-faint`.

## 2. Typography

Three families, each with one job:

```css
--font-body: "Inter", -apple-system, "Segoe UI", Helvetica, Arial, sans-serif;
--font-display: "Barlow Condensed", "Arial Narrow", Helvetica, sans-serif; /* condensed, weight 800, uppercase */
--font-mono: "IBM Plex Mono", monospace; /* data, timestamps, AI grounding tags */
```

- **Inter** — all body text, labels, chat messages, stats.
- **Barlow Condensed (800, uppercase)** — the wordmark ("FOOTREALM"), team crest initials (ARS/CHE), stacked score digits' section titles. Apply via a `.cond` utility class combining `font-family`, `font-weight: 800`, `text-transform: uppercase`.
- **IBM Plex Mono** — anything that's a live data value: kickoff times ("19:30"), AI-chat grounding tags ("Live · Win-Probability · updated 12s ago"), spec labels.

Scale in use: 64px hero score → 52px/42px large stats → 24-26px section headers → 14-16px body → 11-13px labels → 9-10.5px micro (badges/timestamps).

## 3. Spacing, radius, borders

- Card/panel radius: **10–14px** (`10px` small tiles, `12px` widgets, `14px` hero cards).
- Pills/badges/avatars: fully round (`border-radius: 50%` or `20px`+ for pill shape).
- Borders are always `1px solid var(--line)` — never a heavier border except an intentional accent (`border-left: 3px solid var(--green)` on a highlighted hero card).
- Nav bars: `56–64px` tall, `1px solid var(--line)` bottom border, horizontal padding `32–40px`.
- Desktop frame gutter: `24–40px` outer padding; sidebar/dock widths are fixed (`308px` stats sidebar, `420px` AI chat dock, `320px` chat list).

## 4. Core components

### Crest / avatar badge
Every team crest is a plain circle, never a photo or complex logo — keeps it systematic and lightweight:

```html
<svg width="46" height="46" viewBox="0 0 40 40">
  <circle cx="20" cy="20" r="19" fill="#151B14" stroke="#C9A227" stroke-width="2"/>
  <text x="20" y="25" text-anchor="middle"
        font-family="Barlow Condensed, Arial Narrow, sans-serif"
        font-weight="800" font-size="11" fill="#fff">ARS</text>
</svg>
```
`fill = --surface`, `stroke = --gold`, initials in condensed 800 white text. Scales from 20px (table rows) to 64px (hero matchup).

### Brand mark (football icon)
A circular ring (`--gold`, 2–3px) containing an SVG pentagon-and-spokes glyph. **The circular boundary stroke around the pentagon is required** — without it, it reads as a star, not a ball:

```html
<svg viewBox="0 0 100 100">
  <circle cx="50" cy="50" r="44" fill="none" stroke="#FFFFFF" stroke-width="3"/>
  <polygon points="50,37 62.36,45.98 57.64,60.52 42.36,60.52 37.64,45.98" fill="#FFFFFF"/>
  <line x1="50" y1="37" x2="50" y2="7" stroke="#FFFFFF" stroke-width="4" stroke-linecap="round"/>
  <line x1="62.36" y1="45.98" x2="90" y2="37" stroke="#FFFFFF" stroke-width="4" stroke-linecap="round"/>
  <line x1="57.64" y1="60.52" x2="75" y2="84" stroke="#FFFFFF" stroke-width="4" stroke-linecap="round"/>
  <line x1="42.36" y1="60.52" x2="25" y2="84" stroke="#FFFFFF" stroke-width="4" stroke-linecap="round"/>
  <line x1="37.64" y1="45.98" x2="10" y2="37" stroke="#FFFFFF" stroke-width="4" stroke-linecap="round"/>
</svg>
```
Wrap it in a circle div: `border: 2–3px solid var(--gold); border-radius: 50%; background: var(--bg)`.

### Wordmark
"FOOTREALM" — always condensed caps, never mixed case:
```css
.cond { font-family: "Barlow Condensed", "Arial Narrow", Helvetica, sans-serif; font-weight: 800; text-transform: uppercase; }
```

### Top navigation bar
`height: 56–64px; background: #000; border-bottom: 1px solid var(--line);` — wordmark on the left, nav links center (active link = `--green` text + `--green` 2px bottom border underline), search icon + avatar on the right (both circular, gold-ring for search icon, green-ring for user avatar).

### Filter pills
```css
.filter { padding: 8px 18px; border-radius: 20px; font-size: 12px; font-weight: 700;
          text-transform: uppercase; letter-spacing: 0.04em; color: var(--ink-soft); border: 1px solid var(--line); }
.filter.active { background: var(--green); color: #06110B; border-color: var(--green); }
```
An "outline active" variant (green text/border, transparent fill) is used for a secondary-selected state.

### Live match hero card
The signature component — reused (in different sizes) on the dashboard and predictions screens:
- `background: var(--surface); border: 1px solid var(--line); border-radius: 14px;` — optionally `border-left: 3px solid var(--green)` when it's the "you are here" focal card.
- Top row: `LIVE · 67'` tag (green dot + green bold uppercase text) left, competition label (`--ink-soft`, uppercase, 11px) right.
- Middle: two circular crests flanking a large score (`52–64px`, weight 800).
- **Win-probability bar**: a single flex track split into two colored segments (green = home %, gold = away %), with percentage labels above (green text left, gold text right) and a caption below in `--ink-faint` ("win probability · updated on last goal").

```html
<div class="prob">
  <div class="prob-labels"><span style="color:var(--green)">ARS 71%</span><span style="color:var(--gold)">CHE 29%</span></div>
  <div class="prob-track" style="display:flex;height:8px;border-radius:4px;background:var(--surface-2);overflow:hidden;">
    <div style="width:71%;background:var(--green);"></div>
    <div style="width:29%;background:var(--gold);"></div>
  </div>
  <div class="prob-caption">win probability · updated on last goal</div>
</div>
```

### Match stat bars (comparison rows)
Same split-bar pattern as win-probability but horizontal, value-labeled on both ends: `[64%] [=====green====gold==] [36%]`, with a centered uppercase micro-label underneath ("Possession", "Shots", "Corners").

### Sidebar widgets
`background: var(--surface); border: 1px solid var(--line); border-radius: 12px; padding: 18px;` — a widget title row (uppercase 12px `--ink-soft` label + optional "See all ›" link in `--ink-faint`), then stacked rows (`1px solid var(--line)` dividers, last child no border). Numeric/points values always in `--green`.

The **Playmaker AI widget** variant gets a green-tinted gradient background (`linear-gradient(180deg, rgba(62,207,142,0.08), transparent)`) and a `rgba(62,207,142,0.3)` border, with body text `--ink-soft` and inline bold spans in `--green` for the key stat.

### AI chat dock (Playmaker)
Fixed-width right-hand panel (`420px`), `background: var(--surface); border-left: 1px solid var(--line)`:
- Header: gold-ring circular icon (⌘ glyph) + condensed-caps "PLAYMAKER" title + small `--ink-soft` subtitle ("ask anything about football").
- User messages: solid `--green` bubble, `#06110B` text, bold, `border-bottom-right-radius: 3px`, right-aligned.
- Bot messages: `--surface-2` bubble, `--ink` text, `border-bottom-left-radius: 3px`, left-aligned, preceded by a small gold-ring circular avatar (⌘).
- **Grounding tags** below a bot bubble — this is the signature AI-trust pattern, always monospace with a small green dot:
```html
<span class="tag" style="font-family:'IBM Plex Mono',monospace;font-size:10px;color:var(--ink-soft);display:flex;align-items:center;gap:5px;">
  <span style="width:5px;height:5px;border-radius:50%;background:var(--green);"></span>
  Live · Win-Probability · updated 12s ago
</span>
```
A source-citation variant swaps the dot for an emoji icon (e.g. `📖 Stats knowledge base`) — no dot in that case.
- Typing indicator: three small `--ink-faint` dots.
- Input bar: pill-shaped input (`border-radius: 20px; background: var(--surface-2)`) + circular green send button (`↑` glyph, `#06110B` icon color).

### Fixture / table list rows
Plain rows separated by `1px solid var(--line)` (no border on `:last-child`). Team code in bold `--ink-soft` (3-letter, e.g. "MUN"), score in bold white next to it. Finished matches show `FT` in `--ink-faint`; upcoming matches show the kickoff time in **gold, monospace** (e.g. `19:30`).

### Chat / community list (club chat screen)
Left rail `320px`, `background: var(--surface)`. Tab toggle ("Communities" / "Direct Messages") — active tab gets `--green-soft` background + `--green` text, pill-shaped. List items: circular crest or colored-initial avatar, name + relative timestamp top row, message preview truncated below, unread count badge in solid `--gold` (dark text) when present. A DM presence dot is a small `--green` circle with a `--surface` ring border.

System/event messages (e.g. a goal notification) render as a centered pill: `background: var(--green-soft); border: 1px solid rgba(62,207,142,0.35); color: var(--green);` — fully rounded, icon + bold text.

## 5. Layout conventions

- Desktop frame: **1440×960** for full app screens, flex-column root (`display:flex; flex-direction:column; overflow:hidden`).
- Standard structure: top nav (fixed height) → optional sub-nav/tabs/scorebar band → flexible body (`flex:1; overflow:hidden`) that itself splits into a scrollable main column + a fixed-width side panel (sidebar or chat dock).
- Body padding: `24–40px` sides, `18–30px` top/bottom.
- Two-column layouts (main + side) use a `gap: 18–24px` between columns.

## 6. What this is matched to

This palette and component set was matched to a reference design called "Playmaker" (AI football chat) and "FootRealm" (live scores) — dark near-black/green base, mint-green primary + gold secondary two-accent system, monospace data/grounding typography, condensed-caps wordmark. All screens are **desktop/web**, not mobile.

## 7. How to prompt Claude Code with this

Paste this whole file (or point at its path) and say something like:

> "Build the `<screen name>` screen for FootRealm using the attached DESIGN_SYSTEM.md exactly — same color tokens, same component patterns (crest badges, win-probability bar, filter pills, sidebar widgets). Don't invent new colors or a different visual style. This is a desktop web layout, 1440px wide."

For a new/unlisted component, tell it explicitly: "extend the existing token set and component patterns in DESIGN_SYSTEM.md rather than introducing something new."

## 8. Explicitly rejected

- The earlier lime-green (#D6FF3F) / hot-pink (#FF2D78) / pure-black palette — **superseded**, do not use.
- Mixed-case "FootRealm" wordmark styling — replaced with condensed all-caps "FOOTREALM".
- Any mobile-app-shaped layout (phone frames, bottom tab bars) — this system is desktop/web only.
- Photo-based team crests/logos — use the circle + initials + gold ring pattern instead.
- Flat single-color probability/stat bars — always split two-tone (green vs gold) to show a comparison.

---

## 9. Implementation notes (FootRealm frontend, applied 2026-09-14)

How this spec maps onto FootRealm's actual pages, and where the implementation deliberately extends the spec for a real 3-outcome (home/draw/away) sport rather than the 2-way reference mockups:

- **Design tokens**: `frontend/src/index.css` `:root` — implemented verbatim, plus `--on-green: #06110B` (named, since the spec uses it inline repeatedly) and `--red: #C0392B`.
- **Fonts**: loaded via Google Fonts in `frontend/index.html` (Inter 400/500/600/700, Barlow Condensed 700/800, IBM Plex Mono 400/500).
- **Components**: `frontend/src/components/{BrandMark,Avatar}.tsx` — `BrandMark`/`Wordmark` per §4, `Avatar` implements the crest pattern generically (used for both team crests, gold ring, and user/DM avatars, green ring — matching the top-nav spec's "gold-ring for search icon, green-ring for user avatar").
- **Win-probability bar**: extended to **three** segments (home/draw/away — green/`--ink-faint`/gold) since FootRealm's model always predicts a draw probability too, not just a two-way split. The spec's home-vs-away two-tone pattern is preserved exactly for anything genuinely two-way.
- **"Playmaker" branding**: adopted as chatbot-service's in-app display name (nav label + dock header), since the spec ties this exact component design to that identity. `POST /chatbot/query`'s API contract is unchanged — this is presentation-only.
- **Grounding tags**: removed from the rendered UI (the "Cached"/"Knowledge base · N sources" line under each bot bubble was dropped per user request) — `cached`/`sourceCount` are still tracked in frontend state but no longer displayed. While a response is pending, the bubble instead shows a rotating football-themed "thinking" phrase (`THINKING_WORDS` in `ChatbotPage.tsx`) rather than sitting blank.
- **Chat / community list**: implemented without the literal "Communities"/"Direct Messages" tab toggle — FootRealm's rooms are already typed (match/club/dm) and listed together with a type icon (⚽/🏟️) prefix, which serves the same at-a-glance purpose without an extra control.
- **Mobile**: per §8, no mobile-app-shaped layout was built. Narrower viewports degrade gracefully (panels stack to one column, the top nav's link row scrolls horizontally / tightens below 600px) rather than switching to a different paradigm.
- **Fixture rows — grouped by league, horizontal**: extends "Fixture / table list rows" (§4) — since `Team`/`Competition` only ever carry a `name` (no logo/crest asset exists), each match's competition name is used as a `.league-header` label grouping its fixtures, and each row lays out as a single horizontal line (crest — team — score — team — crest via the existing `Avatar` component, `size="sm"`) instead of stacking home/away team names vertically, with the live-dot/FT meta as a second, right-aligned line.
- **Match detail — facts panel + events timeline**: extends the "Live match hero card" (§4) with two additional `.panel` sections below it, both backed by data the API already returns (no invented venue/referee/lineup fields, since those don't exist in the DB): a **match-facts panel** (competition, formatted kickoff date/time, status) and a **match-events timeline** (`GET /matches/{id}/events`) — each row left-bordered in an event-type accent color (green = goal, gold = card, red = half/full-time) with the minute, event label, and any team/scorer/card/substitution detail the event's payload carries. The detail page now also seeds itself via REST on open (`GET /matches/{id}`, `GET /winprob/{id}/current`) rather than waiting on the first WebSocket push, so it's never blank on load.
