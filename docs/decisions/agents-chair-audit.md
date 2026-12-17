# Agent's-chair audit, 2026-12-15 — decisions of record

A record of decisions, moved out of `CLAUDE.md` on 2026-12-17. It is history: where a later record or the code disagrees, the later one wins.

Igor, with the plugin installed: "do the same audit+fix+improve, now from an agent's own
perspective". Method: real tasks through the five verbs on the live account (reads only;
one `POST /v1/account` `dry_run` preview, never confirmed), each friction point fixed in
the engine so every front end gets it, then re-driven live in-process. The panel stays
parked.

- **Handles are never reused.** The response store lives in `/tmp` and the journal does
  not, so after a reboot or a new session directory new answers restarted at `r1` while
  `recent` and `find` still cited the old `r1…r52`. `look "r37"` then opened a different
  answer from the one `find` named. Now `ResponseStore(floor=Memory.max_handle)` numbers
  after the highest handle the journal knows. A citation whose body is no longer stored
  says `gone`; `look "recent"` lists the stored answers one by one and groups the gone
  ones by route ("no longer stored (N) — call again").
- **Every spelling of a route resolves** (`catalog.match`): a concrete path
  (`GET /v1/payouts/po_…` → `{payout}`, the id merged into `args`; a conflicting id is
  refused), a Dashboard or files URL, a query string or trailing slash, any method case,
  a case-folded op name, a path with no method (its one read; several reads → "say
  which"). Literal segments beat placeholders. A miss names the nearest routes
  (`difflib`, cutoff 0.8) and a `find` to run; the old text sent agents to "the search
  tool", which no longer exists. `look` opens the card of a matched spelling. A missing
  path id is refused with the list route that holds the ids and the `each=` that reads
  them all.
- **List answers read as rows** (`shape._table`): the largest list of objects within
  three levels (GraphQL `edges[].node` unwrapped) becomes aligned rows of the columns
  that tell rows apart. Values every row shares print once ("every row: status failed ·
  …"), and epoch fields print as dates. The rows that did not fit get a copyable address
  (`look "r64.data[27:]"`); a slice keeps its list indexes. Before, a list showed one
  exemplar row and spent the budget on its nested bank account. A list under 60% of the
  answer stays an outline. Objects with more than 24 keys show every top-level key before
  any nesting: a payout's `status` and `failure_code` were hidden behind "+23 keys".
  `grep=` folds the same value at the same path into one line `× N` (`r10` grep: 95
  lines → 18). Live: 30 payouts in 1,481 characters, 1.6 ms. After the MCP reconnect,
  minor columns (unranked, `COL_RANK` < `SHED_BELOW` 70: foreign ids, descriptions) give
  way to rows until 8 fit, never below three columns: 10 payouts showed 4 rows and then 8.
- **Liveness, corrected again.** Audit 1's "any test signal wins" made `start/keys` report
  three CRITICAL sandbox answers: a live key list also holds the account's test keys. A
  list is now test only when every item with a mode is test. Live `start/keys`: 5 × 200
  live, nothing flagged. An answer with no mode field reads `sent live, answer unmarked`
  (it said "no liveness marker", which sounded like a fault).
- **Secrets are shown redacted** (`shape.redact`, applied by a decorator on `look`, `call`
  and `keep`): `sk_`/`rk_`/`uk_`/`ek_` live and test keys, `whsec_`, and `…_secret_…`
  client secrets keep their prefix and last four characters, the form Stripe's own
  `secret_redacted` uses. Publishable keys are left alone. The output says how many values
  it redacted. The stored answer and `keep save=` keep them whole. Before, `look r70 grep=`
  printed full test secret keys into the transcript. A sweep of 26,095 card renders found
  0 false redactions. Test fixtures build fake keys at run time, because a literal one
  fails the gate.
- **Findings an agent can act on**:
  - Bare flag keys get their subject (`paused` → "Payouts paused").
  - Failed objects carry their own `failure_code` and Stripe's message. The payout
    advice said "the bank refused it"; the real code was `insufficient_funds`.
  - `disabled_reason`s group by family (the `compliance_disabled_for:cps_…` variants
    are one finding), and severity follows scope: anything account-level, or past-due,
    is critical; a capability that is pending or unsupported is medium. Live: 7 CRITICAL
    findings for minor payment methods became 3 real ones.
  - The same finding across several answers is shown once, with `also:` addresses:
    live attention 28 → 24, `start/money` 16 places → one finding. The answer naming
    the most objects leads, whatever the read order. Before that fix, three payout
    lists (10, 13 and 16 failed) stayed three findings because the shortest was
    newest (seen through the reconnected server).
  - Every date reads `by 2026-12-11 (UTC, 4 days ago)`. `requirements` printed raw
    epochs.
  - Advice for an errored bank account or card points at the external accounts read.
  - Text cut to length says so.
- **Errors**: a gateway validation error lists every required `$variable` not passed, and
  the card that types them. The regex had missed the gateway's `Variable 'x'` spelling.
  A failed `each=` item prints Stripe's message, not a bare status. The MCP tool
  description's example op is `PayoutStatusCountsQuery`, which needs no variables.
  `AccountStatusQuery` needs five, and was the example agents copied.
- **Smaller**:
  - Kind labels lost their echo (`read · read`, `write WRITE`).
  - A form-encoded write preview shows its body decoded, one field per line.
  - `find` gained curated aliases (`GET /v1/balance`: "how much money", "available
    balance"; `GET /ajax/users`: "who can log in", "who has access"; the
    verification-requirements read: "what stripe needs").
  - Write verbs gained invite, reply, attach and reactivate.
- **Ranking, scored honestly**: a new agent set (18 queries, written before the change)
  went 67/78% → 83/89% (rank-1/top-3; no longer blind after tuning). A second set (15),
  written after the change and scored once: 87/93%. The other sets: dev 100/100, holdout
  80/84 → 84/88, check 92/96 → 92/100, final 90/100 (unchanged). Remaining misses: "what
  does stripe need from me", "people with dashboard access", "invite a user" (#3). Of the
  two misses recorded since 12-12, "who can log in to this account" now ranks
  `GET /ajax/users` first, and "how much money do i have" ranks `GET /v1/balance` second,
  behind the money-management balance summary, a fair answer.
- **Guide and docs**: the handshake guide (1,517 characters, cap 1,600) and the skill teach
  route spellings, rows and slices, `gone` handles, and redaction. The suite README
  says the same.
- **Tests**: new `agent-suite/tests/test_agent.py` (33, no wire: handles, route spellings,
  answers, findings, tables, the keys branch). It was mutation-checked: removing the
  handle floor, the tables, the redaction, the new liveness rule, the column shedding or
  the largest-first fold each fails it. `test_account` 58 (+1: reason families and scope
  severity). Suite total 325 (69 + 79 + 58 + 55 + 31 + 33); portal 20, panel 15. Pyright 0 errors. `pnpm build`/`check` green;
  gate clean over the output, engine, tests and skill.
- **Verified live, reads only**, in-process on the new code: start/money (17 × 200, 6.0 s)
  and start/keys (5 × 200 live, 2.0 s). Also the key list (redacted, nothing raw), a
  full Dashboard URL (rows), `/v1/balance` with no method, and the near miss
  `GET /v1/balances` (names `GET /v1/balance`). A missing payout id was refused with the
  list route. Then again through the reconnected MCP server: start/keys 5 × 200 live
  with nothing flagged, a URL call as rows, `look "r77.data[4:]"`, a secrets grep (33
  matches, 3 values redacted, nothing raw), the missing-id refusal, the `GET /v1/balances`
  near miss, `find "who can log in…"` → `GET /ajax/users` #1, and `AccountStatusQuery`'s
  five missing variables named. **No write was sent.**
