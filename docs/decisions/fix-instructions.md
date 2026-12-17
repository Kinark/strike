# Fix instructions — built 2026-12-14

A record of decisions, moved out of `CLAUDE.md` on 2026-12-17. It is history: where a later record or the code disagrees, the later one wins.

Igor asked whether the suite has fix instructions or handles problems itself. The
answer was: errors in the tool itself mostly yes, problems on the account no. I proposed
four changes, and Igor said "DO IIIIITT!!!!" to all four. Engine-side, so the panel and
agents read the same advice.

- **A next step on every finding** (`strike/remedies.py`, pure): each signal from
  `signals.scan` now carries `fix: {why, steps, next}`. `why` is the usual cause in
  plain words, taken from the published meanings: every `disabled_reason` value of
  the 2026-11-18 spec (22 values across account and capability) and the
  requirement-error code families (105 codes, by prefix, so the largest family speaks
  first). Plus two seen live and not published: `risk_block` and
  `compliance_disabled_for:cps_…`. `steps` are verb + address (`look "requirements"`,
  `call "GET /ajax/banking/payouts_paused"`, a write always named with
  `dry_run=true`). `next` renders them ready to pass on, with the finding's own ids
  filled in (`args={"payout": "po_…"}`, or `each=` for up to 5, then "+N more"). A step
  that repeats the read the finding came from is dropped. `look "attention"` prints
  `why:` and `next:` under each finding, and `fix: as for "…"` when the advice was
  already given in that view. `call "start"` prints `next:` under its findings. The
  panel shows `why` on the overview and `Next:` links on a route's findings (a link
  only for steps the panel has a page for). Test-pinned: every route a step names
  exists and a write step names a write, every published reason is explained, every
  scanner rule gets advice.
- **A scanner fix found on the way**: `previous_attributes` (an event's record of what
  the object *was*) is no longer scanned, so old requirements no longer show up as
  current findings. Live: 64 → 57 findings over the same 112 stored answers. Task due
  dates render as days.
- **`call "prepare"`** (`strike/prepare.py`, pure, plus `Tools._prepare`): previews the
  writes that answer the open requirements (past due, currently due, eventually due) and
  sends nothing. Values come from the saved details first (`vault.py`, the panel's
  "Your details"), then from runnable REST reads that hold the field by name
  (links.json; ≤2 sources per field, ≤8 reads, fresh reads reused for 5 min).
  Guards, each a reason the user reads: name-matched values fill only business fields
  (`company[…]`, `business_profile[…]`) of `POST /v1/account`. The link data would fill
  a person's home address from the business address, and the test proves that cannot
  happen. A person's own details come only from the saved details, and only for the
  account's individual or the person marked representative. Never filled: bank details,
  terms acceptance, documents (the upload is named), a value Stripe refused (its error
  advice is shown), a role nobody fills yet, and risk reviews. With `allow_writes`
  each write is dry-run through `call` itself, so the printed
  `call … args={…} confirm=true` matches the stored preview. Read-only, the engine
  previews with no token and says so. Disagreeing sources are both shown. Live on the
  real account (2026-12-14): the one open requirement is a risk review, so 0 writes,
  listed with its route (0.03 s warm, 4.1 s cold).
- **Errors that say what to do**: a failed `call` (≥400, or a gateway answer with
  `errors` and no `data`) prints Stripe's own error. `error` shows code · param —
  message. `param` says whether the route takes it, with type and required. `value`
  says where it may already be (links values, or the list/create route of its id).
  `vars` lists a gateway's missing `$variables`. Then `next`. A 403 names the route's
  permission (`perms`) and `GET /ajax/users`. A 404 on an item route names its list
  route (`resource_missing` drops "or not routed"). Live: a bad payout id → `call
  "GET /v1/payouts" lists the ids`; `limit=lots` → `parameter_invalid_integer · limit`.
  `session.WrongUser`: when the browser is logged in as someone else, the error names
  who is logged in, the `expected_email` setting and the config file (with `~`, the
  expected value never echoed), and **no login wall opens** (logging in again would not
  help). A dead login still walls. Verified live with a throwaway config in /tmp.
- **A write is sent once** (Next task 6, done on Igor's go-ahead): `Transport.call`
  retries a 5xx or a timeout only for reads (`resend_ok = not writes`; `MAX_ATTEMPTS`
  is unchanged at 3). A write that answered 5xx returns `unsure` ("sent once, not
  resent: it may have landed; read the object it edits"). On a timeout it raises
  `TransportError(unsure=True)`. A 401 or login redirect is still resent once with a
  fresh session (refused before processing), and a gateway query is a read. Carried
  through: `Engine.confirm` → `unsure`, `call` prints `UNSURE:` and the twin read to
  check, and the panel's 502 JSON has `unsure`, so its review says "it may have
  landed" instead of "Not sent". The engine's read-only messages now name the switch
  of the front end that asked (panel `--allow-writes`, agents `allow_writes`).
- **Numbers**: tool list 5,893 bytes (cap 6,000), handshake guide 1,416 chars (cap
  1,600). Live `look "attention"` (57 findings, limit 40) is 12.7 KB, of which advice
  is 4.9 KB. `limit=10` is 3.4 KB. Tests: 276 Python (68 + 79 + 57 + 49 + 23 in the
  new `tests/test_fix.py`), panel JS 15, portal 16. `test_fix` caught a deliberately
  removed person guard (2 failures), so it is not a restatement. `pnpm build` green,
  gate clean over output, engine source and tests; pyright clean on the new modules
  (the old `signals.py` `STATUS_BY_OBJECT.get` error remains, untouched). Panel in
  Chrome, read-only on the live session: overview shows `why`, a route's findings show
  `Next:` links that open their routes, zero console errors, no overflow at 390 px.
  **No write was sent.**
