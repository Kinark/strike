# The account panel

Goal 3 of this project: your whole Stripe account as one tree, read live through
your own Dashboard login, with nothing filtered out — restrictions, requirements,
capabilities, keys, notices — and every route that changes something offered as a
form that shows the exact request before it is sent.

It is a local companion: a small server on your machine holds the session and makes
the calls; the page in your browser only ever talks to that server.

## Run it

```sh
cp agent-suite/config.example.json agent-suite/local/config.json   # account id, your email, your browser
python3 -I panel/server.py                             # http://127.0.0.1:8765 — read-only
python3 -I panel/server.py --allow-writes              # reviewed requests may be sent
```

(`pnpm dev:panel` at the repo root runs the first form.) There is no separate
session step: the panel reads the login from the browser named in the config the
first time it needs it, refreshes it on a 401, and if the browser login itself has
expired it opens the Dashboard login page and resumes when you have signed in.

The panel, the MCP server and the CLI share one config and one engine
(`agent-suite/strike/`). The first file found wins: `$STRIKE_CONFIG`, then
`~/.config/strike/config.json` (`$STRIKE_HOME` or `$XDG_CONFIG_HOME/strike`; only if
you made that directory), then `agent-suite/local/config.json`, then an older
`panel/local/config.json`. The write switch is the panel's own: `--allow-writes`. The
config's `allow_writes` is for agents and never turns writes on here.

| Config key | Meaning |
|---|---|
| `account_id` | The account the panel opens on. |
| `label` | A name for it in the sidebar (optional). |
| `expected_email` | The Dashboard login the session must belong to; a session for anyone else is refused. |
| `session.browser` | `firefox` or `safari` — where you are signed in to the Dashboard. |
| `session.dir`, `session.name` | Where the session files live (0600). Leave `dir` out for `/tmp/strike-<uid>/session`; keep it under `/tmp`. |
| `accounts` | More account ids you own (`"<ACCOUNT_ID>"` or `{"id", "label"}`). The panel only ever calls accounts listed here — never one it merely saw in a response. |
| `stripe_version_v1` | Version header for `/v1` and `/ajax`. |
| `stripe_version_gateway` | Internal version header for the GraphQL gateway. The two are different on purpose: `/v1` answers `unknown_api_version` to the gateway's. |
| `login_wall_timeout_s` | How long to wait for you to sign in again before giving up (default 300 s). |
| `allow_writes` | Agents only (MCP server, CLI). The panel ignores it. |

## What is in it

- **Overview** — everything the panel has read that needs attention, most serious
  first: disabled reasons, overdue and due requirements, capabilities that are not
  active, paused or blocked payouts, open risk tasks, failed payouts, an answer that
  came from the sandbox instead of the live account. Each finding links to the exact
  place in the response it came from.
- **Your account** — twelve branches every account has (status and restrictions,
  account and business details, capabilities, balance and payouts, API keys and
  webhooks, team and security, support, payments, billing, issuing, tax, terminal):
  96 reads, each shown in full, plus the tasks that act on them.
- **Everything** — all 5,219 routes of the Dashboard's API in 19 product areas.
  Reads that need no id can be read in bulk (1,783 of them); the rest open one at
  a time. Dashboard pages, third-party hosts, session routes and the file upload
  (`POST /v1/files`) are listed too, each saying why the panel does not call it.
- **What Stripe is asking for** — every requirement on the account, its
  capabilities and its people in one list: how urgent, who asks, any verification
  error, and the form field that answers it. A requirement that is a review rather
  than a field (`interv_…`) points at the open risk task and at support instead.
- **Your details** — the facts Stripe's forms keep asking for (business name,
  addresses, support contacts, representative), kept once in
  `details.json` (0600; in `~/.config/strike/` if you made it, else `panel/local/`) and offered to every form. Government ids, tax
  ids and bank numbers are deliberately never stored.
- **Changes** — every re-read is compared with the read before it; what differs is
  listed, so a status that flips does not pass unnoticed. Kept in memory only.
- **Search** — plain words over every route ("open a support ticket",
  "roll api key", "close my account").

### One route

A read shows the status, whether the answer is live, what it flags, and the whole
response three ways: a table when it is a list (each row opens to its full JSON and
the routes that act on that one item), the complete tree, and find-by-key-or-value.
Secrets (`secret`, `sk_live_…`-shaped values) are masked until you click Reveal —
shown, not withheld. The exact request the panel sent is one click away, with
credentials redacted.

A write is a form generated from the route's own parameters, named exactly as they
travel (`company[address][city]`). It starts from what is live — the matching GET
is read first — so you edit values instead of retyping them, and can fill empty
fields from Your details.

## How a write happens

1. **Review the request.** The server re-reads the live object, drops every field
   whose value already equals it, and returns the diff (live now → will become),
   the fields left out, and the exact request: method, URL, headers with credentials
   redacted, body. It also issues a one-time token bound to that exact request.
2. **Confirm.** A checkbox for a change; for a delete, typing the id of the thing
   being deleted.
3. **Send.** The server rebuilds the request from the token, refuses if it is not
   identical to what was reviewed, sends it once, shows Stripe's answer, and reads
   the live values again.

The guards, all on the server, all covered by tests:

- Read-only unless started with `--allow-writes`; a confirm is answered 403 otherwise.
- **Write interlock**: the transport refuses any non-GET request — and any gateway
  document that is not a query — unless it was armed for exactly that method, path
  and body by a confirm. A write that was not previewed cannot leave, whatever
  code path asks for it.
- Tokens are single-use and expire after ten minutes.
- **Gateway mutations are shown, never sent.** Replaying a captured mutation
  executed real writes when the route map was built; the panel shows what the
  mutation takes and the defused request, and points at the REST routes around it.
- Session routes (they sign you out) and third-party hosts are never called.
- The account id comes from the config on the server; the page cannot retarget it.

## What the browser can and cannot do

The server binds 127.0.0.1, refuses requests whose `Host` is not its own address,
refuses cross-site requests, and requires an `X-Panel` header on every API call —
another website open in your browser cannot drive it. Pages are served with a
strict Content-Security-Policy (own origin only, no inline script or style) and
nothing is loaded from the network. The session — cookie, session key, csrf token —
exists only in the session directory and in outgoing request headers: it is never
sent to the page, logged, or written into a response. Account data lives in the
server's memory until it stops; the browser stores only the theme and which sidebar
sections are open.

## How it is built

```
server.py            HTTP: static files, the /api/* endpoints, the gates
static/              the page: vanilla ES modules, no dependencies, no build step
```

Everything else is the strike engine in `agent-suite/strike/`, shared with the MCP
server and the CLI:

```
engine.py            one engine per account: reads, cache, change log, scan, preview/confirm, interlock
tree.py              the twelve branches, the 19 areas, related-route discovery
signals.py           the scanner that turns any response into findings
forms.py             route parameters → form fields; live prefill; the minimal patch
requirements.py      requirement keys → who asks, how urgently, where to answer
vault.py             Your details: field matching, seeding, storage
fetcher.py           the browser-cookie → session fetcher
catalog.py, transport.py, session.py, call_builder.py, semantic.py   routes, auth, sessions, calls, search
```

The panel has no route map, auth matrix or session logic of its own, so the docs
portal, the agent suite and the panel cannot disagree about a route.

## Tests

```sh
pnpm --filter @strike/panel check        # 14 frontend tests, lint
pnpm --filter @strike/agent-suite test   # the engine, including its 53 account-layer tests
pnpm --filter @strike/panel build        # every module parses, imports resolve, assets exist
```

The account-layer tests (`agent-suite/tests/test_account.py`) run the whole write
path — preview, confirm, exactly one request, single-use token, tampered and
expired previews, the interlock — against a recording fake of the wire. No test
sends anything.

## What to know before relying on it

- The route map is a snapshot: Dashboard captures 2026-12-02/03, its JavaScript
  2026-12-04, Stripe's published spec 2026-11-18.endive. The Dashboard changes; a
  route listed here can be unrouted, beta-gated or platform-only for your account —
  the panel shows the status Stripe answers rather than hiding the route.
- Form fields come from the parameters the Dashboard's own schema declares. A
  route may accept less than it declares, or want a combination the schema does not
  spell out; Stripe's answer is shown as it comes.
- Verified live, read-only (2026-12-12): the twelve branches (96 reads, 95 answered
  200), the attention scanner, requirements, forms prefilled from live values, and
  previews. The send path is verified against a fake wire and a mocked browser
  flow; no write has been sent to a live account by this version.

## Not there yet

- **Gateway mutations** (758 routes) are display-only. Making them sendable — one
  hand-verified mutation at a time, behind the same review and confirmation — is the
  next piece of work.
- **File uploads.** A requirement that wants a document, or a support message with an
  attachment, can be seen here but not answered here yet. The upload route is listed
  as "File upload" and the panel's transport refuses file parts. The agent suite can
  upload (`call "POST /v1/files" … files={"file": "/abs/path"}`, previewed then
  confirmed), and the `file_…` id it returns can be typed into any form here. A
  panel upload form needs a file picker, the file's digest bound into the review
  token, and a first live send on the owner's order.
- **Browsers.** Driven end to end in Chrome only; Firefox, Safari and a screen-reader
  pass are still to do.
- **Several accounts.** Switching between the accounts in your config is built and
  tested, but has only been run live with one.
