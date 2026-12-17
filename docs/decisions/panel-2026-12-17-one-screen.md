# The panel on one screen, 2026-12-17: decisions of record

Igor: "Make panel decently usable. Avoid long scrollings, avoid text pollution. Well,
fix it". No live call was made: everything was measured on a fake-wire demo built from
the invented business in `agent-suite/tests/test_situation.py` (7 cases, the website
and a date of birth missing, a bank holder spelled differently).

- **What made the pages long.** Everything was open at once: 8 findings, each with its
  meaning, record, steps and link; every case with its full status, flag sentences that
  repeated its stamps, and every message; 4 doors of 5 rows each; two long drafts one
  under the other. Then repeats: the plan restated the findings, the kicker restated the
  crumb and the "checked" time in the bar, the account's name and state sat in the index
  and again on the cover, "To send it: open the Help menu…" was printed twice. At
  1440 px about 40% of the width was empty, because every page was one column of
  860–900 px.
- **Summary first, detail on demand, one open at a time.** A finding, a case, a door and
  a details group is one row: stamp and title (a case also shows its age and waiting
  strip) that opens on the rest. Rows of a list share a `<details name>`, so opening one
  closes the other (Chrome 120, Safari 17.2 and Firefox 130 support this; an older engine
  lets several stay open, nothing breaks). The body is built when first opened. An
  opened row whose summary ends up under the bar is scrolled back into view. A page
  that has only one finding opens it.
- **Side by side when there is room.** A container query on `.page` (content box 960 px
  or more) puts the plan beside the findings, and the doors beside what to send. The
  case-row strip goes beside its text from 860 px. The query is on the
  page, not the viewport, because the index takes 252 px of a wide screen.
- **A finding row is a title with a tag** (Igor, on the first version of the list:
  "this piece sucks"). The stamp sat before the title, so the 8 titles started at 8
  different x positions and wrapped lines ran back under the stamp; tone was said three
  times (a 3 px bar, the stamp's color, a double-ruled strong stamp on 5 of 8); every
  title was serif 17 px semibold. Now the title comes first, in the plan's sans at
  16 px/500, at one left edge; the stamp is a quiet tag on the right edge (above the
  title under 640 px); the bar is gone. The asides "Open one for its facts" and "Open
  one for its messages" went too: the chevrons say it.
- **The open case is in the address** (`#/cases/<id>`, written with
  `history.replaceState` so the back button is not filled with case clicks). A reload or
  a shared link opens it; a repaint after a check keeps it open.
- **The complaint and the dated record are tabs**, not two long boxes: one is shown at
  a time, both are built at once so an edit in one survives switching.
- **Words cut.** No kicker on a plain page (the crumb names it); the cover's kicker is
  the account name only. Ledes are one sentence. The Look only note is one line.
  "Waiting on Stripe" is one sentence and two links. A field's wire key moved from a
  visible line to the label's `title`.
- **A missing field is said once** (engine, `checkup.run(…, asked=…)`). The missing
  website showed three times on Fix: as Stripe's ask, as the check-up's "no website",
  and in "asked for before". Now a fix item whose every field Stripe asks for now is
  dropped (the ask carries Stripe's date), and "asked for before" does not name a field
  that is asked now or that a to-fix item already names; it counts it ("1 more is listed
  above") and disappears when nothing is left to name. Pinned by
  `test_a_missing_field_is_said_once`.

- **The owner reads steps, not findings** (Igor, on the restyled list: "the problem was
  never the design", then: "records don't interest people"). The cover said each fact
  three or four times: the headline, a facts strip, 4 plan steps, then 8 findings that
  restated all three, each linking to a page that said it again. Now the cover is the
  headline, one line of numbers, and the steps. The engine moved each finding's point
  into the step it argues for (`situation.build`): the cases step says how many replies
  only say "we are reviewing" and how many cases are marked on you; the outside step
  says Stripe's required action is its own review, its date binds you, and when it was
  "escalated"; the fix step says a review names one problem at a time. Each step's link
  names where it goes (`toText`: "See what to fix", "Get the messages", "Get the
  complaint"). Findings are still made, for agents and **All findings**; the index's
  count beside the cover is now the steps not done. The headline line no longer counts
  "things you can answer today": it disagreed with step 1's count, which includes the
  check-up. Pinned by `test_each_step_says_why_with_its_numbers`.
- **No counter strips, no "record".** The counter strips on Cases (open, since, only
  "reviewing", closed unanswered, oldest unanswered) and Fix (asks, to fix, worth a
  look, in order) repeated the title and each section's count; they are gone, and the
  cases title carries the one number that matters ("5 open cases, and 8 of Stripe's 10
  replies say nothing"). Words a person does not use went: "Set the record straight"
  is "Where they say you are the hold-up", "The dated record" tab is "Your contacts
  with support", the check-up's "differs between records" is "is not the same
  everywhere", "Your business record" is "Your business details". Fix lost its lede;
  Outside's two paragraphs of preamble (who you deal with, the ombudsman note) are
  small print under the doors; a US state is spelled out ("Oregon", not "OR"); a
  value's "source" link shows on hover where a pointer can hover.

- **A newcomer's order, as tiles** (Igor: "have u heard abou tiles?", then: "think what
  a complete newbie normal person would like to see and check and fix, and most
  important: in which order"). The order is: see what is going on; give Stripe what it
  asks for (the only thing that can lift a restriction); fix what does not match
  (before the next review stops on it); write to Stripe once (after, so the message
  can say nothing is missing); complain formally when support is stuck, since a formal
  complaint has a deadline and a case has none. Taking sales elsewhere runs alongside,
  so it is a "Meanwhile" line under the steps, not a step. The pages are named after
  their step (Fix your information, Write to Stripe, Complain formally) and each page
  is in the same order inside: Fix opens on what Stripe asks for, then what does not
  match; Complain formally opens on the complaint to send Stripe, then where to go if
  it is not settled in 15 business days.
- **A step is a tile**: a short title, one figure, a few words for what the figure
  counts, a link that names where it goes. The engine makes them (`situation.build`:
  each step has `figure`, `caption`, `at` for the section it opens on, `meanwhile`;
  `body` keeps the sentence for agents), and `recourse.answer_within` gives the
  complaint's figure (15 business days in most countries). Pinned by
  `test_each_step_is_a_tile_with_one_figure`. Cases are tiles too, and each case has
  its own page (`#/cases/<id>`), so the address says which case is open and Back
  returns to the list. The bodies outside Stripe are tiles that pick the one shown
  under them. On a phone a tile is a short row (the figure beside its caption), and the
  case list drops the waiting strips, which the case's page shows with their dates.

Measured at 1440 × 900 (height of the page, words in `main`), before → after:

| Page | Height: before → folds → steps → tiles | Words |
|---|---|---|
| What is going on | 4,136 → 1,019 → 900 → 900 px (no scroll) | 1,092 → 279 → 204 → 125 |
| Fix your information | 1,805 → 1,425 → 1,184 → 1,184 px | 335 → 240 → 185 → 183 |
| Write to Stripe | 3,987 → 1,415 → 1,317 → 1,306 px | 888 → 267 → 249 → 250 |
| One case (new page) | 1,339 px | 227 |
| Complain formally | 3,268 → 1,203 → 1,156 → 962 px | 645 → 290 → 269 → 298 |
| Your details | 2,020 → 914 px | 190 → 101 |

Complain formally gained words (the deadlines Stripe gives itself, and where to send
the complaint, now on the page) and lost height.

At 390 × 844 now: the cover 920 px, Fix 1,388, Write to Stripe 1,881 (2,515 before the
phone rules), one case 1,625, Complain formally 1,817, Your details 1,359; no horizontal
overflow on any of them.
- **One message, one card** (Igor, on the two send cards: "this piece is a mess"). The
  step is "Write to Stripe once", yet the page had two cards: the message for the case
  to keep, which ends "This is the only case I will write in", and a short reply to
  send in every case marked as waiting on the owner. Up to four messages, and the two
  contradicted each other. Now there is one draft (`situation.build`: `drafts.keep`
  only; `drafts.unasked` is gone). The cases marked as waiting on the owner with
  nothing asked are named in it in one line, by subject and opening date, and nothing
  is written in them: if Stripe closes one, the kept case and the complaint's list of
  contacts still carry the fact. A case that is not the one to keep says "Nothing to
  send here" and links to the one that is. Pinned by `test_the_drafts_carry_the_facts`
  and `test_each_step_says_why_with_its_numbers`.
  Measured on the fake data in Chrome: the cases page is 1272 px at 1440 (was 1306),
  202 words (was 250), one draft; 1474 px at 390 (was 1881); a case's page 1218 px; no
  overflow, no console errors. Safari and Firefox were not run for this round.
- **Read cold, named short** (Igor, on the "Write to Stripe once" tile: "without the
  inside context, what can u infer/understand of this card alone?", then "be brandy in
  the titles, not LOTR-styled titles"). Every element was read as by someone who has
  seen nothing else. What changed:
  - Titles are names, not sentences. Pages: Overview, Your information, Support cases,
    Formal complaint, Saved details, Activity. The headline is a status ("Payouts
    stopped", "Account restricted", "Things to settle", "In good standing"); the
    sentence moved to the line under it. Sections: Next steps, Requested by Stripe,
    Missing or mismatched, Waiting on Stripe, Your message, Cases, Messages, 1. To
    Stripe, 2. Outside Stripe, Changes sent, Changes seen.
  - A tile has no big figure. The 5 on "Write to Stripe once" was the loudest thing on
    the tile and not the thing to act on. The caption now says what the step is, what
    it is for and its counts in a sentence (`situation.build`; `figure` is gone from a
    step). Pinned by `test_each_step_explains_itself_alone`.
  - Stamps say what they mean: Shown as your turn (was Marked on you), Only “reviewing”
    (Stalling), Closed, then reopened (Closed on you), Passed around (Many hands), Write
    in this one (Keep this one). On a case's page each stamp sits beside its sentence
    instead of a row of stamps over an unlinked list.
  - The index counts only what a count can say: things to settle beside Your
    information, open cases (quiet) beside Support cases. The count beside the cover
    (steps not done) is gone.
  - Cut: the account's name over the headline (the index has it), the Business/People
    tag on a check-up item, "(started without --allow-writes)", "re-read", "answers
    held", "Kept here" (now "On this computer").
  This supersedes the tile and title wording in the bullets above.
  Measured after it on the fake data in Chrome, light and dark: at 1440 px the overview
  is 900 px tall (180 words), Your information 1216, Support cases 1344, a case 1223,
  Formal complaint 1016; at 390 px 938, 1444, 1517, 1662 and 1866. The overview has
  more words than before (125) because each tile now explains itself. No overflow, no
  console errors. Safari and Firefox were not run for this round.

- **A case reads as a chat; the representative is named** (later the same day). Igor:
  "Style the support cases chat style", and why "You (representative)" showed someone
  else's name.
  - A case's messages are bubbles, Stripe left and you right, the sender's name and
    date above each; an ask or a holding reply carries a stamp; a close or reopen is a
    line across. The reply box moved under the thread.
  - Saved details' person group was labelled "You (representative)", but it is seeded
    from whoever Stripe has as the account's representative, who need not be the
    person signed in. It is now "Representative" (and "Representative’s address"),
    the person's name is on the group's line, and one sentence says it may not be you.
  - Replying from the panel stays off. The reply route
    (`POST /ajax/support/copilot/support_conversations/{id}`, field `message`) is
    catalogued as appending the message but collapsing its line breaks, and the new
    message is absent from the response and from an immediate re-read, so a send
    could not be confirmed and would have to be reported as unsure (rule 9). It is a
    write on the live account; it waits for Igor's order.
  Measured on the fake data in Chrome, light and dark: chat at 1440 and 390 px, no
  overflow, no console errors.

- **A case in short: one tile that says what to do, flat facts under it; step
  "Message to Stripe" says what becomes of the other cases** (later still, after the
  page could send). Igor: "replace the cases pages summary per tiles", and of the
  step: "what about the other cases? it doesn't say anything". Then, on an audit of
  the first cut against his own account: "fix it all, you're right".
  - A case's page opened on two paragraphs and a list of stamps with a sentence each
    (128 words on the fullest case). The first cut made one tile per fact. On a real
    case it failed six ways: three tiles stated one fact ("asked you for nothing"
    twice, word for word); the red dot sat on a tile that needed nothing while the
    instruction had none; a long case title took three lines and stretched the row;
    facts looked as pressable as the Overview's tiles; five tiles in three columns
    left a hole; "Only “reviewing”" meant little as a title.
  - What it is now: one verdict tile across the page (`caseVerdict` in
    `lib/plain.js`): the title is the instruction, the caption is who wrote last and
    where the message goes, and on a case to leave alone the tile links to the case
    to write in, named on one line. Under it, flat facts (`caseFacts`): no box, a
    title that stands alone with the count in it, an amber dot on a problem. Stripe's
    label is a fact only when it says "waiting on you" and nothing was asked. No fact
    repeats a sentence of the verdict; a test holds that. Red is gone from this page.
  - On a phone the facts are one row to swipe; stacked they were a screen of their own.
  - The step's caption named no case and said only "one of your N open support
    cases, not in all of them". It is now two sentences: "One message, ready to
    send, in one case: “…”. Leave your other N open cases as they are, and open no
    new one." When Stripe asked something in one of the others, it says to answer
    that there and write nothing else. A case title is cut at a word to 40
    characters inside the sentence. What the message asks left the tile: it is in
    the message. The link reads "Review and send".
  - The demo's cases had one-word titles, which is why the long-title failures were
    not seen before Igor's screenshot. The demo's case to keep now has an 80-character
    title.
  Measured on the fake data in Chrome, fullest case: the summary went from 411 px
  to 321 px at 1440 px (first message at 528 px, was 617) and from 651 px to 433 px
  at 390 px (first message at 653 px, was 849); 88 words, was 128. The step tile:
  32 words while earlier steps are open, 198 px tall at 1440 px (the first cut was
  58 words, 254 px). No sideways overflow of the page at 390, 768 and 1440 px,
  light and dark, no console errors. Tests: 450 engine (1 new), 50 page (4 new),
  sixteen mutations caught. Not verified: Safari and Firefox, touch on a real
  phone, a screen reader on the swipe row, the live account.

Checked: `pnpm --filter @strike/panel check` (45 page tests, 25 server tests, eslint,
tsc), `pnpm --filter @strike/panel build`, the suite's `pnpm test` (every file;
`tests/test_situation.py` 46), Chrome through agent-browser: no console errors on any
view, no horizontal overflow at 390 px, light and dark, arrow keys/Home/End on the tabs
and the tile tabs, one fold open at a time, a case opened from its address on a fresh
load.

Not verified: Safari and Firefox (the exclusive `<details name>` and the container
queries were not driven there), axe, screen readers, the live account. The under-the-hood
pages (all findings, requirements, the account file, every route) were not changed; at
390 px all findings is still 2,931 px tall.
