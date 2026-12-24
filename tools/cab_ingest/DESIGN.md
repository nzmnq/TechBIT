---
name: WheelGuard dispatcher cabinet
description: A dark, quiet working page that says in words which truck has to stop.
colors:
  ground: "#1d262d"
  surface: "#26313a"
  tile: "#33414c"
  line: "#37454f"
  edge: "#71848f"
  text: "#e3eaee"
  soft: "#a9b8c1"
  stop: "#c9463a"
  stop-text: "#f19a8e"
  warn: "#d9a03a"
  warn-text: "#e6b964"
  on-warn: "#1d262d"
  metal: "#8fa3ae"
  on-metal: "#131c22"
  body: "#45555f"
  wheel: "#8397a3"
  press: "#f7fafb"
  logo-hot: "#e0764a"
  day-ground: "#e8eef0"
  day-surface: "#fbfcfc"
  day-tile: "#e9eff1"
  day-line: "#d3dce0"
  day-edge: "#728590"
  day-text: "#26343d"
  day-soft: "#50616c"
  day-stop: "#bf4034"
  day-stop-text: "#ad3529"
  day-warn: "#c8841a"
  day-warn-text: "#83590c"
  day-metal: "#768c98"
  day-body: "#d0dbe0"
  day-wheel: "#71858f"
  day-press: "#131c22"
  day-logo-hot: "#b8501f"
typography:
  headline:
    fontFamily: "Roboto Flex, Arial, sans-serif"
    fontSize: "2.625rem"
    fontWeight: 750
    lineHeight: 1.08
    letterSpacing: "-0.018em"
    fontVariation: "'wdth' 92"
  card-title:
    fontFamily: "Roboto Flex, Arial, sans-serif"
    fontSize: "2rem"
    fontWeight: 750
    lineHeight: 1.2
    letterSpacing: "-0.012em"
    fontVariation: "'wdth' 94"
  title:
    fontFamily: "Roboto Flex, Arial, sans-serif"
    fontSize: "1.375rem"
    fontWeight: 700
    lineHeight: 1.2
    letterSpacing: "-0.008em"
    fontVariation: "'wdth' 94"
  sentence:
    fontFamily: "Roboto Flex, Arial, sans-serif"
    fontSize: "1.375rem"
    fontWeight: 400
    lineHeight: 1.42
  lead:
    fontFamily: "Roboto Flex, Arial, sans-serif"
    fontSize: "1.1875rem"
    fontWeight: 400
    lineHeight: 1.5
  body:
    fontFamily: "Roboto Flex, Arial, sans-serif"
    fontSize: "1.0625rem"
    fontWeight: 400
    lineHeight: 1.5
  small:
    fontFamily: "Roboto Flex, Arial, sans-serif"
    fontSize: "0.9375rem"
    fontWeight: 400
    lineHeight: 1.5
  number:
    fontFamily: "JetBrains Mono, ui-monospace, monospace"
    fontSize: "0.95em"
    fontWeight: 600
rounded:
  none: "0px"
spacing:
  xs: "0.5rem"
  sm: "0.75rem"
  md: "1.25rem"
  lg: "1.75rem"
  xl: "2.5rem"
  section: "3.5rem"
components:
  button:
    textColor: "{colors.text}"
    rounded: "{rounded.none}"
    padding: "0.375rem 1.25rem"
    height: "3rem"
  button-hover:
    backgroundColor: "{colors.tile}"
  button-active:
    backgroundColor: "{colors.line}"
  button-main:
    backgroundColor: "{colors.text}"
    textColor: "{colors.ground}"
    rounded: "{rounded.none}"
  button-main-hover:
    backgroundColor: "{colors.press}"
  button-big:
    padding: "0.375rem 1.5rem"
    height: "3.375rem"
  quiet-link:
    textColor: "{colors.soft}"
    height: "2.75rem"
  input:
    backgroundColor: "{colors.ground}"
    textColor: "{colors.text}"
    rounded: "{rounded.none}"
    padding: "0 0.875rem"
    height: "3rem"
  card-stop:
    backgroundColor: "{colors.surface}"
    padding: "2rem 2.5rem"
  card-check:
    backgroundColor: "{colors.surface}"
    padding: "1.25rem 2.5rem"
  row:
    textColor: "{colors.soft}"
    padding: "0.5rem 2.5rem"
    height: "5rem"
  row-hover:
    backgroundColor: "{colors.surface}"
  wheel-stop:
    backgroundColor: "{colors.stop}"
    textColor: "#ffffff"
  wheel-check:
    backgroundColor: "{colors.warn}"
    textColor: "{colors.on-warn}"
  map-plate:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.text}"
    padding: "0 0.75rem"
    height: "2.25rem"
  alarm-line:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.text}"
    padding: "0.75rem 2.5rem"
  toast:
    backgroundColor: "{colors.text}"
    textColor: "{colors.ground}"
    padding: "0.875rem 1.25rem"
---

# Design System: WheelGuard dispatcher cabinet

This file covers `tools/cab_ingest/web/` only. The public site has its own `website/DESIGN.md`. The source of every value is `web/styles.css`; when they differ, the code is right and this file needs a refresh.

## Overview

**Creative North Star: "The Night Desk"**

The cabinet is open all day beside other work, and in a hand in the yard. It stays dark, grey and still until a wheel gets hot. The page then says in a sentence which truck has to stop and offers one light button to call the driver.

Trouble comes first. The headline answers in words («Одну машину треба зупинити», «Усе добре»), the trucks to stop follow as large cards, the trucks to check as short cards, and the calm rest as plain rows. There are no counters, status chips or gauges on the way to that answer.

Every truck is drawn from above, cab up, as on the driver's screen. The picture shows which wheel is meant, so the dispatcher and the driver talk about the same one.

**Key Characteristics:**
- Dark slate by default; a light theme uses the same roles.
- One saturated thing on a page: the wheel that needs attention.
- Square corners, thin lines and no shadows.
- Sentences for state, large targets for actions.
- Desk monitor and phone are equal; no function is missing on either.

## Colors

Grey slate carries the whole interface. Colour is kept for wheels. The dark theme is `:root`; the light one is `[data-theme="day"]`. `theme.js` sets the theme before the first paint and keeps the choice in `localStorage` as `wheelguard_theme`.

### Primary
- **Hot Wheel Red** (`stop`, #c9463a dark, #bf4034 light): the fill of a wheel with a red alarm, its map plate, and the mark and lower border of the alarm line. The number on it is white.
- **Hot Number** (`stop-text`, #f19a8e / #ad3529): the temperature that matters inside a sentence, and the words of a truck to stop in the map list.

### Secondary
- **Check Amber** (`warn`, #d9a03a / #c8841a): a wheel to check, its map plate, the outline of a broken sensor and the border of the connection line.
- **Check Number** (`warn-text`, #e6b964 / #83590c): the same inside text. Text on amber is `on-warn` (#1d262d in both themes).

### Neutral
- **Slate Ground** (`ground`, #1d262d / #e8eef0): the page, the header, the phone tabs and the inside of fields.
- **Raised Slate** (`surface`, #26313a / #fbfcfc): cards, the wheel section, a pointed row, map controls and the alarm line.
- **Tile** (`tile`, #33414c / #e9eff1): a wheel without an alarm in the big drawing, a pointed or pressed button, a plate that groups trucks.
- **Hairline** (`line`, #37454f / #d3dce0): dividers and chart grid.
- **Edge** (`edge`, #71848f / #728590): borders of buttons and fields, underlines of quiet links.
- **Text** (`text`, #e3eaee / #26343d): text, the main button, the focus ring and the first chart line.
- **Soft Text** (`soft`, #a9b8c1 / #50616c): secondary text.
- **Truck Metal** (`metal`, `on-metal`, `body`, `wheel`): the cab, axles and frame; the axle number on the cab; the trailer; the wheels of the small drawing.
- **Press** (`press`, #f7fafb / #131c22): the main button under a pointer.
- **Wordmark Heat** (`logo-hot`, #e0764a / #b8501f): only the second wheel in the wordmark.

Contrast calculated from the tokens (dark / light): text on ground 12.6 / 10.9, soft on surface 6.5 / 6.2, hot number on surface 6.1 / 6.1, check number on surface 7.2 / 6.0, white on red 4.7 / 5.2, `on-warn` on amber 6.6 / 4.9, edge on ground 3.9 / 3.2.

### Named Rules

**The One Hot Thing Rule.** Red and amber fill a wheel, or a map plate or mark that stands for it. They never fill a card, a header or a button.

**The Words Too Rule.** A state is never told by colour alone. The headline, the sentence and the label of the wheel say the same.

## Typography

**Body Font:** Roboto Flex (with Arial, sans-serif)
**Number Font:** JetBrains Mono (with ui-monospace, monospace)

Both are variable fonts served from `web/fonts/` in Latin and Cyrillic subsets, with `font-display: swap`. Roboto Flex carries headings and text; headings are slightly narrower (92% and 94% width). Numbers are tabular on the whole page.

### Hierarchy
- **Headline** (750, 2.625rem, 1.08): one `h1` per page. It is 2rem on a phone, 1.75rem on a phone on its side.
- **Card title** (750, 2rem, 1.2): the truck's name on a stop card; 1.625rem on a phone. The login heading has the same size.
- **Title** (700, 1.375rem, 1.2): the default `h2`. A list or alarm heading is 1.25rem, a page section 1.5rem, an `h3` 1.125rem.
- **Sentence** (400, 1.375rem, 1.42, at most 32em): what is wrong with the truck; 1.1875rem with line height 1.45 on a phone.
- **Lead** (400, 1.1875rem): the grey line under the headline; 1.0625rem on a phone. A truck's name in a row has this size at weight 650.
- **Body** (400, 1.0625rem, 1.5, at most 68ch): everything else. Notes are 1rem.
- **Small** (400, 0.9375rem): `small`. The smallest text is 0.875rem: phone tabs, chart ticks and the map credit.
- **Number** (JetBrains Mono, 600, 0.95em): temperatures that stand alone, phone numbers, IDs and keys. A temperature inside a sentence keeps the text font at weight 700.

Buttons, labels and names in `b` use weights 600 to 650.

### Named Rules

**The Unbroken Value Rule.** «114°», «54 км/год», «3-тя» and a number plate stay on one line. `words.js` puts in the no-break space, the word joiner and the minus sign.

## Layout

The content is at most 72.5rem wide, with 2.5rem at the sides (1.25rem on a phone). The header is 4.25rem high and sticky (3.5rem on a phone). Repeated distances are 0.5, 0.75, 1.25, 1.75 and 2.5rem; sections stand 3.5rem apart, 2.75rem on a phone.

- **Trucks:** headline, stop cards, check cards, calm rows, then trucks without a connection. Moving trucks come first among the stop cards. Calm trucks are sorted by name, so they keep their places. The search appears above 12 trucks and never hides an alarm.
- **One truck:** the sentence and the actions, then a 17rem drawing beside the facts and the chart, then alarms and trailers.
- **Map:** a 23rem panel beside a map that fills the window. On a phone the map takes the whole area and the panel of a chosen truck opens from below, at most 70% high.
- **Alarms:** the text on the left, a 25rem block of answers on the right; one column on a phone.

Breakpoints:

| Condition | Change |
|---|---|
| `max-width: 1080px` | narrower columns, smaller gaps |
| `max-width: 900px` | the engineer's table becomes a list with labels |
| `max-width: 760px` | one column, cards from edge to edge, sections move to bottom tabs |
| `max-width: 359px` | smaller gap between the columns of a row |
| `max-height: 480px` and `min-width: 761px` | phone on its side: smaller type and spacing keep the call button in sight |

`--news` holds the measured height of the alarm and connection lines. The map height and `scroll-padding` use it, together with `--top` and `--tabs`, so nothing hides behind the frame. Safe-area insets are respected.

## Elevation & Depth

There are no drop shadows. Depth is tone: `ground`, then `surface`, then `tile`. A line separates what has the same tone. The inset `box-shadow` values are flat marks: a 3px bar for the current section or period, and a second 1.5px line in a field with an error.

Layers from bottom to top: page, alarm and connection lines (4), header (5), toast (8), skip link (9).

## Shapes

Every corner is square, as are the wheels, plates and buttons. Dividers are 1px, control borders 1.5px, the bar of the current item 3px. Icons are line drawings on a 24-unit grid, 1.25rem in size (1.5rem in the phone tabs), with a 1.9 stroke and round ends. Circles appear only in the wordmark, the icons and the points on the chart.

## Components

### Stop card
The largest thing on the page. A `surface` block has the name, the ride («Їде 54 км/год, причіп …»), the sentence and two big buttons on the left. The big drawing is on the right in a 15rem column and leads to the truck's page. On a phone the drawing goes below the text and the buttons take the full width.

### Check card
One line on `surface`: the small drawing, the name with the sentence, and «Подзвонити» as an ordinary button. It stands 0.75rem below the card above it.

### Calm row
A whole row is one link on the ground: the small drawing, the name, one note, the speed and an arrow. It is at least 5rem high, with a hairline above. A pointer gives it the `surface` tone.

### Truck drawing
`rig.js` draws the axles that report, on top of the usual 2 + 3. A tractor without a trailer is drawn alone.

| State | Big drawing | Small drawing |
|---|---|---|
| `ok` | `tile`, number in `text` | `wheel` |
| `old` | `tile`, number in `soft` | `wheel` |
| `check` | `warn`, bold dark number | `warn` |
| `stop` | `stop` with a `stop-text` outline, bold white number | the same fill and outline |
| `broken` | amber outline, the word «датчик» | amber outline |
| `silent` | `edge` outline, «—» | `edge` outline |
| `none` (no sensor) | empty `tile` | not drawn |

The big drawing (at most 17rem wide) has a temperature on every wheel with a sensor and a number on every axle. On the truck's page each such wheel is a button with a ring: `edge` under a pointer, 2px `text` when chosen, 3px `text` on keyboard focus. The small drawing is 1.6875rem wide, or 2.3rem on a check card, and shows only where the wheel is.

### Buttons
- **Ordinary:** 1.5px `edge` border, no fill, at least 3rem high, weight 650. Hover gives `tile` and a `text` border, only on devices that have hover, so a tap does not leave a mark that looks like an answer. Press gives `line`.
- **Main:** `text` fill with `ground` letters; `press` on hover. It is the call on a truck that must stop, or the one step that completes a form.
- **Big:** at least 3.375rem high, 1.125rem type.
- **Chosen** (`aria-pressed`): `tile` with a `text` border.
- **Waiting or unavailable:** half opacity. A button that waits for the server gets `aria-disabled`, so it keeps the focus.
- **Call button:** contains the driver's number. A phone hides the number, because it dials by itself. Without a number it says «Додати телефон водія» and opens the form in place.

### Quiet links
Grey, underlined, 2.75rem high: «Змінити телефон», «Світлий фон», «Для інженера». A dangerous one asks in place: the first press makes it bold for 4.5 seconds, the second confirms. A second press within 0.7 seconds does not count.

### Periods
«Година», «Доба», «Тиждень», «Місяць» on a hairline. The chosen one has `text` colour and a 3px bar, like the current section in the header.

### Fields and errors
Every field has a label (visually hidden for the search), a `ground` fill and a 1.5px `edge` border that becomes `text` on hover. An error doubles the border in `text`, moves the focus to the field and is written above the button in weight 600. Errors are never red. The text names the problem and the way out: «Це не схоже на номер. Напишіть так: 067 123 45 67.»

### Alarm with answers
An unfilled block under a hairline. It has the sentence with the temperatures of that moment, the time and the place. Beside it is «Що показав огляд?» with four equal buttons: «Гальмо», «Підшипник», «Датчик або кабель», «Хибна тривога». After the answer it says «Огляд показав: …» with a quiet «Змінити». Alarms of one breakdown within 12 hours share one answer.

### Map plates
A plate with the truck's name stands on a 2px pole that points at the place. An ordinary plate is `surface` with an `edge` border, stop is red, check is amber, a lost connection is grey with a dashed border. Plates are 2.25rem high, 2.75rem on a phone. Near trucks share a pole, at most four plates, and the rest wait behind «ще 3». Tiles go through a dark filter at night and lose some saturation by day, so the plates stay the strongest thing on the map.

### Temperature chart
Two 2px lines, no fill: the chosen wheel in `text`, the opposite one in `metal`. The scale covers at least 60° in steps of 20°, or 40° when it covers more than 120°. A gap in the data is a gap in the line. A pointer, a finger or the arrow keys show one moment in the line above the chart. «Показати числами» opens the same data as a table. While a new period loads, the chart is at 45% opacity.

### Alarm line and connection line
Both stick under the header. The alarm line is about trucks that must stop and are not on the screen now. It is `surface` with `text` letters, a small red wheel (1.75 by 0.875rem) and a 3px red lower border; the whole line is a link. On a phone an arrow takes the place of «Подивитися», so the truck's name has room. The connection line is `surface` with a 1px amber lower border and gives the time of the data shown.

### Navigation
«Машини», «Карта», «Тривоги» in the header; on a phone they are bottom tabs with icons, 3.875rem high. «Для інженера» is in the footer, away from daily work.

### Toast
A light plate at the bottom centre, above the phone tabs, for 4 seconds. It confirms a result («Номер збережено: …») or explains a failed press.

### Motion
- **State changes:** colour and border 0.16s, the toast 0.2s, the fill of a wheel 0.3s.
- **A truck changes its group:** a view transition moves it, and the small drawing grows into the big one (0.34s, `cubic-bezier(.2, .75, .25, 1)`; fade 0.22s). For 0.9 seconds after that a tap on a call link is ignored, because it could reach another driver.
- **First load:** grey blocks fade to 45% and back (1.6s each way).
- **Reduced motion:** view transitions and animations are off, transitions take 0.01ms.

### Accessibility
- The focus ring is 2px `text` with a 3px offset. The map draws its ring inside, above the tiles.
- Common targets are at least 2.75rem high. The exception is the row of links in the engineer's table on a wide screen (2rem).
- A new red alarm is read out through `role="alert"` on every page. The toast and the connection line use `role="status"`.
- Wheels work with Enter and Space, the chart is a slider with arrow keys, Home and End, and the map moves with the arrow keys, plus and minus.
- A skip link leads to the content, and the focus moves to the headline of a new page.
- High-contrast mode replaces fills with underlines and makes the second chart line dashed.

## Do's and Don'ts

### Do:
- **Do** put the truck that must stop first and say it in the headline.
- **Do** keep `stop` and `warn` for a wheel that needs attention, on the page and on the map.
- **Do** use the words of the driver's screen (`firmware/lib/TechBitCabUi/strings_uk.h`) and address the reader as «ви».
- **Do** say how old the data are when a truck is silent for three minutes or more («Дані о 02:45»).
- **Do** take both themes from the custom properties and check each change in both.
- **Do** keep the call button on the first screen, on a desk monitor and on a phone.

### Don't:
- **Don't** fill cards, headers, buttons or errors with red or amber. Large saturated blocks hurt the eyes over a working day.
- **Don't** add rounded corners, drop shadows or gradients.
- **Don't** show codes, voltages, temperature differences or UTC on the dispatcher's pages.
- **Don't** write that the system prevents or protects. It measures and warns.
- **Don't** give repair advice. Say what was measured and what to check.
- **Don't** reorder calm trucks by temperature; rows would jump under the finger.
