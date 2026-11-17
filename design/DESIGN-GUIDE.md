# Petra Consulting AI: Design Guide

Every screen in Petra Consulting AI must follow this guide. The app is part of the Petra brand, so it copies the firm website (the `petra-consulting` folder next to this project) exactly. The one difference: everything is a darker version of the website.

If a screen needs something this guide does not cover, look at the website first and copy it. If the website does not have it either, ask the owner before inventing something new.

Source files on the website, for reference:

- `src/index.css`: colors, fonts, buttons, section labels
- `src/components/Header.css`: logo
- `src/components/Hero.css`: background gradient and grid, stats bar
- `src/components/Services.css`: cards, icons
- `src/components/WhyChoose.css`: small cards, quote box
- `src/components/Founder.css`: tags

---

## 0. After dark (the current app look, read this first)

The app is the Petra brand **after dark**: the same identity as the website (logo, fonts, gold section lines, status colors, orb characters, buttons, writing rules), with a near-black, glass treatment. Where this section and a later section disagree on a color, background, card, sidebar, or motion, **this section wins**. Everything else in this guide still applies as written.

**Colors**

| Name | Value | Use |
|---|---|---|
| ink | `#05080f` | Page background (near-black) |
| bg-gradient | `#05080f` to `#060b16` to `#08111f`, top to bottom | Whole-page background |
| glass | `rgba(16, 26, 46, 0.55)` | Cards, stats bar, tables, chat |
| glass-strong | `rgba(18, 30, 54, 0.78)` | Modals and toasts |
| glass-edge | `rgba(255,255,255,0.07)` | Borders on glass |
| glass-shine | `rgba(255,255,255,0.06)` | The inner highlight on the top edge of glass |
| sidebar | `rgba(6, 10, 20, 0.72)` with blur | Sidebar |

Status colors, text colors, gold, teal, and blues are unchanged (section 3).

**Background:** the gradient above, plus two large, very soft, still glows far behind the content: navy (`rgba(27,58,107,0.55)`) at the top left and gold (`rgba(201,168,76,0.12)`) at the bottom right, both blurred 90 px. The website grid stays, at 1.8% opacity. The background never moves on its own.

**Glass panels (replaces solid cards):** `glass` fill, `backdrop-filter: blur(18px) saturate(140%)`, a 1 px `glass-edge` border, 16 px corners, `box-shadow: inset 0 1px 0 glass-shine, 0 24px 48px rgba(0,0,0,0.45)`. The colored top stripe becomes a **1 px glowing line**: a gradient of the stripe color that fades out at both ends, with a soft glow of the same color. Hover lift stays.

**Sidebar:** 220 px wide. Each client is a small orb (18 px, no face) in its stage color, then the client's name with its stage in small muted text. The firm overview link has a small Master orb with a thin gold outline. The reviewer's name sits in a small row at the bottom.

**Motion (adds to section 11):**

| Effect | Where | Settings |
|---|---|---|
| Cross-fade | Changing page (overview or a client) | Old page fades out in 0.14s |
| Rise in | Each section of a page | Up 16 px and fade in over 0.55s, 60 ms apart, in order |
| Eyes follow the mouse | Every orb with a face | Up to 5 units in the orb's drawing, easing 0.25s |
| Lean in | Hovering an agent | Orb grows 7% and brightens 15% |
| Status pulse | An orb whose status just changed | A ring in the status color expands and fades twice (1.1s) |
| Thinking rings | Lead or Master answering | Ring turns faster and turns light blue |
| Rolling numbers | Stats that change | Roll to the new value over 0.7s, with a brief gold glow |
| New rows | Review rows and log lines that just appeared | Slide in and glow gold, fading over 1.6s |
| Row leaves | An approved review row | Slides right and fades out (0.35s) |

All motion turns off with the computer's "reduce motion" setting. Text contrast must stay readable on the near-black background.

**Voice:** every chat with the Master or a Lead, and the onboarding answer box, has a round 40 px glass microphone button next to Send. While listening, the button turns soft red (`#f08a8a` tint) with an expanding ring, and the agent's gold ring turns soft red and spins faster, with "Listening..." in its speech bubble. Answers to spoken questions are read aloud by the computer's own voice; a "Stop speaking" pill (glass, gold edge) sits at the bottom right while it speaks. Shortcut: M starts listening, Escape stops speaking. A "Voice replies: on/off" switch sits in the sidebar.

## 1. Logo

The logo is built in code, not an image file. Copy it exactly from `Header.css`.

- **Mark:** a square, 40 x 40 px, corners rounded 8 px, background `#1b3a6b`, with a white capital **P** in Playfair Display, size 1.4rem, weight 700, centered.
- **Name:** "Petra" in Playfair Display, 1.15rem, weight 700, white.
- **Subtitle:** "Consulting & Accounting" in Inter, 0.65rem, weight 500, uppercase, letter spacing 0.04em, white at 75% opacity.
- Mark and text sit side by side with a 12 px gap. Name and subtitle are stacked with line height 1.15.
- On the dark app background, give the mark a thin border `1px solid rgba(255,255,255,0.15)` so it does not blend into the navy. This is the only change.
- Optional app label under or beside the logo: "AI" as a gold pill tag (see Tags).

## 2. Fonts

Load exactly what the website loads:

```html
<link rel="preconnect" href="https://fonts.googleapis.com" />
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&family=Playfair+Display:wght@600;700&display=swap" rel="stylesheet" />
```

| Use | Font | Size | Weight |
|---|---|---|---|
| Page titles | Playfair Display | clamp(1.75rem, 3vw, 2.5rem) | 700 |
| Card titles | Playfair Display | 1.25rem | 700 |
| Big stat numbers | Playfair Display | 2rem | 700 |
| Body text | Inter | 0.9 to 1rem | 400 |
| Labels, buttons | Inter | 0.72 to 0.95rem | 600 to 700 |
| Table numbers | Inter, with `font-variant-numeric: tabular-nums` so digits line up | 0.9rem | 500 |

Line height for body text: 1.6. Turn on `-webkit-font-smoothing: antialiased` like the website.

## 3. Colors

### Website colors (copied exactly)

| Name | Code | Website use |
|---|---|---|
| blue-900 | `#0f2a52` | Darkest navy, hero start |
| blue-800 | `#1b3a6b` | Navy, logo mark, buttons |
| blue-700 | `#1e4a8a` | Navy card stripe, labels |
| blue-600 | `#2563b0` | Links, icons |
| blue-500 | `#3b82c4` | Accent |
| blue-400 | `#6aaad8` | Light blue accent |
| blue-100 | `#dbeafe` | Tag border |
| blue-50 | `#eff6ff` | Light backgrounds |
| gold | `#c9a84c` | Section label line, accents |
| teal | `#0f766e` | Teal card stripe |
| dark gold | `#92680a` | Gold card text |
| white | `#ffffff` | |

### Dark app colors

| Name | Code | Use |
|---|---|---|
| bg-start | `#0f2a52` | Background gradient start (same as hero) |
| bg-mid | `#1b3a6b` | Background gradient middle (same as hero) |
| bg-end | `#2a5a90` | Background gradient end (same as hero) |
| card | `#0c2245` | Card background (dark navy) |
| card-raised | `#12305c` | Table header rows, hovered rows |
| sidebar | `rgba(10, 28, 56, 0.85)` | Client list panel |
| border | `rgba(255,255,255,0.10)` | Card and table borders |
| text-strong | `#ffffff` | Titles, numbers |
| text | `rgba(255,255,255,0.80)` | Body text |
| text-muted | `rgba(255,255,255,0.60)` | Small labels, hints |

### Status colors (agents, review items, log lines)

Brighter versions of the website's colors so they stay readable on dark navy.

| Status | Text and dot | Soft background | Meaning |
|---|---|---|---|
| Complete | `#2dd4bf` (teal) | `rgba(15,118,110,0.20)` | Finished and tied out |
| Running | `#6aaad8` (light blue) | `rgba(106,170,216,0.15)` | Working right now |
| Needs review | `#c9a84c` (gold) | `rgba(201,168,76,0.15)` | Waiting on a human |
| Problem | `#f08a8a` (soft red) | `rgba(240,138,138,0.15)` | Stopped, failed tie-out, or error |

Never use status colors for decoration. Color always means a status, and every status also has a word next to it (never color alone).

## 4. Background

The whole app uses the website hero background, copied from `Hero.css`:

```css
background: linear-gradient(145deg, #0f2a52 0%, #1b3a6b 45%, #1a4a7a 70%, #2a5a90 100%);
```

On top of it, the same faint grid:

```css
background-image:
  linear-gradient(rgba(255,255,255,0.8) 1px, transparent 1px),
  linear-gradient(90deg, rgba(255,255,255,0.8) 1px, transparent 1px);
background-size: 48px 48px;
opacity: 0.04;
```

The background stays fixed while the page scrolls.

## 5. Cards

Copied from the website's service cards (`Services.css`). Only the background color changes.

- Background: `#0c2245`
- Border: `1px solid rgba(255,255,255,0.10)`
- Corners: 16 px
- Padding: 36 px top and bottom, 32 px left and right (smaller cards: 28 px all around, like the Why Petra cards)
- Shadow: `0 1px 3px rgba(0,0,0,.25), 0 1px 2px rgba(0,0,0,.2)`
- **Top stripe:** 4 px tall, full width, rounded to match the top corners:
  - Navy card: `#3b82c4` (the website uses `#1e4a8a`, which disappears on dark navy, so the app uses the next lighter website blue)
  - Teal card: `#0f766e`
  - Gold card: `#c9a84c`
- **Hover:** lifts 6 px, transition `0.28s cubic-bezier(0.22,1,0.36,1)`, shadow `0 16px 40px rgba(0,0,0,0.35)`
- Card label (small text above the title): 0.72rem, weight 700, letter spacing 0.1em, uppercase, in the card's stripe color (teal cards use `#2dd4bf` for text, gold cards use `#c9a84c`, navy cards use `#6aaad8`)
- Card title: Playfair Display, 1.25rem, white

Which stripe to use:

- Agent cards: stripe matches the agent's current status color
- Stat cards: navy, teal, gold in rotation, same order as the website

## 6. Section labels

Copied from `index.css` (`.section-label`), like "WHAT WE OFFER" and "WHY PETRA".

- Gold line in front: 18 px wide, 2 px tall, `#c9a84c`, rounded, 8 px gap before the text
- Text: 0.78rem, weight 600, uppercase, letter spacing 0.12em
- Text color: `#6aaad8` (the website uses navy text on white; on dark, it becomes light blue)
- 12 px space below the label

Example labels: "OVERVIEW", "AGENTS", "NEEDS REVIEW", "ACTIVITY LOG".

## 7. Buttons

Copied from `index.css` and `Hero.css`. Shared settings:

- Padding 13 px by 28 px, corners 6 px, font 0.95rem weight 600, 8 px gap between icon and text, 2 px border
- Transition: `background 0.22s ease, color 0.22s ease, border-color 0.22s ease, transform 0.22s cubic-bezier(0.22,1,0.36,1), box-shadow 0.22s cubic-bezier(0.22,1,0.36,1)`

**Primary (white)**, from the hero "Call Now" button:

- Background white, text `#1b3a6b`, weight 700
- Hover: background `#eff6ff`, text `#0f2a52`, lifts 2 px, shadow `0 8px 24px rgba(0,0,0,0.2)`

**Outline (white)**, from the hero "Schedule a Consultation" button:

- Transparent background, white text, border `rgba(255,255,255,0.65)`
- Hover: background `rgba(255,255,255,0.1)`, border white, lifts 1 px

Button use in Needs Review: **Approve** is the white primary button. **Edit** is the outline button. Table buttons can use the smaller size from the website header: padding 10 px by 22 px, font 0.88rem.

**Arrow links** (like "Learn More" on the website): 0.88rem weight 600, arrow icon, gap grows from 6 px to 10 px on hover.

## 8. Icons

Same style as the website:

- Thin line icons (Feather style): no fill, `stroke="currentColor"`, rounded line ends and corners
- Line width 1.8 for large icons (28 px), 2 to 2.5 for small icons (16 to 18 px)
- Large icons sit in a rounded square: 56 x 56 px, corners 12 px (service cards). Smaller version: 48 x 48 px, corners 10 px (Why Petra cards).
- Square background is a soft tint of the card color, icon in the bright tint:
  - Navy: background `rgba(59,130,196,0.15)`, icon `#6aaad8`
  - Teal: background `rgba(15,118,110,0.20)`, icon `#2dd4bf`
  - Gold: background `rgba(201,168,76,0.15)`, icon `#c9a84c`

## 9. Tags (pills)

Copied from the founder section tags (`Founder.css`):

- Fully rounded (radius 100 px), padding 5 px by 14 px, font 0.8rem weight 600
- Dark version: background `rgba(59,130,196,0.15)`, text `#6aaad8`, border `1px solid rgba(106,170,216,0.30)`
- Status tags use the status colors: soft background, bright text, border in the bright color at 30% opacity

Used for: status ("Complete", "Needs review"), confidence ("High", "Medium", "Low"), categories, and "Fake test client".

Confidence tag colors: High = teal, Medium = light blue, Low = gold.

## 10. Stats bar

Copied from the hero stats bar (`Hero.css`), for the top of each client page:

- Background `rgba(255,255,255,0.08)`, blur 8 px, border `1px solid rgba(255,255,255,0.15)`, corners 10 px, padding 28 px by 36 px
- Number: Playfair Display, 2rem, weight 700, white
- Label: 0.8rem, weight 500, white at 65% opacity
- Divider between stats: 1 px wide, 48 px tall, gold at 35% opacity `rgba(201,168,76,0.35)`

## 11. Animations

### Reused from the website (copy exactly)

| Effect | Where | Settings |
|---|---|---|
| Card lift | All cards | Up 6 px, `0.28s cubic-bezier(0.22,1,0.36,1)` |
| Small card slide | List items, log rows | Right 5 px, same timing (Why Petra cards) |
| Button lift | All buttons | Up 1 to 2 px, `0.22s cubic-bezier(0.22,1,0.36,1)` |
| Arrow link gap | Arrow links | Gap 6 px to 10 px, `0.2s` |
| Hover tint | Sidebar clients, nav | Background `rgba(255,255,255,0.1)`, `0.2s` |
| Pulse | "Running" status dot | Copy the `scrollPulse` animation: 2s, ease-in-out, repeats |
| Header blur | Top bar when scrolled | `backdrop-filter: blur(12px)`, `0.35s ease` |

### New (built with the same timing so they feel like the website)

| Effect | Where | Settings |
|---|---|---|
| Count up | Stat numbers | Counts from 0 to the value over 1.2s, easing `cubic-bezier(0.22,1,0.36,1)`. Money counts in cents and always shows 2 decimals. |
| Progress fill | Agent progress bars | Bar 6 px tall, rounded, track `rgba(255,255,255,0.10)`, fill in the status color, width grows over 0.8s with the same easing |
| Fade in | New log lines, new review rows | Opacity 0 to 1 and up 8 px over 0.35s ease |

All animations turn off when the computer's "reduce motion" setting is on.

## 12. Page layout

```
+----------------------------------------------------------------------------+
| [P] Petra  AI                                                              |
|     CONSULTING & ACCOUNTING                                                |
+------------------+---------------------------------------------------------+
| ── CLIENTS       | ── OVERVIEW                                             |
|                  | Maria's Tacos                    [Fake test client]     |
| > Maria's Tacos  | +-----------------------------------------------------+ |
|   Joe's Plumbing | | 12.4 hrs  |  412        |  96.8%    |  7            | |
|   + Add client   | | Hours     |  Trans-     |  Accuracy |  Needs review | |
|                  | | saved     |  actions    |           |               | |
|                  | +-----------------------------------------------------+ |
|                  |                                                         |
|                  | ── AGENTS                                               |
|                  | +-----------+ +-----------+ +-----------+               |
|                  | | Sorter    | | Sales     | | Reconcile |  ...          |
|                  | | Complete  | | Running   | | Not built |               |
|                  | | [=======] | | [===    ] | |           |               |
|                  | +-----------+ +-----------+ +-----------+               |
|                  |                                                         |
|                  | ── NEEDS REVIEW                                         |
|                  | Date | Description | Amount | Category | Why | Actions  |
|                  | 3/04 | NETFLIX.COM | (15.49)| Owner... | ... | [Approve][Edit]
|                  |                                                         |
|                  | ── ACTIVITY LOG                                         |
|                  | 10:42:03  Sorter  Categorized 412 transactions          |
|                  | 10:42:05  Sorter  Tie-out passed: $48,210.33            |
+------------------+---------------------------------------------------------+
```

- **Left panel (client list):** 260 px wide, sidebar color, fixed in place. Selected client has the hover tint plus a 3 px gold bar on its left edge.
- **Stats at top:** stats bar style (section 10). Hours saved is always the first stat, because it is the proof for new clients. Other stats: transactions processed, accuracy, items needing review, tie-out status.
- **Agent cards:** grid of cards (section 5), 3 per row on wide screens. Each shows: icon, agent name, status tag, progress bar, last run time, and an arrow link to its results.
- **Needs Review table:** inside a card. Columns: date, description, amount, suggested category, reason, confidence, actions. Approve and Edit buttons on every row.
- **Activity log:** inside a card. Newest line on top. Each line: time, agent name, action. New lines fade in.
- Spacing between sections: 48 px. Spacing between cards: 28 px (same as the website grid).
- Max content width: 1140 px (same as the website).
- On narrow screens (under 900 px), the client list moves into a menu button, and cards stack in one column, like the website.

## 13. Writing rules for screens

- Plain English. Write for a business owner, not a programmer.
- Never use em dashes.
- Money always shows a dollar sign and 2 decimals: `$1,234.50`.
- Negative amounts (money out) show in parentheses: `($1,234.50)`.
- Dates: `Mar 4, 2026` on screens, `2026-03-04` in files.
- Every status has a word, not just a color.
- Buttons say exactly what they do: "Approve", "Edit category", "Run sorter".
- Fake test clients always show the "Fake test client" tag.

## 14. Agent characters (orbs)

Each agent appears as a character: a glowing orb with soft eyes. The orb's color always means its status (section 3), never decoration.

| Status | Orb | Eyes | Motion |
|---|---|---|---|
| Complete | Teal `#2dd4bf` glow | Happy arcs | Slow breathing (4s, up and down 3 px, glow brightens) |
| Running | Light blue `#6aaad8` with a soft swirl | Focused dots | Swirl turns, pulsing dot (the website's `scrollPulse`), live step text under it |
| Needs review | Gold `#c9a84c` | Dots looking down toward the review table | Slow breathing |
| Problem (stopped) | Soft red `#f08a8a` | Worried, slanted brows | Slow breathing, a little faster |
| Never run / idle | Dim gray, no glow | Closed lines (asleep) | Very slow breathing |
| Coming soon (not built) | Dashed gray outline, no fill | None | None |

- Orb: a circle (96 px) filled with a radial gradient (a soft white highlight at the top left, the status color, a darker edge) and a glow `box-shadow` in the status color at about 35% opacity.
- Eyes are drawn in white SVG on the orb. They never use another color.
- Role names under each orb: Importer, Sorter, Reviewer, Report Writer, and the coming soon agents.
- Each agent has a short first person speech bubble in plain English: "I sorted 240 transactions. 16 need you."
- Agents sit in a row in the order they work, joined by a thin line. While one runs, a light travels along the line into it.
- With reduced motion turned on, orbs stay still and only color and eyes show status.

### Lead and Master orbs

- **Lead Agent:** one per client, shown above its team on the client page. Same orb, 1.25 times the team's size, with a thin gold ring (2 px, `#c9a84c` at 70% opacity, 6 px outside the orb) that slowly turns. Its color follows the client's stage: teal when nothing is waiting, gold when something needs a person, soft red on a problem, light blue while it is thinking.
- **Master Agent:** one for the firm, shown on the firm overview. The largest orb (1.5 times the team's size) with a double gold ring. Same color rules, based on the whole firm.
- While a Lead or the Master is answering, it uses the running look (swirl and focused eyes) and the chat shows "Thinking..." with the pulsing dot.
- **Chat panels** sit in a card next to their orb: the person's messages on the right in a light blue tint, the agent's on the left on `--card-raised`, newest at the bottom. Suggested playbook changes and run requests appear inside the chat as small cards with their own buttons.

## 14b. Excel and QuickBooks section

On each client page, below the playbook: one row per month, newest first. Each row has the month in bold, a tag (gold "Ready to import", red "Not ready to import", teal "Imported by NAME on DATE"), the entry count and total debits in muted text, then outline buttons to download the Excel workbook and the QuickBooks file, and a primary "Mark imported into QuickBooks" button that always asks for confirmation. When a file is not ready, the reason shows underneath in small muted text.

## 15. Density

One layout only. A Spacious/Compact switch was tried and removed because the difference was too small to matter.

## 16. Ready-to-use color settings

Copy this block into the top of any future screen's style file.

```css
:root {
  /* Website colors (exact) */
  --blue-900: #0f2a52;
  --blue-800: #1b3a6b;
  --blue-700: #1e4a8a;
  --blue-600: #2563b0;
  --blue-500: #3b82c4;
  --blue-400: #6aaad8;
  --blue-100: #dbeafe;
  --blue-50:  #eff6ff;
  --gold:      #c9a84c;
  --gold-dark: #92680a;
  --teal:      #0f766e;
  --white:     #ffffff;

  /* After dark app surfaces (section 0) */
  --ink:          #05080f;
  --bg-gradient:  linear-gradient(180deg, #05080f 0%, #060b16 55%, #08111f 100%);
  --glass:        rgba(16, 26, 46, 0.55);
  --glass-strong: rgba(18, 30, 54, 0.78);
  --glass-edge:   rgba(255,255,255,0.07);
  --glass-shine:  rgba(255,255,255,0.06);
  --card:         var(--glass);
  --card-raised:  rgba(255,255,255,0.045);
  --sidebar:      rgba(6, 10, 20, 0.72);
  --border:       rgba(255,255,255,0.07);

  /* Text */
  --text-strong: #ffffff;
  --text:        rgba(255,255,255,0.80);
  --text-muted:  rgba(255,255,255,0.60);

  /* Status */
  --status-complete:    #2dd4bf;
  --status-complete-bg: rgba(15,118,110,0.20);
  --status-running:     #6aaad8;
  --status-running-bg:  rgba(106,170,216,0.15);
  --status-review:      #c9a84c;
  --status-review-bg:   rgba(201,168,76,0.15);
  --status-problem:     #f08a8a;
  --status-problem-bg:  rgba(240,138,138,0.15);

  /* Fonts (exact) */
  --font-sans:  'Inter', system-ui, sans-serif;
  --font-serif: 'Playfair Display', Georgia, serif;

  /* Shape (exact) */
  --radius-sm: 6px;
  --radius-md: 10px;
  --radius-lg: 16px;
  --max-width: 1140px;

  /* Motion (exact) */
  --ease: cubic-bezier(0.22,1,0.36,1);
  --speed-fast: 0.2s;
  --speed-button: 0.22s;
  --speed-card: 0.28s;
}

@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after { animation: none !important; transition: none !important; }
}
```
