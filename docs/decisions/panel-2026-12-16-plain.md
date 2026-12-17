# The plain panel, 2026-12-16 — decisions of record

A record of decisions, moved out of `CLAUDE.md` on 2026-12-17. It is history: where a later record or the code disagrees, the later one wins.

Igor: "rewrite the panel from the perspective of people who doesn't even know wtf is an
API, graphql or endpoint. It needs to be a self-serving panel for people to fix up their
stripe's accounts info. raw info is the last thing we need. smart inferring of what's
actually goingon […] and what to do next in each situation (opening cases in gov
services, where and how; fix conflicting or missing info across account etc)." He named
the patterns: many tickets saying the same; a due item pointing at support with cases
already open; escalation; deadlines; a holding reply that flips a case to "action
required"; one wrong item exposed per review round; payouts and refunds blocked while
sales are still taken. Later: "don't delegate subagents" (the one research agent was
stopped and returned nothing) and "stripe is international, I'm the only 'brazilian
element' around" (the doors key on the account's country, never the owner's). **No write
was sent; every live call was a read.**

- **The rule for what the panel says**: a finding states what the record shows and what
  that does to the owner, with the counts and dates it rests on. It never states why
  Stripe does it. The brief's readings of intent ("so they can delay", "shady") are the
  owner's; the shipped words are the observable half: a reply that "asks you for
  nothing, answers nothing and gives no date", a case "marked waiting on you, and
  nothing was asked", a date that "binds you, not Stripe". This keeps a public tool to
  claims its own data proves. Test-pinned the other way too: the plain pages never
  contain a route, a status code or an account id (`test_the_plain_pages_never_speak_in_routes`).
- **Measured on the live account first** (reads only, bodies kept in a 0700 directory
  under `/tmp/strike-<uid>/`, never in the repo), because the rules had to fit real
  shapes:
  - `GET /v1/reporting/execute_data_story` (the support center's list) gives one row per
    case: status, substatus, channel, topic, created, updated. Its enums come quoted
    (`"OPEN"`), and its columns are read by name.
  - `GET /ajax/support/copilot/support_conversations/{support_conversation}` gives each
    case's `transcript` (emails with `author_type` visitor/agent, chats with a
    `history`), its `timeline` (created, solved, reopened, acknowledged) and its own
    `status`/`substatus`. **The list said `TICKET_IN_PROGRESS` where the case said
    `action_required`**: the flip Igor described is visible only in the case itself.
  - `GET /v1/risk/account_status` tasks carry `resolution_path: "support"`,
    `resolution_status`, `requirements: []`, a `cta` and
    `estimated_review_completion_date`. A task with no requirement and a support path
    is the "due item nobody can do".
- **Five engine modules, all pure** (`agent-suite/strike/`; the engine holds the
  logic so agents can get it later, see Next task 9):
  - `cases.py`. `kinds(text)` says what a reply does: `ask`, `hold`, `answer`, plus
    `escalation`. The quoted earlier message is cut first. Phrase families in English,
    with a few Portuguese and Spanish ones. Two guards against overclaiming: a reply
    matching nothing is an `answer`, and a reply over `HOLD_MAX_CHARS` is never a
    `hold`. A chat counts as one message each side, and its housekeeping lines ("left
    the channel") are dropped. Per case: who wrote last, unanswered messages and days,
    holds, closed-then-reopened cycles, sign-off names, and flags
    (`waiting_on_you_unasked`, `unanswered`, `holding`, `closed_on_you`,
    `closed_unanswered`, `escalated`, `many_hands`). Across cases: the cases since the
    oldest open one began, the loop verdict, and the case to keep (the open one where
    a real answer came last). `wanted()` caps the conversation reads at `MAX_CASES`,
    open ones first.
  - `checkup.py`. `run(account, persons, banks, company)` lists every fact as `fix`,
    `check` or `ok`, with the places that hold it and the `edits` that change it. It
    compares; it never decides which value is true. Capitals and punctuation are not a
    mismatch (`squash`). "Asked before" re-checks `previously_due`, only for heads it
    can read (`_CHECKABLE`): the first cut called two settings Stripe fills itself
    "empty".
  - `situation.py`. `build(...)` returns facts, a headline, findings (`selling-not-paid`,
    `nothing-to-do`, `their-date`, `support-loop`, `blamed`, `escalation`,
    `one-at-a-time`, `to-fix`, `asks`, `clear`), the asks in plain words with how each
    is answered (`form`, `upload`, `support`, `dashboard`), the plan and two drafts.
    "No payout for N days" counts from the last payout that arrived when that is
    earlier than the date Stripe puts on its pause (live: 34 days against 5). Dates in
    drafts are the owner's local date: the first cut used UTC and dated a message
    tomorrow.
  - `recourse.py`. `doors(country, state)`, `letter(facts)`, `record(facts, cases)`.
    Read 2026-12-16 from `stripe.com/legal/complaints`, `stripe.com/legal/spc/licenses`,
    consumerfinance.gov, the Financial Ombudsman's small-business site, fspo.ie, gov.br
    and Stripe's support pages; every door keeps its `source`. Stripe's complaints page
    has no United States section, so the US doors are the state money-transmitter
    regulator (named for six states, else looked up in Stripe's licence list), the CFPB
    (its page speaks of consumers; the door says so) and the attorney general. A
    country with no entry gets Stripe's formal complaint and a statement that its
    outside body was not looked up. **A regulator's email address is not in the code**:
    the gate allows no address outside the public domains, and it flagged two; the
    door links the page that gives it. The record lists dates and kinds, never message
    text.
  - `plain.py`. Requirement keys and wire fields in a few words; a person's key takes
    the person's name; an unknown key is read aloud, never hidden.
- **Engine**: `Engine.situation()` builds all of it from held answers, reads nothing, and
  is memoized on the read counter. `SITUATION_READS` is ten reads; `start_scan(...,
  follow=)` runs a second plan that depends on the first (one conversation per listed
  case). `dash_link()` gives a Dashboard page for what no form here changes, only for
  pages the catalog lists. `_knows(route, field)` marks fields the route map lacks
  (the person route carries only its address fields: Next task 7).
- **Panel server**: `GET /api/situation`; scan scope `checkup`; `state.brief` (tone and
  counts for the index).
- **The page**:
  - **Places**: `#/` What is going on, `#/fix`, `#/cases[/<id>]`, `#/outside`,
    `#/details`, `#/history` (was `register`). Under the hood, closed by default:
    `#/docket` (the old Standing page, every finding with its exhibit), `#/asks`,
    `#/file`, `#/atlas`, `#/r`, `#/find`. Old addresses alias. The hood opens itself
    on a raw page, and that is not saved as a preference.
  - **First read**: the fresh-start read is the check-up (24 reads, 14.3 s live), no
    longer the 96 essentials. "Check again" in the bar re-reads it.
  - **One fetch**: `store.loadSituation()` is shared by the four pages and refetched
    when the server's read counter moves. A page with an editor or a draft open is not
    redrawn (the review re-reads the account, which closed the open editor in the
    first cut).
  - **The fixer** (`ui/plain.js`): labelled fields, "Make them all say" chips from the
    spellings on file, one "Check the change" per request. The review has a `plain`
    mode: labels for field names, "Stripe has now / Will become", the carbon copy
    folded under "technical", plain receipts. The checks behind it are unchanged.
  - **The waiting strip** (the signature of these pages): one case as two lanes over
    time. Your messages on top; Stripe's under them, filled for an answer or an ask,
    hollow for a holding reply, a red cross for a close; the shaded end is how long
    your last message has waited. Positions are set through CSSOM (the CSP allows no
    inline style). It has a text equivalent for screen readers.
  - **Nothing is sent to a support case.** The reply is copied; the page says where in
    the Dashboard to paste it. `POST /ajax/support/copilot/support_conversations/{id}`
    was captured, but what it does was not established.
  - **Links out** are `https:` or `mailto:` only (`routes.outsideLink`), new tab, no
    referrer. Saving a letter is a Blob download; no account data is in the file name.
  - **Design**: the "account file" system kept; the plain pages are its cover memo, at
    `--t-read` 16 px, one column (`css/plain.css`, `.interface-design/system.md`).
- **Tests**: `agent-suite/tests/test_situation.py` (43, no wire, an invented business),
  in the package's `test` script; suite total 448. Mutation-checked: removing the
  unasked rule, the hold length cap or the name comparison each fails it. Panel server
  25 (+1: the plain pages read nothing, a check only reads). Panel JS 45 (+11:
  `plain.test.js`, the new routes). `test_situation` and `test_server` pass on
  `/usr/bin/python3` 3.9.6.
- **Verified live, look-only** (Chrome through agent-browser, 1440 and 390 px, light and
  dark): the four pages, details, history and the docket show no console error and no
  horizontal overflow; a previewed change showed "Stripe has now / Will become" and
  was not sendable. On Igor's account the findings were the ones he described, each
  with its count.
- **Not verified**: Firefox, WebKit, axe and a screen reader on the plain pages; a
  fixer's send (fake wire or live); any account outside the US; a second language in
  support replies beyond the few phrases.
- **Found on the way, left as found**: `portal`'s test "chrome nav: builds once, then
  updates the same nodes" fails at HEAD, and `pnpm build` changes
  `public/css/components.css` and `public/js/chrome.js`: the portal source was
  committed without a rebuild. Not touched here.
