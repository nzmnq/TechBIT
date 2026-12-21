---
name: WheelGuard
description: The site as the product's datasheet — white paper, ink rules, one heat-orange band.
colors:
  paper: "#ffffff"
  ink: "#121212"
  ink-secondary: "#3d3d3a"
  ink-muted: "#63635d"
  ink-hover: "#2e2e2b"
  band-light: "#f4f4f1"
  band: "#e6e6e1"
  hairline: "#c9c9c2"
  heat-orange: "#c2410c"
  heat-orange-deep: "#9a3412"
  heat-orange-text: "#b13c0b"
  heat-orange-tint: "#fbece4"
  heat-orange-on-dark: "#fb923c"
  node-module: "#1d4ed8"
  node-module-on-dark: "#60a5fa"
  node-cab: "#047857"
  node-cab-on-dark: "#34d399"
  node-link: "#0369a1"
  node-link-on-dark: "#38bdf8"
  heat-warm: "#d97706"
  heat-alert: "#dc2626"
typography:
  display:
    fontFamily: "Roboto Flex, Helvetica Neue, Arial, sans-serif"
    fontSize: "2.9rem"
    fontWeight: 800
    lineHeight: 0.98
    letterSpacing: "-0.03em"
    fontVariation: "\"wdth\" 84"
  headline:
    fontFamily: "Roboto Flex, Helvetica Neue, Arial, sans-serif"
    fontSize: "clamp(1.625rem, 1.2rem + 1.6vw, 2.25rem)"
    fontWeight: 800
    lineHeight: 1.08
    letterSpacing: "-0.02em"
    fontVariation: "\"wdth\" 88"
  title:
    fontFamily: "Roboto Flex, Helvetica Neue, Arial, sans-serif"
    fontSize: "1.1875rem"
    fontWeight: 700
    lineHeight: 1.25
  body:
    fontFamily: "Roboto Flex, Helvetica Neue, Arial, sans-serif"
    fontSize: "1rem"
    fontWeight: 400
    lineHeight: 1.55
  caption:
    fontFamily: "Roboto Flex, Helvetica Neue, Arial, sans-serif"
    fontSize: "0.8125rem"
    fontWeight: 400
    lineHeight: 1.45
  label:
    fontFamily: "Roboto Flex, Helvetica Neue, Arial, sans-serif"
    fontSize: "0.75rem"
    fontWeight: 700
    letterSpacing: "0.04em"
  mono:
    fontFamily: "JetBrains Mono, ui-monospace, SFMono-Regular, Menlo, monospace"
    fontSize: "0.9375rem"
    fontWeight: 500
    fontFeature: "\"zero\" 1, \"tnum\" 1"
rounded:
  none: "0px"
  dot: "9999px"
spacing:
  gutter-sm: "16px"
  gutter-md: "24px"
  gutter-lg: "32px"
  section: "80px"
  container: "72rem"
components:
  button-primary:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.paper}"
    rounded: "{rounded.none}"
    padding: "0 20px"
    height: "48px"
  button-primary-hover:
    backgroundColor: "{colors.ink-hover}"
  button-secondary:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.none}"
    padding: "0 20px"
    height: "48px"
  button-secondary-hover:
    backgroundColor: "{colors.band-light}"
  header-band:
    backgroundColor: "{colors.heat-orange}"
    textColor: "{colors.paper}"
    height: "64px"
  preview-stamp:
    textColor: "{colors.heat-orange-text}"
    typography: "{typography.label}"
    rounded: "{rounded.none}"
    padding: "4px 10px"
  table-head:
    backgroundColor: "{colors.band}"
    textColor: "{colors.ink}"
    typography: "{typography.label}"
    padding: "11px 14px"
  table-row-hot:
    backgroundColor: "{colors.heat-orange-tint}"
---

# Design System: WheelGuard

## Overview

**Creative North Star: "The Component Datasheet"**

Every page reads like the front page of an electronic component datasheet: a document row with a preview stamp, document number (TB-WG-001A), date and revision; the part name set large on the right; numbered sections ("1 Особливості", "4 Схема роботи…"), figures captioned "Рисунок N." and tables titled "Таблиця N.". The site's job is to make a fleet owner or mechanic understand the mechanism and phone an engineer, and the datasheet form earns trust by looking like engineering paperwork rather than marketing.

The world is white paper and black ink. Structure comes from 1–2 px ink rules, hairlines and two beige bands, never from soft cards, shadows or gradients. One heat-orange band owns the header; orange then appears only where heat or document status is being signalled: section numbers, the preview stamp, the hot table row, the last phrase of the H1. The single dark block is the closing contact section. The form was pinned by the user from a gallery reference; two translations were made on purpose: the reference's red band became WheelGuard heat orange (#C2410C), because red is reserved for the wheel-alarm state, and Archivo became Roboto Flex, because Archivo has no Cyrillic.

Missing data is shown, not invented. Unconfirmed values are written as italic muted "Lorem ipsum" text followed by an orange double dagger (‡), and the footer's "Важливе повідомлення" explains the mark, exactly as a datasheet flags preliminary values.

**Key Characteristics:**
- Square corners everywhere; the only round shapes are 6 px sensor dots.
- Ink rules and hairlines instead of shadows and card fills.
- One orange band, one dark band, everything else white or beige.
- Numbered sections, captioned figures, titled tables.
- Mono for every number, code, temperature and document identifier.
- ‡ marks every placeholder value.

## Colors

Paper and ink with two beige bands, one heat orange, and a small set of node colours that name the parts of the kit.

### Primary
- **Heat Orange** (#c2410c): the sticky header band, focus rings, selection tint, schematic sensor dots. `heat-orange-text` (#b13c0b) is the text-safe variant for section numbers, the preview stamp, table numbers, hot values and link hover; `heat-orange-deep` (#9a3412) is hover; `heat-orange-tint` (#fbece4) washes the one heat row in a table; `heat-orange-on-dark` (#fb923c) is the accent inside the dark closing band.

### Secondary (system nodes)
- **Module Blue** (#1d4ed8): the frame module in the schematic, the kit table and the render legends.
- **Cab Green** (#047857): the 3.5″ cab unit.
- **Link Cyan** (#0369a1): the tractor–trailer wireless link.
- Each node has an `-on-dark` variant (#60a5fa, #34d399, #38bdf8) for legends under the black render frames. The sensor node uses heat orange.

### Tertiary (heat states, schematic only)
- **Warm Amber** (#d97706) on a pale amber fill: a wheel that is warm but paired with its neighbour.
- **Alarm Red** (#dc2626): the one overheated wheel; filled tile, white text, blinking outline.
- Offline is a dashed slate outline (#94a3b8) on paper.

### Neutral
- **Paper** (#ffffff): every page background and surface.
- **Ink** (#121212): text, rules, primary button, the dark closing band (as `obsidian`).
- **Ink Secondary** (#3d3d3a): body copy and table cells. **Ink Muted** (#63635d): notes, placeholder text, reading times.
- **Light Band** (#f4f4f1): notice strip, secondary-button hover, copy control. **Band** (#e6e6e1): table heads and kit-table header row.
- **Hairline** (#c9c9c2): row dividers, section dividers.

### Named Rules
**The Heat Means Orange Rule.** Orange marks heat or document status only: header band, section numbers, preview stamp, ‡, the hot row, the H1's last phrase. Never use it as a generic decoration or button fill.

**The Red Is The Alarm Rule.** Red (#dc2626) appears only for the overheated-wheel state. No brand surface, link or button is red.

**The One Colour Per Part Rule.** A kit part keeps the same node colour in the schematic, the render legends and the kit table.

## Typography

**Display and body:** Roboto Flex (variable, `wdth` axis, Latin + Cyrillic), fallback Helvetica Neue, Arial. Headings are heavy and slightly condensed through the width axis, like a datasheet part name.
**Mono:** JetBrains Mono (400/500/700, slashed zero) for numbers, quantities, temperatures, phone numbers, document IDs and table figures.

### Hierarchy
- **Display** (800, 2.375rem mobile to 2.9rem desktop, line-height 0.98, −0.03em, wdth 84): H1, the part name in the document row (2.25–3rem), and the closing-band headline.
- **Headline** (800, clamp 1.625–2.25rem, 1.08, −0.02em, wdth 88): numbered section headings (`.ds-h2`), orange number then title on one baseline.
- **Title** (700, 1.1875rem, 1.25): sub-sections such as "8.1", "1 Особливості" (`.ds-h2-sm`); card heads at 1.125rem bold.
- **Body** (400, 15–17px, 1.55–1.65, measure 54–62ch): ink-secondary paragraphs with ink bold for key phrases.
- **Caption** (400, 0.8125rem, 1.45): figure captions, "Рисунок N." in bold ink.
- **Label** (700, 0.75rem, uppercase, 0.04em in table heads; 0.12em in the stamp and footer section labels).
- **Wordmark** (800, uppercase, 0.08em tracking, wdth 118): the only expanded setting, used for "WHEELGUARD" in header and footer.

## Layout

A single centred container (max-width 72rem) with gutters of 16 / 24 / 32 px at mobile / sm / lg. Content sits on a 12-column grid at `lg`: hero text 7 columns and figure 5; three-up description rows 4/4/4; cost tables 7/5; FAQ 4/8. Sections are separated by 80 px top padding and, where a run of parts needs one, a hairline or 2 px ink rule spanning the container. The page opens with the document row (2 px ink rule beneath), then hero and features. The header band is 64 px and sticky; it holds the section links from `xl` and a menu button below that. Breakpoints are Tailwind defaults (640, 768, 1024 px).

## Elevation & Depth

Flat. There are no drop shadows anywhere. Depth comes from rules and bands: a 2 px ink top rule on tables, FAQ lists and part grids; 1 px hairline rows; beige head bands; 1.5 px ink outlines on controls. The only `box-shadow` in the system is structural: the active header link's 4 px white inset underline. Media sit in 1 px ink frames on black. Figures may sit on the faint drafting grid (`.ds-grid`, 24 px cells of ink at 5%).

**The Rule Not Shadow Rule.** If something needs separating, draw a line or change the band. Never lift it.

## Shapes

All radius tokens resolve to 0, so every Tailwind `rounded-*` utility renders square. The only round forms are `rounded-full` sensor and legend dots (6 px). Borders come in three weights: 1 px hairline, 1.5 px control outline, 2 px section rule. Bullets are 7 px solid ink squares (`.ds-list`); secondary lists use a 10 × 2 px ink dash. Placeholders use a dashed ink outline at 50% over the drafting grid.

## Components

**Header band.** Sticky orange band, 64 px: brand mark and expanded wordmark with "by TechBIT" in white on the left; locale switch and a white phone button (mono number, orange text, tint on hover) on the right. Below `lg` the phone collapses to a short button beside the menu.

**Header links.** The section links sit inside the sticky orange band from 1280 px, so they never scroll away: white 15px semibold, heat-orange-deep on hover, 4 px white underline on the active page. Below 1280 px a black square button opens a full obsidian menu under the header: 24px extra-bold links between hairlines, phone, Telegram and language at the bottom.

**Price reels (`PriceReel`).** The figures in "Чому один перегрів коштує дорого" spin once like slot-machine reels when they scroll into view, stopping left to right (1.1–2.1 s). Only for these figures; off with reduced motion.

**Render note.** Every 3D render carries "3D-візуалізація. Реальний вигляд і розташування елементів можуть відрізнятися." (`RENDER_NOTE`), plus "Показники умовні." where readings are visible.

**Document row.** Preview stamp, mono document ID, date and revision on the left; part name in Display on the right; 2 px ink rule below.

**Buttons.** Square, 48 px min height, 20 px side padding, 15px bold. Primary: ink fill, white text, ink-hover on hover. Secondary: white with a 1.5 px ink outline, light band on hover. On-dark: transparent with a white 55% outline, 8% white wash on hover. All press down 1 px on `:active` (150 ms) and take a 2 px orange focus ring offset 2 px. Arrows inside links nudge 3 px right on hover.

**Phone copy box.** The number in a 1.5 px ink box like an order code: mono number as a tel: link on the left, a light-band "Копіювати" control on the right that confirms in place.

**Preview stamp.** 1.5 px orange outline, 12px extra-bold uppercase, 0.12em tracking, orange text.

**Tables (`.ds-table`).** 2 px ink top rule, band-coloured uppercase head, hairline rows, ink-bold first column, mono figures. One row may carry heat: orange tint fill, orange value. Titled above with "Таблиця N." in orange bold.

**Figures.** Black-framed render with a legend strip of node-coloured squares beneath, caption below in Caption style starting with bold "Рисунок N.".

**Rig schematic (signature).** Scenario tabs as a 1 px ink-gapped grid (active tab ink fill, white text); a rig plan on the drafting grid with 48 px square wheel tiles showing mono temperatures, axle lines in 2 px ink, module chips in Module Blue, and the link drawn dashed in Link Cyan; beside it the cab-screen view. Tiles cross-fade colour (360 ms); only the alarm tile blinks.

**FAQ list.** 2 px ink top rule, hairline items, 56 px bold summaries that turn orange on hover, chevron rotating 180°, height animating open.

**Notice strip.** Light band between ink rules above the footer, uppercase label "Важливе повідомлення", explaining ‡ and preview status.

**Placeholder (‡).** Italic ink-muted text followed by a non-italic bold orange ‡. Use for any figure the team has not confirmed; never substitute an invented number.

**Black stage (signature, `BlackStage`).** The main page opening from 2026-12-21: light-band header with the headline in Unbounded 800 uppercase, its ending in heat-orange text, above an obsidian stage with transparent 16:9 renders. From 1200 × 640 px the stage is pinned and scrolling or the numbered list cross-fades the shots (700 ms, nothing else moves); below that it is a grid of picture and caption, and on phones (under 640 px) a swipe row with number tabs above the picture. Callouts are a dot, a 2 px line and a square mono label. Shots live in `src/lib/stage-shots.ts`, files in `public/media/stage/`, framing in `BlackStage.module.css`. At most one per page. Unbounded is for this headline only.

## Do's and Don'ts

### Do:
- **Do** keep every corner square (0 px) and reserve `rounded-full` for dots.
- **Do** number sections and caption every figure and table ("Рисунок N.", "Таблиця N.").
- **Do** set every number, temperature, quantity, code and phone number in JetBrains Mono.
- **Do** separate content with 2 px ink rules, 1 px hairlines (#c9c9c2) and the two beige bands (#f4f4f1, #e6e6e1).
- **Do** mark every unconfirmed value with italic muted text and an orange ‡, and keep the footer notice that explains it.
- **Do** keep a part's node colour identical across schematic, legends and kit table.

### Don't:
- **Don't** add drop shadows, gradients, soft cards or pill badges; the datasheet refuses the SaaS landing template.
- **Don't** use orange for anything other than the header band, heat and document status.
- **Don't** use red outside the overheated-wheel state.
- **Don't** add a second orange band or further dark sections; the black stage and the closing contact band are the only dark blocks.
- **Don't** invent figures to fill a gap; use the ‡ placeholder.
- **Don't** swap Roboto Flex for a face without Cyrillic.
