# Everything not done, 2026-12-16 — decisions of record

A record of decisions, moved out of `CLAUDE.md` on 2026-12-17. It is history: where a later record or the code disagrees, the later one wins.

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
