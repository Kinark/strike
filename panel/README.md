# The account panel

Goal 3 of this project: your Stripe account kept as one file, read live through your
own Dashboard login. It opens on where the account stands and what Stripe is asking
for. Every finding cites the answer it came from. Every route that changes something
is a form, and the exact request is shown before anything is sent.

It is a local companion: a small server on your machine holds the session and makes
the calls; the page in your browser only ever talks to that server.

## Run it

```sh
python3 -I panel/server.py                  # http://127.0.0.1:8765, read-only
python3 -I panel/server.py --allow-writes   # reviewed requests may be sent
```

(`pnpm dev:panel` at the repo root runs the first form.) There is no separate
session step. The first time the panel needs the login, it reads it from your
browser. It refreshes the login on a 401. If the browser's own login has expired, it
opens the Dashboard login page and carries on once you have signed in.

The panel needs to know which account to open. Run any agent-suite call once (it
finds the account of your Dashboard login and remembers it), or set `account_id` in
the config. The panel, the MCP server and the CLI share one config and one engine
(`agent-suite/strike/`). The first config file found wins:
1. `$STRIKE_CONFIG`
2. `~/.config/strike/config.json` (or `$STRIKE_HOME`, or `$XDG_CONFIG_HOME/strike`;
   only if you made that directory)
3. `agent-suite/local/config.json`
4. an older `panel/local/config.json`

The write switch belongs to the panel: `--allow-writes`. The config's `allow_writes`
is for agents and never turns writes on here.

| Config key | Meaning |
|---|---|
| `account_id` | The account the panel opens on. |
| `label` | A name for it in the index (optional). |
| `expected_email` | The Dashboard login the session must belong to; a session for anyone else is refused. Learned at the first login when unset. |
| `session.browser` | `auto` (the default: the browser you are signed in to the Dashboard with) or a browser's name (`firefox`, `chrome`, `safari`, `arc`, …). |
| `session.dir`, `session.name` | Where the session files live (0600). Leave `dir` out for `/tmp/strike-<uid>/session`; keep it under `/tmp`. |
| `accounts` | More account ids you own (`"<ACCOUNT_ID>"` or `{"id", "label"}`). The panel only ever calls accounts listed here, never one it merely saw in a response. |
| `stripe_version_v1` | Version header for `/v1` and `/ajax`. |
| `stripe_version_gateway` | Internal version header for the GraphQL gateway. The two are different on purpose: `/v1` answers `unknown_api_version` to the gateway's. |
| `login_wall_timeout_s` | How long to wait for you to sign in again before giving up (1–3600 s, default 300). |
| `allow_writes` | Agents only (MCP server, CLI). The panel ignores it. |

## What is in it

The index on the left is the file: the account, four pages, the twelve branches
and the atlas.

- **Standing** (`#/`) opens with one sentence on where the account stands, built
  from five reads: the account, the balance, the payout pause, Stripe's banner and
  the open risk tasks. For example: "Payouts are paused and 1 ask is past due."
  Under it:
  - charges and payouts on or off, the deadline, the money available and pending;
  - Stripe's own banner, quoted, with its button;
  - the open risk tasks, earliest first;
  - the docket: every finding in every answer read, most serious first (Needs you ·
    Needs action · Worth a look · Notes);
  - one line for what is about the reads rather than the account (refused, not
    routed, gated by permission, answered with GraphQL errors). After a full read
    of every route there are hundreds; each stays noted on its own route.

  A finding gives its cause in plain words and its next step as links. It also
  carries an **exhibit**: the route and the JSON path it came from. The exhibit opens
  the answer at that path, highlighted. The same finding in several answers is
  listed once, with the other places under "also".
- **What Stripe asks** (`#/asks`): every requirement on the account, its
  capabilities and its people in one list, by how late it is (past due, due now,
  eventually, being checked). Each requirement shows who asks, any verification
  error, the deadline, and the form field that answers it; the link opens that form
  with the field in view. A requirement that wants a document says to upload it
  first, with the purpose Stripe files it under. A requirement that is a review
  rather than a field (`interv_…`) points at the open risk task and at the
  support-case route.
- **Your details** (`#/details`): the facts Stripe's forms keep asking for (business
  name, addresses, support contacts, representative), typed once and offered to
  every form. "Propose them from the live account" fills only the empty fields and
  saves nothing until you press Save. They are kept in `details.json` (0600; in
  `~/.config/strike/` if you made it, else `panel/local/`). Government ids, tax ids
  and bank numbers are never stored.
- **Register** (`#/register`) has two parts:
  - every write sent from this panel since it started, stamped Sent, Refused or
    Unsure;
  - every re-read whose answer moved: what changed, was added or was removed, each
    linking to its path.
- **The file** (`#/file`): the twelve branches every account has. They are status and
  restrictions, account and business details, capabilities, balance and payouts, API
  keys and webhooks, team and security, support, payments, billing, issuing, tax, and
  terminal: 96 reads in all. Each branch lists its reads with their last answer and
  what they flagged, and the tasks that act on them.
- **The atlas** (`#/atlas`): all 5,219 routes of the Dashboard's API in 19 product
  areas. An area filters by words, method, "read already" and "writes only".
  "Read the N routes that need no id" reads the bulk-readable ones (1,783 across all
  areas).
- **Find** (⌘K or `/` anywhere; `#/find?q=` as a page) searches the places and every
  route in plain words: "roll api key", "open a support case", "who can log in".

### One route (`#/r?id=…`)

The head names the route, its transport and how it is known (seen in the Dashboard,
answered a live probe, …).
- **Reads.** A read shows the status, whether the answer is live, what it flags, and
  the whole answer four ways:
  - **Rows**, for a list: each row opens to its full JSON and the routes that act on
    that item;
  - **Tree**, the complete JSON;
  - **Find**, by key or value;
  - **Request**, the exact request the panel sent, with credentials redacted.
- **The side column.** It holds the routes around this one (the same resource, its
  items, the routes above and below) and the reference: auth, permissions, the
  documented return shapes and errors.
- **Pages, other hosts and sessions.** Dashboard pages, third-party hosts, session
  routes and the gateway's own addresses (`POST /graphql` with no operation) are
  listed, each saying why the panel does not call it.

Opening a page never reads anything. A read is always a click ("Read it", "Read
again", "Re-read the file"). The one exception is a fresh start: when the panel has
read nothing at all, Standing reads the twelve branches once, three reads at a time
(about 30 s).

Secrets in answers (`secret`, `client_secret`, `sk_live_…`-shaped values, …) are
masked by one rule in every view: rows, tree, find, the register and the review.
"Show secrets" reveals them everywhere at once until you hide them again. They are
shown, not withheld.

## How a write happens

A write is a form generated from the route's own parameters, named exactly as they
travel (`company[address][city]`). It starts from what is live: the matching read is
shown with its age, so you edit values instead of retyping them. Required, live and
edited fields come first; the rest are one click away, and a filter finds any of
them (`POST /v1/account` has 990). A field says what it expects (a list, one value
per line; a map, `key=value` lines; a number; true or false), and a value that does
not fit is marked before review. Emptying a live value is an explicit clear, and
the form says so. "Use your details" fills a field from Your details; "Fill N empty
fields" does them all. Drafts are kept in memory per route and account until you
discard them.

1. **Review the request.** The server re-reads the live object, drops every field
   whose value already equals it, and returns the changes, the fields left as they
   are, and the exact request: method, URL, headers with credentials redacted, body.
   The review shows it as a carbon copy. The server also issues a one-time token
   bound to that exact request.
2. **Confirm.** A change needs a checkbox. A delete, and a verified gateway
   mutation, need the id of the thing they act on typed out; the id comes from the
   reviewed request, not from the form.
3. **Send.** The server rebuilds the request from the token and refuses if it is not
   identical to what was reviewed. It then sends it once, shows Stripe's answer
   stamped Sent or Refused, and reads the live values again. A send whose fate is
   unknown (a timeout, a 5xx) is stamped **Unsure**: it was not resent and may have
   landed, and the receipt names the read that tells. So is a confirm the panel
   server did not answer clearly (a dropped connection, a server error): "Not sent"
   appears only when the server refused before sending.

**Uploads.** `POST /v1/files` is a form with a file picker (or a dropped file) and
the purpose Stripe files it under. The page sends the file's bytes to the panel
server (`POST /api/upload`, at most 32 MiB), which previews the multipart request
like any write. The review names the file, its type, size and SHA-256, and never
shows its bytes. The confirm sends exactly those bytes once to `files.stripe.com`,
and the receipt shows the `file_…` id with a copy button: every route that wants a
document takes that id. Choosing another file throws the previous preview away.

**Gateway mutations.** Replaying a captured mutation executed real writes when the
route map was built, so a gateway mutation is shown with the request it would send
and is never sent, unless it is on the verified list (`agent-suite/strike/verified.py`).
A verified mutation has a document written and checked by hand, a form for exactly
its variables (choices for its enums, a link to the read that lists valid ids), the
mutation that undoes it, and the read that shows the object afterwards. It goes
through the same review, with its document and variables on the carbon copy, and
its target's id typed at the confirm.

Closing a review that was not sent throws its token away, so nothing stays
confirmable.

The guards, all on the server, all covered by tests:

- Read-only unless started with `--allow-writes`; a confirm is answered 403 otherwise.
- **Write interlock**: the transport refuses any non-GET request unless a confirm
  armed it for exactly that method, path and body. The same holds for any gateway
  document that is not a query. A write that was not previewed cannot leave, whatever
  code path asks for it.
- Tokens are single-use and expire after ten minutes.
- **Gateway mutations are shown, never sent**, except the verified ones. A verified
  mutation sends its own checked document and only the variables it declares; an
  undeclared variable, a value outside an enum, or a document from anywhere else is
  refused.
- Session routes (they sign you out) and third-party hosts are never called.
- The account id comes from the config on the server; the page cannot retarget it.

## What the browser can and cannot do

The server only talks to pages it served itself:
- It binds 127.0.0.1 and refuses requests whose `Host` is not its own address.
- It refuses cross-site requests.
- Every API call must carry an `X-Panel` header, which another website open in your
  browser cannot add without a preflight this server never answers.

Pages are served with a strict Content-Security-Policy (own origin only, no inline
script or style) and nothing is loaded from the network. The session (cookie,
session key, csrf token) exists only in the session directory and in outgoing
request headers. It is never sent to the page, logged, or written into a response.
Account data lives in the server's memory until it stops. The browser stores only
the theme and whether the atlas is open (`localStorage`, `strike.panel.v2`); form
drafts stay in the page's memory.

## How it is built

```
server.py            HTTP: static files, the /api/* endpoints, the gates
static/index.html    the shell: the index, the bar, the page
static/css/          tokens → base → shell → parts → views (values live only in tokens.css)
static/js/           vanilla ES modules, no dependencies, no build step
  main.js            the router: one view at a time, one AbortController per view
  store.js           the one source of truth: state, tree, drafts; one poll clock
  api.js, dom.js     fetch with the X-Panel header; the h() builder (textContent only)
  lib/               pure functions: format, routes and hashes, data shaping (unit-tested)
  ui/                the shell, the find palette, parts (stamps, exhibits, marks), the
                     answer (rows, tree, find, request), the JSON tree, the form, the review
  views/             standing, asks, details, register, file, atlas, route, find
  types.d.ts         the server's answers, typed; tsc checks every module (checkJs, strict)
static/tests/        node --test over lib/
tests/test_server.py the server's gates and endpoints over loopback HTTP, fake wire
```

The page is drawn from the state on the server. A poll (every second while a scan
runs, every ten when idle, paused while the tab is hidden) brings the counts. Each
state carries an account generation, so an answer for the account you just left is
dropped. A view re-draws only when what it shows moved. A form you are editing is
never re-drawn under you: it says the live values changed and offers to start from
them.

The look is a case file: paper and ink, one carbon-blue accent, red only for what is
past due, critical or a delete. Titles are set in a serif, the interface in the
system sans, and routes, ids and values in mono. It has a light and a night theme
(following the system until you pick one) and honours reduced motion.

Everything else is the strike engine in `agent-suite/strike/`, shared with the MCP
server and the CLI:

```
engine.py            one engine per account: reads, cache, change log, scan (3 at a time),
                     attention, standing, preview/confirm/discard, interlock
standing.py          where the account stands, from five reads
tree.py              the twelve branches, the 19 areas, related-route discovery
signals.py, remedies.py   the scanner that turns any answer into findings; their next steps
health.py            one finding across many answers, listed once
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
pnpm --filter @strike/panel check        # 34 frontend tests, 24 server tests, lint, typecheck
pnpm --filter @strike/agent-suite test   # the engine, including its 70 account-layer tests
pnpm --filter @strike/panel build        # every module parses, imports resolve, assets exist
```

What each test file covers:
- **`tests/test_server.py`** starts the real server on a loopback port with the
  engine's wire replaced by a recording fake. It checks:
  - the gates: Host, cross-site, `X-Panel`, the path out of `static/`, bad bodies;
  - that opening pages sends nothing, and the requirements page reads only when
    asked;
  - that a closed review leaves nothing confirmable;
  - that a confirm sends once and lands in the register;
  - that a timed-out write answers Unsure and is not resent;
  - two accounts, each its own engine, and an account not in the config refused
    everywhere;
  - uploads: a read-only preview names the bytes and refuses to send, a confirmed
    upload sends exactly the previewed bytes once, as multipart, to
    `files.stripe.com`, a second pick replaces the first, and bad uploads (empty,
    too big, wrong type, no `X-Panel`) send nothing;
  - verified mutations: the checked document on the carbon copy with
    `STRIPE-V2-SIG` shown and the secrets redacted, the target id to type, one send,
    and an unlisted mutation never sendable.
- **The account-layer tests** (`agent-suite/tests/test_account.py`) run the whole
  write path against the same fake: preview, confirm, exactly one request,
  single-use, tampered and expired tokens, the interlock. They also cover the
  three-at-a-time scan, standing and the folded docket.

No test sends anything.

## What to know before relying on it

- The route map is a snapshot: Dashboard captures 2026-12-02/03, its JavaScript
  2026-12-04, Stripe's published spec 2026-11-18.endive. The Dashboard changes. A
  route listed here can be unrouted, beta-gated or platform-only for your account;
  the panel shows the status Stripe answers rather than hiding the route.
- Form fields come from the parameters the Dashboard's own schema declares. A
  route may accept less than it declares, or want a combination the schema does not
  spell out. Stripe's answer is shown as it comes.
- Verified live, read-only (2026-12-15), in Chrome and Firefox: every view, the
  twelve branches (96 reads, three at a time), standing, the docket and its
  exhibits, requirements, forms prefilled from live values, and the review. Also
  verified: no page overflows sideways at 390 px, and the drawer holds focus. The
  send path is verified against a fake wire only. **No write has been sent to a live
  account by this panel.**

## Not there yet

- **A live write.** Writes, uploads and verified mutations are proven end to end
  in a browser against a fake wire (sent once, receipts, Unsure on a 502, the typed
  id), not against a live account. The first live send is the owner's order.
- **Verified mutations: two.** The other 756 gateway mutations stay display-only;
  each one added to the list is checked by hand, one at a time.
- **Browsers.** Driven in Chrome, Firefox and WebKit (Safari's engine, through
  Playwright; not the Safari app itself), light and dark, with axe (WCAG 2.2 AA)
  clean on every view. No live screen-reader pass yet.
- **Several accounts.** Switching is built, tested, and driven in a browser on two
  fake accounts (a switch in the middle of a read drops the stale answers). Only one
  real account has been configured: the other account a login can see is never
  called unless it is in the config.
