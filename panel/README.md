# The account panel

Goal 3 of this project: a panel for the owner of a Stripe account, written for someone
who does not know what an API is. It reads your account through your own Dashboard
login and tells you, in plain words:

- **what is going on**: whether Stripe is taking your sales without paying you, whether
  the "required action" it shows is something you can do at all, whether your support
  cases are going in circles;
- **what to fix**: everything Stripe holds about your business, compared with itself,
  so every mismatch and gap can be settled in one sitting instead of one review at a
  time;
- **what to send**: the one message worth writing to support, drafted from your own
  dates and amounts;
- **where to go next**: Stripe's formal complaints process and the regulator or
  ombudsman for your account's country, with a complaint letter and a dated list of
  your contacts with support prepared.

Raw data comes last. Every answer Stripe gave and every route its Dashboard can call
are still here, under "Under the hood", closed until you open it.

It is a local companion: a small server on your machine holds the session and makes
the calls; the page in your browser only ever talks to that server.

## Run it

```sh
python3 -I panel/server.py                  # http://127.0.0.1:8765
```

(`pnpm dev:panel` at the repo root runs it.) There is no separate login
step. The first time the panel needs your login, it reads it from your browser. If
the browser's own login has expired, it opens the Dashboard login page and carries on
once you have signed in.

The panel needs to know which account to open. Run any agent-suite call once (it
finds the account of your Dashboard login and remembers it), or set `account_id` in
the config. The panel, the MCP server and the CLI share one config and one engine
(`agent-suite/strike/`). The first config file found wins:
1. `$STRIKE_CONFIG`
2. `~/.config/strike/config.json` (or `$STRIKE_HOME`, or `$XDG_CONFIG_HOME/strike`;
   only if you made that directory)
3. `agent-suite/local/config.json`
4. an older `panel/local/config.json`

| Config key | Meaning |
|---|---|
| `account_id` | The account the panel opens on. |
| `label` | A name for it (optional). |
| `expected_email` | The Dashboard login the session must belong to; a session for anyone else is refused. Learned at the first login when unset. |
| `session.browser` | `auto` (the default: the browser you are signed in to the Dashboard with) or a browser's name (`firefox`, `chrome`, `safari`, `arc`, …). |
| `session.dir`, `session.name` | Where the session files live (0600). Leave `dir` out for `/tmp/strike-<uid>/session`; keep it under `/tmp`. |
| `accounts` | More account ids you own (`"<ACCOUNT_ID>"` or `{"id", "label"}`). The panel only ever calls accounts listed here, never one it merely saw in a response. |
| `stripe_version_v1`, `stripe_version_gateway` | Version headers. The two are different on purpose. |
| `login_wall_timeout_s` | How long to wait for you to sign in again before giving up (1–3600 s, default 300). |

## The four pages

The four pages are the order a newcomer should take, and the index lists them in that
order: see what is going on, give Stripe what it asks for, fix what does not match,
write to Stripe once (after, so the message can say nothing is missing), and complain
formally when support is stuck. Each page fits about one screen at 1440 px; on a phone
a step is a short row. A list shows one tile or one line per thing, and its detail
opens on its own page or one at a time. No sentence is said twice on a page, and no
fact is said on two plain pages when one of them is where you act on it.

### Overview (`#/`)

A short status as the title ("Payouts stopped"), one line under it from your account's
own answers (Stripe still takes your sales, how long no payout has arrived, how much
is held), then the **next steps, in order**, as tiles in one row. A tile is a short
name, a caption that makes sense to someone who has seen nothing else (what it is,
what it is for, the counts in a sentence), and the link to where you take it. There is
no big number on a tile. A step already done shows a tick.

| Step | Its caption says | Opens |
|---|---|---|
| Stripe's requests | How many things Stripe is waiting for from you, naming the first two, and how many are past Stripe's date. | Your information, at what Stripe requested. |
| Your information | How many things are missing, or written differently in different places. When there are none, the step is ticked: "Nothing is missing or mismatched". | Your information, at what does not match. |
| Message to Stripe | Two sentences: "One message, ready to send, in one case", naming the case (its title cut at a word to 40 characters), and what becomes of the others: "Leave your other N open cases as they are, and open no new one". If Stripe asked you something in one of the others, it says to answer that there and write nothing else. While the steps above are not done: "Do the earlier steps first". Its link reads "Review and send". What the message asks is in the message, on the page it opens. | Support cases. |
| Formal complaint | That support has no deadline and a formal complaint does (15 business days in most countries), and that the letter is ready. Shown when the account is restricted and support is going in circles, asks only to "contact support", or has been stuck for weeks. | Formal complaint. |

Under the tiles, **Meanwhile** (not a step: it runs alongside them): when payments are
on and payouts are off, that every sale through Stripe adds to what is held.

Each step also
carries a sentence with its facts (`body`), for agents.

The findings behind the steps are not on this page (Igor: "records don't interest
people"). They are still made, for agents and under the hood (**All findings**):

| Stamp | When |
|---|---|
| Money held | Payments are on while payouts are off or paused. It says how much is held and since when no payout arrived. |
| Not yours to do | Stripe lists a required action that names no document and no field, only "contact support", and your cases are already open. |
| Their date | Stripe shows a date on a restriction. It says what the date is (the day the restriction applied, or may apply) and that nothing commits Stripe to answer by any date. |
| Loop | Several cases about the same thing, and most of Stripe's replies say only "we are reviewing". |
| Marked on you | A case is shown as waiting on you, and Stripe's last message there asked you for nothing. |
| Escalated | Stripe's replies say "escalated" or name another team, and nothing visible has changed since. |
| One at a time | The account is restricted and Stripe has required many things over time: check them all now rather than hear the next one after the next wait. |
| Asked of you | Requirements you can really answer, with a field or a document. |
| Clear | Nothing is holding the account. |

A finding, and a step, states what your account's answers show and what that does to
you. It does not claim to know why Stripe does it.

### Your information (`#/fix`)

The line under its title is the count ("Stripe is waiting for 2 things from you, and 2
more are missing or do not match."), and its sections are in the order to work through
them:

1. **Requested by Stripe**: each requirement in plain words, with its
   date and the one way it is answered: a field here ("Answer it"), or a document
   picked here ("Send the document": the file is uploaded and attached to what asked
   for it, in one go).
2. **Missing or mismatched**, from the check-up. It compares four answers (the
   account, its people, its bank accounts, the company registration when Stripe holds
   one):
   - the legal name, in every place that holds it (the account, the registration, each
     bank account's holder name);
   - the business address across records, and a second country on file;
   - the business phone, and whether it is from the account's country;
   - the tax ID and registration number against the registration;
   - the public details Stripe reviews (name, website, description, category, support
     contacts), the account email, the terms;
   - each person: missing name, date of birth, address, ID number or title; identity not
     verified, with Stripe's own reason; no representative, or one living in another
     country; owners' shares over 100%;
   - each bank account: rejected, asked for more, in another country or currency;
   - everything Stripe has asked for before, checked again for empties.
3. **Worth a look**: what the check-up could not call wrong, but may be.
4. **On Stripe's side**: a requirement that names no field and no document, only
   "contact support", is a review on Stripe's side; it links to your support case,
   where the answer is sent from here, and the formal complaint.

Then, folded: what is in order, and what Stripe will ask for later. A step's tile opens
the page at its section (`#/fix/asks`, `#/fix/to-fix`).

A missing field Stripe asks for now is listed once, under what Stripe asks for, with
its date; the check-up does not repeat it, and "asked for before" counts a field it
has already named without naming it again.

"Change it" opens a few labelled fields. Where several places should say the same
thing, "Make them all say" offers the spellings on file. "Send the change" sends
it at once and shows what Stripe had and what it has now. Every missing detail of a
person has its field (name, date of birth, address, email, phone, ID number, title).
A field the route map does not carry is sent like the others once you change it, with
one line saying Stripe may refuse it; the link to the Dashboard page stays beside it.
An identity or a business Stripe has not verified gets "Send a document".

### Support cases (`#/cases`)

Your support cases, read together. The line under the title says what they add up to
("5 open. 8 of Stripe's 10 replies only say “we are reviewing”."). First **your message**, on one card: the
case to write it in (the open one where a person last gave a real answer) and the
message, drafted from your account's dates and amounts, in a box you can edit, with a
Copy button. Cases marked as waiting on you with nothing asked get a line in that
message; nothing is written in them. **Send in this case** sends what is in the
box as a reply in that case, at once, the way the Dashboard's own reply box does;
Copy is still there to paste it yourself.

Then **your cases**, one tile each: its subject, its age, its stamps (Write in this one,
Shown as your turn, No answer, Only “reviewing”, Closed then reopened, Escalated,
Passed around) and its
waiting strip. A tile opens the case on its own page (`#/cases/<id>`), which has:

- **what to do in this case, as one tile** across the page, under a line with when
  it was opened, by whom and how. Its title is the instruction and its sentence is
  who wrote last:
  - "Write in this one" on the case your one message goes in, with what becomes of
    your other open cases;
  - "Leave this one as it is" on any other open case. The tile is the link to the
    case to write in, named on one line (a long title is cut where the tile ends)
    with the day it was opened;
  - "Answer it here" when Stripe asked you something in this one;
  - "Closed" or "Closed unanswered" on a closed case;
- **what the record shows**, as a few flat facts under the tile: no boxes, nothing to
  press, a rule over each and an amber dot on the ones that are a problem. A fact's
  title stands alone, and none repeats the tile:
  - "Shown as waiting on you", only when Stripe's label says so and nothing in the
    case waits on you;
  - the replies counted in the title ("4 of 5 replies only say “reviewing”", "All 3
    replies only say “reviewing”", "No reply from Stripe"), with how many times you
    wrote;
  - one for each other thing the record shows: Escalated; Closed, then reopened;
    Passed around.

  As many facts to a row as fit. On a phone they are one row you swipe sideways,
  with the next one showing at the edge;
- **the waiting strip** with its dates: your messages on top; under them Stripe's
  replies, filled when it answered or asked you something, hollow when it only said it
  is reviewing, a red cross where it closed the case. The shaded end is how long your
  last message has waited. On a phone the strip is shown only here;
- every message as a chat: Stripe's on the left with the sender's name, yours on the
  right; a reply that asks you for something or only says it is reviewing carries a
  stamp (the second is a hollow, dashed bubble, as on the strip); a close or a reopen
  is a dated line across;
- under the thread, a reply box: the one message, if this is the case to write in;
  an empty box otherwise (the tile at the top names the case your one message goes in). A
  closed case says so. **Send in this case** sends it once. Stripe keeps a message
  as one block of text, so each paragraph break is sent as ` ¶ `. Stripe's copy of
  the case shows a new reply late: until it does, the message sits in the thread
  with a dashed outline, "sent from here, not in Stripe's copy yet", and the box is
  not refilled with the draft. A reply Stripe refuses stays in the box, with what
  Stripe said.

How a reply is read (`agent-suite/strike/cases.py`): the quoted earlier message is
cut off, then phrase families decide whether the reply asks you for something, only
says it is reviewing, or answers. A reply that matches nothing counts as an answer,
and a long reply is never called a holding reply. The rules are English, with a few
Portuguese and Spanish phrases.

### Formal complaint (`#/outside`)

A formal complaint has a deadline; a support case does not. The page is in the order
to use it:

- **1. To Stripe**: Stripe's formal complaints process, a form and an
  address separate from support. Two tabs: the **letter**, drafted (only dates,
  counts and amounts from your own account), and your **support history** (one
  dated line per message and status change, never the messages themselves). Both can
  be copied or saved as a text file. Under them, the deadlines Stripe publishes for
  itself (most places: acknowledged in 5 business days, answered in 15, never later
  than 35).
- **2. Outside Stripe**, for when Stripe has not settled it in 15 business days: the bodies outside Stripe for the
  account's country, as tiles; the one picked shows how to file, who can use it, what
  to do first, what happens next and what it costs, and the official page it was read
  from (on 2026-12-16).

| Account in | Doors |
|---|---|
| Any country | Stripe's formal complaints process: a form and an address separate from support, with deadlines Stripe publishes for itself (most places: acknowledged in 5 business days, answered in 15, never later than 35). |
| United States | The state regulator that licenses Stripe Payments Company as a money transmitter; the CFPB; the state attorney general. |
| UK, Switzerland, Gibraltar | Financial Ombudsman Service. |
| EEA | Financial Services and Pensions Ombudsman (Ireland). |
| Brazil | Stripe's Ouvidoria; Banco Central do Brasil. |
| Australia, New Zealand, India | AFCA; FSCL; Stripe's Nodal Officer, then the RBI Ombudsman. |
| Canada, Malaysia | Stripe's own process only: its complaints page names no outside body. |
| Elsewhere | The formal complaint, and a note that the outside body was not looked up. |

Which doors apply follows the account's country, not where you live: the Stripe
company you deal with is the one that serves the account, named in small print under
the doors (a US state is spelled out: "Oregon", not "OR").

This page is not legal advice.

## The other pages

- **Saved details** (`#/details`): the facts Stripe's forms keep asking for, typed
  once and offered to every form. One group open at a time, each line saying how many
  of its fields are filled. The person group is the account's **representative** as
  Stripe has it, named on its line, who may not be the person signed in. Kept in `details.json` (0600). Government ids, tax ids and
  bank numbers are never stored.
- **Activity** (`#/history`): every change this panel sent, stamped Sent, Refused or
  Failed, and everything on the account that was different at the next check.
- **Under the hood** (closed until you open it):
  - **All findings** (`#/docket`): every finding in every answer read, each citing the
    route and JSON path it came from;
  - **Requirements** (`#/asks`): the requirements as Stripe keys them;
  - **The account, branch by branch** (`#/file`): twelve branches, 96 reads;
  - **Every route** (`#/atlas`): all 5,219 routes in 19 areas;
  - **One route** (`#/r?id=…`): its answer as rows, tree, find and request; a write as
    a form of its own parameters. A gateway operation with no captured document, and
    the gateway's own address, take the GraphQL document typed into the form;
  - **Find** (⌘K or `/`): pages and routes in plain words.

## When the panel reads

Opening a page never reads anything. "Check again" (top right) reads the account: ten
reads, then one per support case, three at a time, about 15 seconds. It changes
nothing. The one exception is a fresh start: when the panel holds no answer at all, the
first page runs that check once.

## How a change is sent

A change is sent when you press its button ("Send the change", "Send it", "Upload
it", "Delete it", "Send the document", "Send in this case"). There is no switch to turn
writes on and no confirmation step, except for a repeat (below).

1. **The server reads** what Stripe holds now, to show what will change.
2. **It sends every value**, retrying a 429, a server error or a timeout like a read,
   tells you whether Stripe accepted it, and reads the account again. A send that never
   answered is stamped **Failed**.
3. **The receipt** shows "Stripe had" beside "Now", Stripe's answer, and the exact
   request folded under "technical".

Three things keep a send from landing twice by accident:

- **A repeat asks first.** The engine remembers each send for ten minutes by the
  request itself (the route, every value, each file's digest; a reply by its words,
  however they were laid out). The same one pressed again is not sent: the page says
  what became of the first ("…and Stripe took it", "…and Stripe did not answer, so it
  may or may not have arrived", "This is already on its way") and offers "Leave it"
  (focused) and "Send it again". What Stripe refused is not a repeat and goes straight
  out.
- **A slow send says what it is doing.** After 2.5 seconds the line reads "Still
  sending your message" or "The file is still uploading", with the seconds beside it.
  When an attempt fails it says why and which one is next ("Stripe did not answer.
  Trying again: attempt 2 of 3").
- **"Stop waiting" ends the attempts.** No further attempt is made and the wait before
  one ends at once. An attempt already out is not recalled, and the page says so: it
  may still arrive, and sending the same thing again will ask first. Closing the
  dialog during a send stops it the same way.

Words typed in a reply box stay there until they are sent: the page is not redrawn
over them, wherever the focus went.

What the server holds to, covered by tests:

- A gateway mutation sends its captured document; a hand-verified one sends its own
  checked document; one with no captured document sends the one given.
- A reply (`POST /api/reply`) goes to the Dashboard's own route for the case, once,
  with paragraph breaks marked; an empty one is refused before anything is sent.
- A document (`POST /api/attach`) is two requests: the upload, with the purpose
  Stripe names for that requirement, then the write that puts the file's id in the
  field that asked. If the upload does not land, nothing is written.
- A Dashboard route outside `/v1` and `/ajax` is sent with the cookie and the csrf
  token, never the session key.
- Session routes are called like any other (one can sign you out). A third-party route
  goes to its own host with no Stripe credentials. Neither is swept by a check.
- The account id comes from the config on the server; the page cannot retarget it.

## What the browser can and cannot do

The server binds 127.0.0.1, refuses requests whose `Host` is not its own address,
refuses cross-site requests, and requires an `X-Panel` header on every API call.
Pages are served with a strict Content-Security-Policy (own origin only, no inline
script or style) and nothing is loaded from the network. Links to regulators and to
Stripe open in a new tab with no referrer, and only `https:` and `mailto:` addresses
are ever made into links.

The session (cookie, session key, csrf token) exists only in the session directory
and in outgoing request headers. Account data, your support messages included, lives
in the server's memory until it stops. The browser stores only the theme and whether
"Under the hood" is open (`localStorage`, `strike.panel.v3`). A letter or record you
save as a file is written by your browser, wherever you put it.

## How it is built

```
server.py            HTTP: static files, the /api/* endpoints, the gates
static/index.html    the shell: the index, the bar, the page
static/css/          tokens → base → shell → parts → views → plain; the hues are the logo's
static/img/          the logo as the index's mark and the tab icons (cut by tools/build_brand.py)
static/js/           vanilla ES modules, no dependencies, no build step
  main.js            the router: one view at a time, one AbortController per view
  store.js           one source of truth: state, the situation, the tree, drafts; one poll clock
  lib/               pure functions: format, routes, data shaping, plain words (unit-tested)
  ui/plain.js        the waiting strip, the fixer, the document sender, the draft box, folds, tabs
  ui/review.js       the review; `plain` mode for the plain pages
  ui/                the shell, the palette, parts, the answer, the JSON tree, the form
  views/             home, fix, cases, outside, details, history; docket, asks, file, atlas, route, find
  types.d.ts         the server's answers, typed; tsc checks every module (checkJs, strict)
static/tests/        node --test over lib/
tests/test_server.py the server's gates and endpoints over loopback HTTP, fake wire
```

The plain pages are drawn from one answer, `GET /api/situation`, which the server
builds from the reads it already holds and never by reading. It is fetched once per
change (the server's read counter) and shared by the four pages. A page with an
editor or a draft open is not redrawn under you.

Everything that decides what to say is in the strike engine (`agent-suite/strike/`),
shared with the MCP server and the CLI, pure and tested without a network:

```
cases.py             support cases: what each reply does, who waits on whom, the loop
checkup.py           everything Stripe holds about the business, compared with itself
situation.py         the findings, the plan, the drafts
recourse.py          the doors outside Stripe by country, the complaint, its deadlines
plain.py             requirement keys and form fields in plain words
engine.py            situation(): the above from the answers held; the check's read plan
standing.py, signals.py, remedies.py, health.py, forms.py, requirements.py, vault.py, …
```

## Tests

```sh
pnpm --filter @strike/panel check        # 50 frontend tests, 28 server tests, lint, typecheck
pnpm --filter @strike/agent-suite test   # the engine: 450 tests, 61 of them the plain layer
pnpm --filter @strike/panel build        # every module parses, imports resolve, assets exist
```

`agent-suite/tests/test_situation.py` runs the plain layer on an invented business
with invented cases: what a reply does, the "waiting on you" flag (and that it is not
raised when Stripe did ask), the loop, the check-up's every rule, each finding, that
the plain pages never speak in routes, the doors by country, and that the letter
states only what the record shows. `tests/test_server.py` checks that the plain pages
read nothing on opening and that a check only reads, and that a reply and a document
are each sent once, to the right place. Every test runs on a fake wire: none reaches
Stripe.

## What to know before relying on it

- **It reads; it does not know.** A finding is a rule over your account's answers. The
  panel says what the record shows, with the numbers, so you can check it against
  what you remember.
- **Support replies are read by their wording.** A reply in a language or a phrasing
  the rules do not know counts as an answer, so the count of "we are reviewing"
  replies can be too low, never too high by that mistake. Stripe can change its
  wording.
- **The doors were read on 2026-12-16** from each body's own site. Rules and addresses
  change; each door links its source. Countries not listed get only Stripe's own
  process.
- **The route map is a snapshot**: Dashboard captures 2026-12-02/03, its JavaScript
  2026-12-04, Stripe's published spec 2026-11-18.endive.
- **No write has been sent to a live account by this panel**, a reply and a document
  included. The send paths are proven on a fake wire. The reply route was captured
  twice from the Dashboard (2026-12-02/03); the field a document's file id goes in
  (`…[document][front]`, `…[files]`) is from Stripe's published spec, not a capture.
- **A reply shows as pending until Stripe's copy has it.** The match is on the first
  60 characters; the pending mark lives in the server's memory and is gone when it
  stops (the message itself is in the case). The plain pages were driven in Chrome, light and dark, at 1440 and
  390 px: no console errors, no sideways overflow.

## Not there yet

- A live send of anything, a reply and a document included.
- Three things on "Your information" still only link to the Dashboard: adding a
  person, adding a bank account, accepting the terms. Each has its raw form under the
  hood.
- A Dashboard page (27 `GET` routes that answer HTML) is listed, not read, by the
  panel; an agent's `call` fetches one.
- Firefox, WebKit, an automated accessibility check and a screen-reader pass for the
  plain pages (the pages under the hood had them on 2026-12-16).
- Other languages, in the interface and in the reading of support replies.
- More countries' outside bodies, each read from its own site.
