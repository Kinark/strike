# Portal — the docs site (goal 1)

A static, dependency-free documentation site for the full Stripe Dashboard API surface:
every one of the 5,219 endpoints the Dashboard at dashboard.stripe.com can call, with auth,
parameters, response shapes, capture provenance, permissions, both GraphQL schema surfaces,
and the published-spec coverage story.

## Build

```sh
python3 -I tools/build_portal.py     # from the repo root
```

Regenerates all of `public/` from the private foundation, scrubs by pattern, self-tests and
runs the scrub gate, then copies these assets in. `public/` is fully reproducible output.

## Dev

```sh
pnpm --filter @strike/portal dev    # or: python3 -I portal/scripts/dev_server.py
```

Serves `http://127.0.0.1:8766` — the live `portal/` source tree with `/data` mapped to
`public/data/` (the scrubbed build output; run `pnpm build` at the repo root to refresh it).
Both trees are watched: any edit to `portal/` source or built data reloads every open tab
over SSE. The reload snippet is injected by the dev server into served HTML only — the source
tree and `pnpm build` output never contain it. Traversal out of `/data` is refused (the
private foundation is unreachable from the dev origin).

## Run

Open `public/index.html` — over `file://` or any static host. No server, no build step at
view time, no dependencies. Endpoint records (450 chunks) load on demand; browsing and
search run over a prebuilt light index (`PD_SEARCH`). Ranked search measures 1.7–3.4 ms per
query over 5,219 routes; the biggest product area (555 rows then, 554 since the 2026-12-15
schema fix) renders complete in 40–57 ms with zero long tasks (Chrome, `file://`, the
2026-12-12 sweep and the 2026-12-15 review).

**Hosted** on GitHub Pages: `.github/workflows/pages.yml` publishes `public/` as committed
whenever it changes on `main` (nothing is built in CI, the build needs the foundation).
The custom domain and HTTPS live in the repo's Pages settings, not a `CNAME` file a build
would erase; its DNS record is a DNS-only `CNAME` to `kinark.github.io` on Cloudflare
(proxying it would stop GitHub from renewing the certificate).

## Architecture

**Classic scripts, not ES modules** — `file://` support is a decision of record and modules
are blocked by CORS there. Every script adds to the single `window.SF` namespace; the load
order in `index.html` IS the dependency graph:

```
portal/
  index.html          # the shell: header, sidebar, view slot, script order
  img/                # the logo as the header's mark and the tab icons (cut by tools/build_brand.py)
  css/
    tokens.css        # colors, type, spacing, radii, motion — the only place values live;
                      # the accent and the neutrals are the logo's blue, navy and glass
    base.css          # element defaults, layout shells, focus, reduced-motion
    components.css    # every named component (12 commented sections)
    responsive.css    # the viewport ladder (1100/880/640) + touch targets + print
  js/
    core.js           # SF namespace: h() DOM builder, data loader, router, link builders, fmt
    lib.js            # pure logic (node-tested): param parsing, shape layout, ranked search, curl builder
    store.js          # one source of truth for UI state + persisted defaults (localStorage)
    components.js     # badges, chips, param tables, rows, cards, empty states, breadcrumbs
    chrome.js         # the nav tree (sidebar + drawer), theme toggle, toasts, keyboard shortcuts
    views/
      listing.js      # the one endpoint-list surface: facets, drafts, resource sections, rAF batches
      home.js         # overview: product-area directory, start links, continue-where-you-left-off
      guide.js        # how to call it: transports, auth headers, sandbox trap, provenance, agent suite
      area.js         # a product area (#/a/:id) and one resource (#/a/:id/:res)
      group.js        # one path prefix (#/g/:slug) — reference, same listing surface
      paths.js        # index of path prefixes
      endpoint.js     # one endpoint in reading order: facts, call it, params, response, related
      search.js       # ranked search, area facet chips, ↑/↓ keyboard walk
      coverage.js     # the two-directional published-API story
      schema.js       # both GraphQL root-field surfaces, filterable
    app.js            # boot: restore defaults, load manifest, wire routes, own the search input
```

**No framework** — the same `h()` DOM-builder discipline as the panel deliverable, promoted
to a shared namespace. No innerHTML on data anywhere (the old portal's one string-concat
rendering path is gone); textContent everywhere.

**Organised by product, not by URL.** `tools/taxonomy.py` assigns every endpoint one of 19
product areas (Payments, Fraud/risk & disputes, Billing, … Dashboard internals) and one
resource inside it, at build time — keyword scoring over path, gateway package, root fields
and operation name, with data-driven splits of the big REST namespaces. The lap's path
groups (first path segment) survive as a reference index (`#/paths`).

**Rendering at scale**: lists append rows in batches inside `requestAnimationFrame` so the
first rows paint before the last are built; a newer filter cancels a running render.

**Smart defaults & drafts** (the VectorLab `defaults` skill):
- Theme defaults from `prefers-color-scheme`; an explicit toggle pins light/dark and a second
  click returns to system. The choice persists; a restored choice surfaces a toast.
- The search query is a draft — it is put back in the search box on every load, and a bare
  visit (no address) reopens its results with a "draft restored" notice and Discard. A deep
  link always wins over the draft.
- Each list's facets (text, method, transport, answered-live) are a per-list draft (area,
  resource or prefix), restored on return with a banner and Discard; LRU-capped at 60,
  TTL 30 days, schema-versioned.
- The last place visited (area, resource, endpoint) is remembered; the overview offers
  "continue where you left off".
- The last-used schema surface is remembered and `g s` returns to it.
- Nothing sensitive is ever stored — the portal holds no secrets, only UI preferences.

**Keyboard**: `/` focuses search, `Esc` clears it, `↓`/`↑` walk search results, `g h`/`g i`/
`g c`/`g s` jump (overview, guide, coverage, schema), `?` opens the shortcut sheet. Rows are
real links (middle-click, copy-link, screen readers); focus moves to the page on navigation.

**Accessibility**: skip link (focuses the page, never navigates), aria-current on nav,
role=status on live counts, the shortcut sheet is a native `<dialog>` (focus trap + restore
for free), the narrow-screen drawer makes the page behind it `inert` while open and returns
focus to its button on close, `prefers-reduced-motion` honored,
`prefers-color-scheme` honored, `color-scheme` set so UA chrome follows the theme.

**Print**: tables and cards print cleanly; chrome is hidden.

## Views

- **Overview** — the product-area directory (name, blurb, count, top resources), start links,
  snapshot dates.
- **How to call it** — the two transports, exact auth headers as curl skeletons, the sandbox
  trap, the provenance legend, sessions, the agent suite.
- **Product area / resource** — every endpoint in the area, sectioned by resource, with
  facets: text, method, transport, answered-live.
- **Endpoint** — area › resource crumbs; route + copy; facts (provenance in words, kind,
  transport, auth, permissions, published-API status); "Call it" (curl skeleton with
  env-var placeholders + the agent-suite command; for the one multipart route,
  `POST /v1/files`, the skeleton targets files.stripe.com and sends the file with `-F`
  and text with `--form-string`); parameters with type/observed/notes,
  request headers apart; laid-out response shapes; errors; example; schema signatures and
  used-by collapsed; the neighbouring endpoints in the same resource.
- **Search** — ranked (operation names and whole path segments beat substrings), facet chips
  per area with counts, highlighted hits, 100 at a time.
- **Coverage** — the two-directional published-API story as meters and tables.
- **Schema surfaces**, **By path prefix** — reference indexes.

## Data contract

- `public/data/manifest.js` — `PD_MANIFEST`: path groups, product `areas` (id, name, blurb,
  count, transport split, live count, resources `[key, label, count]`) and coverage numbers.
- `public/data/search.js` — `PD_SEARCH`: `[slug, method, path, operation, areaIx, resource,
  prov (c|p|x|n), kind (r|w|d|q|u|o)]` per endpoint.
- `public/data/g-<slug>.js` — `PD["<slug>"]`: endpoint records for one group.
- `public/data/schema1.js` / `schema2.js` — root-field signature lines per surface.

Provenance marks: Captured (organic traffic), Probed 2xx, Probed non-2xx, Not seen —
a filled, ringed or hollow dot plus a word, so it reads without color. Capture status is provenance, not a promise: a route in a
schema can still be unrouted for a given account, beta-gated, or Connect-only.

## Development

The portal is a workspace package (`@strike/portal`). Its only dev dependency is
ESLint (flat config, `eslint.config.mjs`); runtime stays dependency-free.

```sh
pnpm --filter @strike/portal build   # verify-static: parse + resolve + namespace assembly
pnpm --filter @strike/portal test    # node --test: router, links, drafts, badges
pnpm --filter @strike/portal lint    # eslint js
pnpm --filter @strike/portal check   # test + lint
```

The runtime JS is classic scripts (not ES modules — `file://` forbids them), so the tests in
`static/tests/` carry their own `package.json` (`"type": "module"`) and eval the kernel into
a stubbed `window`. After any change: rebuild with `pnpm build` at the repo root, then verify
in a real browser — over `file://` for the built site, or the dev server while iterating.
