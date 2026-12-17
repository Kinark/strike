# The panel, written 2026-12-15 — decisions of record

A record of decisions, moved out of `CLAUDE.md` on 2026-12-17. It is history: where a later record or the code disagrees, the later one wins.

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
