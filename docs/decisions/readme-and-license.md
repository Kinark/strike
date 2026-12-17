# README and license, 2026-12-15 — decisions of record

A record of decisions, moved out of `CLAUDE.md` on 2026-12-17. It is history: where a later record or the code disagrees, the later one wins.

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
