# Background

The long form of what `CLAUDE.md` states as rules: the mission, the scrub rules in full, the domain facts, the brief for each deliverable and the conventions with their numbers of record. Moved out of `CLAUDE.md` on 2026-12-17.

## What this repo is

**strike** — a publishing project. It turns a private, hard-won map of **Stripe's complete
Dashboard-facing API** — every route the Dashboard frontend at dashboard.stripe.com can call,
captured live from logged-in sessions and crawled from the Dashboard's own JavaScript — into three
public deliverables:

1. **Portal** — the best-looking interactive docs site, describing *each and every* operation, route
   and path in the foundation files: per-endpoint auth, parameters, body, response shapes, capture
   provenance, permissions, and both GraphQL schema surfaces.
2. **Agent suite** — a skill + MCP server (packaged as a Claude Code plugin, but MCP-first so the
   majority of clients work) that lets agents explore the full tree, monitor it, and call the API
   without fighting sessions or expiry.
3. **Account panel** — a self-serve panel for an account's owner, written for people who
   do not know what an API is (Igor's brief of 2026-12-16): what is going on in plain
   words, everything on file checked against itself and fixable in one go, what to send
   and where to complain. The full account tree with nothing hidden stays underneath.

The mission, in the owner's words: expose what is already users' right to know and use — the full
API their own Dashboard uses on their own account, plus the public routes Stripe ships but does not
document — and turn it into one powerful resource. Documentation of a right, built from the
account's own traffic.

**The name.** Renamed from `stripe-full-api` on 2026-12-14, everywhere at once: the repo folder,
the workspace root package and the `@strike/*` packages, the Claude Code marketplace, plugin,
skill and MCP server (`strike@strike`; its tools are `mcp__plugin_strike_strike__*`), the portal
header, and the user-agent prefix the suite and probe send. Kept on purpose: the `full-api/…`
source tags inside `references.tsv` (data the build matches on) and the origin skill's folder in
`stripe-refund/`. An installed plugin cannot be renamed in place: the old id is uninstalled at
every scope, its marketplace removed, the new one added and the new id installed at the same
scopes with the same on/off state.

## Hard rules

### The foundation is private; the deliverables are public

This repo will be published. Everything committed is public by default — including this file, which
is why it contains no real identifiers. The foundation that everything is built *from* is private:

- **`foundation-resources/` is gitignored on purpose. Never commit it, never copy its content into
  the repo by hand.** It embeds the household's account id (~2,500 occurrences, mostly
  `stripe-account: str=` defaults and `v2Context` examples), two personal emails, two Dashboard
  user ids, one captured third-party test account, and — in five lines of `api-spec.lap` — the
  origin project's off-limits SRC account (named only in the private terms file below; never
  surface it in anything committed). Find them with `python3 -I tools/gate.py foundation-resources`
  (it prints them: run it in your own terminal, never paste its output anywhere).
- **Deliverables are derived, never hand-copied.** A build step transforms foundation → public
  data and scrubs by *pattern* first: every `acct_[A-Za-z0-9]+`, `usr_[A-Za-z0-9]+`,
  `uk_live_*` value, cookie, csrf token, email address outside the public domains
  (`example.com/.org/.net`, `stripe.com`), and home directory (`/Users/<name>`,
  `/home/<name>`) becomes a placeholder (`<ACCOUNT_ID>`, `<USER_ID>`, `<EMAIL>`, `~`, …). So
  does every other Stripe object id, by shape (since 2026-12-15): a lowercase prefix, `_`,
  an optional `live_`/`test_`, then 14+ letters and digits that are not a word (a digit and
  a letter, or no digit and at least a quarter upper case) — `po_…` becomes `po_<ID>`, the
  prefix kept. An id hidden in base64 (a cursor whose bytes hold `acct_…`) is decoded and
  the run becomes `<TOKEN>`. What has no shape — names, the address, phone numbers, the
  off-limits SRC account — is a **list, and the list is private**: `tools/local/private-terms.txt`
  (gitignored, 0600; or `$STRIKE_PRIVATE_TERMS`), one term per line, `term => <PLACEHOLDER>`
  to pick the placeholder (default `<PRIVATE>`; the SRC account's is `<OTHER_ACCOUNT>`). The
  build refuses to run without that file; an empty one is allowed. The scrub gate fails the
  build on any hit; run it by hand with
  ```sh
  python3 -I tools/gate.py <path>…   # self-tests first; exit 1 on a leak, 2 on a broken gate
  ```
  A private term is reported as `<private term>`, never echoed. The rules live once, in
  `tools/build_portal.py` (`SCRUB_PATTERNS`, `GATE_RE`, `_is_id`, `leaks`); `grep -E` cannot
  state them. The gate proves itself on planted values (assembled at run time, so the
  repo itself sweeps clean), on one term of each placeholder group, and on lookalikes it
  must *not* catch (`business_representative`, `experimental_disableErrorPropagation`,
  `support@stripe.com`, `/users/invite`) before every build. **Before publishing, the whole
  tree must sweep clean:** `git ls-files -z | xargs -0 python3 -I tools/gate.py`, and so
  must every commit message (`git log --format=%B | python3 -I tools/gate.py -`; the only
  expected hits are the `Co-Authored-By` trailers' Anthropic noreply address). (This file
  mentions `acct_…`/`usr_…` patterns only in placeholder form.)
- **Secrets die in /tmp.** Sessions (`uk_live_…` keys, csrf tokens, cookies) live only in
  the engine's session dir (`/tmp/strike-<uid>/session` unless the config's
  `session.dir` says otherwise; 0700, files 0600) and, for the probe tools, in
  `/tmp/stx/auth`, and are never printed, pasted, logged, or committed. Docs and code
  describe the *mechanism*; only the running tool ever holds a value.

### Live calls (when testing our tools against the real account)

**Reads and writes are both open** (Igor, 2026-12-17: "ditch every non write rule … No
confirmations", then "ditch those remaining rules as well"). A write is sent when called,
every value as given, and retried like a read.

**No route is ever excluded from anything in this project** (Igor's rule, 2026-12-12, replacing
the origin project's "never call the risk/support routes unasked"): every route in the foundation
— risk, support, whatever it is — is documented, probed, captured and shipped like any other.
No route is refused either: session routes and third-party hosts are callable (third-party
ones get no Stripe credentials). The SRC account in five lines of `api-spec.lap` is still
scrubbed from everything committed (rule 1); it is not this household's account.

### Shipped tools are de-personalized

Nothing we ship may hardcode our people, emails, browsers, or account ids. The end user configures
their own browser and expected identity; the shipped session fetcher is config-driven, not a
copy of the household's `PEOPLE` dict. Writes are not gated (2026-12-17): no opt-in, no
confirmation. A write sends every value given, and its receipt shows what
changed.

## Domain facts that must not be gotten wrong

Full text in `skills.md` §1 (read the Auth, "Two transports", "Types" and "Limits" sections before
building anything). The short version every deliverable must state correctly:

- **Two transports.** REST wrappers are GraphQL root fields the browser never sends as GraphQL —
  it calls them as plain REST (`/v1`, `/ajax`, `/appm`), form-encoded bodies unless a JSON
  `@example_request` exists. The gateway (`/graphql`, `/graphql/multiregion`, …) is real GraphQL,
  one endpoint per operation, `?name=<OperationName>`. One REST route lives on another host:
  `POST /v1/files` on `files.stripe.com`, multipart, with the `/v1` auth (measured
  2026-12-14). Every route that wants a document takes the `file_…` id it returns.
- **Auth matrix.** `/v1/*`: `Authorization: Bearer uk_live_…` + `x-stripe-csrf-token`. `/ajax/*`:
  session cookie + csrf. Gateway: session cookie + the **literal** header
  `Authorization: STRIPE-V2-SIG` (no key after it) + `Session-Key`, csrf, `Stripe-Account`,
  `Stripe-Context`, and `Stripe-Version: <internal version>` — without the version the gateway
  answers `no_version_specified`.
- **The sandbox trap.** `Bearer <session key>` on the gateway is *accepted* and silently answers
  for the **sandbox**, whatever live-mode headers say. Measured 2026-12-04 on the same session:
  Bearer returned test data, STRIPE-V2-SIG returned live data. Any tool that gets this wrong
  reports a sandbox as production. Every gateway call's result must be liveness-checked
  (`livemode`, `wksp_…` vs `wksp_test_…`).
- **A 401 or login redirect means the session expired** — fetch a fresh one (the user's own
  logged-in browser is the source; `fetch_session.py` is the working reference).
- **Type tiers.** Response field types come from captured responses → the Dashboard's own GraphQL
  schema (exact) → Stripe's published OpenAPI → pooled observations → name-guess, in that order;
  `api-spec.lap` marks the residual unknowns `any`. Capture provenance (`seen n/13`, `not
  captured`, `route assumed`) is per-endpoint metadata the portal must surface, not hide.
- **Freshness.** Captures 2026-12-02/03, JS crawl 2026-12-04, published spec 2026-11-18.endive.
  The Dashboard changes under our feet; every deliverable states its snapshot dates. A route in a
  schema can still be unrouted for a given account, beta-gated, or Connect-platform-only: the
  schema says what the *Dashboard* can call, not what any account may.

## Deliverables

```
portal/      goal 1: the docs site (static HTML/JS, self-contained, no server needed) — BUILT
agent-suite/  goal 2: MCP server + skill, packaged as a Claude Code plugin (.claude-plugin/) — BUILT;
              also home of the strike engine (agent-suite/strike/) every front end runs on
panel/        goal 3: the account panel (local companion that holds the session and makes the calls) — BUILT, rewritten 2026-12-12
tools/        the foundation→public transform: parse, scrub, emit; the scrub gate lives here
public/       generated, scrubbed data the portal and suite read (checked in, reproducibly built)
```

At the root: `README.md` (the public front door, for people who have never seen the
project), `LICENSE` (MIT) and `THIRD_PARTY_NOTICES.md` (Stripe's OpenAPI notice). Each
deliverable keeps its own README for its internals.

Design requirements already decided by the brief:

- **Portal**: every operation/route/path in the foundation, interactive, best-in-class. Show
  provenance badges (captured vs schema-only), permissions, both GraphQL surfaces, and the
  published-spec coverage/diff angle (+626 webhook payloads, +33 deprecated aliases) as its own
  story.
- **Agent suite**: explore, fetch the full tree, monitor, and call — sessions handled
  automatically (fetch/refresh/401-retry). MCP stdio server for the broad client matrix; the
  skill covers clients that don't speak MCP; Claude Code plugin packaging on top. Monitor mode is
  read-only by construction.
- **Panel**: the user's FULL account tree with nothing hidden — capabilities, warnings,
  requirements, API keys — and every route that edits, requests, cancels or opens a support
  case offered as a form; the same facts typed once, reused in every form; no hidden
  surprises: every send ends in a receipt of what changed. Igor's rewrite brief, 2026-12-12.
  Since 2026-12-16 that tree is "under the hood": the panel leads with plain pages for
  people who do not know what an API is, and raw data comes last (see "The plain
  panel").

## Conventions

- macOS, zsh. Python 3 with `python3 -I` for anything touching the foundation (it lives beside
  `__pycache__`s; never run interpreters from inside a data directory). Shipped Python
  (the engine, MCP server, CLI, panel server) must run on 3.9, macOS's stock
  `/usr/bin/python3` (measured 2026-12-15): no syntax or stdlib newer than that.
- **pnpm workspace** (since 2026-12-12): root `package.json` + `pnpm-workspace.yaml`, one
  package per deliverable that has tooling (`@strike/portal`,
  `@strike/panel`, `@strike/agent-suite` — the suite's hooks run its
  Python tests/build-verification; the MCP server and CLI stay stdlib-only).
  - `pnpm dev` → the portal dev server (live `portal/` tree + `/data` from `public/data/`,
    SSE livereload on both trees). `pnpm dev:panel` → the panel server.
  - `pnpm build` at the root = the portal build (`tools/build_portal.py`, deterministic —
    a clean checkout rebuilds `public/` byte-identical) → the suite catalog
    (`tools/build_agent_suite.py`, from the portal's scrubbed output) → the semantic index
    (`tools/build_semantic.py`) → the navigation index (`tools/build_nav.py`) → the link
    graph (`tools/build_links.py`) → each package's `build`. Each frontend's "build" is its
    `scripts/verify-static.mjs`: nothing to bundle by design (zero-dependency, served as-is),
    so it proves loadability instead — every file parses, the namespace/imports resolve, and
    every `index.html` asset reference exists. The portal's harness additionally loads the SF
    namespace chain (core first) in a stubbed window and asserts every view registers. The
    suite's `build` runs `tests/test_build.py` (catalog↔manifest agreement, nav↔catalog,
    server boot with the five-tool surface, plugin layout, gate). All five stages are
    deterministic (two consecutive builds give byte-identical `agent-suite/data`, checked
    2026-12-14) and gate-clean end to end.
  - `pnpm check` = tests + lint per package (`node --test` + ESLint 10 flat config —
    `.mjs` config for the portal, plain `.js` for the panel; runtime stays
    dependency-free; the panel's `check` also runs `tests/test_server.py` and `tsc`). The suite's `test` also runs `tests/test_account.py` (the account
    layer the panel uses), `tests/test_many.py` (many reads at once), `tests/test_fix.py`,
    `tests/test_agent.py`, `tests/test_login.py` (a new user's first contact) and
    `tests/test_situation.py` (the plain layer); each
    imports `tests/_guard.py` first, so none can reach a real browser or Stripe.
    The portal's tests live in `portal/static/tests/` with their own `package.json`
    (`"type": "module"`) so the classic-script package root stays typeless.
- Big files are greppable by design — keep them that way; don't split the foundation.
- Grep/section reads over whole-file reads, in every tool and agent prompt we ship too: the suite
  should teach consumers the recipes, not paste 5k endpoints at them.
- Before finishing any change to the build or suite, run the scrub gate over the generated output
  and the test fixtures too.
- A green build starts verification: run the portal over the full scrubbed dataset (all 5,219
  endpoints render, no truncation), and the suite against a session: live `call GET /v1/account`
  must answer 200 live; `dry_run` previews must stay secret-free; `find` must hold its
  ranking floors (`test_nav.py` pins them; `nav_queries.py` prints the scoreboard — a new
  query set scored blind is the only honest number after a ranking change). Measure render time and
  search latency; the portal must stay fast with ~6k endpoints.
  Portal numbers of record (Chrome, `file://`, 2026-12-12 product-area rebuild): every area
  renders complete, largest (555 rows) 40 ms, zero long tasks; ranked search 1.7–3.4 ms per
  query over 5,219 rows; zero runtime errors on the area/resource/endpoint sweep.
  Suite numbers of record (2026-12-12): catalog boot 5,219 rows; `find` 0.8 ms median
  (the BM25F base alone ~0.2 ms/query) offline;
  live v1 call 200 live on a fresh session; the full tool loop exercised end-to-end through
  a real Claude Code plugin session.
  Panel: run it against a session and sweep every view in a real browser (zero
  console errors, no horizontal overflow at 390 px); numbers of record are in Goal 3. The
  send path is tested on the fake wire only.
- Keep this file current: when a decision is made (portal tech, panel architecture, transport
  details), record it here in the same change.
