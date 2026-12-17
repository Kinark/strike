# Goal 1 (Portal) — built, decisions of record

A record of decisions, moved out of `CLAUDE.md` on 2026-12-17. It is history: where a later record or the code disagrees, the later one wins.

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
