# strike

**A complete map of the API behind the Stripe Dashboard, and the tools to read it,
search it and call it on your own account.**

Stripe's published API documents about 700 operations. The Dashboard at
dashboard.stripe.com uses far more than that: **5,219 routes**. They cover your
account's status and restrictions, risk reviews, paused payouts, capability
requirements, team and security settings, support cases, and many settings that the
public API does not expose. The Dashboard calls these routes for you every time you
open a page. They are part of your own account, but none of them are documented.

strike maps every one of these routes and documents each one. It also lets you, or an
AI agent, call them through your own Dashboard login, with safety rails that make
writes deliberate.

> **Unofficial.** strike is not affiliated with, endorsed by or supported by Stripe.
> These routes are Stripe's internal interface. They can change or disappear without
> notice, and what a route does is inferred from observed traffic. Use strike on
> accounts you are entitled to operate. Every call is made as you, with your own login,
> and Stripe's terms still apply.

---

- [What's in the box](#whats-in-the-box)
- [The map in numbers](#the-map-in-numbers)
- [Quick start](#quick-start)
- [Working with the agent suite](#working-with-the-agent-suite)
- [How calls are made](#how-calls-are-made)
- [Safety](#safety)
- [Where the data comes from](#where-the-data-comes-from)
- [Privacy: a private source, public outputs](#privacy-a-private-source-public-outputs)
- [Repository layout](#repository-layout)
- [Development](#development)
- [Limits](#limits)
- [License](#license)

## What's in the box

| | What it is | Where |
|---|---|---|
| **Portal** | A static docs site covering all 5,219 routes. Each route shows its auth, parameters, response shape, permissions, where its data comes from, and a ready-to-adapt `curl`. Both of the Dashboard's GraphQL schemas are included, along with a coverage report comparing the Dashboard with Stripe's published API. No server and no network needed: it opens from disk. | [`portal/`](portal/README.md) → built into `public/` |
| **Agent suite** | An MCP server, a CLI and a skill. Together they let an agent find the right route among 5,219, call it with the session handled automatically, and work with large answers without pasting them into its context. It is packaged as a Claude Code plugin, and any MCP client can use it. | [`agent-suite/`](agent-suite/README.md) |
| **Account panel** | A local web app for an account's owner, written for someone who has never heard the word API. It says in plain words what is going on (payments taken while payouts are stopped, a "required action" nobody can do, a support loop), checks everything Stripe holds about the business against itself so it can all be fixed in one go, drafts the one message worth sending, and lists where to complain outside Stripe for the account's country. Every change is shown before it is sent. The raw answers and all 5,219 routes stay one click away, under the hood. | [`panel/`](panel/README.md) |

All three run on one engine (`agent-suite/strike/`). It owns the session, the route
catalog, the rate limit and every safety check, so the three front ends cannot drift
apart.

## The map in numbers

| | |
|---|---|
| Routes | **5,219** in 19 product areas: payments, risk and disputes, billing, balances and payouts, Connect, treasury, issuing, capital, tax, terminal, identity, reporting, developers, account settings, team and security, and more |
| By transport | 2,086 `/v1` · 1,366 `/ajax` · 1,696 GraphQL gateway operations · 9 `/appm` · 62 on other hosts |
| Answered at least once with 2xx | 2,891: 614 in real Dashboard traffic, 2,277 in a probe of every route the captures never saw |
| Answered the probe with an error | 2,309. A 400 naming the required parameters is still useful documentation |
| GraphQL schemas | gateway: 1,457 root fields · REST-wrapper ("manage"): 3,440 root fields |
| Against Stripe's published API | 364 Dashboard routes match a published operation exactly; the other 4,855 do not. Of the published API's 706 operations, the Dashboard calls 364. The SDK copy of the spec adds 606 webhook event payloads, and the public copy carries 33 deprecated path aliases |

**Snapshot dates.** Traffic captures: 2026-12-02/03. Dashboard JavaScript crawl:
2026-12-04. Stripe's published OpenAPI spec: `2026-11-18.endive`. Probe census:
2026-12-12. The Dashboard keeps changing, so every deliverable states these dates.

## Quick start

### Browse the docs

Open `public/index.html` in a browser. It works straight from disk (`file://`), with
no build step, no server and no network.

To serve it with live reload while you edit the portal's source, run `pnpm dev` and
open http://127.0.0.1:8766.

### Give an agent the API

**You need:**
- Python 3.9 or newer. It uses only the standard library, so there is nothing to
  install. The `python3` that ships with macOS works.
- macOS, or Linux with Firefox.
- A browser where you are logged in to the Stripe Dashboard.

**In Claude Code**, install the plugin from this repository:

```sh
claude plugin marketplace add Kinark/strike
claude plugin install strike@strike
```

That installs the `agent-suite` folder alone — the repo's other workspaces (portal,
panel) are not part of the plugin. The MCP server needs no configuration.
`claude plugin update strike@strike` brings in a newer version after the
marketplace refreshes (new session to apply). Its optional settings (browser,
Stripe account, expected Dashboard email) can be changed under `/config`.

Installing from a clone of this repository instead (`claude plugin marketplace
add <repo>`) runs the plugin **in place** from that tree: `pnpm build` rebuilds
propagate at the next session start, no reinstall.

**In any other MCP client** (Claude Desktop, Cursor, …), add a stdio server:

```json
{
  "mcpServers": {
    "strike": {
      "command": "python3",
      "args": ["-I", "/path/to/strike/agent-suite/mcp/server.py"]
    }
  }
}
```

**Without MCP**, the CLI has the same five verbs:

```sh
python3 -I agent-suite/cli.py find "why are payouts paused"
python3 -I agent-suite/cli.py call "GET /v1/account"
```

#### What happens on the first call

Nothing has to be configured. On the first call that needs Stripe, strike:

1. **Finds your login.** It looks through the browsers it can read for one that holds a
   Dashboard login. To do that it looks only at cookie names and dates, so nothing is
   decrypted and no permission is asked. Your default browser is tried first. Supported
   browsers:
   - Firefox and the browsers built on it: Zen, LibreWolf, Waterfox, Floorp, …
   - Safari, which needs Full Disk Access for the app running strike.
   - Chrome, Chromium, Brave, Edge, Arc, Vivaldi, Opera and Opera GX. macOS asks you
     once to release the browser's cookie key from the Keychain. Choose *Always Allow*
     to be asked only once.
2. **Opens the login page if nobody is logged in**, tells you so, and carries on once
   you have logged in.
3. **Remembers who logged in.** That email becomes the expected user, and a later login
   as someone else is refused, with a message that names who is logged in.
4. **Picks the account** if your login has exactly one live account. If it has more, it
   asks you to name one, and it never lists them.

The session is kept in `/tmp/strike-<uid>/session` (mode 0700, files 0600). When it
expires it is refreshed by itself. It is never printed, logged or returned by a tool.
Everything is pinnable through plugin settings, `STRIKE_*` environment variables or a
config file; see the [agent suite README](agent-suite/README.md#setup).

### The account panel

```sh
python3 -I panel/server.py                  # http://127.0.0.1:8765
```

It reads the same config and the same browser login as the suite. It needs to know
the account: run any suite call once, or set `account_id`. On a fresh start it checks
the account once: ten reads, then one per support case (about 15 s). After that,
nothing is read without a click. It also writes: a change to your information, a
document Stripe asked for (uploaded and attached in one step), and a reply in a
support case, each sent when you press its button. See the
[panel README](panel/README.md).

## Working with the agent suite

5,219 routes do not fit in an agent's context, and neither does a 24 KB response. So
the suite never lists everything or pastes anything whole. Instead, everything has an
address, and there are five verbs:

| Verb | What it does |
|---|---|
| `find "<intent>"` | Plain words or a path fragment give ranked one-line cards. Ranking uses the text plus what a caller needs: routes that answered live rank above routes that never did, routes the Dashboard leans on rank higher, and reads come first unless you lead with a write verb. |
| `look "<address>"` | Shows one place, sized to read: the map, an area, a route's card, a stored response (`r7.data[0]`), `attention` (problems the account's answers flag, each with its cause and a next step), or `requirements` (what Stripe asks of the account). |
| `call "<route>"` | Calls a route by id, gateway operation name, pin or Dashboard URL. The body is stored as `rN`, and you get its status, a liveness check, an outline and what changed since the last identical call. Reads can follow pages (`pages=`) or run once per id (`each=`). `call "start"` runs 96 curated account reads in one call. |
| `keep` | Notes and pins that persist per account, and `save=` to write a stored answer to `.json`, `.jsonl` or `.csv`. |
| `session` | Who is logged in and where each setting came from; refresh, or forget the session and the learned identity. |

A short example:

```
$ python3 -I agent-suite/cli.py find "why are payouts paused"
find "why are payouts paused" — 163 match, showing 1–8 (reads first — lead with a verb (create/update/cancel…) for writes)
 1 GET /ajax/alert/paused_payouts · read · captured 1/13 · no args · balances/other · ★ Paused payouts
 2 GET /ajax/paused_payouts_status · read · probed 200 · no args · balances/other · ★ Paused payouts status
 …
```

Each card tells the agent how much to trust the route ("captured 1/13", "probed 200"),
what the route needs, and where it lives. A failed call prints Stripe's own error and
the parameter it names. It also says where the missing value or id can usually be read
from, using a link graph between write fields and the reads that hold them.

## How calls are made

These rules were measured against the live Dashboard, and every deliverable states
them the same way.

**Two transports.**
- Most routes are **REST** (`/v1`, `/ajax`, `/appm`). The Dashboard defines them as
  GraphQL fields of its own schema but sends them as plain REST. Bodies are
  form-encoded unless the route is known to take JSON.
- The **gateway** (`/graphql`, `/graphql/multiregion`, …) is real GraphQL, with one
  endpoint per operation (`?name=<OperationName>`).
- One route lives on another host: `POST /v1/files` (on `files.stripe.com`) is the only
  multipart upload. Every other route that wants a document takes the `file_…` id it
  returns.
- A few Dashboard routes sit outside all of these (`/conversations/api/…`, and 27
  pages that answer HTML). They are called too, with the cookie and csrf only.

**The auth matrix.**

| Transport | Credentials |
|---|---|
| `/v1/*` | `Authorization: Bearer <session key>` + `x-stripe-csrf-token` |
| `/ajax/*` | the session cookie + csrf |
| gateway | the session cookie + the literal header `Authorization: STRIPE-V2-SIG` + `Session-Key`, csrf, `Stripe-Account`, `Stripe-Context`, and Stripe's internal `Stripe-Version` |
| any other Dashboard path | the session cookie + csrf, no session key (assumed from how the Dashboard calls them; not measured) |

The gateway answers `no_version_specified` without its version header. `/v1` and
`/ajax` refuse the gateway's internal version, so the two use different versions.

**The sandbox trap.** Send the gateway a `Bearer` session key and it *accepts* it, then
quietly answers from the **sandbox**, whatever the live-mode headers say. A tool that
gets this wrong reports test data as production. strike never sends Bearer to the
gateway, and it checks every answer for liveness (`livemode`, `wksp_…` vs
`wksp_test_…`) and marks it `live` or `TEST`.

**Sessions.** The session key and csrf token come from `GET /ajax/preloaded`, traded
for your browser's Dashboard cookies. A 401 or a redirect to the login page means the
session expired. strike then fetches a new one and retries once.

**Pacing.** One shared clock allows 3 requests per second across every transport, and
interactive calls go ahead of bulk reads. A 429 pauses the clock for its `Retry-After`.
After that the request is retried, a write like a read.

## Safety

Writes are not gated: a write is sent when it is called (an agent's `call`, the
panel's button). There is no opt-in switch and no confirmation step, with one exception
in the panel: it asks before sending again what it sent in the last ten minutes.

- **A preview is there when you want one.** `dry_run: true` (agents) shows the exact
  request and, beside a fresh read of the object it edits, what would change. A write
  sends every value it is given.
- **A write retries like a read.** A 429, a 5xx or a timeout is sent again, up to three
  attempts; a retried send can land twice. The panel shows which attempt a slow send is
  on and why, and "Stop waiting" ends the attempts (one already out is not recalled).
- **The panel asks before a repeat.** The engine remembers what it sent for ten minutes.
  The same request pressed again is held when the first landed, never got an answer or
  is still on its way, and the page says which ("You sent this same message 40 seconds
  ago and Stripe took it") with "Leave it" and "Send it again". What Stripe refused is
  not a repeat. An agent's `call` is not held.
- **GraphQL mutations send their captured document.** Replaying a captured mutation
  executes it, so a mutation is a real change when called. A short, checked-in list of
  **verified mutations** (two today, in `agent-suite/strike/verified.py`) sends a
  document written and checked by hand instead, with only the variables it declares.
  Seven gateway addresses have no captured document (the gateway's own, and operations
  seen only by name): they send the document you pass.
- **Every route is callable.** The 12 session routes are called like any other; one can
  sign the session out, and the next call fetches a fresh one. Routes on third-party
  hosts go to their own host with no Stripe credentials: credentials go only to
  `dashboard.stripe.com` and `files.stripe.com`. Scans skip both kinds.
- **Secrets stay put.** Session keys, cookies and csrf tokens exist only in the session
  directory (0600) and in request headers. They never appear in a preview, a stored
  answer or a log. Secret values inside Stripe's own answers, such as API keys, are
  shown redacted.

## Where the data comes from

The map was assembled from five sources:

1. **Live captures** of logged-in Dashboard sessions: 13 of them.
2. **A crawl of the Dashboard's JavaScript**, which names routes and gateway operations
   that the captures never saw.
3. **The Dashboard's own GraphQL schemas**: the gateway schema, and the "manage" schema
   in which every REST route is a field carrying its method, path and permissions.
4. **Stripe's published OpenAPI spec**, in both its SDK and public copies.
5. **A probe census** (2026-12-12) of every route the captures never saw. Each route
   was called so that its answer documents it, even when the answer is a refusal naming
   the required parameters. Gateway mutations were sent defused then; the census tools now
   replay them as captured.

Response field types are taken from the best source available, in this order: captured
responses, then the Dashboard's GraphQL schema, then the published spec, then pooled
observations, then the field name. Whatever is still unknown is marked `any`.

Every route carries its **provenance**. The portal and the agent cards show it:
"captured n/13" (seen in real traffic), "probed ✓" (answered 2xx to the probe), or
"probed 404" and similar (it answered, with that status).

## Privacy: a private source, public outputs

The raw material (captures, crawl output, the compiled spec) lives in
`foundation-resources/`. It is **not in this repository**, because it is full of one
real account's identifiers. Everything published is *derived* from it by a build that
scrubs by pattern rather than by list:
- account, user and key ids
- every Stripe object id of any kind (`po_…` becomes `po_<ID>`)
- cookies and csrf tokens
- email addresses outside the example domains
- home-directory paths
- a private list of names and addresses kept outside the repo

A gate then fails the build if anything matching those patterns survives. It tests
itself on planted values first, because a gate that matches nothing proves nothing.
You can run it on any path:

```sh
python3 -I tools/gate.py public agent-suite/data     # exit 0 clean, 1 leak, 2 usage
```

## Repository layout

```
portal/          the docs site's source (vanilla JS, zero dependencies)
public/          the built site and its scrubbed data (generated, checked in)
agent-suite/
  strike/        the engine: catalog, session, transport, safety checks, ranking
  mcp/server.py  the MCP server (stdio, JSON-RPC 2.0)
  cli.py         the same verbs on the command line
  skills/        the skill that teaches the verbs
  data/          the route catalog and its search and link indexes (generated, checked in)
  tests/         the engine's tests (no network, no real browser)
panel/           the account panel: a local server and a dependency-free page
tools/           the build: parse, scrub, gate, index; the probe tools
CLAUDE.md        the rules for working in this repo
docs/            the decisions of record: what was measured, decided and why
```

## Development

**You need:** Python 3.9+, plus Node and pnpm for the frontends' lint and tests (the
pnpm version is pinned in `package.json`). The portal, the panel, the MCP server and the
CLI have no runtime dependencies.

```sh
pnpm check     # every test suite and linter
pnpm build     # regenerate public/ and agent-suite/data (needs the private foundation)
```

**`pnpm check`** runs the engine's 449 tests, the panel server's 28, the portal's
and panel's JavaScript tests and linters, and the panel's type check. The engine's tests never touch the network, a real browser, the
Keychain or your session: `agent-suite/tests/_guard.py` replaces every way out with a
hard failure.

**`pnpm build`** rebuilds every generated file from `foundation-resources/` in five
deterministic stages: portal data, agent catalog, semantic index, navigation index and
link graph. Two builds in a row give byte-identical output, and every stage is gated.
Without the foundation, use the checked-in `public/` and `agent-suite/data/`.

Each deliverable's README covers its internals: [portal](portal/README.md),
[agent suite](agent-suite/README.md), [panel](panel/README.md). `CLAUDE.md` holds
the rules, and [`docs/decisions/`](docs/decisions) records every decision with the
measurement behind it. Read the one for the part you are changing.

## Limits

- **A snapshot, not a live feed.** The map is as of the dates above. Stripe changes the
  Dashboard all the time, so a route here may be renamed or gone.
- **"The Dashboard can call it" is not "your account may".** A route can be unrouted
  for your account, behind a beta, or for Connect platforms only. Its provenance and a
  `find` card tell you how much to trust it.
- **Platforms.** Login reading works on macOS (all the browsers above) and on Linux
  (Firefox). Windows is not supported.
- **The panel** has been driven in Chrome, Firefox and WebKit (Safari's engine, run by
  Playwright; not the Safari app), with an automated accessibility check (axe) but no
  live screen-reader pass. Its writes, uploads, verified mutations, case replies and
  attached documents are proven on a fake wire only: no write has been sent from it to
  a live account. Its plain pages (2026-12-16, replies and documents 2026-12-17) were
  driven in Chrome only.
- **The panel's reading of support cases** is a set of rules over the wording of
  replies, in English with a few Portuguese and Spanish phrases. It states what the
  record shows (who wrote last, which replies ask for nothing), never why. The list of
  places to complain was read from each body's own site on 2026-12-16 and is not legal
  advice.

## License

[MIT](LICENSE).

The generated data includes facts taken from Stripe's published OpenAPI
specification, which Stripe distributes under the MIT license; its notice is in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). "Stripe" is a trademark of
Stripe, Inc., used here only to say what this project describes.
