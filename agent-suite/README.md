# The agent suite — the full Stripe Dashboard API for agents

Goal 2 of this project: a skill + MCP server (packaged as a Claude Code plugin,
MCP-first so the majority of clients work) that lets agents explore the full
5,219-route surface of the Stripe Dashboard's own API and call any route or
gateway operation without ever handling a session, a header or a token.

It is the easiest way to consume this repo's foundation: sessions come from
your own logged-in browser and refresh on expiry. When there is no login (the
first call of a new user, or a login that died), the suite opens your browser
at the Dashboard login page, tells you so, asks you to confirm once you are
in, and carries on with the call. Every call carries the measured-correct auth for its
transport (v1 Bearer+csrf, ajax cookie+csrf, gateway the literal
`STRIPE-V2-SIG` — never Bearer, which the gateway accepts while silently
answering for the sandbox). Every answer is liveness-checked.

## Setup

Nothing has to be configured. Install it (see "Use"), log in to the Stripe
Dashboard in your browser, and make a call. On the first call the suite:

- finds the browser you are logged in to the Dashboard with and reads the
  login there (or reads the browser you name). It checks every browser it
  reads for a Dashboard cookie by name and date only, without decrypting
  anything or asking the Keychain. It then tries the ones that have one:
  your default browser first, then the one the last session came from, then
  the one used most recently. When none holds a login, the login page opens
  in your default browser if the suite reads it, else in one it does, and
  says why;
- remembers the email of the user it found as the **expected user**. From
  then on a login as anyone else is refused, with a message that names who
  is logged in. To switch users on purpose, run `session action=forget`;
- uses the login's **account** when it has exactly one live account. When it
  has several, it says how many and asks you to name one. It never lists
  them, because a login can see accounts that are not yours to touch.

What it learns is kept in `identity.json` (0600) beside the suite's memory.

**Browsers** (macOS):
- Firefox and the browsers built on it (Zen, LibreWolf, Waterfox, Floorp,
  Mullvad Browser, Developer Edition, Nightly, …) need no prompt. They are
  found from the app itself: its `application.ini` names its data folder, so
  no list has to know them.
- Safari needs no prompt either, but its cookies sit behind Full Disk Access:
  the app that runs the suite (your terminal, editor or Claude) needs it, or
  log in with another browser.
- Chrome, Chromium, Brave, Edge, Arc, Vivaldi, Opera and Opera GX encrypt
  their cookies with a key kept in the Keychain. The first read makes macOS
  ask you to release "<Browser> Safe Storage". Choose *Always Allow* to be
  asked only once. Only the browser being read is asked. The key is held in
  memory only and never written.
- Not read: Orion, DuckDuckGo and other WebKit browsers (their web cookies
  are not where Safari's are), and Chromium browsers whose Keychain entry
  has not been checked against a source (Comet, Helium, Yandex, Whale, …).
  When the default browser is one of them, the suite says so by name and
  uses one it reads.

When something cannot be read, the error names the browsers installed here
that the suite does read.

On Linux only Firefox can be read (including Firefox 147+'s
`~/.config/mozilla/firefox`, snap and flatpak). Windows is not supported.

**To pin something** (any of these overrides what the first call learns):
- **Claude Code plugin:** the plugin's settings (Browser, Stripe account,
  Dashboard user email), asked when you enable it and changed under `/config`.
  They reach the server as `STRIKE_BROWSER`, `STRIKE_ACCOUNT_ID` and
  `STRIKE_EXPECTED_EMAIL`, which any other client can set too.
- **A config file:** copy `config.example.json` and keep only the keys you need.
  The first file found wins:
  1. `$STRIKE_CONFIG`
  2. `~/.config/strike/config.json` (if you made that directory)
  3. `$CLAUDE_PLUGIN_DATA/config.json` (a plugin install's own data
     directory, kept across updates)
  4. `agent-suite/local/config.json` (gitignored)
  5. an older `panel/local/config.json`

  The environment overrides the file. `allow_writes` is only ever set in a
  file, never by a plugin setting.

The session directory (default `/tmp/strike-<uid>/session`, 0700) holds the
credentials. They are never printed, logged or returned by any tool.

## Use

- **MCP clients** (Claude Code, Claude Desktop, Cursor, …): run
  `python3 -I agent-suite/mcp/server.py` (stdio, JSON-RPC 2.0, stdlib only —
  no SDK, no dependencies). Five tools: `find`, `look`, `call`, `keep`,
  `session` (see "Getting around" below).
- **Claude Code plugin**: `claude plugin marketplace add Kinark/strike` then
  `claude plugin install strike@strike`. That installs a **copy** of this
  folder alone (tracked files only, no `local/`) — updates come via
  `claude plugin update strike@strike` after the marketplace refreshes, and
  rebuilds do not propagate until then. Developing against this tree instead:
  `claude plugin marketplace add <this-repo>` runs the plugin **in place**
  (rebuilds propagate at the next session start, no reinstall), and
  `claude --plugin-dir ./agent-suite` is the per-session dev load. The plugin
  ships the MCP server plus the skill (which also covers non-MCP clients
  through the CLI).
- **No MCP at all**: the skill (`skills/strike/SKILL.md`) teaches the
  CLI, which is the same five verbs — `cli.py find "why are payouts paused"`,
  `cli.py call "GET /v1/account"`, `cli.py look "r1.capabilities"` — on the
  same class, same catalog, same gates.

## Getting around: five verbs

5,219 routes do not fit in a context window, and neither does a 24 KB response.
So nothing is listed and nothing is pasted whole; everything has an address.

| Verb | What it does |
|---|---|
| `find "<intent>"` | Intent or path fragment → ranked one-line cards (route, verb, trust, needs, where). Ranks by text **and** by what a caller needs to be true: answered live, how many Dashboard operations lean on it, needs an id or not, read vs write as asked, and how it answered on *this* account. |
| `look "<address>"` | One place, sized to read: `""` the map · `start/<branch>` curated live-proven reads · `<area>` · `<area>/<resource>` · `/v1/payouts` · a route's card (`more=` for params, returns, links, schema, usedby, example, family, raw) · `r7.data[0]` or `r7.data[20:]` inside a stored response · `kept` · `recent` (handles are never reused; an answer no longer stored is `gone`) · `attention` (what stored answers flag, most urgent first, each with why and the next step) · `requirements` (what Stripe asks of the account, its capabilities and persons, with the field that answers each). |
| `call "<route>"` | Takes a route id, op or pin name, or any spelling of a route (a concrete path whose ids fill the params, a Dashboard URL, no method, any case; a near miss names the nearest). Runs it through the unchanged gates and auth matrix; stores the body as `rN`; returns status, liveness, an outline (a list reads as rows), and what changed since the same request was last made. Secret values show redacted; the stored answer keeps them. `files={"file": "/abs/path"}` for the one multipart route, `POST /v1/files`. Reads also take `pages=N` (follow the list's cursor into one answer) and `each={"<param>": "r7.data[*].id"}` (once per value, ≤100). `call "start"` runs the 96 curated reads into one answer keyed by route, with findings and what changed since the last run. `call "prepare"` previews the writes that answer the open requirements, filled from the saved details and the account's own reads; it sends nothing. A failed call prints Stripe's error code, the parameter it names, and where that value may be. |
| `keep` | Notes on any address and named pins (a pin on a route with arguments is a saved call). Per account, across sessions. `save="~/x.csv"` writes a stored answer to a file (`.json`, `.jsonl`, `.csv`; 0600; no clobber). |
| `session` | Session facts (and where each one came from), refresh, read-only heartbeat, `forget` (drop the session and what the first login taught, to switch users). |

Numbers of record (2026-12-12): the tool list is 4.4 KB for five tools (it was
4.5 KB for nine; 5.9 KB since 2026-12-14, with annotations and the many-read
arguments). A search answer went from a median 2.8 KB of bare ids to
1.1 KB of callable cards; a route's detail from a median 2.4 KB (worst 49 KB)
of JSON to a 0.8 KB card (worst 1.8 KB); a live `GET /v1/account` from 24.1 KB
to an 825-character outline with the body one `look` away. `find` runs in
0.8 ms median, 6 ms worst; the server cold-starts in about 0.15 s.

Ranking quality, measured on `tests/nav_queries.py` (first acceptable route at
rank 1 / within 3), plain text ranking (`ask`) beside `find`:

| Set | n | `ask` | `find` |
|---|---|---|---|
| tuned on | 45 | 27% / 40% | 100% / 100% |
| held out, scored blind | 25 | 16% / 20% | 64% / 72% |
| the same after fixing the error classes it showed | 25 | 16% / 20% | 80% / 80% |
| written after the last change, scored once | 20 | 30% / 45% | 90% / 100% |

### Links: what already holds a write's values

`data/links.json` (`tools/build_links.py`, 0.1 MB, deterministic, gated) records
two kinds of link, and every card shows them:

- **values**: a write's field ← a leaf of a read's answer, matched by field
  name and its parents' names (`company[address][line1] ← business_address.line1`
  from `GET /ajax/atlas/company`). Sources are reads the suite can run unattended:
  answered live (captured or probe 2xx), no id beyond the account. Generic
  leaves (`status`, `currency`) only pair when their parent agrees. 170 writes,
  701 pairs, from 1,033 readable answers.
- **ids**: a param that takes an object id → that object's list and create
  routes. 204 writes, 63 objects. Every `file_…` slot (verification documents,
  dispute evidence, branding) is named by the published spec's "file upload"
  descriptions and points at `GET /v1/files` / `POST /v1/files`.

A write's card: `values` and `ids`. A read's card: `fills` and `ids for`.
`look "<route>" more="links"` lists every pair. A match by name is a lead, not a
proof, so check the value before sending it.

### Files

`POST /v1/files` is the one multipart route. It runs on files.stripe.com, which
the published spec names as the operation's own server, with the `/v1` auth.
`call "POST /v1/files" args={"purpose": …} files={"file": "/abs/path"}`: the file
is read once (regular files only, 32 MiB cap on what the suite holds), the
preview shows name/type/size/sha256, and a confirm whose file bytes changed is
refused. An upload, like every write, is never resent on a 5xx or a timeout. The transport sends
credentials only to the Dashboard and an allowlist of API hosts
(`files.stripe.com`).

### What changed, and who did it

The account keeps its own history: `GET /ajax/account/activities` (Dashboard
changes, with the user and the new value), `GET /v1/events` (API events, last
30 days) and `SearchSecurityEventsQuery` (sign-ins and security changes). `find`
ranks them for "what changed", "who changed the email", "audit log" and the
like, and the handshake guide tells agents to read them before asking the user.

## Safety model

- **Read-only by default.** Writes need `allow_writes: true` in the local
  config, then a per-call flow: `dry_run: true` → the exact wire preview →
  `confirm: true` with the same arguments. A REST write goes through the same
  engine path as the panel's: the preview re-reads the object it edits and sends
  only the fields that differ; the confirm previews again and is refused if the
  request would no longer be the one shown (the live object changed meanwhile).
- **The interlock.** The transport sends a write only when a confirm armed it
  for exactly that method, path, body and file digests — whatever code holds
  the transport. A 429 pauses every call for its `Retry-After`; reads retry,
  writes do not.
- **Gateway mutations are defused, unless hand-verified.** Replaying a captured
  mutation document once executed eleven writes (2026-12-12 incident). The suite
  keeps the operation signature and replaces the selection set with
  `{ __typename }`; validation names the required variables, nothing executes.
  The exception is `strike/verified.py`: a checked-in list (two today:
  `AcknowledgeHealthInsightMutation` and its undo,
  `ClearHealthInsightSuppressionMutation`). Each has a document written and
  checked by hand against the Dashboard's schema, the variables it may send (an
  undeclared one is refused, enums are checked), the read that shows the object
  after the send, and the mutation that undoes it. A listed mutation goes through
  the same `dry_run` → `confirm` as a REST write and is sent once; its card says
  "verified". Anything not on the list stays defused.
- **Session-surface routes are quarantined** (12 routes proven to kill the
  session that probes them). Third-party endpoints are catalogued, never
  called: a host is third-party unless the published spec names it as the
  operation's own server, and `files.stripe.com` is the only one that does.
  Credentials go to the Dashboard and that one API host, nowhere else. Every
  call's first line carries its liveness.
- **A write is sent once.** A 5xx or a timeout on any write (an upload too) is
  not retried, because it may have landed: the answer says `UNSURE:` and names
  the read to check (`GET /v1/files` for an upload). Reads still retry 5xx and
  timeouts, three attempts; a 401 is resent once with a fresh session, since
  Stripe refused it before processing.
- **Prepared, never sent**: `call "prepare"` fills business fields from reads
  that hold them by name, and a person's details only from the saved details,
  and only for the representative. It never fills bank details, terms acceptance,
  documents, refused values or risk reviews.
- **A confirm must match its preview**: same route, same arguments, within ten
  minutes, once.
- **Where things are kept**: response bodies beside the session
  (`<session dir>/responses`, 0700/0600, the last 120); notes, pins and the
  per-route journal in `local/memory.json` (0600, gitignored, no bodies).

## The data

`data/catalog.jsonl` + `data/index.json` — 5,219 endpoints (3,440 REST
wrappers, 1,686 gateway ops; v1 2086 / ajax 1366 / appm 9 / gateway 1696 /
other 62), rebuilt deterministically from the portal's scrubbed output by
`tools/build_agent_suite.py`, re-scrubbed and re-gated before it is trusted.
Both files are replaced whole (temp file, fsync, rename; records first), and
the index carries the records file's size and sha256. A running server keeps
the pair it booted with until it restarts, so after a build, reconnect the MCP
server (Claude Code: `/mcp`) to see the new data. A record that does not match
its index is reported as "restart the server", never as a parse error.
`data/sem.json` — the natural-language index: a precomputed BM25F sparse-vector
database over all 5,219 routes (path segments, operation names, root fields,
groups, params, response-shape field names), a corpus-validated synonym map
('chargeback'→dispute, 'kyc'→verification, delete→expire), two-word phrases
('support ticket'→support case) and a corpus-built plural fold map. Built by `tools/build_semantic.py`, ~3 MB, queries in
milliseconds offline, deterministic. `ask` and `cli.py ask` read it.
`data/links.json` — the link graph (`tools/build_links.py`, see "Links" above).
`data/nav.json` — the navigation index (`tools/build_nav.py`, 0.6 MB): per
route a verb class (list/get/create/update/delete/action/…), its CRUD family,
required inputs with transport headers removed, the probe statuses and how
many Dashboard operations use it; plus the panel's 12 curated branches as
landmarks and a short curated alias list ("who am i", "statement descriptor",
"audit log", "upload a document"), every id validated against the catalog at
build.
Capture provenance (seen n/13, probe census 2026-12-12, schema-only) is on
every record; every index row also carries its product area, resource and a
one-letter provenance code (`ar`, `rs`, `prov`), which the account panel reads
— the panel runs on this same engine and catalog. Snapshots: captures 2026-12-02/03, JS crawl 2026-12-04,
published spec 2026-11-18.endive.

## Tests

`python3 -I agent-suite/tests/test_suite.py` — 69 deterministic tests: catalog
shape, the catalog snapshot (a rebuild under a reader, a half-renamed build,
eight threads reading at once), multipart encoding and its refusals (FIFO,
empty, oversized, relative path; never resent on a 5xx or timeout), search
filters, quarantine flags, write gates, mutation defusal, path params, liveness,
semantic-search quality (the measured queries of 2026-12-12 locked as
regressions). No wire, no session.

`python3 -I agent-suite/tests/test_nav.py` — 79 more for the navigation layer:
the path/outline/grep/diff functions, memory (privacy, atomicity, four
concurrent writers, corrupt-file recovery), the response store (eviction,
single-use previews), every area, resource and all 5,219 route cards rendering
inside their budgets, ranking floors on the query sets, the confirm-matches-
preview rule (for uploads, the file's bytes too), links in both directions,
the history sources ranking, every route the handshake guide names existing,
and a sweep that no tool output or stored file ever carries a
credential. `python3 -I agent-suite/tests/nav_queries.py` prints the ranking
scoreboard.

`python3 -I agent-suite/tests/test_many.py` — 55 for many reads at once: the
paging walk (cursor, search token, gateway `$page`; a cursor that does not
move, an empty page claiming more, a failed page, a 400 on the injected
limit, a sandbox page), the batch runner (order, progress on the calling
thread, a dead session stops the rest), `pages=`, `each=` and `"start"` on a
fake wire (one answer, findings that open, Δ on a second run, one `recent`
line per batch), `attention` and `requirements` from stored answers (newest
wins, sandbox answers refused), `save=` (formats, 0600, no clobber, the CSV
formula guard), the store's byte cap, tool annotations and progress
notifications, and one login wall per minute for concurrent refreshes.

`python3 -I agent-suite/tests/test_fix.py` — 31 for fix instructions: every
route a next step names exists (and a write step names a write), every
published `disabled_reason` is explained, every rule the scanner has gets
advice, a step never repeats the read its finding came from, error advice
(a 400's parameter, a 403's permission, a 404's list, a gateway's missing
`$variables`), and `prepare`: business values from reads, the confirm it
prints sends exactly the preview, read-only leaves nothing confirmable, the
seven kinds of requirement it never fills, a business address never filling a
person's, saved details only for the representative. Plus a 5xx write
reported as unsure.

`python3 -I agent-suite/tests/test_agent.py` — 33 from the agent's chair: what
an agent met using the five verbs on a live account (handles, route
spellings, and the rest of the 2026-12-15 review), pinned. No wire.

`python3 -I agent-suite/tests/test_login.py` — 48 for a new user's first
contact: config layers (plugin settings over the file, an unset setting,
values never echoed, the learned identity at 0600, state in the plugin's
data dir), Chromium stores (a synthetic encrypted `Cookies` DB, v23 and v24,
partitioned and expired cookies skipped, the Keychain asked once, a wrong key
asked again, Opera's store at the top of its folder), the default browser
(named by its app, never a bundle id), browsers built on Firefox found from
synthetic apps (Thunderbird and an escaping profile path refused), the
Dashboard probe over synthetic Firefox, Chromium and Safari stores, auto
(only browsers holding a Dashboard cookie are read, default then last then
newest, the expected user across browsers, where the login page opens and
why, Safari without Full Disk Access as default or not, a refused Keychain,
a name strike does not read), Safari's Full Disk Access message, the
login wait (opened on the first call, accept, decline, a dismissed question,
a cancelled call, the timeout, no wait when a login would not help), the
first login trusted then held to, finding the account without naming any,
`forget`, and the MCP server asking the human (elicitation round trip, the
answer never answered, `find` served while a call waits on a login, rising
progress, `logging/setLevel`). No browser, Keychain or Stripe is touched.

`python3 -I agent-suite/tests/test_verified.py` — 20 for verified gateway
mutations: the list against the catalog (one mutation per document, calling
its own root field, declaring exactly its variables; the undo and the after
read exist), variable checks (unknown, missing, enum, non-text refused), the
builder (unlisted stays defused, a listed one sends only its own document, an
unarmed send stopped by the interlock), the engine (read-only preview and a
403 confirm, one send then a re-read, single use, no secret in any result, a
gateway refusal reported as not ok), and the agents' `dry_run` → `confirm`.

`_guard.py` is imported first by every test module: it unsets the `STRIKE_*`
settings and swaps every browser reader, the Keychain, Stripe's login
answers, the login page and `identity.json` for hard failures, so no test can
reach the developer's real session.
