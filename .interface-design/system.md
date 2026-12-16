# The account file: the panel's design system

The panel (`panel/static/`) is the owner's case file on their own Stripe account.
Every value lives in `panel/static/css/tokens.css`. This file records why the values
are what they are, so later work extends the system instead of replacing it. The
docs portal has its own system and does not share these tokens.

## Direction and feel

- **The person**: the account's owner, usually when something is wrong (payouts
  paused, a requirement past due), wanting to know what Stripe holds and what to do
  next, without surprises.
- **The feel**: a working file on a desk, with paper, ink and carbon copies. It should
  be calm and exact, dense like a workbench, and never alarming without a cause.
- **Vocabulary**: standing, asks, exhibit, docket, carbon copy, receipt, register,
  atlas. Use these words in the interface and the code.

## Color (oklch, one hue per family; surfaces shift only lightness)

| Token | Role | Rule |
|---|---|---|
| `--paper`, `--paper-sunk`, `--paper-shade`, `--paper-raised` | Surfaces | Inputs are sunk (darker), overlays are raised. The index uses the canvas color, not its own. |
| `--ink` | Primary text | |
| `--pencil` | Secondary text | |
| `--graphite` | Tertiary text and meta | At least 5:1 on every paper and wash (axe, 2026-12-16). |
| `--faint` | Rules, marks, separators drawn in CSS | **Never text** (2.55:1). |
| `--carbon`, `--carbon-ink`, `--carbon-wash`, `--carbon-tint` | The one accent | Links, the primary action, the request slip. |
| `--stamp`, `--stamp-wash` | Stamp red | Only for critical, past due and delete. |
| `--amber`, `--amber-mark`, `--amber-wash` | Amber | Needs action. |
| `--note`, `--note-wash` | Bank-note green | Live, on, sent. |

- **Dark mode** is the "night file": the same hierarchy with lightness inverted. It
  is emitted twice, under `:root[data-theme='dark']` and under the
  `prefers-color-scheme` media query on `:root:not([data-theme])`, because no
  selector can say "no pinned theme and the system is dark".
- Color always carries a meaning. Structure is drawn with rules and shades of paper.

## Type: three voices

- **Serif** (`--serif`: Charter, Bitstream Charter, Sitka Text, Cambria): the
  document's voice. Page titles, the standing sentence, finding titles, dialog
  titles.
- **Sans** (`--sans`, the system's): the clerk's voice. All of the interface.
- **Mono** (`--mono`): the wire. Routes, ids, field wire names, values, the request.
- **Scale**: ratio 1.2 from 14 px. The sizes are 12 (`--t-xs`), 13 (`--t-sm`,
  `--t-mono`), 14 (`--t-base`), 17 (`--t-md`), 20 (`--t-lg`), 24 (`--t-xl`) and 34
  (`--t-hero`, the standing sentence).
- **Hierarchy** comes from weight and color before size. Kickers are 11 px, 600,
  uppercase, tracked 0.06–0.08em, in graphite.
- **Numbers** in counts, money and dates use `tabular-nums`.

## Space, depth, radius, motion

- **Space**: a 4 px base. `--s1`…`--s8` = 4, 8, 12, 16, 24, 32, 48, 64. The density
  is workbench-tight: controls are 34 px high, `--hit` is 40 px, and every target is
  at least 24 px (WCAG 2.5.8).
- **Depth**: rules only (`--rule` 10%, `--rule-strong` 18%, `--rule-ink` 55% of
  ink). One shadow, `--lift`, is for overlays only (dialog, palette, drawer).
- **Radius**: 3 for stamps, 4 for controls, 6 for panels, 10 for dialogs.
- **Motion**: `--ease` `cubic-bezier(0.23, 1, 0.32, 1)` at 120, 180 or 240 ms,
  transform and opacity only, with `prefers-reduced-motion` honored.
  - The palette and shortcuts get no animation.
  - There is no page crossfade: a view transition swallowed a click right after
    navigation.
- **Proportions**: the index is 252 px; reading measure is 68ch; pages are at most
  1180 px wide; the bar is 52 px high.

## Signature elements

- **Stamps**: uppercase, 600, 10.5 px, 18 px high, 5 px padding. A strong stamp gets
  a border plus an offset outline (a double rule). Examples: RESTRICTED, PAST DUE,
  SENT, UPLOADED, NOT SENT, UNSURE, LIVE, SANDBOX, VERIFIED MUTATION, WRITES ON,
  READ-ONLY.
  - In a `.note`, a stamp is placed with `justify-self: start`; it must never stretch.
- **Exhibits**: every finding cites its route and the JSON path it came from. The
  citation opens the answer's tree at that path, highlighted. "and N other answers"
  names the folded copies.
- **The carbon copy**: the review's request slip. It is carbon-tinted with a
  perforated top edge, and shows the method, URL, headers (credentials
  `<redacted>`, `STRIPE-V2-SIG` shown), then the body: form fields decoded one per
  line; for a gateway request, the document and variables; for an upload, the file's
  name, type, size and SHA-256, never its bytes.
- **Docket margin marks**: critical is a filled stamp-red dot, high a filled amber
  dot, medium a ring, and info a small faint dot.
- **The standing sentence**: 34 px serif, composed from facts ("Payouts are paused
  and 1 ask is past due."), with a fact line under it (`dl.facts`) and Stripe's own
  banner quoted.

## Component patterns (measured)

- **Button**: 34 px min height, 0 12px padding, 4 px radius, 500 weight. The primary
  is carbon, danger is stamp red (deletes only), and quiet is text on paper.
- **Input / select**: 34 px min height, 6px 8px padding, sunk paper, a
  `--rule-strong` border. A select is drawn (`appearance: none`, a two-gradient
  chevron in `--graphite`), because WebKit's native select ignores `min-height`.
- **Review dialog**: native `<dialog>` (it traps and restores focus for free), 10 px
  radius, `--lift`, a sticky foot. The confirm is a checkbox, or the target's id
  typed for a delete or a verified mutation. After the send the dialog is retitled
  (Sent once, Uploaded once, Refused by Stripe, Not sent, Sent once, outcome
  unknown).
- **Docket entry**: a mark, a serif title, then label/value lines (Why, Next,
  Exhibit) at 11 px uppercase graphite labels; a repeated cause collapses to "Same
  cause and next step as above".
- **Upload drop zone**: a dashed `--rule-ink` border on sunk paper, 72 px min
  height. It turns carbon on hover or drag-over and solid once a file is picked.

## Checks this system passed (2026-12-16)

WebKit 27.2 and Chrome for Testing, light and dark, 1440 and 390 px, 16 views. The
results were zero axe violations (WCAG 2.2 AA and best practice), zero console
errors, zero horizontal overflow and zero long tasks, on a fake-wire server and on
the live read-only one. Firefox drove the upload and the verified mutation.
