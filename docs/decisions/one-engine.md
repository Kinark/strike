# The one engine — decided 2026-12-14, steps 1–3 of 4 done

A record of decisions, moved out of `CLAUDE.md` on 2026-12-17. It is history: where a later record or the code disagrees, the later one wins.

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
