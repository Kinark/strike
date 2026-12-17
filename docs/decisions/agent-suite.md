# Goal 2 (Agent suite) — built 2026-12-12, decisions of record

A record of decisions, moved out of `CLAUDE.md` on 2026-12-17. It is history: where a later record or the code disagrees, the later one wins.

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
