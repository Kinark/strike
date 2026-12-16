# CLAUDE.md

Guidance for Claude Code working in this repository.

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
3. **Account panel** — a user-driven panel showing one's own full account tree with nothing
   hidden (capabilities, warnings, requirements, keys) and every edit / request / cancel /
   support action as a guided form: simple, with no hidden surprises.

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
  surface it, never call it). Find them with `python3 -I tools/gate.py foundation-resources`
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

**Reads are fine; a write only on Igor's explicit order.** The account is live money under review.

**No route is ever excluded from anything in this project** (Igor's rule, 2026-12-12, replacing
the origin project's "never call the risk/support routes unasked"): every route in the foundation
— risk, support, whatever it is — is documented, probed, captured and shipped like any other.
The one boundary that remains is the read/write one above, and the SRC account in five lines of
`api-spec.lap` (named in the private terms file: never surface it, never call it — it is not
this household's account).

### Shipped tools are de-personalized

Nothing we ship may hardcode our people, emails, browsers, or account ids. The end user configures
their own browser and expected identity; the shipped session fetcher is config-driven, not a
copy of the household's `PEOPLE` dict. Shipped tools default to **read-only**; write/mutate
capabilities are explicit opt-in. The panel previews every mutation — the exact diff of what will
change — and confirms before sending. No writes behind the user's back, ever.

## The foundation (`foundation-resources/`, gitignored — read-only input)

Consolidated 2026-12-11 from the two skills' references (live copies:
`stripe-refund/.claude/skills/stripe-full-api/` and `get-stripe-session/`; if those change,
re-consolidate — never hand-edit here). Nothing is compressed; every file is greppable plain
text. **Never read any of them whole** — sizes are 29k–546k lines. Grep, or read by section.

| File | What it is | Read it with |
|---|---|---|
| `api-spec.lap` | The compiled spec: 5,219 endpoints (3,440 REST wrappers, 1,686 gateway ops) with params, body, response, example | `grep -n '^@endpoint …'`, then an awk block (recipes below) |
| `schemas.graphql` | §1 gateway (v2) schema, 1,457 root fields; §2 REST-wrapper ("manage") schema, 3,440 root fields with `@v1Dispatch(method, path)`, `@permission`, `@scopes` | grep for `^  fieldName(`, awk `input X …,/^}/` |
| `references.tsv` | Two stacked TSVs, `source` column tags each row: dispatch (3,440: field, kind, method, path, permissions) and graphql-fields (6,513: field, transport, operation, op_kind, key, method, endpoint, arguments, returns, captured) | `awk -F'\t'` with `$NF=="full-api/dispatch.tsv"` or `…graphql-fields.tsv"` |
| `stripe-openapi-specs.yaml` | Stripe's *published* OpenAPI, two copies: §1 SDK (read first: +626 webhook payloads, extra fields), §2 public (+33 deprecated aliases). API version 2026-11-18.endive | section-aware grep; this is the only file with no personal data |
| `skills.md` | Both skills' SKILL.md: §1 the full-API skill (auth, transports, type tiers, findings journal from live probes), §2 the session fetcher | read §1's Auth/Transports/Types sections in full once; grep the journal |
| `fetch_session.py`, `account-tree-builder.py` | Runnable: browser-cookie → session fetcher; the read-only OMNISCAN account snapshotter (references `/tmp/stx/fix/dash.py` and stripe-refund paths — they do not exist in this repo) | source reading only here |

Merged files carry `####… SECTION N:` banner lines; `references.tsv`'s two sections have
different column counts (6 vs 11) — always filter on the `source` column before assuming columns.

### The `.lap` grammar (lapsh v0.3)

```
@group <name>                 450 groups = path prefix, or gateway operation name
@endpoint <METHOD> <path>     gateway ops carry ?name=<OperationName>; some hosts lead @desc instead
@desc <kind> · <operation> · <auth> · <status>
    kind:  Read | Write | Delete | GraphQL query → <field> | GraphQL mutation → <field>
           | Dashboard page (HTML, not JSON) | <other-host>: third-party endpoint
    auth:  uk_+csrf (/v1) | cookie+csrf (/ajax) | V2-SIG+cookie+csrf (gateway) | cookie | no auth
    status: not captured (≈88% of the surface) | seen n/13 | route assumed
@required/@optional {name: type=observed # comment, …}    GET params or form body; `[]` = list
@returns(200) {shape}     e.g. {has_more: bool, data: [map]{id: str, …}}; `any` = unknown
@errors {code: Response}   @example_request <full JSON body — gateway: the operation text itself>
```

### Lookup recipes

```sh
F=foundation-resources
# one endpoint in full
awk '$0=="@endpoint GET /v1/charges"{p=1} p&&/^$/{exit} p' $F/api-spec.lap
# endpoints whose path matches a word
grep '^@endpoint .*capabilit' $F/api-spec.lap
# which fields/routes an operation uses; which operations use a field
awk -F'\t' '$3=="PayoutSettingsPageQuery"' $F/references.tsv
awk -F'\t' '$1=="v2SearchList"&&$2=="gateway"' $F/references.tsv
# a root field's exact signature (args, return, dispatch, permissions)
grep -n '^  v1AccountsAccountCapabilitiesCapability(' $F/schemas.graphql
# an input type in full
awk '/^input V2AccountsUpdateConfigurationParamInput /,/^}/' $F/schemas.graphql
# every REST route matching a word, with method and permissions
awk -F'\t' '$NF=="full-api/dispatch.tsv"&&$4~/capabilit/' $F/references.tsv
# a gateway operation's query text
awk '/^@endpoint POST \/graphql\?name=GetAccountListQuery$/{p=1} p&&/^@example_request/{print;exit}' $F/api-spec.lap
```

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
  surprises (see the preview-then-confirm rule above). Igor's rewrite brief, 2026-12-12.

### Goal 2 (Agent suite) — built 2026-12-12, decisions of record

- **Run**: no config is needed since 2026-12-15 (see "New users"): the browser, the
  expected user and the account are found or learned at the first call, and the Claude
  Code plugin's settings or a config file (`agent-suite/config.example.json` says where;
  the one config every front end reads, see "The one engine") pin them. Then either the MCP server
  (`python3 -I agent-suite/mcp/server.py`, stdio JSON-RPC 2.0, stdlib only, zero deps) or the
  CLI (`python3 -I agent-suite/cli.py call "GET /v1/account"`). Claude Code, persistent
  install (2026-12-12, verified live): the repo root is a local plugin marketplace
  (`.claude-plugin/marketplace.json` → `./agent-suite`) — `claude plugin marketplace add
  <repo>` + `claude plugin install strike@strike` (user scope, MCP server
  approved at install). CC then runs the plugin **in place** from this tree (verified via
  `ps`: the server process is `agent-suite/mcp/server.py`, and `claude plugin update` says
  "read from its folder; edits take effect at next session start") — `pnpm build` rebuilds
  propagate with **no reinstall**, but a server that is already running keeps the catalog
  it booted with: reconnect it (`/mcp`) or start a new session to see a rebuild (Goal 2,
  "A running server keeps the catalog it booted with"). A snapshot copy does land in
  `~/.claude/plugins/cache/strike/` (21 MB on 2026-12-14, including a copy of
  `local/config.json` — the real id rides along there; cache is user-only under `~/.claude`,
  but know it exists, and `rm -rf` the cache dir on uninstall). **GitHub flow** (2026-12-16,
  the repo is public at `Kinark/strike`): `claude plugin marketplace add Kinark/strike` +
  `claude plugin install strike@strike` installs a **copy** of `agent-suite` alone (tracked
  files only — `local/` is gitignored, so unlike the local-marketplace snapshot the copy has
  **no** config) into the versioned cache dir; `claude plugin update strike@strike` refreshes
  it after the marketplace refreshes. The installed copy resolves config/state to
  `$CLAUDE_PLUGIN_DATA` (`~/.claude/plugins/data/strike-strike/`), so `local/config.json` +
  `local/memory.json` must be copied there (0600) for `allow_writes`, the pinned browser and
  the journal to survive an install; the repo-run CLI keeps reading `agent-suite/local`, so
  the two journals diverge — re-sync when switching between repo and installed copies.
  `test_build` pins the root marketplace (name `strike`, one plugin, source `./agent-suite`).
  Per-session dev load:
  `claude --plugin-dir ./agent-suite`. `local/` stays the one place a real id lives *in the
  repo*. Package `@strike/agent-suite` in the pnpm workspace (`test`/`build` hooks run the
  Python suites).
- **Catalog** (`agent-suite/data/`, 14.9 MB JSONL + 3.1 MB index on 2026-12-15): derived from the portal's
  *already-scrubbed, gated* `public/data` by `tools/build_agent_suite.py` (never from the
  foundation directly — portal and suite can't disagree), re-scrubbed and re-gated on the way
  out, planted-leak self-test included. One JSONL line per endpoint (the full record, seekable
  by byte offset) + a light in-RAM index of every row. 5,219 endpoints, 446 groups, 1,687
  named gateway ops; per-row `w` (write flag), `tp` (third-party: a host that is not the
  operation's own published server), `sess` (session-surface quarantine), `host`, `enc`
  (`multipart` on `POST /v1/files`, 2026-12-14), and — added 2026-12-12 for the panel —
  `ar`/`rs` (the portal's
  product area and resource) and `prov` (`c` organic capture 614 / `p` probed 2xx 2,277 /
  `x` probed non-2xx 2,309 / `n` never 19); `meta.areas` carries the 19 areas with their
  resources. Compact JSON tripped the gate (`csrf` + `=` across token boundaries) —
  suite data is serialized with spaced separators for the gate's sake.
- **Semantic index** (`agent-suite/data/sem.json`, ~3 MB, built by `tools/build_semantic.py`):
  natural-language route search for the `ask` tool (MCP + CLI). A precomputed **BM25F
  sparse-vector database** over all 5,219 routes — nine weighted fields (path 3.0 / ops 2.0 /
  root fields 1.5 / group / params / response-shape names / host / kind / method), per-field
  length normalization, postings built at load, idf from corpus df. No model, no network,
  deterministic (checksum-proven), queries ~0.2 ms. A **corpus-validated synonym map** maps
  user words to real route vocabulary ('chargeback'→dispute, 'kyc'→verification/identity,
  delete→expire — Stripe *expires* keys, so delete-intent queries must rank the expire
  routes), with decayed expansion weight (0.7) so expansions never outvote exact tokens;
  hard redirects (`paid`→payout: the literal token is the paid_support plan surface, not
  getting paid) drop the user word entirely. A **corpus-built plural fold map** (405 entries:
  'payouts'→'payout' only where the singular dominates) is applied at BOTH index time and
  query time — the first cut folded only queries, so canonical plural-named REST routes
  (`GET /v1/payouts`, `/settings/webhooks`) fell out of their own results; one shared fold
  map fixed it (fold at index, fold at query, one token space). Query-time stop words kill
  function-word noise ('list all payouts' scoring every `/all/` path). Two-word phrases
  fold before scoring ('support ticket'→support case: Stripe says "case", and the literal
  token 'ticket' is the add-funds surface, which outranked `/ajax/support/create_case`).
  Quality locked by 11 regression tests (the measured queries of 2026-12-12:
  get-paid→payouts, webhooks-configured→settings/webhooks, chargeback→dispute,
  delete-key→V2Expire, kyc→verification, support-ticket→create_case, plural folding,
  stopwords, gibberish→0, explain, terminal).
  Gate-clean; synonym targets must have df ≥ 3 (the build refuses off-corpus targets).
- **Sessions are the whole point** ("hassle-free, auto-refreshing"): config-driven; the
  cookie readers (Firefox, Safari and, since 2026-12-15, the Chromium family through
  `cookie_sets(browser)`), `preloaded` and the 0600
  save live in the engine's one fetcher, `agent-suite/strike/fetcher.py`. (Until
  2026-12-14 it was `panel/fetch_session.py`, shipped to the suite as a generated twin
  because an installed plugin copy has no sibling `panel/`; the engine move made the
  plugin own it, and the twin is gone.) No session on disk → silent fetch. 401/redirect → one silent refetch, retry once. No login
  in the browser (first call, or login dead) → `open` the browser at the login page, tell
  the user and ask them through the MCP client (see "New users"), poll every 10 s, resume
  the call when a fresh session lands (the probe's 401-wall flow, proven live: blanked
  session files → read → silent refetch from Firefox → 200 live). Tokens only ever exist in
  the session dir (0600) and in request headers — never printed, logged, or returned by any
  tool (verified by sweep over every live tool result).
- **Transport** (auth matrix exactly as measured): v1/ajax/appm → `Bearer uk_live` + csrf +
  `Stripe-Livemode: true` + account headers + `Stripe-Version`; gateway → cookie + literal
  `Authorization: STRIPE-V2-SIG` (never Bearer — the sandbox trap) + `Session-Key` + csrf +
  internal `Stripe-Version` + `Stripe-Context` v2Context with `liveMode: FORCE_LIVE`. Every
  result is liveness-checked (`livemode`, `wksp_…` vs `wksp_test_…`) and the marker rides on
  the tool result. Since 2026-12-14: one request clock per process (`transport.Pacer`,
  3 rps shared by every transport, interactive calls ahead of scans); a 429 pauses the
  clock for its `Retry-After` (capped at 60 s) and a read retries, a write never does;
  per-route headers (`tree.HEADER_OVERRIDES`, the risk banner's beta version) reach
  agents too — `GET /v1/risk/ui/account_status_banner` answered 400 to the suite and 200
  since.
- **Tools — five verbs since 2026-12-12** (`find`, `look`, `call`, `keep`, `session`; the
  nine tools of the first cut — `get_route`, `ask`, `search`, `groups`, `schema`,
  `session_status`, `fetch_session`, `monitor` — are gone from the MCP surface and live on
  only as the CLI's raw-JSON commands). See "The navigation layer" below. `call` accepts a
  route id (`GET /v1/account`), a gateway op name (`PayoutStatusCountsQuery`) or a pin name;
  path params `{"id": "…"}`; query/form args; `files` (part name → absolute path, for
  `POST /v1/files` only); `dry_run` returns the exact wire preview (secrets redacted, files
  as name/type/size/sha256) without sending. Since 2026-12-14 (see "The one engine",
  step 3): reads take `pages=` and `each=`, `call "start"` runs the curated reads,
  `look` adds `attention` and `requirements`, and `keep save=` writes an answer to a file.
- **The navigation layer** (Igor's brief, 2026-12-12: "your dream solution for finding
  exactly what you wanted, where you wanted, when you wanted" — designed from the agent's
  side of the table). The diagnosis, measured: `ask` put a right route first for 27% of 45
  everyday intents (it ranks text only — a create route that answered non-2xx outranked
  the list route, unrouted routes outranked `GET /v1/balance`); the 19-area tree existed
  in the data but no tool exposed it; `get_route` returned 2.4 KB median / 49 KB worst of
  JSON; `call` returned whole bodies. Decisions:
  - **Everything has an address, one verb shows any of them** (`look`): `""` the map ·
    `start/<branch>` · `<area>` · `<area>/<resource>` · a path prefix · a route id or op
    name (its card; `more=` params/returns/links/schema/usedby/example/family/raw) ·
    `rN[.path]` a stored response · `kept` · `recent`. Every rendering has a character
    budget and says what it cut and how to get it (test-pinned: all 19 areas, 636
    resources and 5,219 cards render inside budget; worst card 1.8 KB).
  - **`data/nav.json`** (`tools/build_nav.py`, 0.57 MB, deterministic, gated; runs after
    `build_semantic.py`): per route `[verb, family, needs, usedBy, probe statuses]` —
    verb and CRUD family from path *shape* and the routes beside it (never a table);
    needs = required inputs with transport headers out, and for gateway ops the required
    `$variables` the captured document does not already carry (v2Context is injected).
    Plus **landmarks**: the `ESSENTIALS` (12 branches, 117 titled routes) loaded from
    `agent-suite/strike/tree.py` at build — one canonical curation, a derived copy in
    `nav.json`; a route id missing from the catalog fails the build. Plus **aliases**:
    16 routes' other names ("who am i", "statement descriptor", "kyc", "sso") — curated like the synonym map, validated the same way.
  - **Ranking** (`strike/nav.py`): BM25F base + how exactly the route's own name is the
    query + landmark/alias title match (both idf-weighted: an unseen word like "sso"
    counts most, "settings" hardly), times trust (captured 1.0 · probed 200 0.95 · 400
    0.8 · 404 0.5), Dashboard centrality (log of usedBy and capture count), intent (reads
    first; a leading create/update/delete verb flips it and must agree with the route's
    write class; "open invoices" is not a write, "open a case" is), id-need, and the
    journal. **A 404 on an item route is not "unrouted"**: the census probed with
    placeholder ids — sinking those hid every `GET …/{id}`; they are labelled
    "probed 404 on a placeholder id" and weighted 0.75. Query words that are one word in
    the routes ("api keys" → `apikeys`) are joined when the compound is in the corpus.
  - **Responses are places** (`strike/shape.py`, pure functions): `call` stores the body
    and returns an outline (real scalar values, lists as `N × first item`, cut to
    budget, the uncut key names listed); `look "r7.data[*].id"` picks, `grep=` finds
    leaves by key or value, and a repeat of the same request reports the leaf-level
    diff — the suite's "monitor" in the brief's sense (the session heartbeat stays,
    as `session watch`).
  - **Memory** (`strike/memory.py`), two lifetimes on purpose: `local/memory.json` (0600,
    gitignored, per account, flock + temp-file + fsync + rename; survives a corrupt
    file) holds the per-route journal, notes and pins — never a body; the **response
    store** lives beside the session (`<session dir>/responses`, 0700/0600, last 120)
    because bodies are account data and die in /tmp like the session does. The MCP
    handshake's `instructions` carry the guide plus the names of the account's pins.
  - **A confirm must match its preview** — the doctrine this file always stated, now
    enforced in `tools.py`: `confirm=true` is refused unless the same route + arguments
    was dry-run within 10 minutes, once (it was only documented before; `call_builder`
    never checked). `{account}`/`{account_id}` path params fill from the config.
  - **One class, two doors**: `strike/tools.py` implements the verbs as plain text;
    `mcp/server.py` (protocol only) and `cli.py` both call it.
  - **Numbers of record**: tool list 4.5 KB/9 tools → 4.4 KB/5; search answer 2.8 KB
    median (ids) → 1.1 KB (callable cards); route detail 2.4 KB median → 0.8 KB card;
    live `GET /v1/account` 24.1 KB → 825-char outline; `find` 0.8 ms median, 6 ms worst;
    cold load 81 ms, server answers initialize in 0.15 s. Ranking (`tests/nav_queries.py`,
    rank-1 / top-3, `ask` → `find`): tuned set (45) 27/40% → 100/100%; held-out (25),
    blind: 16/20% → 64/72%, and 80/80% after fixing the error classes it showed; a set
    written after the last change and scored once (20): 30/45% → 90/100%. Known misses,
    left honest: "how much money do i have", "who can log in to this account" (both answered well since 2026-12-15, see "Agent's-chair audit").
  - **Verified live, read-only**: `call "GET /v1/account"` 200 live, outline, drill,
    grep, repeat → "identical", journal → `you: 200 live` in `find`. No write was sent.
- **Safety gates** (in `call_builder.gate`, test-covered): writes refused unless
  `allow_writes` (config) AND `dry_run` preview seen AND `confirm: true` with the same args —
  the panel's preview-then-confirm doctrine. Since 2026-12-14 a REST write or upload goes
  through the account engine's write path (`strike/engine.py`, the panel's): the
  preview re-reads the object it edits and keeps only what differs; the confirm
  previews again, refuses if the request's digest is not the one the user was shown,
  and sends through the transport's **interlock** (armed for exactly that method, path,
  body and file digests — no code path sends an unarmed write). A query route refuses a
  user `document` that defines a mutation or subscription (a hole until then: it was
  forwarded); the transport parses every gateway document (strings, comments and input
  defaults skipped) and refuses one that could write. Gateway mutations are NEVER sent a replayable
  document — defused to `{ __typename }` with the signature kept (the 2026-12-11 executed-
  writes incident rule); a user-supplied document for a mutation is refused outright.
  The one exception since 2026-12-16 is the hand-verified list (`strike/verified.py`,
  see "Everything not done"). Session-surface routes (12, incl. `/ajax/sessions`, `/ajax/invalidate_session` — each killed
  a live session during the probe census) are quarantined: catalogued, never called.
  Third-party endpoints catalogued, never called; the transport sends credentials only to
  the Dashboard and `transport.API_HOSTS` (`files.stripe.com`) and refuses any other host.
  Every write is sent once, never resent (since 2026-12-14, Igor's go-ahead; uploads
  always were): see "Fix instructions". `DELETE` is never pre-filled.
- **Files (multipart)** — 2026-12-14, after an agent hand-rolled an upload because the
  suite "can't send multipart". `POST /v1/files` (files.stripe.com) is the one multipart
  route; every other route that wants a document takes the `file_…` id it returns. The
  lap carries no body params for it, so `build_portal.py` reads the published spec's
  request bodies and `servers:` override: the record gains `srv` (its host), `enc:
  "multipart"` and the published params (`file`, `purpose` with its 15-value enum,
  `expand`, `file_link_data`). A host is third-party only when it is not the
  operation's own published server (`tp = host and srv != host`), so telemetry hosts
  stay uncallable. `transport.API_HOSTS = {files.stripe.com}`: any other host is
  refused. Same auth recipe as `/v1` (live read on files.stripe.com 200, 2026-12-14).
  `strike/upload.py` reads the file: absolute or `~` path only, regular files only
  (`O_NONBLOCK`, so a FIFO cannot hang the server), empty refused, 32 MiB cap (the
  suite's memory bound, not Stripe's limit), sha256. RFC 7578 part headers (`"`, CR
  and LF percent-escaped), random boundary checked against the payload. The preview
  names each file (path, sent-as name, type, size, sha256) and never shows bytes. The
  file digests are part of the preview signature, so a file changed between preview
  and confirm is a different request and is refused. **An upload is never resent** on a
  5xx or timeout: it may have landed, so the error says to check `GET /v1/files`. MCP
  `call` takes `files={"file": "/abs/path"}`; the CLI takes `--file file=/abs/path`.
  The panel shows the route as kind `upload`, a file upload not offered as a form
  (the engine takes file parts; the panel server passes none). No upload has been sent by this repo's
  tests or by us: the first one is Igor's order, like any live write.
- **Links** (`tools/build_links.py` → `data/links.json`, 0.10 MB, 0.7 s, deterministic,
  gated; runs after `build_nav.py`) — 2026-12-14, after the same agent read local PDFs
  for a business address that `GET /ajax/atlas/company` already held. Two kinds of edge:
  *values*, where a write's field is matched to a leaf of a runnable read's documented
  answer (folded name tokens, with parent and route context, scored by idf; list paths,
  type mismatches and generic single words without context are rejected), and *ids*,
  where an id-shaped param is matched to the list and create routes of its object (by
  exact object name; file slots come from the published "file upload" wording). Numbers: 170
  writes with value sources, 701 pairs from 1,033 readable answers; 204 writes with id
  params over 63 objects. `nav.py` loads it and builds the reverse direction. Cards show
  `values`, `ids`, `fills` and `ids for`, and `more="links"` lists every pair.
  `POST /v1/account`'s top source is `GET /ajax/atlas/company` (name, phone, tax id,
  address.*). Name matching is a lead, not a proof, and the skill says so. Known gaps:
  person-update routes carry only the captured fields, with no `verification[…]` params
  (the published params are not merged there), and the file slot `additional_documentation`
  matches nothing.
- **History sources** — 2026-12-14, after an agent asked the user what had changed on the
  account: aliases bring `GET /ajax/account/activities` (who changed what),
  `GET /v1/events` and `SearchSecurityEventsQuery` (sign-ins) to the top of history
  queries, and the handshake guide and the skill name all three. With an empty journal,
  "audit log" ranks #2 and "account activity log" #3, behind IAM ops whose names contain
  those exact words. This is test-pinned and left that way, because changing weights for
  two queries would need a blind re-score.
- **A running server keeps the catalog it booted with** — 2026-12-14 bug: `Catalog` read
  records by byte offset from an index loaded at boot, but opened `catalog.jsonl` lazily,
  and the build truncated and rewrote that file in place. A rebuild under a running server
  therefore paired the old offsets with new bytes, and every later record read failed as
  `internal error: Expecting value…` (an agent's `ListEvents` and `ListEventTypesQuery`).
  Now the build writes both files with temp, fsync and rename (records first, then the
  index), and the index meta carries `linesBytes` and `linesSha256`. `Catalog` opens the
  records file at boot and keeps that inode for its whole life. It retries briefly if
  the size disagrees (a build caught between its two renames), reads with `pread` (the
  panel's request threads), and raises `catalog.Stale` ("reconnect") if a record does not
  carry its own id. `test_build.py` checks size, sha and that every offset lands on its
  own record. Verified live: an MCP server answered gateway and v1 reads before and after
  a rebuild under it. A server serves its boot-time build until it is restarted.
- **Tests (navigation layer)**: `agent-suite/tests/test_nav.py` (79, no wire: shape,
  memory incl. four concurrent writers, store eviction and single-use previews, every
  place rendering in budget, ranking floors, preview-matched confirm, no secret in any
  output or stored file, links both ways, the upload card, confirm bound to the previewed
  bytes, history sources, every route the guide names exists) + `tests/nav_queries.py` (the four query sets and the
  scoreboard). `test_build.py` also checks nav.json ↔ catalog, links.json ↔ catalog,
  catalog.jsonl ↔ index (size, sha256, every offset) and the five-tool surface.
  `tests/test_many.py` (55, no wire) covers many reads at once: paging, fan-out,
  batches, attention, requirements, export, the store's byte cap, annotations,
  progress, the login-wall memo, and the MCP protocol (version negotiation, bad lines,
  batches, ping and cancel while a call runs). `tests/test_fix.py` (31, no wire) covers fix
  instructions: remedies ↔ catalog, error advice, `prepare` and its guards, unsure writes,
  and since 2026-12-15 what happens after a send (a store or journal failure cannot lose
  a sent write's answer), corrupt state files, and request shape (dot-segment path
  params, bracket-form read arguments).
- **Tests**: `agent-suite/tests/test_suite.py` (68 deterministic, no wire — catalog shape,
  the catalog snapshot (a rebuild under a reader, an in-place rewrite, a half-renamed
  build, eight threads reading at once), multipart (email-parser round trip, FIFO
  refused without hanging, never resent on 502 or timeout while a GET still retries),
  search filters, quarantine, write gates, defusal, path params, liveness, plus 11 semantic
  quality regressions: get-paid→payouts, webhooks-configured→settings, chargeback→dispute,
  delete-key→V2Expire, kyc→verification, support-ticket→create_case, plural folding,
  stopwords, gibberish→0, explain, terminal) +
  `test_build.py` (build verification: catalog↔manifest agreement, server boot, plugin
  layout, gate). Live verification 2026-12-12: v1 read 200 live; gateway query with captured
  doc 200; validation-error capture for ops missing vars (the probe behavior); auto-refresh
  from broken session files; write gates (preview→confirm flow, mutation defusal preview,
  document refusal); full Claude Code plugin session end-to-end (status, search, call — the
  agent never touched a header or a token).
- **The 4 duplicate gateway ops** (e.g. `OrgOverviewQuery` on both `/graphql` and
  `/graphql/multiregion`): the op index prefers the live-proven (non-route-assumed) row; the
  build notes them. A data fact, kept.
- **Skill** (`skills/strike/SKILL.md`): teaches the five verbs — as MCP tools
  first, as the identical CLI for non-MCP clients (the verbs are the recipes; the 14 MB
  catalog is never grepped into a context); states the auth matrix, the sandbox trap, defusal, quarantine,
  snapshot dates, and the read/write rule. Since 2026-12-14 it also teaches links (where a
  write's values and ids already live), file uploads, and the history routes to read before
  asking the user what changed. Frontmatter kept to the portable field set.


### Goal 1 (Portal) — built, decisions of record

- **Build**: `pnpm build` at the root (`python3 -I tools/build_portal.py` + per-package
  builds) → regenerates all of `public/` from the foundation (parse `api-spec.lap` +
  `references.tsv` + `schemas.graphql` root fields + the two OpenAPI sections), scrubs by
  pattern, runs the gate (with a planted-leak self-test first — `leaks()`, every hit on a
  line, not only the first; see "Hard rules"), then copies the `portal/` source
  tree in (recursive, minus dev tooling — node_modules, scripts, static, package.json,
  eslint config). Deterministic; `public/` is always rebuildable.
- **Tech**: one static `index.html`, vanilla JS, zero dependencies, works over `file://`.
  Data as JS chunks (`window.PD[slug] = [...]`, 450 per-group files loaded on demand as script
  tags — XHR/fetch is blocked on `file://`, script tags are not). Search over a prebuilt
  `[slug, method, path, operation]` index: avg 0.9 ms / max 2.7 ms for 5,219 rows in the
  browser (20-query sweep).
- **Rebuilt 2026-12-12 as a layered app** (Igor's order — "organized as fuck", a UI framework
  allowed but not required): the framework stay was deliberate — ES modules are blocked by CORS
  over `file://` (a decision-of-record constraint), and CDN/bundler paths would break the
  no-server/no-network promise. Instead: classic scripts into one `window.SF` namespace, the
  panel's `h()` DOM-builder discipline promoted to a shared kernel. Load order in
  `index.html` IS the dependency graph: `core → store → components → chrome → views/* → app`.
  CSS is layered too: `tokens.css` (the only place values live) → `base.css` →
  `components.css` (10 commented sections) → `responsive.css` (viewport ladder 1100/880/640 +
  touch targets + print). No `innerHTML` on data anywhere — `textContent` only, escaped at
  the few pre-built markup spots. Every view renders FROM the store (one source of truth).
- **Rendering at scale** (the two big groups are 1,584 and 1,366 rows): rows append in batches
  of 200 inside `requestAnimationFrame` — the first rows paint before the last are built.
  Measured in Chrome: 1,584-row group fully rendered in 102 ms wall, **zero** long tasks
  (PerformanceObserver longtask census during the 1,366-row render: empty).
- **Smart defaults & drafts** (the vectorlab `defaults` skill, all schema-versioned + TTL 30d
  in localStorage, nothing sensitive ever stored): theme defaults from
  `prefers-color-scheme` with a persisted pin (toggle cycles system→pinned→system); search
  query is a draft restored across reloads with a visible "draft restored" notice + Discard;
  per-group filters (text + method) are drafts with a restore banner + Discard on return,
  LRU-capped at 60 groups; last-visited group powers a "continue where you left off" banner
  on home; last-used schema surface is remembered (`g s` returns to it).
- **Theme done right** (a real bug found and fixed in verification): the dark palette must be
  emitted TWICE — once under `[data-theme="dark"]` and once under
  `@media (prefers-color-scheme: dark) { :root:not([data-theme]) }` — because there is no CSS
  selector for "attribute absent AND media matches", and a JS-set class races first paint.
- **Keyboard & a11y**: `/` focus search, `Esc` clear, `g h`/`g c`/`g s` jumps, `?` shortcut
  sheet (native `<dialog>` = free focus trap/restore); skip link; `aria-current` nav; rows
  are focusable links (Enter/Space activate); live counts are `role=status`;
  `prefers-reduced-motion` honored; `color-scheme` set so UA chrome follows.
- **Verified in a real browser** (Chrome 153, `file://`): home/coverage/schema/group/endpoint/
  search/404/drawer/theme/drafts/shortcuts all exercised; zero runtime errors across a
  full route sweep; search 20-query sweep avg 0.9 ms / max 2.7 ms. Two hard bugs the
  verification caught: the theme media-query miss above, and a boot-time no-op — assigning
  `location.hash` its current value fires no `hashchange`, so the restored-draft boot now
  routes explicitly.
- **Dev server** (`pnpm dev` at the root → `portal/scripts/dev_server.py`, stdlib-only like
  the panel's): serves the live `portal/` tree at http://127.0.0.1:8766 with `/data` mapped
  to `public/data/` — no copy step, CSS/JS edits are instant, data refreshes via `pnpm build`.
  Livereload over SSE watches both trees; the client snippet is injected by the server into
  served HTML only and never exists in the source tree or build output. `/data` traversal is
  refused (the foundation is unreachable from the dev origin). Verified live 2026-12-12:
  edit→reload round-trip, 1,584-row chunk through the dev origin, zero console errors.
- **Beware inline-script traps** (both hit, both fixed): the literal text `<script>` inside an
  inline script's comment flips the HTML tokenizer into script-data-escaped state and silently
  mangles the script; and mixed quote characters inside one string literal (`"...'..."`-style)
  break parsing. `loadScript(file, global)` takes the filename and the global separately —
  passing the global name where a filename was expected made boot load `data/PD_MANIFEST.js`
  (nonexistent) and every page silently rendered empty until a manual load "fixed" it.
- **Reorganised by product area, 2026-12-12** (Igor: "make the portal actually usable and
  ACTUALLY organized"). The diagnosis: navigation was the lap's 450 path groups (first path
  segment), so `/ajax` (1,366) and `/graphql` (1,584) were two unusable mega-lists and 135
  groups were singletons; the param parser collapsed multi-param lists into one row; the
  endpoint page had no "how do I call this" and no neighbours. Decisions:
  - `tools/taxonomy.py` (imported by `build_portal.py`) assigns every endpoint one of **19
    product areas** and one **resource** inside it — keyword scoring over path (head-weighted),
    gateway `com.stripe.<pkg>`, root fields and op name; big REST namespaces split
    data-driven; resources under 3 endpoints fold into their parent or "Other"; labels from
    the most common raw spelling + a word-form map (GraphQL, OAuth, v2). Records gain
    `ar`/`rs`; the manifest gains `areas`; `PD_SEARCH` rows grow to
    `[group, method, path, op, areaIx, resource, prov, kind]`. Area sizes sum to 5,219.
  - `split_params` fixed (outer braces stripped, comment-aware): 22,006 param rows, 3,432
    endpoints with >1 param (they were collapsed). This also improved the agent-suite
    catalog/semantic index (rebuilt; 38 suite tests green).
  - IA: sidebar = Overview / How to call it / Coverage → Product areas (active one expands to
    its resources) → Reference (both schemas, By path prefix). Header nav removed (it
    duplicated the sidebar); the drawer renders the same tree below 1100px. Routes added:
    `#/guide`, `#/a/:id`, `#/a/:id/:res`, `#/paths`; `#/g/` and `#/e/` URLs unchanged.
  - One list surface (`views/listing.js`) for area/resource/prefix with facets (text,
    method, transport, answered-live) as per-list drafts. Endpoint page in reading order
    with a curl skeleton built from the suite's auth matrix (env-var placeholders only,
    gateway never Bearer — test-pinned). Ranked search (`SF.lib.search`) with area chips.
    Stat-card walls replaced (craft floor): coverage is meters + tables.
  - Numbers of record (Chrome, `file://`): all 19 areas render complete (largest, 555 rows,
    40 ms), 57 resource pages + 38 endpoints sweep with zero errors and **zero** long tasks;
    ranked search 1.7–3.4 ms/query. Portal tests 16, 20 since the 2026-12-15 audit (lib.js pinned: params, shape layout,
    search ranking, highlight, request builder, area links, last place, and since
    2026-12-14 the multipart request for `POST /v1/files`: files.stripe.com, `-F` for the
    file, `--form-string` for text).
- **Data facts encoded** (all measured at build, none hand-copied): 5,219 endpoints in 450
  groups (4 group names appear twice in the `.lap` — slugified distinctly); transports
  v1 2086 / ajax 1366 / gateway 1696 / appm 9 / other 62; 614 captured ≥1/13, 4,605 not
  captured; published-API coverage is two-directional — 364 dashboard endpoints match the
  published spec verbatim (4,855 don't), and only 364 of the published API's 706 operations
  are called by the Dashboard at all; SDK-only copy carries 606 webhook event payloads
  (331 thin + 275 classic) and the public copy 33 deprecated path aliases (12 markers
  `deprecated: true`, 8 at op level — the rest are schema-level). The +626/+33 numbers in the
  brief were the merged-spec's own counts; the portal states what it measures.
- **Duplicate dispatch rows** (`POST /ajax/get_layout_v2`, `POST /ajax/rank_dynamic_slots`):
  two manage root fields dispatch to the same route in the foundation — a data fact, kept, the
  build warns and the first row wins for the `df`/`perm` lookup.
- **Probe census (2026-12-12, read-only, complete)**: all 4,605 uncaptured routes probed, plus
  the form-refire and cleanup passes below (statuses: 2,239+86+cleanup answered 200; 1,292
  answered 400 naming required params; 875 unrouted 404; 139 permission-gated 403; 35 Stripe
  500s). Portal provenance badges: "captured n/13" (organic), "probed ✓" (probe 2xx),
  "probed NNN" (probe non-2xx — a live status is provenance too). Tools: `probe_routes.py`
  (sweep), `probe_learn.py` (parse 4xx rules → refire), `merge_probe.py` (log →
  `tools/probe_overlay.json`, consumed by the build, scrubbed — the gate once caught real
  account ids mined into refired query strings).
  Sessions live in `/tmp/stx/` only.
- **Form-refire pass** (Igor's order, 2026-12-12): the learn pass also refires POST/PUT routes —
  only the server-NAMED required params, values already at hand (mined ids + gentle scalars),
  form-encoded where `/v1` and `/ajax` read them. 1,084 routes refired, 86 flipped to 2xx.
  DELETE is never refired (a delete with a valid id destroys the object it names). The 2xx set
  is audited before merge: reads-in-disguise vs. executed writes, the writes on the record.
- **The cleanup, and the API findings it produced** (Igor's order, 2026-12-12): the 9
  probe-created objects were removed/deactivated and every cleanup call doubled as a capture
  (all those routes were "not captured"; tier-3 probe records, `cleanup` tag). Findings:
  (1) `DELETE /v1/sigma/queries/{id}` is a no-op — answers 200 with a byte-identical echo of
  the GET response, deletes nothing, under every header combination; schema-only route, the
  only sigma-query delete in the surface. (2) `POST /v1/payments_config`'s required `token`
  param is the config id itself — the schema presents it as opaque. (3) `PUT /ajax/connect/
  platform/payments_configs/{id}` wants a `payments_config` hash we can't construct without
  inventing state — the POST route above is the real deactivation path. Census after all
  passes: 2,376 of 5,219 endpoints with 2xx provenance.
- **The mutation incident, and the rule it left** (2026-12-12): replaying the lap's
  `@example_request` for an all-optional-argument gateway mutation EXECUTED it — 11 writes,
  one of which (`v2DeleteIamAuthToken`) deleted our own session token. Since then: gateway
  mutations are NEVER sent a replayable document; they are *defused* (operation signature kept,
  selection set replaced by `{ __typename }` — 200 capture, nothing resolves). Verified across
  the whole mutation region: zero executions. Also: probing `V2CreateAccountSession` creates a
  session and kills ours — it is why the 401-wall exists; the sweep now auto-refreshes, and if
  the browser login is dead it raises Firefox at the login page, polls the fetcher, and resumes
  (Igor's order of 2026-12-12), re-probing the dead-session 401 streak with the fresh session.
  The 11 executed writes from the incident itself are mostly moot after cleanup; the ones that
  remain on the account (all awaiting Igor's per-item go-ahead, all writes to clean): the
  connected account (`acct_…`) created by `CreateAccountMutation`, the tax-integration config write,
  a live checkout session (`cs_live_…`), three `osi_` outbound-setup-intents, and a `pcert_`
  pending certificate upload. The deleted IAM token is moot (session was re-logged).

### Goal 3 (Panel) — rewritten from the ground up 2026-12-12, decisions of record

(The frontend was written again on 2026-12-15, and the engine gained what it needed:
see "The panel, written 2026-12-15" below. Where the two disagree, that section wins.)

Igor's brief: the FULL account tree with nothing hidden (capabilities, warnings, API keys),
Stripe's many forms filled from the same information, and edit / request / cancel / open a
support case / manage everything. The first panel (six fields of `POST /v1/account`) is gone.

- **Run**: the one strike config (`agent-suite/config.example.json`; see "The one
  engine" for which file wins — an older `panel/local/config.json` is still read last),
  `python3 -I panel/server.py` → http://127.0.0.1:8765, read-only;
  `--allow-writes` lets reviewed requests be sent (the config's `allow_writes` is the
  agents' switch and never turns this one on). No separate session step — the session
  is fetched, refreshed and login-walled automatically. `panel/local/` is gitignored
  (`details.json` lives there once saved, unless a strike home exists).
- **One engine, not two**: the panel runs on the strike engine (`agent-suite/strike/`),
  imported in place — no second route map, auth matrix or session logic. The account
  layer moved there from `panel/backend/` on 2026-12-14: `engine.py` (per-account engine:
  reads, in-memory cache, change log, scan, preview/confirm, interlock), `tree.py`
  (essentials + areas + related routes), `signals.py` (attention scanner), `forms.py`
  (param spec → fields, prefill, minimal patch), `requirements.py`, `vault.py`,
  `fetcher.py`. The panel itself is `server.py` + `static/`.
- **The tree**: *Your account* = 12 curated branches, 96 reads, 21 tasks, every id validated
  against the catalog at boot (`Tree.missing == []`, test-pinned); *Everything* = all 5,219
  routes by the portal's 19 areas. Bulk-readable = a read, proven 2xx (prov c/p), needing
  no id beyond the account: 1,783 routes. Responses are shown whole — table (lists), full
  JSON tree, find — never cherry-picked like the foundation's snapshotter. Dashboard pages,
  third-party hosts, the 12 session routes and the file upload (kind `upload`, since
  2026-12-14) are listed with the reason they are not called.
- **Attention scanner** (`signals.py`): generic rules over ANY response — sandbox liveness,
  requirement lists, `disabled_reason`, deadlines, `*_enabled: false`, trouble flags, open
  `tasks`, object statuses, notices, HTTP status as provenance. The same finding on many
  objects is one signal (≤3 owners named, else "N places"). Verified against the live
  account: it surfaces restrictions, overdue requirements, inactive capabilities, paused
  payouts and open risk tasks unprompted (the findings themselves are account data and
  are not recorded here).
- **Requirements** in one list (account + capabilities + persons), each with its target
  form field. **A past-due key can be a risk intervention** (`interv_<id>.<ask>.<channel>`):
  not a field on any form — its target is the open task in `GET /v1/risk/account_status`
  plus the support-case route.
- **Forms**: generated from the catalog's param spec, wire names shown
  (`company[address][city]`). `POST /v1/account` flattens to 990 leaf fields; the form shows
  required + live-valued fields first (172 prefilled from the GET twin), the rest behind a
  filter. **Your details** (`vault.py`): 37 facts kept once in `panel/local/details.json`
  (0600), matched to form fields by name and offered per field or all at once; seeded from
  the live account on request; government ids, tax ids and bank numbers are never stored
  (test-pinned).
- **Writes**: preview re-reads the twin, sends only what differs (an emptied live field is
  an explicit clear), returns diff + exact request (redacted) + a single-use token (10 min)
  bound to that request; confirm rebuilds, refuses any difference, sends once, re-reads.
  **Write interlock** in the transport (the base one since 2026-12-14, so every front
  end): a non-GET REST call, or a gateway document holding a mutation or subscription
  that selects more than `__typename`, leaves only if armed by a confirm for exactly that
  method/path/body/file digests — a write that was not previewed cannot leave by any
  code path. Deletes need the object id
  typed. Read-only unless `--allow-writes`. **Gateway mutations are shown, never sent**
  (the 2026-12-12 incident rule kept; 758 routes) — the panel points at the REST routes
  around them. Igor approved making them sendable (2026-12-12) as the next session's work —
  see "Next tasks"; until that lands the rule above stands unchanged.
- **Account switching only inside the config allowlist** (`account_id` + `accounts`). The
  user's own responses list other accounts (`/ajax/current_user_retrieve`,
  `/ajax/dashboard/mobile/other_accounts`) — including the off-limits SRC one — so the
  panel never calls an account it merely saw. One session file per configured account.
- **Measured live, read-only** (2026-12-12): `/v1` and `/ajax` answer 400
  `unknown_api_version` under the gateway's internal version — two version keys in the
  config (`stripe_version_v1` 2025-06-30.basil, `stripe_version_gateway`).
  `GET /v1/risk/ui/account_status_banner` needs
  `Stripe-Version: 2025-06-30.basil;account_status_banner_beta=v1` (400 without).
  Essentials scan: 96 reads in 89 s, 95 × 200, `GET /ajax/saml/settings` 404 (unrouted for
  this account). Gateway variables typed in a form are JSON-parsed where the captured
  request does not show a string (a list variable sent as text is rejected).
- **Frontend** (the 2026-12-12 one, replaced 2026-12-15): vanilla ES modules, zero
  dependencies, no build; strict CSP (`default-src 'self'`, no inline style, CSSOM
  only). The review is a native `<dialog>`. No page crossfade: a view transition
  swallows input while it runs and lost a click right after navigation (kept).
- **Tests**: `agent-suite/tests/test_account.py` (no wire: forms, signals, vault,
  requirements, tree, and the engine on a recording fake wire — preview, read-only refusal,
  single-use/expired/tampered tokens, interlock, defused mutations, no secret in any
  result). Counts and the panel's own tests: see the 2026-12-15 section.
- **Gate note**: the person-id fragment this note recorded is scrubbed since 2026-12-15,
  with every other object id (see "Audit, 2026-12-15").

### The panel, written 2026-12-15 — decisions of record

Igor, through the interface-design skill: "Start and finish the panel rewrite." The
2026-12-12 frontend (a generic blurple, system-font dashboard; the audit's ten parked
bugs) was removed and written again. The server and engine changed only where the new
page needed them. No write was sent: the server ran read-only throughout.

- **Direction: "the account file"**, the owner's case file on their own account. The
  domain words are standing, asks, exhibits, the docket, the carbon copy, the receipt,
  the register and the atlas.
  - **Palette** (oklch, in `css/tokens.css` only): paper and blue-black ink, pencil and
    graphite for secondary text, and one carbon-blue accent. Stamp red is used only for
    critical, past due and delete, amber for needs-action, and bank-note green for live
    and on. Dark is the "night file", with the palette emitted twice like the portal's
    (`[data-theme]` and the media query).
  - **Type**: three voices. Charter serif for titles and the standing sentence, the
    system sans for the interface, mono for routes, ids and values. The scale is 1.2
    from 14 px, and hierarchy is carried by weight and color.
  - **Spacing and depth**: a 4 px base and workbench density. Depth is drawn with
    rules, plus one lift shadow for overlays.
  - **Signature elements**:
    - stamps (Restricted, Past due, Sent, Unsure, Live, Sandbox);
    - **exhibits**: every finding cites its route and JSON path, and the citation opens
      the answer's tree at that path, highlighted;
    - the review's request as a perforated **carbon copy**;
    - docket margin marks.
  - The panel no longer shares the portal's tokens; it is its own world on purpose.
- **Places** (hash routes; old ones aliased: `b`→file, `a`→atlas,
  `requirements`→asks, `changes`→register, `search`→find, `overview`→standing):
  - `#/` Standing;
  - `#/asks`;
  - `#/details`;
  - `#/register`;
  - `#/file[/<branch>]`;
  - `#/atlas[/<area>]` (filters: words, method, read already, writes only);
  - `#/r?id=&args=&at=&tab=&field=` (one route: `at` opens the tree at a path,
    `field` focuses a form field);
  - `#/find?q=`, plus a ⌘K / `/` palette over places and routes.
- **No read without a click.** Opening any page, an exhibit or an outside link sends
  nothing. The one exception: when the engine holds no answer at all, Standing reads the
  essentials once. This fixed the parked "an outside link triggers reads".
- **Standing** (`strike/standing.py`, pure; `Engine.standing()`; in `/api/state`): one
  sentence and a fact line from five held reads. The five are the account, the balance,
  the payout pause, the risk banner (its beta version) and the risk account status.
  Sandbox and non-200 answers are skipped. The Dashboard's own status word leads;
  otherwise the word is derived.
- **The docket**: `Engine.attention()` folds the same finding across answers through
  `health.folded(rows, addr=…)`. The panel records `[route id, args]` in `also`; the
  agents keep (route, look address). Findings are grouped Needs you / Needs action /
  Worth a look / Notes. A repeated cause and next step collapses to "Same cause and next
  step as above".
- **Scans run three at a time** (`engine.SCAN_WORKERS = 3`, taken in plan order; a stop
  lets in-flight reads finish; a dead session stops all). The transport's pacer still
  holds 3 rps for the process. Essentials: 96 reads in about 30 s (39 s on Python 3.9),
  down from 87–89 s serial.
- **Asks read only when asked**: `GET /api/requirements` reads nothing.
  `read=missing` reads the sources never read, and `read=fresh` re-reads all three.
- **Search ranks like the agents' `find`.** `App.search` uses `nav.Nav.rank`, which
  weighs trust, intent, landmarks and aliases; the text index is only the fallback.
  "open a support case" put `/ajax/support_case_merchants` first and now puts
  `POST /ajax/support/create_case` first. "who can log in" now leads with
  `GET /ajax/users`. Test-pinned.
- **One source of truth on the page** (`js/store.js`): state, tree and drafts. One
  poll clock runs every second while scanning and every ten when idle, and pauses while
  the tab is hidden. Each answer carries an account generation, so a mid-poll switch
  drops stale answers. Each view gets one `AbortController`, and the next navigation
  aborts it (no overlapping loads). A view re-draws only when what it shows moved.
  A form being edited is never re-drawn; it offers "Start from the new values".
- **One secret rule** (`lib/format.isSecret`, `maskSecret`) in rows, tree, find, the
  register and the review. "Show secrets" toggles them all at once, in memory only.
- **The write path, on the page**:
  - **The form**: drafts are kept per account, route and path arguments. A field that
    does not fit its type (`lib/data.fieldProblem`: int, number, bool, map lines,
    lists) is marked, and the review is refused until it is fixed. An emptied live
    value is labelled as a clear.
  - **Big forms**: all 990 fields of `POST /v1/account` render. Above 250 fields they
    are drawn 40 at a time over frames, because one group can hold hundreds.
  - **The review**: the changes (was → becomes), the unchanged fields, the twin's age,
    the carbon copy, then a checkbox. A delete wants the id typed, and the id comes
    from the preview's new `target` (the path params as previewed), not the live form;
    this fixed the parked delete bug.
  - **Closing the review** calls the new `POST /api/discard`, so its token dies.
  - **An unsure send** shows the Unsure stamp with the engine's own message and the
    read that tells; it is never shown as "Not sent". The engine records it in the
    write log as `{status: 0, unsure: true}`.
  - **Receipts**: a confirm's `unsure` is a message string (`''` when the fate is
    known), typed that way in `types.d.ts`.
- **Details**: "Propose them from the live account" (`/api/details/seed`) returns
  values and saves nothing. It fills only empty fields, and Save stores them.
- **The audit's parked panel bugs**: all ten were fixed by the rewrite.
  - the delete confirm (preview `target`);
  - the mid-poll account switch (generation);
  - "Not sent" after an uncertain confirm (Unsure);
  - secret masking (one rule);
  - a malformed `%` in the hash (`routes.safeDecode`; the page says there is no page
    there);
  - the skip link (it focuses `#content`);
  - focus lost on sidebar rebuild (the index updates counts in place);
  - overlapping loads (abort per view);
  - outside links reading (no read without a click);
  - the review's token (discard).
- **Typed and checked**: `panel/tsconfig.json` (TypeScript 7, `checkJs`, strict,
  `noEmit`) over every module, with the server's answers in `static/js/types.d.ts`.
  `pnpm typecheck` is part of the panel's `check`. Pyright is now clean on
  `panel/server.py` (the 6 errors it had at HEAD were fixed) and on the engine modules
  this touched.
- **Tests**:
  - panel JS 30 (`static/tests/`: format 9, routes 9, data 12; the old
    `lib.test.js` 15 is gone with its module);
  - **`panel/tests/test_server.py`** (15, new: the panel server had no tests). It runs
    the real server on a loopback port with the suite's fake wire. It covers: the
    Host, cross-site and `X-Panel` gates and the CSP; paths out of `static/`; bad
    bodies; that opening pages sends nothing; requirements read modes; search limit
    and ranking; a read that returns no secret; read-only confirm 403; discard; send
    once and the register; unsure on a timeout.
  - `test_account` 58 → 68 (standing, a three-at-a-time scan, stop, the fold, preview
    `target`, discard, unsure on 502 and timeout). Suite total 383 (69 + 79 + 68 + 55
    + 31 + 33 + 48).
  - Mutation checks: one worker fails the scan test; no Host gate, no discard, reading
    regardless, or no ranker each fails its server test.
  - Every new test passes on `/usr/bin/python3` 3.9.6, and the server ran live on it.
- **Numbers of record** (Chrome 153, 1440×900, live server, reads only):
  - the 554-row `account` area in 21 ms;
  - `POST /v1/account` opens with 173 fields in 17–19 ms; "show the other 817" paints
    in 5–10 ms and completes 990 in about 250 ms with **zero** long tasks (one 59 ms
    task before the field-split drawing);
  - Standing (26 docket items) in 20 ms;
  - the `GET /v1/account` tree in 15 ms;
  - find in 10–17 ms.
  - Zero console errors over every view in Chrome (light and dark) and Firefox.
  - No horizontal overflow at 390 px on any view, the 990-field form and the review
    included. The drawer makes the desk `inert` and Esc restores focus.
  - The accessibility tree was read: landmarks are present and every control is named.
    Method badges speak "GET", not "GETGET".
- **Not verified** (that day): Safari, a live screen-reader pass, several accounts
  live, the panel under `--allow-writes` against a live account (no write was sent),
  and the file upload form. All but the live send and the screen reader were done
  the next day: see "Everything not done".

### Everything not done, 2026-12-16 — decisions of record

Igor, after the panel rewrite's report: "doneverything not done". That list was a
live write, file uploads in the panel, gateway mutations, Safari, a screen-reader
pass and a second account. Two of them stay his call or his hands: a live write
(and the first live upload) on an account under review is his explicit order, and
a live VoiceOver pass would take over his speakers and keyboard. A second live
account is impossible: the only other account his login sees is the off-limits SRC
one. Everything up to those points was built and driven. **No write was sent to a
live account.**

- **Verified gateway mutations** (Next task 1, the shape decided 2026-12-12):
  - `agent-suite/strike/verified.py`, a checked-in list. Each `Mutation` carries its
    route, root field, a document written by hand, its `Var`s (name, GraphQL type,
    label, required, enum values, the read that lists ids), what it does, the
    mutation that undoes it, and the read that shows the object afterwards
    (`after`). Two today: `AcknowledgeHealthInsightMutation` and its undo,
    `ClearHealthInsightSuppressionMutation`. They were chosen because they have no
    REST twin and change only what the Dashboard shows. Their enums were checked
    against `schemas.graphql` §1 (`mhns_write`). The live account has no health
    insights (`ListHealthInsightsQuery` answered an empty list), so neither has been
    sent live.
  - `call_builder.build(verified=True)` sends the listed document with only its
    checked variables (unknown, missing, non-text and out-of-enum values are refused;
    `v2Context` is injected). A listed route with a user document, an unlisted
    route asked as verified, or a variable the document does not declare is refused.
    Everything else stays defused, exactly as before.
  - **One write path**: the engine previews a listed mutation like a REST write
    (`_preview_verified`: the variables as changes, the `after` read re-read as the
    twin, a single-use token bound to the exact body, and `target` = the id
    variables), and `_confirm_verified` arms the interlock for that body, sends once
    and re-reads. Agents use `dry_run` then `confirm`, and the card, guide and skill
    say "verified". The suite and the panel share the list: the suite was not left
    defused-only, because one rule in one place beats two.
  - The panel types the target id at the confirm (the decided shape: `--allow-writes`
    **and** an id typed). Its form shows enum choices, links the read that lists
    ids, and shows the undo; the carbon copy shows the document and variables.
- **Gateway previews carry their headers.** Before, a gateway preview had none, and
  the panel's carbon copy of a mutation was a bare URL. `redact` keeps
  `Authorization: STRIPE-V2-SIG` visible, because it is a literal and the one header
  a reader must see (the sandbox trap); cookie, session key and csrf stay redacted.
- **File uploads in the panel** (Next task 4):
  - `upload.from_bytes(part, filename, data)` shares `load()`'s checks (empty
    refused, type by name, then by magic bytes). The filename is reduced to its last
    segment, control characters are stripped, and it is capped at 200 characters.
  - `POST /api/upload` on the panel server takes the raw bytes
    (`application/octet-stream`, `Content-Length` required, ≤ `upload.MAX_BYTES`,
    32 MiB), behind the same gates, and previews `POST /v1/files` with `files=`.
    The engine keeps only the newest upload preview, so a second pick drops the
    first one's bytes.
  - The page (`ui/upload.js`): a drop zone over a real file input, the 15 published
    purposes as a select, the review's file card (name, type, size, SHA-256, never
    bytes), and a receipt with the `file_…` id and a copy button. Asks that want a
    document link to the upload with its purpose (`lib/data.uploadPurposeFor`).
- **Opening a write reads nothing.** `node()` used to read the write's twin on open;
  now the form offers "Read it and start from them".
- **The full read, start to finish** (Next task 4's last open item), live and
  read-only: **1,879 reads in 644 s, 0 transport errors** (1,705 × 200, 61 × 400,
  15 × 404, 1 × 403). It found what only scale shows, all fixed in the engine, so
  agents get it too:
  - The three gateway addresses with no operation (`POST /graphql`,
    `/graphql/multiregion`, `/graphql/onlinelz`) were planned as reads, and the
    write interlock refused each. They are now kind `gateway`
    (`tree.is_gateway_itself`), listed and never called; a full read is 1,876.
  - **The scanner flooded.** Critical went from 3 to 10 and high from 15 to 210:
    - 78 "flags" came from one feature-flag answer (`flag_x_disabled: true` names a
      flag). `evaluated_feature_flags` objects, and any map of 24 or more
      booleans, are flag tables now.
    - 109 GraphQL errors were called "verification errors". A verification error
      now needs `requirement` in each item. A gateway answer with data and errors
      becomes one info note, "Answered in part".
    - A reference list of invalid configurations ranked critical five times. A
      `disabled_reason` inside a list of options Stripe says are unavailable
      (`invalid_…`, `unsupported_…`, `ineligible_…`, `unavailable_…`: the
      `signals.OPTION_LIST` rule) is no finding at all. Any other is graded by
      scope: the account critical; a capability as before; any other object
      "worth a look", or high when past due.
    - Re-scanning the 1,785 stored answers with the new rules: critical 7 (the
      account's own restriction, seen through two routes), high 27.
    - **The full read again, on the fixed engine**: 1,876 reads in 633 s, 0 errors,
      nothing refused by the interlock (1,705 × 200, 61 × 400, 15 × 404, 1 × 403).
      After folding: critical 3 (the account's own disabled reason, payouts
      disabled, the past-due ask), high 23, medium 14. The option-list rule came
      after this read; re-scanning its answers drops five more medium findings. All 374 notes are about
      reading (318 answers with GraphQL errors, 56 refused, unrouted or gated), so
      Standing shows them as one line and its Notes section stays empty.
  - **Liveness**: `transport.liveness(body, gateway)` decides by `wksp_` ids only for
    gateway answers, and a live id wins over a test one. Two REST answers that only
    *name* a sandbox (`GET /v1/sandboxes/fallback`, the Dashboard's preload) had
    read TEST. A sandbox finding is critical for a gateway answer or a REST object
    that is itself test-mode. A REST list of nothing but test objects (the crypto
    onramp parties) is "worth a look", with advice to read `GET /v1/account`.
  - Standing counts the findings about reading (refused, not routed, gated, GraphQL
    errors: 850 of 896 after a full read) in one line (`lib/data.readingFacts`), and
    the Notes fold is built when it is first opened.
- **Driven in a browser on a fake wire** (`/tmp` script: the real panel server, two
  accounts, writes on, `PanelWire` plus a gateway). This covered a write sent once
  with its receipt, an upload (multipart to `files.stripe.com`, the `file_…` id),
  the verified mutation (the typed id, the document on the carbon copy), a delete
  (the typed id), a forced 502 (Unsure, "Sent once, outcome unknown"), and an
  account switch in the middle of a read (account two shows "Not read yet", with
  nothing stale). Chrome drove all of it; Firefox drove the upload and the verified
  mutation with its typed id (zero page errors).
- **Review fixes found that way**:
  - **Receipts are retitled** (Sent once, Uploaded once, Refused by Stripe, Not sent,
    Sent once, outcome unknown).
  - **"Not sent" only for a refusal before sending** (400, 401, 403, 404, 409, 422).
    A dropped connection or a server error after the confirm is Unsure.
  - **A table with nothing to compare** (an upload, a mutation's variables) has two
    columns, Field and Sent as.
  - **Small fixes**:
    - "Continue from the new live values" appears only after a re-read; otherwise
      the button says Done.
    - "Mode unmarked" replaces a bare "Unmarked", with a title explaining it.
    - A gateway write's badge says MUT and is named "GraphQL mutation"
      (`parts.rowMethod`).
    - Enum choices are humanized, with words like PCI, APK, Wi-Fi and DBA keeping
      their spelling (`format.WORD_FORM`).
    - The verification record reads as one sentence (`format.checkedLine`).
    - The state refreshes after every read and send.
- **WebKit, Chrome and axe** (`/tmp` Playwright script: WebKit 27.2, Chrome for
  Testing, axe-core with WCAG 2.2 AA and best practice; 16 views at 1440 px in light
  and dark, and at 390 px). It found:
  - Text in `--faint` failed contrast (2.55:1), as did `--graphite` on shaded
    surfaces (4.22:1). Light `--graphite` went 0.55 → 0.51 (≥ 5:1 on every paper and
    wash), dark 0.64 → 0.67, and light `--amber` 0.55 → 0.52. `--faint` is for rules
    and marks only, never text.
  - The Find button's label dropped its visible ⌘K (`label-content-name-mismatch`).
    It is named by its own text now, with the shortcut in `aria-keyshortcuts`, and
    the text stays readable to a screen reader at 390 px.
  - WebKit's native select is 22 px and ignores `min-height`. Selects are drawn
    (`appearance: none`, a two-gradient chevron that takes the theme). JSON tree
    heads are at least 24 px (WCAG 2.5.8).
  - `scroll-padding-bottom` keeps a focused field clear of the form's sticky foot
    (WCAG 2.4.11).
  - After the fixes, **zero axe violations, zero console errors, zero horizontal
    overflow and zero long tasks on every view in both engines and both themes**,
    on the fake server and the live read-only one. Two notes remain. A deliberately
    malformed hash logs the browser's own 404 resource line. On the live
    990-field form, WebKit's axe flags two selects partly under the sticky foot at
    scan time; with the scroll padding, keyboard focus is not obscured.
- **Tests**:
  - suite 405: `test_account` 70 (+2: a full read does not flood; compartment ids
    decide only a gateway answer) and `test_verified` 20 (new, in the package's
    `test` script). Both were mutation-checked: removing the flag tables, or the
    gateway-only liveness, fails them.
  - `test_fix` gained the list-of-test-objects advice.
  - panel server 24 (+9: two accounts, uploads, verified mutations through the
    server, the typed target).
  - panel JS 34 (+4: `readingFacts`, the gateway kind, `checkedLine`, word forms).
- **Prepared, not sent**: a dry-run of the first live write through the panel,
  read-only. It is `POST /v1/account` with `metadata[strike_panel_check]=1`, one
  invisible metadata key, cleared by a second write with an empty value. The preview
  re-read the account (200) and showed one change and the exact request. It waits
  for Igor's order (Next task 2).

### The one engine — decided 2026-12-14, steps 1–3 of 4 done

Igor: "why not make 1 engine and make cli/panel/agent-suite just interfaces for that?" —
then, given library-vs-process: **one process**, and **the panel does not ship with the
plugin**. Why: the suite and the panel each had half the account logic (the panel's
scan, signals, requirements, minimal-patch previews and details never reached agents),
two write-safety systems enforcing one rule (suite: preview signature + `call_builder`
gate; panel: single-use token + transport interlock), two configs and session dirs, and
a 3 rps "ceiling" counted per process.

- **Shape**: one engine process (the service) owns session, catalog, rate limit, read
  store and scans; the MCP server, the CLI and the panel's HTTP server are thin clients
  over a private Unix socket. The engine lives in `agent-suite/strike/` because an
  installed plugin sees only its own folder; the panel (repo only) reaches it by path.
- **Step 1, done (move only, no behavior change)**: `agent-suite/mcp/*` engine modules
  and `panel/backend/*` → `agent-suite/strike/`; `panel/fetch_session.py` →
  `strike/fetcher.py` (the generated twin and its build step are gone);
  `panel/tests/test_backend.py` → `agent-suite/tests/test_account.py`. The package is
  `strike`, not `mcp` (the official MCP Python SDK is also `mcp`; the MCP front end stays
  at `mcp/server.py`, a script, so the plugin needs no reinstall, and tests load it by
  path). 181 Python tests green (53 + 75 + 53), `pnpm build` green, `public/`
  byte-identical, `nav.json` differs only in its source note.
- **Found on the way**: `build_portal.gate()` walks a *directory*; the old build handed
  it the fetcher twin's *file* path, `os.walk` yields nothing for a file, so the shipped
  fetcher was never gated (proven with a planted value). The build now sweeps every
  shipped `.py` under `strike/` with `gate_sources()` and plant-tests it first; `.pyc`
  caches are skipped (they embed the absolute compile path; gitignored, never shipped).
  (Since 2026-12-15 `gate()` takes a file too; see "A fresh history".)
- **Found on the way**: `panel/local/config.json` and `agent-suite/local/config.json`
  name the same account but different expected users; Firefox is logged in as the
  suite's, so the panel's fetch fails ("session belongs to …") — the HEAD fetcher fails
  identically, so not a regression. One config means deciding one identity or several.
- **Found on the way**: `transport.py`'s docstring promises "adaptive backoff on 429";
  no code handles 429 (it returns as a normal result).
- **Adopted** (proposed, not vetoed; Igor: "keep going autonomously"): one config
  and state home; the session in `/tmp/strike-<uid>/session` by default; each front
  end keeps its own write switch (panel `--allow-writes`, config `allow_writes` for
  agents — one never turns on the other); one login wall of 300 s; 429 backoff
  honoring `Retry-After`. Nothing creates `~/.config/strike/`: it is used when the
  user made it.
- **Step 2, done (the engines merged in-process)**:
  - **One config** (`strike/config.py`): `$STRIKE_CONFIG` (must exist) →
    `<strike home>/config.json` (`$STRIKE_HOME`, else `${XDG_CONFIG_HOME:-~/.config}/strike`
    if it exists) → `agent-suite/local/config.json` → `panel/local/config.json`. One
    normalized shape (account allowlist, two versions, login wall, `allow_writes` true
    only for a JSON `true` — the old check let the string `"false"` open writes).
    Memory and details follow the home, else stay where they were. One example
    (`agent-suite/config.example.json`); the panel's is gone. Live consequence: the
    panel now reads the suite's file, whose expected user is the one signed in to
    Firefox, so the panel's session fetch works again.
  - **Sessions**: one refresh at a time (a thread lock plus an `flock` on
    `<name>.lock` in the session dir, so processes too); a caller whose session went
    stale while it waited takes the replacement instead of fetching (`refresh(stale=)`):
    six concurrent 401s are one fetch (test-pinned). The transport's sticky
    `_forced_sess` is gone (shared instance state; a per-call variable now).
  - **One write path**: see Goal 2 "Safety gates". The engine takes an injected
    transport, file parts (digest in the token and the interlock key), a
    `issue_token=False` preview (agents' dry runs leave nothing confirmable) and
    `discard`. Agents keep their API: `dry_run`, then `confirm` with the same
    arguments; the store records the previewed request's digest, so a confirm from
    another process (the CLI) is checked against what was shown. Gateway mutations:
    the panel describes them; agents still get the defused send (it selects only
    `__typename`, cannot execute, and the transport lets exactly that shape through).
  - **Wire calls leave the engine's lock** (the session, the clock and the interlock
    are thread-safe; the interlock is thread-local), so a scan no longer blocks the
    panel's clicks. Measured live, read-only: two interactive reads during an
    essentials scan took 695 and 930 ms end to end against 671 and 908 ms on the wire.
  - **Agents' reads are recorded** in the engine's read store (`Engine.record`), ready
    for step 3's shared store. Nested argument objects expand to Stripe's bracket form
    (`a[b][c]`, `items[0][price]`); before, both front ends sent Python's `str()` of a dict.
  - **Found on the way**: the engine tests injected their session through the
    transport's private `_forced_sess`; with it gone they fell through to the real
    manager, read Firefox's cookies and asked `/ajax/preloaded` (403 for the fake id;
    `current()` never walls, so no browser was raised). Every test module now replaces
    the cookie readers and `preloaded` with a hard failure, and the engine tests inject
    a fake manager. Also: `HTTPError` bodies were never closed (one socket held per
    non-2xx answer until GC) — closed now.
  - **Verified**: 200 Python tests (64 + 79 + 57), 30 JS, lint, `pnpm build`
    (deterministic, no drift), gate clean over output, engine source and tests. Live,
    reads only: CLI `GET /v1/account` 200 live; the risk banner 200 (was 400 for
    agents); a `POST /v1/account` preview with the live value re-read the account and
    reported nothing to send, nothing left confirmable; the panel booted read-only on
    the one config and read the account 200 live. **No write was sent.**
- **Order changed** (Igor, 2026-12-14: "prioritize the agents-suite over the cli and
  panel"): what agents lack came before the service. It is step 3 now, done; the service
  and the CLI/panel as its clients is step 4.
- **Step 3, done (what agents lacked, built once in the engine, five verbs kept)**:
  - **`pages=N`** (`strike/pages.py`, pure, injected fetch): follows `has_more` +
    `starting_after` (v1/ajax lists), a search `next_page` token, or a gateway list's
    `next_page` into a `$page` variable (146 live-proven ops declare one), merging into
    the first page's envelope. `limit=100` is added where the route takes `limit`; a 400
    on that page retries once without it. It stops on: no next, N pages (≤100), 10,000
    items, 32 MiB, a cursor that does not move, an empty page claiming more, or a non-2xx
    page (the pages before it are kept). The last line says complete or not, and the
    `args`/`variables` that continue. Any sandbox page marks the whole answer TEST.
  - **`each={"<param>": "r7.data[*].id" | [values]}`**: one read per value (≤100,
    deduped, zipped across params), three at a time (`strike/batch.py`; the transport's
    pacer still holds 3 rps), as background reads. Stored as ONE answer keyed by value,
    so `r8[*].amount` and `r8["po_…"]` work. A write is refused.
  - **`call "start"` / `"start/<branch>"`**: the curated reads (96 / a branch), through
    `Engine.read`, three at a time, stored as one answer keyed by route id (route +
    args when a route repeats). Output lists only routes with news (a finding, a
    non-2xx, a change since the last run of the same scope) and the findings with the
    `look` address that opens each. Running it again is the monitor. One `recent` line
    per batch (`Memory.record_batch`); each route's journal line still counts.
  - **`look "attention"` / `"requirements"`** (`strike/health.py`): computed from the
    response store, the one place bodies live (state in one place: no second cache).
    Newest answer per (route, args) wins, batch and fan-out answers included (the store
    entry now carries `parts`: route, args, status, liveness per key). Attention uses the
    panel's `signals.py`; requirements use `requirements.py`, plus the form field's
    presence in the route's params and the read that may hold the value (`links.json`).
    Requirements re-read the three source routes when the stored copy is older than
    5 min; a sandbox answer is shown as such and not used.
  - **`keep at="rN[.path]" save="/abs/file"`** (`strike/export.py`): `.json`; `.jsonl`
    (a list's items, a Stripe list's `data`, a gateway list's `data.<f>.data`, or a
    batch's `{key, body}` lines); `.csv` (flattened `a.b[0].c` columns, first-seen
    order, ≤2,000; a string starting `= + - @ \t \r` gets a `'` prefix, as OWASP advises,
    counted in the result). The file is created 0600 by `mkstemp`, then fsync and a hard
    link into place (no clobber, even racing) or, with `overwrite`, a rename. The path
    must be absolute or start with `~`, with an existing directory.
  - **MCP surface**: tool `annotations` (find/look read-only; call destructive; keep and
    session not), only where they differ from MCP's defaults. `notifications/progress`
    per finished read when the request carries a `progressToken`, written from the
    main thread. Tool list 5.9 KB (budget 6 KB, test-pinned); the guide 1,297 chars
    (budget 1,600). The CLI has the same arguments (`--pages`, `--each p=r7.data[*].id`
    or `p=a,b`, `keep --save`) and a one-line progress on a TTY's stderr.
  - **Store byte cap**: a full batch is ~2.6 MB, so `ResponseStore` evicts oldest first
    by count (120) AND bytes (64 MiB; sizes kept in the index), never the answer just
    stored. Decided here because batches made the count cap meaningless as a bound.
  - **Sessions**: after a login wall times out, other refreshes fail fast for 60 s
    (`WALL_MEMO_S`), so three workers meeting a dead session open one wall, not three;
    a batch stops sending once the session is dead (the rest say "not sent").
  - **Found on the way**: a batch's liveness read `''` when its `/ajax` answers carried
    no marker; now one live answer vouches for the set (one session made them all) and
    any sandbox answer still marks it TEST. `Tools.call` passed uploads through an
    untyped `**kw` (pyright); now `files=` explicitly.
  - **Verified**: 249 Python tests (64 + 79 + 57 + 49 in `tests/test_many.py`),
    `pnpm build` green, gate clean over output, engine source and tests; pyright clean on
    every module this step touched. Live, reads only, through the MCP server over stdio:
    `GET /v1/payouts pages=10 limit=10` → 4 pages, 33 items, complete (2.9 s); `pages=3`
    → NOT complete with the `starting_after` to continue; `each` over 5 payout ids →
    5 × 200 live in 2.1 s with 5 progress notes; `start/account` 7 reads 2.7 s, again
    with Δ; `call "start"` **96 reads in 37.3 s** (95 × 200, `GET /ajax/saml/settings`
    404 as before), 2.6 MB, 96 progress notes, 32 findings, server peak RSS 112 MB;
    `look "attention"` over 103 stored answers 0.03 s; `look "requirements"` 4.1 s cold
    (one read), 0.01 s warm; a 33-row CSV at 0600, the second save refused. **No write
    was sent.**
- **Next**: step 4 — the service (on-demand start under a lock, single instance, idle
  exit, protocol-version handshake, data reload and code re-exec after a rebuild) and
  the CLI and the panel as its clients, with lifecycle tests. Then the panel can show
  what agents read (and the reverse) from one live store.

### Fix instructions — built 2026-12-14

Igor asked whether the suite has fix instructions or handles problems itself. The
answer was: errors in the tool itself mostly yes, problems on the account no. I proposed
four changes, and Igor said "DO IIIIITT!!!!" to all four. Engine-side, so the panel and
agents read the same advice.

- **A next step on every finding** (`strike/remedies.py`, pure): each signal from
  `signals.scan` now carries `fix: {why, steps, next}`. `why` is the usual cause in
  plain words, taken from the published meanings: every `disabled_reason` value of
  the 2026-11-18 spec (22 values across account and capability) and the
  requirement-error code families (105 codes, by prefix, so the largest family speaks
  first). Plus two seen live and not published: `risk_block` and
  `compliance_disabled_for:cps_…`. `steps` are verb + address (`look "requirements"`,
  `call "GET /ajax/banking/payouts_paused"`, a write always named with
  `dry_run=true`). `next` renders them ready to pass on, with the finding's own ids
  filled in (`args={"payout": "po_…"}`, or `each=` for up to 5, then "+N more"). A step
  that repeats the read the finding came from is dropped. `look "attention"` prints
  `why:` and `next:` under each finding, and `fix: as for "…"` when the advice was
  already given in that view. `call "start"` prints `next:` under its findings. The
  panel shows `why` on the overview and `Next:` links on a route's findings (a link
  only for steps the panel has a page for). Test-pinned: every route a step names
  exists and a write step names a write, every published reason is explained, every
  scanner rule gets advice.
- **A scanner fix found on the way**: `previous_attributes` (an event's record of what
  the object *was*) is no longer scanned, so old requirements no longer show up as
  current findings. Live: 64 → 57 findings over the same 112 stored answers. Task due
  dates render as days.
- **`call "prepare"`** (`strike/prepare.py`, pure, plus `Tools._prepare`): previews the
  writes that answer the open requirements (past due, currently due, eventually due) and
  sends nothing. Values come from the saved details first (`vault.py`, the panel's
  "Your details"), then from runnable REST reads that hold the field by name
  (links.json; ≤2 sources per field, ≤8 reads, fresh reads reused for 5 min).
  Guards, each a reason the user reads: name-matched values fill only business fields
  (`company[…]`, `business_profile[…]`) of `POST /v1/account`. The link data would fill
  a person's home address from the business address, and the test proves that cannot
  happen. A person's own details come only from the saved details, and only for the
  account's individual or the person marked representative. Never filled: bank details,
  terms acceptance, documents (the upload is named), a value Stripe refused (its error
  advice is shown), a role nobody fills yet, and risk reviews. With `allow_writes`
  each write is dry-run through `call` itself, so the printed
  `call … args={…} confirm=true` matches the stored preview. Read-only, the engine
  previews with no token and says so. Disagreeing sources are both shown. Live on the
  real account (2026-12-14): the one open requirement is a risk review, so 0 writes,
  listed with its route (0.03 s warm, 4.1 s cold).
- **Errors that say what to do**: a failed `call` (≥400, or a gateway answer with
  `errors` and no `data`) prints Stripe's own error. `error` shows code · param —
  message. `param` says whether the route takes it, with type and required. `value`
  says where it may already be (links values, or the list/create route of its id).
  `vars` lists a gateway's missing `$variables`. Then `next`. A 403 names the route's
  permission (`perms`) and `GET /ajax/users`. A 404 on an item route names its list
  route (`resource_missing` drops "or not routed"). Live: a bad payout id → `call
  "GET /v1/payouts" lists the ids`; `limit=lots` → `parameter_invalid_integer · limit`.
  `session.WrongUser`: when the browser is logged in as someone else, the error names
  who is logged in, the `expected_email` setting and the config file (with `~`, the
  expected value never echoed), and **no login wall opens** (logging in again would not
  help). A dead login still walls. Verified live with a throwaway config in /tmp.
- **A write is sent once** (Next task 6, done on Igor's go-ahead): `Transport.call`
  retries a 5xx or a timeout only for reads (`resend_ok = not writes`; `MAX_ATTEMPTS`
  is unchanged at 3). A write that answered 5xx returns `unsure` ("sent once, not
  resent: it may have landed; read the object it edits"). On a timeout it raises
  `TransportError(unsure=True)`. A 401 or login redirect is still resent once with a
  fresh session (refused before processing), and a gateway query is a read. Carried
  through: `Engine.confirm` → `unsure`, `call` prints `UNSURE:` and the twin read to
  check, and the panel's 502 JSON has `unsure`, so its review says "it may have
  landed" instead of "Not sent". The engine's read-only messages now name the switch
  of the front end that asked (panel `--allow-writes`, agents `allow_writes`).
- **Numbers**: tool list 5,893 bytes (cap 6,000), handshake guide 1,416 chars (cap
  1,600). Live `look "attention"` (57 findings, limit 40) is 12.7 KB, of which advice
  is 4.9 KB. `limit=10` is 3.4 KB. Tests: 276 Python (68 + 79 + 57 + 49 + 23 in the
  new `tests/test_fix.py`), panel JS 15, portal 16. `test_fix` caught a deliberately
  removed person guard (2 failures), so it is not a restatement. `pnpm build` green,
  gate clean over output, engine source and tests; pyright clean on the new modules
  (the old `signals.py` `STATUS_BY_OBJECT.get` error remains, untouched). Panel in
  Chrome, read-only on the live session: overview shows `why`, a route's findings show
  `Next:` links that open their routes, zero console errors, no overflow at 390 px.
  **No write was sent.**

### Audit, 2026-12-15 — decisions of record

Igor: "audit the project against its own objectives and improve/fix any and everything
you find" (then: "panel isnt written yet, ignore it for now" — the panel's frontend
findings are parked, unfixed, at the end of this section). No live Stripe call was made.

- **Private data in the public output** (the brief's first hard rule, broken):
  - **Object ids**: `public/data`, the suite catalog and its indexes, and
    `tools/probe_overlay.json` carried real object ids of the account, in "Observed:"
    param notes, `str=` defaults, return shapes and refired probe keys. 20 families were
    in the lap and 30 with the overlay (`ch_ po_ person_ ba_ pi_ ic_ wksp_ cus_ in_
    card_ we_ …`), in 64 record fields. They are now scrubbed and gated by shape (see
    Hard rules). `probe_overlay.json` was re-scrubbed in place: 5,051 keys became 5,037,
    because 14 keys merged once their ids became placeholders. The 75 id-bearing keys
    never matched a record. `load_probe_overlay` scrubs again at load, and
    `merge_probe.py` gates its output and writes it with temp, fsync and rename.
  - **The SRC account's name** was a map key in `GET /ajax/settings/pci_compliance`'s
    return shape. It is now `<OTHER_ACCOUNT>`.
  - **Checking it**: `tools/gate.py` is the gate by hand. Sweeping the repo's source
    and tests finds no false positives.
  - **Widened the same day, before the fresh start** (see "A fresh history"): the gate
    first named the household's mail domains, home directory and the SRC account in
    its own patterns, so the patterns themselves leaked what they guarded. Now every
    rule is generic and the names live in the private terms file (Hard rules). The
    wider rules found 3 digitless ids, an account id hidden in a base64 cursor and the
    household's product name in an observed value, all in the then-current output.
  - **The probe** (`tools/probe_routes.py`) hardcoded two household first names. It now
    takes its profiles from `$STRIKE_PROBE_PROFILES`, with none built in. It also raised
    an undefined `Fail` when no session existed (NameError instead of exit 2), now fixed.
- **Schema roots were a third wrong.** `load_schema_roots` merged `type Query` and `type
  Mutation` into one dict keyed by name. 368 manage (§2) names are both: the GET wrapper
  is a Query and the POST wrapper is a Mutation. So the Manage schema listed 3,072 of
  3,440 fields, and 366 GET routes showed the POST signature in `sig2` (for example,
  `GET /v1/shipping_rates`). The regex also missed 2 gateway fields with no arguments.
  Worse, it cut 104 multi-line gateway definitions (one argument per line, with `"""`
  docs) down to `name(`, with no return type, permission or route.
  - **Fix**: the parser keeps (name, root, signature), joins multi-line definitions, and
    `pick_manage_sig` takes the signature whose `@v1Dispatch` names this route's method
    and path.
  - **Result**: §1 has 1,457 fields and §2 3,440, matching the foundation table above.
    All 3,438 REST-wrapper `sig2` agree with their route's method. The schema view tags
    each field query or mutation.
  - **Side effects**: the fuller signatures moved 92 gateway routes to better
    resources, mostly out of "Other", and the largest area is now 554 rows. The `find`
    scoreboard is unchanged on all four sets (100/100, 80/84, 92/96, 90/100), compared
    against a HEAD worktree.
- **Portal** (an independent review in Chrome over `file://`, then fixed and re-driven):
  - **Mutation pages**: they claimed "shown without a replayable selection set" above a
    live, copyable document, 743 of them, including the token-deleting one from the
    incident. They now carry a live-write warning; the suite command is `--dry-run`. The
    12 session-killing routes are flagged and get no suite command (build `sess`, the
    same `SESS_RE` as the suite quarantine, now defined once in `build_portal.py`).
  - **The curl skeleton** sent path params a second time as data (1,207 routes). It
    lacked `Stripe-Version` and `Stripe-Context` on REST and `Stripe-Context` on the
    gateway, forced `v2Context` into 840 ops that do not declare it, and ignored the risk
    banner's beta version. All fixed: records carry `hdr` from `tree.HEADER_OVERRIDES`, and
    the gateway body is `--data @request.json`. A test sweeps every record.
  - **Routing**: a saved search draft hijacked every deep link at boot (deep links now
    win). The skip link opened the 404 page. A malformed `%` in the hash blanked the view.
    `g h`/`g c` worked only while `g` was held. `?` stacked shortcut sheets. Search added a
    history entry per pause.
  - **The mobile drawer** did not hold focus; the rest of the page is `inert` while it is
    open.
  - **Filter drafts** dropped the transport and "live" facets.
  - **Snapshot dates** were on two pages; the footer now states them on every page.
  - **Responses**: 12 endpoints never showed their observed response shape.
  - **Path list**: it overflowed sideways.
  - **Continue link**: the "continue" link accepted a planted `javascript:` address
    (all `file://` pages share storage).
  - **Copied lockfile**: the build copied `portal/bun.lock` into `public/`; lockfiles
    are skipped now.
  - **Tests**: portal 20.
- **Engine, MCP server, CLI** (an independent review that reproduced each bug, then
  fixed):
  - **A sent write could lose its answer.** `ResponseStore.put` could evict the very
    answer a repeat diffs against, and a lone surrogate in a body made the save raise
    after the send. Now nothing that runs after a send can raise (`Tools._bookkeep`),
    eviction spares the new answer and the one it is compared with, and state files are
    written ASCII-escaped.
  - **Path params** `""`, `.`, `..` and whitespace are refused. Dot segments could land a
    write on its parent route: `…/tax_ids/..` → `DELETE /v1/customers/{customer}`.
  - **Read arguments** now go out in Stripe's bracket form. Nested filters,
    `expand[]` and booleans used to go out as Python `str()`.
  - **Corrupt state files** (`memory.json` or the store index holding `null`, non-UTF-8
    bytes, a session file that is not an object) no longer break every tool. The file is
    moved aside.
  - **The MCP server**:
    - It negotiates `2025-06-18`, `2025-03-26` or `2024-11-05`. Before, it always
      answered `2024-11-05` while sending annotations and progress messages from later
      versions.
    - A batch, a scalar, a bad byte or a missing method no longer kills it; each
      gets its JSON-RPC error.
    - Bad arguments come back as `isError`.
    - `tools/call` runs on a worker thread, so `ping` and `notifications/cancelled` are
      read during a login wall or a 37 s scan.
    - The log moved from a world-readable `/tmp/stripe-suite-mcp.log` (symlink-followed)
      to `<session dir>/mcp.log` (0600, `O_NOFOLLOW`).
    - `keep` is no longer marked non-destructive (`save=` with `overwrite` replaces
      files).
  - **Private directories** (`config.private_dir`) must belong to the user and are 0700.
    Before, a pre-created `/tmp/strike-<uid>` could plant a session.
  - **Login wall**: a `login_wall_timeout_s` of `0` or `null` meant "forever"; it is now
    1–3600 s.
  - **The CLI**: exit 2 on a usage error. A closed pipe exits quietly. Any other failure
    is one line, not a traceback.
  - **Write previews**: they said nothing when they cut text; they now name what they
    cut, with longer budgets for writes.
  - **The plugin's `network.hosts`** now includes `files.stripe.com`.
  - **Liveness of v1 lists**: `transport.liveness` read only a top-level `livemode`,
    which a `{object: "list", data: […]}` envelope does not have. Every v1 list read
    said "no liveness marker", and a sandbox list would not have said TEST. A list now
    speaks through its items. Found by the live check below. (The rule "any test
    signal wins" was itself wrong — a live key list holds test keys; corrected the same
    day, see "Agent's-chair audit".)
  - **Verified live, reads only, after the audit**:
    - `GET /v1/account` answered 200 live.
    - `GET /v1/payouts` with `created={"gte": …}` and `expand=["data.destination"]` went
      out as `created[gte]=…&expand[]=…`, answered 200, and expanded the destination
      to an object.
    - The same list now reads "200 live".
    - The session was fetched without the login wall first, so no browser was raised.
    - **No write was sent.**
  - **Tests**: suite 291 (69 + 79 + 57 + 55 + 31). The protocol tests keep the server's
    log in their temp dir; they used to append to the user's real `mcp.log`. Pyright
    reports 0 errors over `strike/`, `mcp/server.py`, `cli.py` and `tools/`.
  - **Not covered by tests**: the tool-level tests' fake transport has a no-op `armed()`,
    so `test_nav` never exercises the real interlock (`test_account` and the reviewer's
    harness do).
- **Parked (panel, per Igor)**, all fixed by the 2026-12-15 rewrite (see "The panel,
  written 2026-12-15"): the delete confirm compared against the live form, not
  the previewed arguments. A mid-poll account switch. "Not sent" shown after an
  uncertain confirm. Secret masking differed across Find, Changes and JSON. A malformed `%`
  in the hash blanked the page. The skip link went to the overview. A sidebar rebuild dropped
  focus. Loads overlapped. An outside link triggered reads. Closing the review kept its token.
- **For Igor**:
  - The repo has no root README and no LICENSE, though `plugin.json` says MIT. Both
    added 2026-12-15; see "README and license" below.
  - `bun.lock` files sit beside the pnpm lockfile at the root and in `portal/`.

### Agent's-chair audit, 2026-12-15 — decisions of record

Igor, with the plugin installed: "do the same audit+fix+improve, now from an agent's own
perspective". Method: real tasks through the five verbs on the live account (reads only;
one `POST /v1/account` `dry_run` preview, never confirmed), each friction point fixed in
the engine so every front end gets it, then re-driven live in-process. The panel stays
parked.

- **Handles are never reused.** The response store lives in `/tmp` and the journal does
  not, so after a reboot or a new session directory new answers restarted at `r1` while
  `recent` and `find` still cited the old `r1…r52`. `look "r37"` then opened a different
  answer from the one `find` named. Now `ResponseStore(floor=Memory.max_handle)` numbers
  after the highest handle the journal knows. A citation whose body is no longer stored
  says `gone`; `look "recent"` lists the stored answers one by one and groups the gone
  ones by route ("no longer stored (N) — call again").
- **Every spelling of a route resolves** (`catalog.match`): a concrete path
  (`GET /v1/payouts/po_…` → `{payout}`, the id merged into `args`; a conflicting id is
  refused), a Dashboard or files URL, a query string or trailing slash, any method case,
  a case-folded op name, a path with no method (its one read; several reads → "say
  which"). Literal segments beat placeholders. A miss names the nearest routes
  (`difflib`, cutoff 0.8) and a `find` to run; the old text sent agents to "the search
  tool", which no longer exists. `look` opens the card of a matched spelling. A missing
  path id is refused with the list route that holds the ids and the `each=` that reads
  them all.
- **List answers read as rows** (`shape._table`): the largest list of objects within
  three levels (GraphQL `edges[].node` unwrapped) becomes aligned rows of the columns
  that tell rows apart. Values every row shares print once ("every row: status failed ·
  …"), and epoch fields print as dates. The rows that did not fit get a copyable address
  (`look "r64.data[27:]"`); a slice keeps its list indexes. Before, a list showed one
  exemplar row and spent the budget on its nested bank account. A list under 60% of the
  answer stays an outline. Objects with more than 24 keys show every top-level key before
  any nesting: a payout's `status` and `failure_code` were hidden behind "+23 keys".
  `grep=` folds the same value at the same path into one line `× N` (`r10` grep: 95
  lines → 18). Live: 30 payouts in 1,481 characters, 1.6 ms. After the MCP reconnect,
  minor columns (unranked, `COL_RANK` < `SHED_BELOW` 70: foreign ids, descriptions) give
  way to rows until 8 fit, never below three columns: 10 payouts showed 4 rows and then 8.
- **Liveness, corrected again.** Audit 1's "any test signal wins" made `start/keys` report
  three CRITICAL sandbox answers: a live key list also holds the account's test keys. A
  list is now test only when every item with a mode is test. Live `start/keys`: 5 × 200
  live, nothing flagged. An answer with no mode field reads `sent live, answer unmarked`
  (it said "no liveness marker", which sounded like a fault).
- **Secrets are shown redacted** (`shape.redact`, applied by a decorator on `look`, `call`
  and `keep`): `sk_`/`rk_`/`uk_`/`ek_` live and test keys, `whsec_`, and `…_secret_…`
  client secrets keep their prefix and last four characters, the form Stripe's own
  `secret_redacted` uses. Publishable keys are left alone. The output says how many values
  it redacted. The stored answer and `keep save=` keep them whole. Before, `look r70 grep=`
  printed full test secret keys into the transcript. A sweep of 26,095 card renders found
  0 false redactions. Test fixtures build fake keys at run time, because a literal one
  fails the gate.
- **Findings an agent can act on**:
  - Bare flag keys get their subject (`paused` → "Payouts paused").
  - Failed objects carry their own `failure_code` and Stripe's message. The payout
    advice said "the bank refused it"; the real code was `insufficient_funds`.
  - `disabled_reason`s group by family (the `compliance_disabled_for:cps_…` variants
    are one finding), and severity follows scope: anything account-level, or past-due,
    is critical; a capability that is pending or unsupported is medium. Live: 7 CRITICAL
    findings for minor payment methods became 3 real ones.
  - The same finding across several answers is shown once, with `also:` addresses:
    live attention 28 → 24, `start/money` 16 places → one finding. The answer naming
    the most objects leads, whatever the read order. Before that fix, three payout
    lists (10, 13 and 16 failed) stayed three findings because the shortest was
    newest (seen through the reconnected server).
  - Every date reads `by 2026-12-11 (UTC, 4 days ago)`. `requirements` printed raw
    epochs.
  - Advice for an errored bank account or card points at the external accounts read.
  - Text cut to length says so.
- **Errors**: a gateway validation error lists every required `$variable` not passed, and
  the card that types them. The regex had missed the gateway's `Variable 'x'` spelling.
  A failed `each=` item prints Stripe's message, not a bare status. The MCP tool
  description's example op is `PayoutStatusCountsQuery`, which needs no variables.
  `AccountStatusQuery` needs five, and was the example agents copied.
- **Smaller**:
  - Kind labels lost their echo (`read · read`, `write WRITE`).
  - A form-encoded write preview shows its body decoded, one field per line.
  - `find` gained curated aliases (`GET /v1/balance`: "how much money", "available
    balance"; `GET /ajax/users`: "who can log in", "who has access"; the
    verification-requirements read: "what stripe needs").
  - Write verbs gained invite, reply, attach and reactivate.
- **Ranking, scored honestly**: a new agent set (18 queries, written before the change)
  went 67/78% → 83/89% (rank-1/top-3; no longer blind after tuning). A second set (15),
  written after the change and scored once: 87/93%. The other sets: dev 100/100, holdout
  80/84 → 84/88, check 92/96 → 92/100, final 90/100 (unchanged). Remaining misses: "what
  does stripe need from me", "people with dashboard access", "invite a user" (#3). Of the
  two misses recorded since 12-12, "who can log in to this account" now ranks
  `GET /ajax/users` first, and "how much money do i have" ranks `GET /v1/balance` second,
  behind the money-management balance summary, a fair answer.
- **Guide and docs**: the handshake guide (1,517 characters, cap 1,600) and the skill teach
  route spellings, rows and slices, `gone` handles, and redaction. The suite README
  says the same.
- **Tests**: new `agent-suite/tests/test_agent.py` (33, no wire: handles, route spellings,
  answers, findings, tables, the keys branch). It was mutation-checked: removing the
  handle floor, the tables, the redaction, the new liveness rule, the column shedding or
  the largest-first fold each fails it. `test_account` 58 (+1: reason families and scope
  severity). Suite total 325 (69 + 79 + 58 + 55 + 31 + 33); portal 20, panel 15. Pyright 0 errors. `pnpm build`/`check` green;
  gate clean over the output, engine, tests and skill.
- **Verified live, reads only**, in-process on the new code: start/money (17 × 200, 6.0 s)
  and start/keys (5 × 200 live, 2.0 s). Also the key list (redacted, nothing raw), a
  full Dashboard URL (rows), `/v1/balance` with no method, and the near miss
  `GET /v1/balances` (names `GET /v1/balance`). A missing payout id was refused with the
  list route. Then again through the reconnected MCP server: start/keys 5 × 200 live
  with nothing flagged, a URL call as rows, `look "r77.data[4:]"`, a secrets grep (33
  matches, 3 values redacted, nothing raw), the missing-id refusal, the `GET /v1/balances`
  near miss, `find "who can log in…"` → `GET /ajax/users` #1, and `AccountStatusQuery`'s
  five missing variables named. **No write was sent.**

### A fresh history, 2026-12-15 — decisions of record

Igor, on the old history (27 commits, every one authored with a personal address, the
old outputs holding real object ids, the SRC account's name and an account-id fragment):
"overwrite the git history and clean it up from ignored files and personal info", then
"fuck the history, trash everything and simply start a new git". Done that way: the old
`.git` was archived outside the repo (0700, in `/tmp`, so it dies on reboot), removed,
and the tree was committed as one root commit. The repo-local `user.email` is the
owner's GitHub noreply address, so no personal mailbox is in the commit metadata; the
author name is the owner's full name, and the gate flags both (the surname is a private
term). Keeping them is Igor's call (`git config user.name …` then `git commit --amend
--reset-author` changes them). No remote existed, so nothing was pushed or overwritten
anywhere else. The archive of the old `.git` holds the old ids; delete it with
`rm -rf /tmp/strike-old-git` once it is not needed (a reboot also clears it).

- **`.gitignore`, rewritten before the commit**: the foundation (`/foundation-resources`,
  no trailing slash, so a symlink is covered too), every `local/` directory (configs,
  memory, details, the private terms file), session files, `.env*` except
  `.env.example`, keys and certificates, `.claude/settings.local.json` and worktrees,
  interpreter and tool caches, logs, and OS litter. Checked with the user's global
  excludes off: no tracked file is ignored, 17 planted private paths are ignored, and 9
  lookalikes that must ship (`config.example.json`, `catalog.jsonl`, `probe_overlay.json`,
  `.env.example`, `.claude/settings.json`, …) are not.
- **What the commit was checked against**: every file it holds (602) swept by
  `tools/gate.py` with the private terms (0 hits), plus a hand grep for the account
  holder's handle and surname, local hostnames and the absolute repo path (none). The
  private terms file holds the household's names, address, phone numbers, the business
  names and the SRC account, taken from the account's own answers by a script that never
  printed them. It does not hold the owner's first name: he signs this file.
- **The gate passed what it did not read, until the same day.** `tools/gate.py`
  returned 0 for a symlink, stdin or a pipe named on its command line, without reading
  it, so the first check of the root commit's message (piped to `/dev/stdin`, a
  symlink) proved nothing. Now a named path is swept whatever it is (a symlink as its
  link text and its target, `-` as stdin, a pipe read through), and a symlink met in a
  walk is swept as its link text, which is what git commits, and is not followed; a
  FIFO or socket in a walk is named on stderr as not swept. Tested on a planted value
  each way. Re-run: the message's one hit is the attribution trailer, and every
  tracked file still sweeps clean (the tree has no symlinks, so the file sweep was
  never affected).
- **The gate got fast** (the build had gone from 9 s to 26 s with the wider rules: four
  stages each re-swept all of `agent-suite/data`, 21.8 MB, line by line). A profile
  showed three costs: decoding 180k base64 candidates (37,676 unique — now cached), a
  per-line, per-term substring loop, and one case-insensitive alternation over the text
  (1.6 s for 21.8 MB; now `str.find` plus the token-boundary test decides whether the
  term pattern runs at all). `gate_text` checks a file whole and splits it into lines
  only to say where a hit is (`csrf[^ \n]*=` keeps the per-line meaning, and no other
  rule crosses a line break; the result is the same as per line, test-planted).
  `gate()` takes a file as well as a directory: it once yielded nothing for a file.
  **Each stage now gates the text it is about to write, before writing it**: a leak
  fails the build with the old file in place, where before the leaking file was written
  first and gated after. `test_build` still sweeps the whole data directory at the end.
  Build 26 s → 10.6 s, two builds byte-identical (480 files).

### New users, 2026-12-15 — decisions of record

Igor asked how the suite behaves for a new user getting logged in and having cookies
read. Seven problems were found by simulation (a real `Server` with the browser, Stripe and
`open` faked). Igor's answer: "fix them all".

- **The login page opened only after a 401.** A first call with no login answered at
  once with "log in first" and raised nothing, although the README and skill promised
  the login page. Now `fetcher` raises `LoginNeeded` for "no cookies" and "login
  expired", and `SessionManager.current(wall=True)` (the transport's call) waits on the
  login wall exactly like `refresh`. The Monitor heartbeat still never walls. Nothing
  waits when logging in would not help: `WrongUser`, `BrowserUnreadable` (Full Disk
  Access, Keychain denied, a browser never run, an unsupported platform) and an
  unreachable Stripe (`fetcher.Unreachable`: network or 5xx) answer at once. Only a
  timeout or a decline is remembered for the 60 s fail-fast; a cancelled call
  (`session.Cancelled`) is not.
- **Nobody was told during the wall, and every other tool waited behind it.** The wall
  logged to `mcp.log` only, and the MCP server ran tools one at a time, so `find` and
  `look` hung for up to 300 s. Now:
  - The wall speaks through a `ui` the front end hands in (`notify`, `ask`,
    `cancelled`; contract in `session.py`'s docstring).
  - The MCP server sends a progress note with a message on the call's token, a
    `notifications/message` (it declares `logging`, honours `logging/setLevel`), and a
    form elicitation ("log in …, then Accept"; empty schema). It asks only clients
    that declare form elicitation on 2025-06-18.
    - accept: fetch now; decline: stop with "nothing was called"; cancel or no
      answer: keep checking every 10 s.
    - An unanswered question is withdrawn with `notifications/cancelled` when the
      login lands.
  - Client responses (an `id` and no `method`) are routed to the waiting question and
    never answered; before, the server would have answered them with -32600.
  - Two worker lanes: `wire` (call, session, `look "requirements"`, which may re-read)
    and `local` (find, look, keep). A login wait no longer blocks the catalog.
  - A call cancelled by the client, or stdin closing, ends the wait.
  - The CLI prints the notes on stderr and never asks.
- **Measured**: Claude Code 2.1.346 in `-p` mode answers every elicitation with
  `cancel` at once (throwaway plugin, logged JSON-RPC). That is why "cancel" keeps
  polling instead of stopping. The interactive dialog has **not** been seen yet. CC
  also sends a `server/discover` request before `initialize`; it gets -32601, which CC
  accepts.
- **Config lived where a marketplace update deletes it.** `${CLAUDE_PLUGIN_ROOT}` is
  replaced on update, so `agent-suite/local/` was the wrong home for an installed
  plugin. Now:
  - The plugin has `userConfig` settings (`browser`, `account_id`,
    `expected_email`; strings, none required). `.mcp.json` passes them as
    `STRIKE_BROWSER`, `STRIKE_ACCOUNT_ID` and `STRIKE_EXPECTED_EMAIL`.
  - `config.load()` layers them over the file and tracks each key's origin (`file`,
    `env STRIKE_…`, `learned`, `default`) so errors name the right place to change.
    An empty value, or an unexpanded `${user_config…}`, counts as unset.
  - `$CLAUDE_PLUGIN_DATA/config.json` is read (third, after `$STRIKE_CONFIG` and the
    strike home), and state lives in `$CLAUDE_PLUGIN_DATA` unless a strike home exists
    or an older install already keeps `memory.json`/`identity.json` in
    `agent-suite/local/` (Igor's does, so nothing moved).
  - Measured with a throwaway plugin: an unset string setting arrives as `""`; an unset
    boolean with default false arrives as `"false"`. So `allow_writes` is **not** a
    plugin setting: unset and "no" cannot be told apart. Writes still need the file.
- **The account id and email were typed by hand**, and there was no way to start without
  a file. Now nothing is required:
  - The first login's email is trusted and remembered (trust on first use) in
    `identity.json` (0600, atomic, beside the memory). After that a different login is
    `WrongUser`, whose text names who is logged in and how to change the expectation:
    the file key, the plugin setting, or `session action=forget` for a learned one.
  - The account comes from `GET /ajax/current_user_retrieve` (cookie only; measured
    live): `fetcher.accounts` reads only the `token` ids and sandbox flags, never the
    names. Exactly one live account is used and learned. With several (Igor's login has
    two, one of them the off-limits account) or none, the call refuses, gives the count,
    never an id or a name, and says where to set it. `/ajax/preloaded` carries no account
    id (measured: `merchant` is `{}`).
  - `session action=forget` drops the saved session and the learned identity. A
    configured value stays. The panel needs an account and says how to get one (any
    suite call), exit 2.
- **Safari without Full Disk Access was an internal error** that told the "terminal" to
  get access, though the responsible app can be Claude or an editor. It is now
  `BrowserUnreadable`, naming the app from `__CFBundleIdentifier` (Terminal, iTerm,
  Ghostty, Warp, kitty, WezTerm, VS Code, Claude, else the bundle id) and the way out.
- **Chrome, Chromium, Brave, Edge, Arc and Vivaldi** (`fetcher.CHROMIUM`):
  - The cookie key comes from the Keychain (`/usr/bin/security find-generic-password -w`,
    which makes macOS ask the user; 120 s timeout). It is turned into a key with
    PBKDF2-SHA1 (`saltysalt`, 1003 rounds, 16 bytes) and held in memory only.
  - Values are decrypted with AES-128-CBC through CommonCrypto by `ctypes` (no
    dependency), with the `v10` prefix and, for DB version ≥ 24, the leading
    `sha256(host)` stripped.
  - Partitioned (`top_frame_site_key`) and expired cookies are skipped. Profiles are
    taken newest first.
  - The Keychain is asked only when a profile holds Stripe cookies. A key that
    decrypts nothing is dropped, so the next call asks again instead of failing for
    the process's life.
  - `browser: "auto"` (the new default) was the macOS default browser from the
    LaunchServices plist; Linux uses Firefox. Since "Which browser" (below) it finds
    the browser holding the Dashboard login, default first.
  - **Never run against Igor's Keychain.** It is tested on synthetic encrypted DBs
    only (`tests/test_login.py`).
- **macOS-only was unstated**: Linux reads Firefox (`~/.mozilla`, snap, flatpak) and
  opens the login with `xdg-open`; any other browser there, or any other OS, is
  `BrowserUnreadable` with that said. The README and skill state the matrix.
- **Tests**: `tests/test_login.py` (30, no wire). `tests/_guard.py` is imported first by
  every suite test module: it unsets the `STRIKE_*` settings and `CLAUDE_PLUGIN_DATA`,
  and replaces every cookie reader, the Keychain, `preloaded`, `accounts`, the default
  browser, the login page and `identity.json` with hard failures, so no test reaches the
  developer's browser or Stripe. A mutation check (the login page not opened; a client
  response not routed) fails two tests, so they are not restatements. Existing fakes
  moved to the new contract: `current(wall=False)`, `LoginNeeded` for a dead login.
- **Found on the way**: the gate's public-mail exemption was case-sensitive, so
  `A@Example.com` in a test was flagged as a private address. Domains are
  case-insensitive; the exemption is now `(?i:…)`, with `Ops@Example.COM` added to the
  self-test's lookalikes (17). Private addresses in any case are still caught. Build
  output unchanged.
- **Verified**: `pnpm check` green (suite 355 = 69 + 79 + 58 + 55 + 31 + 33 + 30, portal
  20, panel 15), `pnpm build` green with no drift in `public/` or `agent-suite/data`,
  the whole tree sweeps clean, pyright 0 errors (engine, server, CLI, tools),
  `claude plugin validate --strict` passes. Handshake guide 1,525 chars (cap 1,600, the
  login sentence included). Live, reads only:
  - Igor's config: `session` shows each value's origin; `GET /v1/account` answered
    200 live.
  - A throwaway config in `/tmp` (no account, no email, `STRIKE_HOME` in `/tmp`): the
    first call learned the email (`identity.json`, 0600) and refused with "2
    accounts", naming none.
  - Same config with `STRIKE_ACCOUNT_ID`: 200 live.
  - With `STRIKE_EXPECTED_EMAIL` set to another address: `WrongUser` naming the
    setting, and no browser opened.
  - `session forget` dropped the session and the learned email. The throwaway was
    removed.
  - **Not verified live**: the wall opening a real browser (Igor's Firefox login was
    not logged out on purpose), the elicitation dialog in an interactive Claude Code
    session, Chromium decryption against a real Keychain, Linux.

### Which browser, 2026-12-15 — decisions of record

Igor asked "what if the user doesn't have firefox?". Simulated with the real
`SessionManager` on fake homes, the answers were:
- A Chromium-family default worked after one Keychain prompt.
- Safari without Full Disk Access said "or set browser to firefox", even on a Mac
  with no Firefox.
- Any other default (Opera, Zen, Orion, …) failed and showed a bundle id.
- A login in a browser that was not the default was never looked for.
- Firefox Developer Edition alone could be read, but `open -a Firefox` failed for it.

I proposed three changes and Igor said "do the 3 of them".

- **Auto finds the login** (`session.py`). Every installed browser strike reads is
  probed by `fetcher.last_dashboard_use`. The probe looks for an unexpired *host-only*
  cookie on `dashboard.stripe.com` and reads names and dates only, so nothing is
  decrypted and the Keychain is never asked. (stripe.com's website sets its cookies on
  `.stripe.com`, so only a store that was used for the Dashboard has one.)
  - The stores that hold such a cookie are read in this order: the default browser,
    then the browser the last session came from (`browser` is now saved in the session
    file), then by most recent use. The first usable login wins. The expected user wins
    across browsers, and someone else everywhere is `WrongUser` naming the browsers.
  - Only the browser being read is asked for its Keychain key. A refused Keychain is
    `BrowserUnreadable`, with the other browsers as the way out, and no wall.
  - When no store holds a login, `LoginNeeded` carries the browser to open: the default
    browser if strike reads it; otherwise the first installed one, with the Firefox
    family before Chromium (no question asked) and Safari last. Its `note` names the
    unreadable default ("your default browser, Orion, is not one strike reads").
  - A store closed to strike counts only when it is the default browser (Safari without
    Full Disk Access is on every Mac and must not block a Chrome user's login page).
    That case is `BrowserUnreadable` with the Full Disk Access steps and the
    alternatives.
  - Measured on Igor's Mac (metadata only, no Keychain): 7 browsers found in 31 ms, each
    probe ≤ 2 ms. Auto would try Vivaldi (his default, Dashboard used 0.6 h ago), then
    Firefox, then Safari. His config pins `firefox`, so nothing changes for him.
- **Advice names installed browsers, never a bundle id.**
  - `fetcher` errors state only the fact. `SessionManager._way_out` adds the other
    browsers whose *app* is installed. A data folder can outlive its app: Chrome, Edge
    and Arc on Igor's Mac are leftovers, still probed but never offered. `Browser.has_app`
    marks the difference.
  - Auto says "Or log in to the Stripe Dashboard in …". A set browser says "Browsers here
    that strike reads: …; set browser to … or to auto".
  - An unknown default is named by its app (`fetcher.app_name`, from the app's
    Info.plist).
  - The browser setting is now any name (`config.BROWSER_RE`: shape only), resolved when
    used (`fetcher.find`: key, browser name or app name, case and spacing ignored).
    "netscape" fails at the first call with the installed list, not at load.
- **More browsers, each from a source**.
  - **The Firefox family is found, not listed.** An installed `.app` with
    `Contents/Resources/application.ini` and an `https` URL scheme is a Gecko browser.
    Its data folder is `~/Library/Application Support/<Profile, else Name>` (Gecko's
    `nsXREDirProvider::AppendProfilePath` ignores the vendor on macOS, checked in the
    source). Homebrew's casks agree for Zen, LibreWolf, Waterfox, Floorp and Mullvad.
    Thunderbird has no `https` scheme and is refused, and so is a profile path that
    escapes (`..`, absolute). Developer Edition and Nightly share Firefox's folder, and
    the login page opens in the build the user has as default
    (`app_for(prefer=default_bundle())`, by app path: `open -a <path>`).
  - **Chromium rows**: Opera (`com.operasoftware.Opera`, cookies at the top of the
    folder, "Opera Safe Storage"/"Opera") is confirmed by yt-dlp 2026.12.12 and rookie
    0.5.6, with the folder and bundle id from Homebrew. Opera GX's Keychain item has
    rookie as its only source. The table cites its sources.
  - rookie gives Chromium's item as "Chrome Safe Storage". Chromium's own
    `components/os_crypt/common/keychain_password_mac.mm` says "Chromium Safe Storage"
    for unbranded builds, so strike's row stays. Ungoogled Chromium's bundle id was added
    (verified locally).
  - **Not added** (no Keychain source): Comet, Helium, Yandex, Whale, and the Chrome and
    Edge beta channels. Orion and DuckDuckGo are WebKit browsers whose web cookies are not
    where Safari's are.
  - **Linux**: Firefox 147+ keeps new profiles under `$XDG_CONFIG_HOME/mozilla/firefox`
    (yt-dlp cites bug 259356), plus the flatpak config path. Both were missing.
- **Tests**: `tests/test_login.py` 30 → 48, all on synthetic apps and stores. They cover:
  Gecko discovery, the probe over Firefox, Chromium and Safari stores (a binarycookies
  writer is in the test), Opera's top-level store, the default browser named by its app,
  auto ordering, the expected user across browsers, where the wall opens and why, Safari
  closed as default or not, a refused Keychain, an unknown name, status, opening Dev
  Edition by path, and the Linux XDG path. `_guard` also swaps `installed`,
  `last_dashboard_use` and `default_bundle`, and empties `APP_DIRS`. A mutation check
  (no family ranking, no `has_app` filter, no default-first) fails one test each.
- **Verified**: suite 373 (69 + 79 + 58 + 55 + 31 + 33 + 48), pyright 0 errors on the
  engine, `claude plugin validate --strict` passes. Live, reads only, Firefox pinned:
  `fetcher.py --check` 200, `GET /v1/account` 200 live. No browser was opened and no
  Keychain was asked.
  - **Not verified live**: reading a Chromium store, auto end to end on Igor's Mac (it
    would ask Vivaldi's Keychain), any Gecko fork or Opera installed for real, Linux.

### README and license, 2026-12-15 — decisions of record

**README.** Igor: "Write a nice and well explained README.md". The root `README.md` is
written for someone who has never seen the project, in this order: what it is and why
(Stripe publishes about 700 operations; the Dashboard calls 5,219 routes), an
"Unofficial" notice, the three deliverables and their one engine, the numbers, the
quick start (portal from disk; the plugin, other MCP clients, the CLI; what the first
call does), the five verbs with a real `find`, the transports and auth matrix with the
sandbox trap, safety, where the data comes from, the scrub, the layout, development,
limits, license.
- Every number in it is read from the build output (`public/data/manifest.js`,
  `agent-suite/data/index.json`), not from memory.
- Checking each claim against this file caught three overstatements in the draft,
  which were fixed: the probe census also sent writes (form refire, cleanup), so it is
  not called read-only; Stripe's own secret values (API keys in an answer) are kept in
  stored answers and shown redacted, unlike session credentials, which never appear;
  4,855 routes "do not match a published operation exactly" rather than "are not in the
  published API".
- **Python 3.9 is the floor, measured**: all seven suite test files (373) and
  `test_build.py` pass under macOS's stock `/usr/bin/python3` 3.9.6, and the CLI runs on
  it. The README states 3.9+.
- Its internal links and anchors resolve (checked by script), the scrub gate is clean on
  it, and its documented commands (`tools/gate.py public agent-suite/data`, the `find`
  example) run as written.
- When a change alters something the README states (counts, browsers, verbs, safety
  rules, setup), update it in the same change, like this file.

**License.** Igor: "do whatever with the license". **MIT** (`LICENSE`), because `plugin.json`
already declared it and the published spec the data draws on is MIT too. The
copyright line says "the strike authors": committed files name no person (the
de-personalization rule), and the owner can put his name there himself.
- `THIRD_PARTY_NOTICES.md` carries Stripe's MIT notice for its OpenAPI spec (fetched
  from `stripe/openapi` 2026-12-15), as MIT requires for copies of substantial
  portions. The generated data takes paths, parameter names, types, enums, servers,
  deprecation markers and event names from it. The notice also says "Stripe" is
  Stripe's trademark, used only descriptively.
- The plugin installs from `agent-suite/` alone (a copy lands in Claude Code's plugin
  cache), so `agent-suite/` carries identical copies of both files. `test_build.py`
  fails if they are missing, differ from the root ones, or if `plugin.json` stops
  saying MIT.
- Not covered: whether publishing the Dashboard's internal route map is consistent
  with Stripe's terms is a separate question from copyright, and no license answers
  it. The README's "Unofficial" notice says to use strike only on accounts the user is
  entitled to operate.

## Next tasks

Ordered. Each one says what is decided and what is not.

1. ~~Gateway mutations sendable from the panel~~ — done 2026-12-16 for the agents and
   the panel alike: see "Everything not done". **Next**: add mutations to
   `strike/verified.py` one at a time, each with its document checked against the
   schema by hand and its undo named, starting from what the account actually needs.
   Never bulk-enable. 756 stay display-only.
2. **The first live write through the new panel** — only on Igor's explicit order. It
   is prepared: `POST /v1/account` `metadata[strike_panel_check]=1`, then the same
   key emptied to clear it (dry-run shown, read-only). The first live upload and the
   first live verified mutation are his order too.
3. ~~A private id fragment in the public data~~ — done 2026-12-15 (Igor: "fix any and
   everything"), wider than the person id: see "Audit, 2026-12-15". The old history
   that still held them is gone: the repo restarted from one root commit the same day
   (see "A fresh history"). Before any push, sweep again:
   `git ls-files -z | xargs -0 python3 -I tools/gate.py`.
4. **Panel gaps known today**:
   - No live send yet (task 2).
   - No live screen-reader pass: axe is clean in WebKit and Chrome, and the
     accessibility tree has been read, but VoiceOver needs Igor at the machine.
   - Safari the app has not been driven (WebKit through Playwright has).
   - Only one real account is configured (two fake ones were driven).
   - The Safari cookie reader is exercised by the suite, not by the panel.
5. **Left on the account from the 2026-12-12 incident** (unchanged, all awaiting Igor's
   per-item go-ahead): see the last bullet of Goal 1.
6. ~~The transport resends writes~~ — done 2026-12-14 on Igor's go-ahead: every write
   is sent once (see "Fix instructions"). Kept here so the numbering stays stable.
7. **Person-update routes lack the published params**: `POST /v1/accounts/{account}/
   persons/{person}` and `POST /v1/account/persons/{person}` carry only captured fields,
   so `verification[document][front]` and the rest have no form field and no link.
   Merging published params into these lap records is the same move `POST /v1/files`
   got, but for routes the lap already describes in part, so decide the merge rule first.
8. **Before publishing** — published 2026-12-16 at github.com/Kinark/strike (public),
   by Igor's order: the terms question was his call and he made it. Pre-push checks, all
   green: the gate over every tracked file and every commit message (the only message
   hits are the `Co-Authored-By` trailers), no `local/` or foundation file tracked, the
   fresh GitHub clone gates clean. Still his call, left as-is: the `LICENSE` copyright
   line ("the strike authors") and the commit author name the gate flags (see "A fresh
   history").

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
    `tests/test_agent.py` and `tests/test_login.py` (a new user's first contact); each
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
  Panel: run it against a session read-only and sweep every view in a real browser (zero
  console errors, no horizontal overflow at 390 px); numbers of record are in Goal 3. The
  send path is tested on the fake wire only — a live write stays Igor's explicit order.
- Keep this file current: when a decision is made (portal tech, panel architecture, transport
  details), record it here in the same change.
