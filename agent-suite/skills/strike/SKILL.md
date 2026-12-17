---
name: strike
description: Explore and call the full Stripe Dashboard API — every one of the 5,219 routes, paths and gateway operations the Dashboard's own frontend uses (v1, ajax, appm and GraphQL gateway), with auth handled automatically. Use when the user asks about Stripe Dashboard capabilities, wants to read account data the public docs don't cover, or needs a route the published API doesn't have. Sessions auto-fetch from the browser, auto-refresh on expiry; a write is sent when called.
---

# strike — the complete Stripe Dashboard surface

The Stripe Dashboard frontend calls ~5,219 routes the published API docs never
mention: `/v1` wrappers, `/ajax` and `/appm` REST, and a real GraphQL gateway
(1,686 operations, one endpoint per operation; 1,687 distinct named ops in the
catalog — four are registered on two gateway routes each, the suite resolves them
to the live-proven one). This suite catalogues every one
with auth, params, response shapes, permissions and capture provenance — and
calls them for you with the session handled entirely automatically.

## Setup

None is required. The user logs in to the Stripe Dashboard in their browser;
the first `call` does the rest:
- reads that login: from the browser the user is logged in with (found
  without reading any secret: the default browser first), or the one set;
- remembers the user's email as the expected user;
- uses the login's account when it has exactly one live account.

When the login has several accounts, the call says how many and asks for one.
It never names them: a login can see accounts that are not the user's to
touch, so ask the user. The account goes in the plugin setting "Stripe
account" (`STRIKE_ACCOUNT_ID`) or a config file (`config.example.json` says
where).

Browsers on macOS: Firefox and the browsers built on it (Zen, LibreWolf,
Waterfox, Floorp, …), Safari (needs Full Disk Access), Chrome, Chromium,
Brave, Edge, Arc, Vivaldi, Opera and Opera GX. The Chromium family needs a
one-time Keychain approval, so tell the user a macOS dialog is coming. When a
browser cannot be read, the error names the ones installed that can; pass
that on rather than guessing. On Linux only Firefox works.

Exploring (`find`, `look`) needs no login at all.

## Five verbs — the whole surface, paged in on demand

Never list the catalog and never read a response whole. Everything has a short
address, and every answer is sized for a context window and says what it left out.

- **`find "<what you want>"`** — intent or path fragment → ranked one-line cards:
  `route · verb · trust · needs · area/resource · ★ landmark`. Reads rank first;
  lead with a verb (`create…`, `update…`, `cancel…`) for writes. Narrow with
  `within` (an area, `area/resource`, or a path prefix) and `only`
  (`read, write, rest, v1, ajax, gateway, proven, callable`).
- **`look "<address>"`** — show one place:
  - `""` the map: 12 curated live-proven branches, the 19 areas, your pins and
    recent calls
  - `start/<branch>` — reads that answered live, with the arguments that worked
  - `<area>` · `<area>/<resource>` · a path prefix like `/v1/payouts`
  - a route id or gateway op name → its **card**: how to call it, what it needs
    and which list route its ids come from, what it returns, how far to trust
    it, its CRUD family, and its **links** (below). `more=` opens `params`,
    `returns`, `links`, `schema`, `usedby`, `example`, `family`, `raw`; `grep=`
    filters inside
  - `r7`, `r7.data[0].status`, `r7.data[*].id`, `r7.data[20:40]` — a stored
    response, or a path or slice in it; with `grep=` every leaf whose key or
    value matches (the same value at the same path on many rows is one line,
    `× N`)
  - `kept` · `recent` — your own trail. Handle numbers are never reused; an
    answer that aged out of the store (or a reboot cleared it) is cited as
    `gone`: call again to read it
  - `attention` — what every stored answer flags (restrictions, past-due
    requirements, disabled capabilities, paused payouts, sandbox answers),
    most urgent first, each with the `look` address that opens it, a `why:`
    (the usual cause, from Stripe's published meaning of the reason) and a
    `next:` (the steps, ready to pass on: the finding's own ids are filled in,
    and a write is named with `dry_run=true`). Advice repeated on another
    finding says `fix: as for "…"`. Computed from answers already stored, so it
    is only as fresh as they are; `grep=` narrows, `offset=` pages
  - `requirements` — what Stripe still asks of the account, its capabilities
    and its persons, in one list, with the write and the form field that
    answers each item and the read that may already hold the value. A key
    like `interv_….…` is a risk review: no field answers it, its open task
    does, or a message in a support case (see "Support cases"). Reads the three source routes if the stored
    copies are older than five minutes
- **`call "<route>"`** — by route id, gateway op name, or pin name. Any
  spelling of a route works: a concrete path (`GET /v1/payouts/po_…` fills
  `{payout}`), a Dashboard URL, a path without its method (the route's one
  read), any case; a near miss names the nearest routes. Returns status,
  liveness and an **outline**; the body is stored as `rN`. A list reads as
  rows (the columns that tell rows apart, the values every row shares once,
  and the `look` address of the rows that did not fit); a large object shows
  every top-level key before going deeper. Read it with `look`, don't call
  again. Calling the same request again says what changed. `pick=` returns
  one path directly. `{account}` fills itself; a missing path id is refused
  with the list route that holds it. Secret values (`sk_…`, `rk_…`, `whsec_…`,
  client secrets) are shown redacted to their last four characters; the
  stored answer keeps them, and `keep save=` writes them to a file only the
  user can read. `sent live, answer unmarked` means the request went in live
  mode and the answer carries no mode field of its own. Reads also take:
  - `pages=N` — follow the list's cursor (`starting_after`, a search
    `next_page`, or a gateway `$page`) for up to N pages (≤100) into one
    stored list; the last line says whether it is complete, and how to go on
  - `each={"payout": "r7.data[*].id"}` — run the read once per value (a stored
    path or a list, ≤100, three at a time), stored as one answer keyed by
    value: `look "r8[*].amount"` across all, `look 'r8["po_…"]'` one
- **`call "prepare"`** — the writes that answer the open requirements, filled
  and previewed, **nothing sent**. Values come from the user's saved details
  first, then from the account's own reads that hold the field by name (each
  value is shown with where it came from). It previews each write like
  `dry_run` does and prints the exact call that sends it. It never fills: a person's own details
  from another read (only the saved details, and only for the
  representative), bank details, terms acceptance, documents (it names the
  upload and the exact field the `file_…` id goes in),
  a value Stripe refused, a role nobody fills yet, or a risk review. Each of
  those is listed with why.
- **`call "start"`** — the 96 curated reads at once (about 35 s;
  `"start/<branch>"` for one branch), stored as one answer keyed by route:
  `look 'r12["GET /v1/balance"]'`. It lists only the routes with news (a
  finding, a non-2xx, a change) and the findings with their addresses. Run it
  again later and it says what changed since: that is the monitor.
- **`keep`** — your organisation, kept per account across sessions: a `note` on
  any address (shown on its card and in `find`), or a named pin — on a route,
  with `args`/`pick`, a saved call that `call "<name>"` runs. `save=` writes a
  stored answer to a file: `keep at="r7.data" save="~/payouts.csv"` (`.json`,
  `.jsonl` one item per line, `.csv` flattened, with formula-looking cells
  prefixed `'`); mode 0600, never over an existing file without
  `overwrite=true`.
- **`session`** — facts, `refresh`, heartbeat. Rarely needed: calls refresh an
  expired session themselves.

The loop: `find` → `call` (the one-line card usually says enough) → `look "rN.…"`.
Open the card with `look "<route>"` when the line says `needs …`. For "what is
wrong with the account" start from `call "start"` and `look "attention"`, not
from a guess at the right route; for "fix it", `look "requirements"` then
`call "prepare"`.

### Links: where a write's values already live

The account already holds most of what its forms ask for, on routes with other
names. A write's card says where:

- `values` — reads whose answers carry this write's fields, matched by field name:
  `GET /ajax/atlas/company: company[…]←… (3) · company[address][…]←business_address.… (6)`
  means the Atlas company record holds the company name, phone, tax id and
  address that `POST /v1/account` takes. `more="links"` lists each pair
  (`company[address][line1] ← business_address.line1`) — call the read, then
  `look "rN.business_address"`. A match by name is a lead, not a proof: check the
  value before you send it.
- `ids` — where each object id comes from: `file ← GET /v1/files · new: POST /v1/files`
  for every document slot, `price ← GET /v1/prices`, `customer ← GET /v1/customers`…
- On a read's card, `fills` (whose fields its answer fills) and `ids for` (where a
  list's ids go) show the same links from the other side.

### Files (multipart)

One route takes bytes: `POST /v1/files` on files.stripe.com. Every other route
that wants a document takes the `file_…` id it returns.

```
call "POST /v1/files" args={"purpose": "account_requirement"} files={"file": "/abs/path/proof.pdf"} dry_run=true
call … the same, without dry_run (sends it)
```

The preview names each file with its size and sha256, never its bytes.
Paths are absolute (or `~/…`). An upload, like every write, is retried on a
timeout or a 5xx, so it can land twice: `GET /v1/files` shows what Stripe holds. Files Stripe already
holds (an Atlas packet, earlier uploads) are in `GET /v1/files` and can be reused
by id. CLI: `--file file=/abs/path.pdf`.

Where the id goes (from the published spec, not from a capture): an identity
document takes it one level down, `verification[document][front]` (`[back]`
for the other side); a `…[files]` slot is a list, `{"documents":
{"bank_account_ownership_verification": {"files": ["file_…"]}}}`. Purposes:
`identity_document` for a person, `additional_verification` for the company's
own document, `account_requirement` for a `documents[…]` slot. `call
"prepare"` names both for every open document.

### Support cases

```
call "GET /ajax/support/copilot/support_conversations"                      the cases
call "GET /ajax/support/copilot/support_conversations/sco_…"                one case, with its messages
call "POST /ajax/support/copilot/support_conversations/{support_conversation}" args={"support_conversation": "sco_…", "message": "…"}
call "POST /ajax/support/create_case" …                                     a new case
```

The third line adds a message to an existing case (captured 2/13). Stripe
stores the message with its line breaks collapsed to spaces, so write it as
one paragraph or mark the breaks yourself (the panel marks them ` ¶ `). The
new message is **not** in the response and not in an immediate re-read of
the case: it shows up later. Do not send it again because the re-read lacks
it. Whether a closed case takes a message was not measured.

### What changed, and who did it

The account records its own history. Read it before asking the user what happened:

- `GET /ajax/account/activities` — Dashboard changes: `action`, `created`, `user.email`,
  `new_value` (filters: `action`, `created`, `ip`, `limit`).
- `GET /v1/events` — API object events, last 30 days (`types[]`,
  `related_object=<id>`, `created[gte]`).
- `SearchSecurityEventsQuery` — sign-ins and security changes; `GET
  /v1/account_security/anomalies` for what Stripe flagged.

### MCP (preferred)

```sh
python3 -I agent-suite/mcp/server.py   # JSON-RPC 2.0 over stdio, stdlib only, no SDK
```

Five tools: `find`, `look`, `call`, `keep`, `session`. Claude Code users install
the plugin once: `claude plugin marketplace add Kinark/strike` then
`claude plugin install strike@strike`. Developing against a checkout instead:
`claude plugin marketplace add <repo>` loads it in place, and
`claude --plugin-dir ./agent-suite` is the per-session dev load.

### No MCP: the same verbs as a CLI

```sh
python3 -I agent-suite/cli.py look                                  # the map
python3 -I agent-suite/cli.py find "why are payouts paused"
python3 -I agent-suite/cli.py look "GET /v1/payouts"                # the card
python3 -I agent-suite/cli.py look "POST /v1/account" --more params --grep address
python3 -I agent-suite/cli.py call "GET /v1/payouts" --arg limit=3
python3 -I agent-suite/cli.py look "r1.data[0]"                     # inside the stored body
python3 -I agent-suite/cli.py look r1 --grep 'fail|status'
python3 -I agent-suite/cli.py keep "GET /v1/payouts" --name payouts-failed --arg status=failed
python3 -I agent-suite/cli.py call "GET /v1/payouts" --pages 20        # every page, one answer
python3 -I agent-suite/cli.py call "GET /v1/payouts/{payout}" --each 'payout=r2.data[*].id'
python3 -I agent-suite/cli.py call start                              # the 96 curated reads
python3 -I agent-suite/cli.py look attention
python3 -I agent-suite/cli.py look requirements
python3 -I agent-suite/cli.py keep r2.data --save ~/payouts.csv
```

The CLI and the MCP server share the response store and the journal: a batch
the server ran is `look attention` from the CLI, and the other way round.

Raw JSON for scripts: `search`, `ask`, `get`, `groups`, `schema`, `status`,
`fetch-session`, `call --json`. Do not `cat` or grep `data/catalog.jsonl`
(14 MB) into a context — `find` and `look` are the recipes.

## Reading a card's trust

- `captured n/13` — seen organically in n of 13 Dashboard captures
- `probed 200` — answered 2xx in the 2026-12-12 probe census
- `probed 400` — the route exists and wants parameters (the error names them)
- `probed 404 on a placeholder id` — an item route probed with a fake id: says
  nothing about the route
- `probed 404` / `403` — unrouted or permission-gated *for the probe account*;
  yours may differ
- `you: 200 live 2h ago (r7)` — how it answered on **your** account; this
  outranks everything above, and `find` uses it

## What the suite handles for you

- **Auth per transport** (measured, from the foundation): `/v1` → `Bearer uk_live…`
  + csrf; `/ajax` → cookie + csrf + Bearer; **gateway → the literal
  `Authorization: STRIPE-V2-SIG` + `Session-Key` + cookie + csrf +
  `Stripe-Version: <internal>`**. A Dashboard path outside all three (four
  POSTs: `/conversations/api/v2/…`, `/sessions/handoff…`) goes with cookie +
  csrf and no `Authorization` (assumed, not measured). Never send `Bearer` to the gateway — it is
  *accepted* and silently answers for the **sandbox** while every header says
  live (measured 2026-12-04). The suite always sends STRIPE-V2-SIG and
  liveness-checks every answer (`livemode`, `wksp_` vs `wksp_test_`).
- **Sessions, invisibly**: fetched from the user's own logged-in browser, 0600 in a
  tmp dir, never printed. A 401 mid-call refetches automatically.
- **A login wait**: on the first call, or when the browser's own login is dead,
  the suite opens the browser at the login page, tells the user through the
  client (a progress note and a log message), and asks them to Accept once
  they are in. It then resumes the call. It also checks the browser every
  10 s, so a client that cannot ask still works. The wait ends after
  `login_wall_timeout_s` (300 s by default). Declining or cancelling the call
  ends it at once. `find`, `look` and `keep` keep answering during the wait.
  If no login arrives, the call fails and says where to log in.
- **Body shapes**: `/v1` and `/ajax` writes are form-encoded; the gateway is
  JSON; `POST /v1/files` is multipart on files.stripe.com with the `/v1` auth
  (the only host besides the Dashboard that the suite sends credentials to).
  A captured gateway document is sent as captured; captured variables fill
  the ones you do not pass.

## The rails (don't fight them — they're load-bearing)

- **A write is sent when called.** `dry_run: true` shows the exact request
  without sending it. The preview re-reads the object and marks which values
  are `already live`; they are sent all the same. Nested arguments are fine:
  `{"business_profile": {"url": …}}` goes out as `business_profile[url]`.
- **Every value given is sent.** A write is not trimmed to what differs, and
  a 429, 5xx or timeout is retried like a read: a retried send can be a second
  case, refund or file.
- **Gateway mutations send their captured document.** A captured mutation
  executes when called (on 2026-12-12 replaying one deleted the session's own
  IAM token: dry_run first if unsure what it does). A short list checked by
  hand (`verified.py`; the card says "verified mutation") sends its own listed
  document with only its listed variables instead. Today: acknowledging a
  health insight and clearing that again.
- **A gateway address with no captured document takes yours.** Seven write
  addresses were seen without a document (their card says so), and the bare
  `POST /graphql` and `POST /graphql/multiregion` have none by nature: pass
  `document="mutation X(…) {…}"` with `variables`. The operation name is read
  from the document. Without one the call is refused before anything is sent.
- **Dashboard pages are callable.** 27 `GET` routes answer HTML, not JSON:
  the answer is stored like any other, and there is little to read in it.
- **Session routes are callable.** `/ajax/sessions` and
  `/ajax/invalidate_session` signed out the sessions probing them: the next call
  then fetches a fresh one from the browser.
- **Third-party endpoints** (errors.stripe.com beacons etc.) are called on their
  own host with no Stripe credentials.
- **Liveness is checked on every answer** — the first line of a `call` says
  `live`, or `TEST — sandbox data, not the live account`.
- **Responses stay out of your context and out of the repo**: bodies live
  beside the session (0700/0600, in `/tmp`), the last 120 only. Notes, pins and
  the per-route journal live in `agent-suite/local/memory.json` (gitignored) —
  no body is ever in it.

## Reading the provenance

Every route carries its provenance (see "Reading a card's trust"). A route in the schema can still be unrouted for an account, beta-gated, or
Connect-platform-only — the schema says what the *Dashboard* can call, not what
any account may. Snapshots: captures 2026-12-02/03, JS crawl 2026-12-04,
published spec 2026-11-18.endive.

## When a route surprises you

A 400 that names required params is a normal answer for an uncaptured route —
the error *is* the documentation: a failed `call` prints Stripe's own code and
the parameter it names, whether the route takes it, and where its value or id
may already be (`error`, `param`, `value`, `vars` for a gateway's missing
`$variables`, then `next`). A 403 names the permission the route needs; a 404 on
an item route names the list its ids come from. A 401/login redirect means the
session expired; the suite refetches (`session` shows it). If the browser is
logged in as a different user than the expected one, the error says who is
logged in and where the expectation came from: a config file, the plugin
setting, or the first login. In the last case, `session action=forget` lets
the next login become the expected user, but only when the user asks for
that. No login page opens, because logging in again would not help. Safari
without Full Disk Access, or a Keychain request that was denied, is reported
with the app to grant and the way out. Nothing waits on a login in those
cases either. Record what you learned with `keep` — the next session's `find`
and cards will carry it; the catalog itself is rebuilt from the foundation by
`pnpm build`. "Restart the server" on a route that worked before means the
catalog was rebuilt under a running server: reconnect it (Claude Code: `/mcp`)
or start a new session. It is not a problem with the route or the account.
