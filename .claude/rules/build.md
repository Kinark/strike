---
paths:
  - "tools/**"
  - "public/**"
  - "agent-suite/data/**"
---

# Build and scrub rules

- **`public/` and `agent-suite/data/` are generated.** Never edit them by hand.
- **The build is deterministic**: two runs give byte-identical output. Check
  `git status` after `pnpm build`.
- **Scrub by pattern first, then gate the text before writing it.** A leak fails the build
  with the old file in place. The rules live once, in `tools/build_portal.py`
  (`SCRUB_PATTERNS`, `GATE_RE`, `_is_id`, `leaks`).
- **The gate's own patterns are generic.** Names, addresses and the off-limits account
  live only in `tools/local/private-terms.txt` (gitignored).
- **The suite's data is derived from the portal's scrubbed output**, never from the
  foundation directly.
- **Read the foundation by grep or by section**, with `python3 -I`: see
  `docs/foundation.md`.
- Suite data is written with spaced JSON separators (compact JSON trips the gate).
- **The icons in `portal/img/` and `panel/static/img/` are cut from `assets/logo/`** by
  `python3 -I tools/build_brand.py` (needs ImageMagick; not a stage of `pnpm build`).
  Never draw or edit one by hand. The gate cannot read an image: look at it.

Records: `docs/decisions/audit-2026-12-15.md`, `fresh-history.md`, `portal.md`.
