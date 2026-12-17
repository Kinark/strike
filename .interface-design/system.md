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
  atlas. Use these words in the code and under the hood. The plain pages use the
  owner's words instead (see "The plain pages").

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

- **The hues are the logo's** (`assets/logo/`, 2026-12-17). Its field of blue is
  carbon (hue 261), its navy is the ink and the night file's paper (261), the banknote
  glass of its S is the paper (200) and the night file's ink (185), and the mint of its
  highlight is the note green (168). Stamp red and amber are not in the logo and did
  not move: they carry a meaning. Lightness steps are the ones measured before, so no
  contrast pair fell (graphite 5.19:1 or more on every paper, 4.88:1 on carbon tint;
  carbon 6.57:1 or more as text).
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
- **Radius**: 3 for stamps, 4 for controls, 6 for panels, 10 for dialogs, 14 for a
  chat bubble (`--r-bubble`).
- **Motion**: `--ease` `cubic-bezier(0.23, 1, 0.32, 1)` at 120, 180 or 240 ms,
  transform and opacity only, with `prefers-reduced-motion` honored.
  - The palette and shortcuts get no animation.
  - There is no page crossfade: a view transition swallowed a click right after
    navigation.
- **Proportions**: the index is 252 px; reading measure is 68ch; pages are at most
  1180 px wide; the bar is 52 px high.
- **The mark**: the logo at 32 px (`--mark`) heads the index, beside the account's
  label and name. It is decorative (`alt=""`): the page title already says strike. The
  same logo is the tab icon. The files in `static/img/` are cut by
  `tools/build_brand.py`, never by hand.

## Signature elements

- **Stamps**: uppercase, 600, 10.5 px, 18 px high, 5 px padding. A strong stamp gets
  a border plus an offset outline (a double rule). Examples: RESTRICTED, PAST DUE,
  SENT, UPLOADED, NOT SENT, FAILED, LIVE, SANDBOX, VERIFIED MUTATION.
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
  radius, `--lift`, a sticky foot. It opens on the receipt: the change is sent by the
  button that opened it, with no confirm step. The dialog is titled
  (Sent, Uploaded, Refused by Stripe, Not sent, Failed, Stopped, and for a repeat
  You just sent this, It may have arrived, Already on its way).
- **A send, watched** (`.sending`, in the dialog's waiting line or a reply box's status
  line): one sentence, then after 2.5 s the seconds in tabular graphite (hidden from
  screen readers, which hear the sentence only when it changes) and a quiet "Stop
  waiting". A repeat replaces it with the engine's sentence in ink on its own line and
  two buttons: "Leave it" (primary, focused) and "Send it again" (quiet). The dialog's
  travelling rule is hidden while the question is open: nothing is on its way.
- **Docket entry**: a mark, a serif title, then label/value lines (Why, Next,
  Exhibit) at 11 px uppercase graphite labels; a repeated cause collapses to "Same
  cause and next step as above".
- **Upload drop zone**: a dashed `--rule-ink` border on sunk paper, 72 px min
  height. It turns carbon on hover or drag-over and solid once a file is picked.

## The plain pages (2026-12-16): the file's cover memo

The panel now leads with four pages for an owner who does not know what an API is,
in the order a newcomer takes them: Overview, Your information, Support cases, Formal
complaint. A title is a short name (a page, a section, a tile); the sentence that
explains it goes under it. They use the same paper, ink and stamps. What changes is the reader: stressed, not technical, and
reading rather than scanning.

- **Type**: body at `--t-read` (16 px, line-height 1.55) at the reading measure.
  Titles stay serif. Mono does not appear: no route, id or status code is
  shown on a plain page. The index's four plain entries are 15 px, 500, 38 px high;
  everything raw sits under a closed "Under the hood".
- **Words**: what the account's answers show and what that does to the owner, with
  the numbers. Never a claim about why, and never "the record": the owner reads what
  to do and the fact that makes it the thing to do. Findings and their stamps (MONEY
  HELD, NOT YOURS TO DO, THEIR DATE, LOOP…) live under the hood; a plain page shows
  only a case's stamps and WRITE IN THIS ONE.
- **The waiting strip** (signature): one support case as two lanes over time, 20 px
  each, with a 52 px label column. Your messages are 9 px ink dots; Stripe's replies
  are carbon dots when it answered or asked, hollow graphite rings when it only said
  it is reviewing, and an 11 px stamp-red cross where it closed the case. A
  stamp-wash band at the end is how long your last message has waited. Positions are
  one scalar (percent of the case's span), set through CSSOM.
- **One screen, summary first** (2026-12-17): a list is tiles or rows. A tile is a
  summary that links to the thing's own page (a step, a case) or picks what is shown
  under the list (a door); a row is a fold whose summary is the thing's title and
  whose body is the detail. Rows of one list share a `name`, so one is open at a
  time. A page says each sentence once: no
  kicker that repeats the crumb, no lede that repeats the headline, no counter strip
  that repeats the title or a section's count. Small print (where a value was read,
  who the complaint is addressed to) sits under what it qualifies, not above it; a
  value's "source" link shows on hover where a pointer can hover.
- **Row fold** (`.fold--row`): full width, 44 px or more, 12 px graphite chevron
  (ink when open), hover `--paper-shade`, a rule between rows; the body is indented
  to the title.
- **Split** (`.split`): two equal columns when the page's content box is 960 px or
  more (a container query on `.page`): the complaint beside where to go next. One
  column below that.
- **Tile** (`.tile`): raised paper, a 1 px rule-strong border, 6 px radius, 16 px
  padding; the whole tile is the link (border to rule-ink on hover). Top to bottom: a
  22 px numbered ring (a note-green tick when done) and a 15 px/600 title, a pencil 13 px caption
  that explains the tile to someone who has read nothing else, and a carbon
  13 px link that names where it goes ("Answer them →"). Two columns from 520 px of
  content; the steps in one row from 960 px, cases in three. No big figure: a number lives in the caption's sentence.
  A tile with a tone carries an 8 px dot before its title (amber, carbon); the title's
  words say what it means, the dot never does it alone. Carbon is "this needs you";
  amber is "the record shows a problem". Red is not used on a case's page: it reads
  as "act on this" next to a tile that says there is nothing to do.
- **Verdict tile** (`.tile--verdict`, the top of a case's page): one tile across the
  page, 12 px by 16 px padding. The title is the instruction ("Leave this one as it
  is"); the caption, 15 px, is who wrote last and where the message goes. When it
  sends you to another case the whole tile is the link and its last line is that
  case's name on one line, cut with an ellipsis where the tile ends, then the day
  it was opened.
- **Facts** (`.shows`, under the verdict): not tiles. No box and nothing to press: a
  1 px rule-strong line over each, a 13 px/600 title that stands alone (a count goes
  in the title: "4 of 5 replies only say “reviewing”"), a pencil 13 px caption. As
  many to a row as fit at 14 rem or more, so a short list leaves no empty box. No
  fact repeats a sentence of the verdict. Below 520 px they are one row that scrolls
  sideways: each 72% of the content width so the next one shows, bled to the
  screen's edges, snapping to a fact's start (`proximity`). The row takes keyboard
  focus only while it scrolls.
- **Case tile**: the subject in serif 17 px, its age, its stamps, and the waiting
  strip at the foot, hidden from screen readers (the case's page says it in words)
  and, below 520 px, from sight: a phone shows the strip on the case's page.
- **Chat** (`.msgs`, a case's messages): bubbles at most 82% of a 820 px column
  (92% below 640 px). Stripe's on the left on raised paper with a rule-strong border,
  yours on the right on carbon wash with no border; corners `--r-bubble` (14 px) with
  the tail corner at `--r-stamp`. A holding reply is a dashed amber, transparent
  bubble (hollow, as on the strip). The sender and date sit above the bubble in 12 px
  graphite; a close or reopen is a centred dated line between two rules (a close in
  stamp red). A message sent from here that Stripe's copy does not show yet is
  a dashed carbon, transparent bubble on the right, and its line above says so in
  words; a ` ¶ ` in a message starts a new paragraph. The reply box comes after
  the thread.
- **Reply box** (`.reply`, every read case): the draft box with "Send in this case"
  as the primary button (send icon) and Copy as the quiet one, then one status line
  (`.send__says`, 13 px pencil; stamp red at 500 when Stripe refused), then where
  the message goes. After a send the box is emptied and focus lands on the status
  line. While a sent message is pending the box stays empty at 4 rows.
- **Tile tabs** (`.tabs--tiles`): tiles that pick what is shown under them (the
  bodies to go to after the complaint). The selected one has an inset 1 px ink ring.
  Arrow keys (all four), Home and End move between them.
- **Send card** (`.send`): raised paper, a rule-strong border, 6 px radius, 16 px
  padding, at most 860 px wide; a pencil lead, the reply box (or, for the complaint, the draft and where to
  paste it). One per
  page. Below 520 px the draft is 10 em high (it scrolls).
- **Tabs**: a segmented control on sunk paper (3 px inset, 1 px rule); the selected
  tab is raised paper with a rule-strong ring. Arrow keys, Home and End move between
  tabs.
- **Check-up item**: a 12 px state mark (filled stamp red: to fix; amber ring: worth a
  look; note green with a tick: in order), the title at 16 px/600, and the places that
  hold the fact as a two-column list on sunk paper, each with a small "source" link.
- **Fixer**: raised paper, 16 px padding, 40 px inputs, chips (32 px, 16 px radius) for
  "Make them all say", one primary button per request. A request for a document
  is the same card with a file box in place of the inputs and "Send the document"
  as its button. A field the map does not list is an ordinary input; one 13 px
  note under the fields says Stripe may refuse it.
- **Draft box**: an editable textarea on sunk paper with Copy (primary) and Save as a
  file (quiet). Where the page can send the text itself, the send button is the
  primary one and Copy is quiet.
- **Fold**: a carbon text summary with a 12 px chevron; the body is built when first
  opened. An opened row whose summary ends up under the bar is scrolled back into
  view.

## Checks this system passed (2026-12-16)

WebKit 27.2 and Chrome for Testing, light and dark, 1440 and 390 px, 16 views. The
results were zero axe violations (WCAG 2.2 AA and best practice), zero console
errors, zero horizontal overflow and zero long tasks, on a fake-wire server and on
the live read-only one. Firefox drove the upload and the verified mutation.
