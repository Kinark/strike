# Goal 3 (Panel) — rewritten from the ground up 2026-12-12, decisions of record

A record of decisions, moved out of `CLAUDE.md` on 2026-12-17. It is history: where a later record or the code disagrees, the later one wins.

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
