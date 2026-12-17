---
paths:
  - "portal/**"
---

# Portal rules

- **One static page, vanilla JS, no dependencies, works over `file://`.** No ES modules
  (CORS blocks them there), no fetch for data: chunks load as script tags.
- **Classic scripts into `window.SF`; load order in `index.html` is the dependency
  graph**: core → store → components → chrome → views → app.
- **Values live in `tokens.css` only.** No `innerHTML` on data. Every view renders from
  the store.
- **Edit `portal/`, never `public/`**: `pnpm build` copies it in. Commit both together.
- **Long lists render in frames** (200 rows per `requestAnimationFrame`): no long tasks.
- **The curl skeleton follows the suite's auth matrix**: env-var placeholders only,
  gateway never Bearer. Mutation pages carry the live-write warning.
- **Inline-script traps**: the literal text `<script>` in a comment, and mixed quotes in
  one string, both break the page silently.
- Every page states the snapshot dates.

Record: `docs/decisions/portal.md`.
