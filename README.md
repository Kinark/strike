<p align="center">
  <img src="assets/logo/strike-512.webp" width="176" height="176" alt="strike's logo: a cracked glass S engraved like a banknote, with a few banknotes leaving the frame">
</p>

<h1 align="center">strike</h1>

<p align="center">
  <strong>The whole API behind the Stripe Dashboard: mapped, documented, and callable on your own account.</strong>
</p>

Stripe publishes a fine API reference: 706 operations, beautifully documented.
Its own Dashboard, meanwhile, gets by on **5,219 routes**, of which 4,855 match no
published operation. We assume the documentation for those is under review, and that
someone will be in touch.

They are not exotic. They are your account's status and restrictions, the risk review,
the paused payout, the capability requirements, the support cases, and a long list of
settings the public API never mentions. Your browser calls them every time you open
dashboard.stripe.com. It is your account, served to your browser, in JSON. It just was
never written down.

So we wrote it down. Then we made it callable, because a map you cannot walk is a
poster.

> **Unofficial**, to put it mildly. strike is not affiliated with, endorsed by or
> supported by Stripe. These routes are Stripe's internal interface: they can change
> or vanish without notice, and what a route does is inferred from observed traffic.
> Use strike on accounts you are entitled to operate. Every call is made as you, with
> your own login, and Stripe's terms still apply.

## Start in a minute

Three ways in, ordered by how much you want to commit. You need Python 3.9 or newer
and nothing else: the `python3` that ships with macOS will do, and there is no
`pip install` step, which we understand is unusual.

### 1. Read the map

```sh
git clone https://github.com/Kinark/strike
open strike/public/index.html        # Linux: xdg-open
```

That is the whole installation. The docs site opens straight from disk: no build, no
server, no network, no cookie banner. Every route has its auth, parameters, response
shape, permissions, provenance and a `curl` to adapt.

### 2. Hand it to an agent

In Claude Code:

```sh
claude plugin marketplace add Kinark/strike
claude plugin install strike@strike
```

Then ask it something a Dashboard owner would ask, like *why are my payouts paused?*
There is nothing to configure. `claude plugin update strike@strike` fetches a newer
version; optional settings (browser, account, expected email) live under `/config`.

In any other MCP client (Claude Desktop, Cursor, …), add a stdio server:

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

No MCP at all? The CLI has the same five verbs:

```sh
python3 -I agent-suite/cli.py find "why are payouts paused"
python3 -I agent-suite/cli.py call "GET /v1/account"
```

### 3. Open the panel

```sh
python3 -I panel/server.py           # http://127.0.0.1:8765
```

A local page for the account's owner, written for people who have never needed the
word "API" and would like to keep it that way. It needs to know the account first: run
any call from step 2 once, or set `account_id` ([panel README](panel/README.md#run-it)).

### What the first call does

You paste no API key anywhere. strike uses the login you already have:

1. **It finds your Dashboard login** in a browser it can read, your default browser
   first. It looks at cookie names and dates only, so nothing is decrypted and no
   permission is asked just to look.
   - Firefox and its relatives (Zen, LibreWolf, Waterfox, Floorp, …): no prompt.
   - Safari: needs Full Disk Access for the app running strike.
   - Chrome, Chromium, Brave, Edge, Arc, Vivaldi, Opera, Opera GX: macOS asks once to
     release the browser's cookie key from the Keychain. *Always Allow* makes it once.
2. **Nobody logged in?** It opens the login page, says so, and carries on when you
   have signed in.
3. **It remembers who logged in.** A later login as someone else is refused, by name.
4. **It picks the account** when your login has exactly one live account. With more,
   it asks you to name one, and never lists them.

Works on macOS (all of the above) and on Linux (Firefox). Not on Windows. The session
lives in `/tmp/strike-<uid>/session` (0700, files 0600), refreshes itself when it
expires, and is never printed, logged or returned by a tool. Everything can be pinned
by plugin settings, `STRIKE_*` variables or a config file: see the
[agent suite README](agent-suite/README.md#setup).

## What's in the box

| | What it is | Where |
|---|---|---|
| **Portal** | A static docs site for all 5,219 routes, with both of the Dashboard's GraphQL schemas and a coverage report against Stripe's published API. | [`portal/`](portal/README.md), built into `public/` |
| **Agent suite** | An MCP server, a CLI and a skill. They let an agent find the right route among 5,219, call it with the session handled for it, and work with large answers without swallowing them whole. Packaged as a Claude Code plugin; any MCP client can use it. | [`agent-suite/`](agent-suite/README.md) |
| **Account panel** | A local web app that says in plain words what is going on with an account (payments taken while payouts are stopped, a "required action" nobody can perform, a support case going in circles), checks what Stripe holds about the business against itself, drafts the one message worth sending, sends it when you press the button, and lists where to complain outside Stripe in the account's country. | [`panel/`](panel/README.md) |

All three run on one engine (`agent-suite/strike/`). It owns the session, the catalog,
the rate limit and the rules, so the three front ends cannot quietly disagree.

## The map in numbers

| | |
|---|---|
| Routes | **5,219** in 19 product areas: payments, risk and disputes, billing, balances and payouts, Connect, treasury, issuing, capital, tax, terminal, identity, reporting, developers, account settings, team and security, and more |
| By transport | 2,086 `/v1` · 1,366 `/ajax` · 1,696 GraphQL gateway operations · 9 `/appm` · 62 on other hosts |
| Answered at least once with 2xx | 2,891: 614 in real Dashboard traffic, 2,277 in a probe of every route the captures never saw |
| Answered the probe with an error | 2,309. A 400 that names its required parameters is, by the standards of this API, documentation |
| GraphQL schemas | gateway: 1,457 root fields · REST-wrapper ("manage"): 3,440 root fields |
| Against Stripe's published API | 364 Dashboard routes match a published operation exactly; the other 4,855 do not. Of the published API's 706 operations, the Dashboard calls 364. The SDK copy of the spec adds 606 webhook event payloads, and the public copy carries 33 deprecated path aliases |

**Snapshot dates.** Traffic captures: 2026-12-02/03. Dashboard JavaScript crawl:
2026-12-04. Stripe's published OpenAPI spec: `2026-11-18.endive`. Probe census:
2026-12-12. The Dashboard keeps changing without asking us, so every deliverable
states these dates.

## Five verbs

5,219 routes do not fit in an agent's context, and neither does a 24 KB response. So
the suite never lists everything and never pastes anything whole. Everything has an
address, and there are five verbs:

| Verb | What it does |
|---|---|
| `find "<intent>"` | Plain words or a path fragment give ranked one-line cards. Routes that answered live rank above routes that never did, routes the Dashboard leans on rank higher, and reads come first unless you lead with a write verb. |
| `look "<address>"` | Shows one place, sized to read: the map, an area, a route's card, a stored response (`r7.data[0]`), `attention` (problems the account's answers flag, each with its cause and a next step), or `requirements` (what Stripe asks of the account). |
| `call "<route>"` | Calls a route by id, gateway operation name, pin or Dashboard URL. The body is stored as `rN`; you get its status, a liveness check, an outline and what changed since the last identical call. Reads can follow pages (`pages=`) or run once per id (`each=`). `call "start"` runs 96 curated account reads in one go. |
| `keep` | Notes and pins that persist per account, and `save=` to write a stored answer to `.json`, `.jsonl` or `.csv`. |
| `session` | Who is logged in and where each setting came from; refresh, or forget the session and the learned identity. |

```
$ python3 -I agent-suite/cli.py find "why are payouts paused"
find "why are payouts paused" — 163 match, showing 1–8 (reads first — lead with a verb (create/update/cancel…) for writes)
 1 GET /ajax/alert/paused_payouts · read · captured 1/13 · no args · balances/other · ★ Paused payouts
 2 GET /ajax/paused_payouts_status · read · probed 200 · no args · balances/other · ★ Paused payouts status
 …
```

Yes, there is a route for that, and no, it is not in the reference. Each card says how
far to trust the route ("captured 1/13", "probed 200"), what it needs and where it
lives. A failed call prints Stripe's own error and the parameter it names, and says
where the missing value can usually be read from.

## How calls are made

Measured against the live Dashboard, since there was nobody to ask.

**Two transports, one of them in disguise.**
- Most routes are **REST** (`/v1`, `/ajax`, `/appm`). The Dashboard defines them as
  GraphQL fields of its own schema and then sends them as plain REST. Bodies are
  form-encoded unless the route is known to take JSON.
- The **gateway** (`/graphql`, `/graphql/multiregion`, …) is real GraphQL, with one
  endpoint per operation (`?name=<OperationName>`).
- `POST /v1/files` (on `files.stripe.com`) is the only multipart upload. Every other
  route that wants a document takes the `file_…` id it returns.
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
Naturally.

**The sandbox trap, our favourite.** Send the gateway a `Bearer` session key and it
*accepts* it, then quietly answers from the **sandbox**, whatever the live-mode headers
say. No error, just somebody else's reality. A tool that gets this wrong reports test
data as production with a straight face. strike never sends Bearer to the gateway, and
it checks every answer for liveness (`livemode`, `wksp_…` vs `wksp_test_…`) and marks
it `live` or `TEST`.

**Sessions.** The session key and csrf token come from `GET /ajax/preloaded`, traded
for your browser's Dashboard cookies. A 401 or a redirect to the login page means the
session expired; strike fetches a new one and retries once.

**Pacing.** One shared clock allows 3 requests per second across every transport, and
interactive calls go ahead of bulk reads. A 429 pauses the clock for its `Retry-After`;
then the request is retried, a write like a read.

## Safety, such as it is

There are no rails, on purpose. A write is sent when it is called: an agent's `call`,
the panel's button. No opt-in switch, no "are you sure". strike assumes that you meant
it, which is more trust than most payment software will extend to you. One exception:
the panel asks before sending again what it sent in the last ten minutes.

- **A preview exists if you want one.** `dry_run: true` (agents) shows the exact
  request and, beside a fresh read of the object it edits, what would change. A write
  sends every value it is given.
- **A write retries like a read.** A 429, a 5xx or a timeout is sent again, up to three
  attempts, and a retried send can land twice. The panel shows which attempt a slow
  send is on and why; "Stop waiting" ends the attempts (one already out is not recalled).
- **The panel asks before a repeat.** The same request pressed again within ten minutes
  is held when the first landed, never got an answer or is still on its way, and the
  page says which ("You sent this same message 40 seconds ago and Stripe took it"),
  with "Leave it" and "Send it again". What Stripe refused is not a repeat. An agent's
  `call` is not held.
- **GraphQL mutations send their captured document.** Replaying a captured mutation
  executes it, so a mutation is a real change when called. A short, checked-in list of
  **verified mutations** (two today, in `agent-suite/strike/verified.py`) sends a
  document written and checked by hand instead, with only the variables it declares.
  Seven gateway addresses have no captured document: they send the document you pass.
- **Every route is callable.** The 12 session routes are called like any other; one can
  sign the session out, and the next call fetches a fresh one. Routes on third-party
  hosts go to their own host with no Stripe credentials: credentials go only to
  `dashboard.stripe.com` and `files.stripe.com`. Scans skip both kinds.
- **Secrets stay put.** Session keys, cookies and csrf tokens exist only in the session
  directory (0600) and in request headers, never in a preview, a stored answer or a
  log. Secret values inside Stripe's own answers, such as API keys, are shown redacted.

## Where the data comes from

Five sources, none of them a press release:

1. **Live captures** of logged-in Dashboard sessions: 13 of them.
2. **A crawl of the Dashboard's JavaScript**, which names routes and gateway operations
   the captures never saw.
3. **The Dashboard's own GraphQL schemas**: the gateway schema, and the "manage" schema
   in which every REST route is a field carrying its method, path and permissions.
4. **Stripe's published OpenAPI spec**, in both its SDK and public copies.
5. **A probe census** (2026-12-12) of every route the captures never saw. Each was
   called so that its answer documents it, even when the answer is a refusal naming
   the required parameters. Gateway mutations were sent defused then; the census tools
   now replay them as captured.

Response field types come from the best source available, in this order: captured
responses, the Dashboard's GraphQL schema, the published spec, pooled observations,
the field name. What is still unknown is marked `any`, which is at least honest.

Every route carries its **provenance**: "captured n/13" (seen in real traffic),
"probed ✓" (answered 2xx to the probe), or "probed 404" and similar (it answered, with
that status).

## Privacy: a private source, public outputs

The raw material lives in `foundation-resources/` and is **not in this repository**,
because it is full of one real account's identifiers. Everything published is derived
from it by a build that scrubs by pattern rather than by list: account, user and key
ids, every Stripe object id of any kind (`po_…` becomes `po_<ID>`), cookies and csrf
tokens, email addresses outside the example domains, home-directory paths, and a
private list of names and addresses kept outside the repo.

A gate then fails the build if anything matching survives. It tests itself on planted
values first, because a gate that matches nothing proves nothing. Run it on any path:

```sh
python3 -I tools/gate.py public agent-suite/data     # exit 0 clean, 1 leak, 2 usage
```

## Repository layout

```
portal/          the docs site's source (vanilla JS, zero dependencies)
public/          the built site and its scrubbed data (generated, checked in)
agent-suite/
  strike/        the engine: catalog, session, transport, the rules, ranking
  mcp/server.py  the MCP server (stdio, JSON-RPC 2.0)
  cli.py         the same verbs on the command line
  skills/        the skill that teaches the verbs
  data/          the route catalog and its search and link indexes (generated, checked in)
  tests/         the engine's tests (no network, no real browser)
panel/           the account panel: a local server and a dependency-free page
tools/           the build: parse, scrub, gate, index; the probe tools; the icon cutter
assets/logo/     the logo, which the colours of both sites are taken from
CLAUDE.md        the rules for working in this repo
docs/            the decisions of record: what was measured, decided and why
```

## Development

**You need:** Python 3.9+, plus Node and pnpm for the frontends' lint and tests (the
pnpm version is pinned in `package.json`). The portal, the panel, the MCP server and
the CLI have no runtime dependencies, a fact we mention at every opportunity.

```sh
pnpm check     # every test suite and linter
pnpm build     # regenerate public/ and agent-suite/data (needs the private foundation)
```

**`pnpm check`** runs the engine's 450 tests, the panel server's 28, the portal's and
panel's JavaScript tests and linters, and the panel's type check. The engine's tests
never touch the network, a real browser, the Keychain or your session:
`agent-suite/tests/_guard.py` replaces every way out with a hard failure.

**`pnpm build`** rebuilds every generated file from `foundation-resources/` in five
deterministic stages: portal data, agent catalog, semantic index, navigation index and
link graph. Two builds in a row give byte-identical output, and every stage is gated.
Without the foundation, use the checked-in `public/` and `agent-suite/data/`.

**The logo** is `assets/logo/`. `python3 -I tools/build_brand.py` cuts it into the
icons both sites ship (it needs ImageMagick, so it is not a stage of the build).

Each deliverable's README covers its internals: [portal](portal/README.md),
[agent suite](agent-suite/README.md), [panel](panel/README.md). `CLAUDE.md` holds the
rules, and [`docs/decisions/`](docs/decisions) records every decision with the
measurement behind it. Read the one for the part you are changing.

## Limits

The part of a README where the claims above meet the facts.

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
  a live account. Its plain pages (2026-12-16, replies and documents 2026-12-17) and
  the logo's colours (2026-12-17) were driven in Chrome only.
- **The panel's reading of support cases** is a set of rules over the wording of
  replies, in English with a few Portuguese and Spanish phrases. It states what the
  record shows (who wrote last, which replies ask for nothing), never why. The list of
  places to complain was read from each body's own site on 2026-12-16 and is not legal
  advice.

## License

[MIT](LICENSE). Do what you like; we did.

The generated data includes facts taken from Stripe's published OpenAPI
specification, which Stripe distributes under the MIT license; its notice is in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). "Stripe" is a trademark of
Stripe, Inc., used here only to say what this project describes.
