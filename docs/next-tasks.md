# Next tasks

Ordered. Each one says what is decided and what is not.

1. ~~Gateway mutations sendable from the panel~~ — done 2026-12-16 for the agents and
   the panel alike. Since 2026-12-17 every captured mutation is sent when called;
   `strike/verified.py` only adds checked documents and their undo. **Next**: grow it
   where a captured document is unclear about what it changes.
2. **The first live write through the new panel.** It is prepared: `POST /v1/account`
   `metadata[strike_panel_check]=1`, then the same key emptied to clear it. Since
   2026-12-17 nothing gates it: a write is sent when called, no confirmation.
3. ~~A private id fragment in the public data~~ — done 2026-12-15 (Igor: "fix any and
   everything"), wider than the person id: see "Audit, 2026-12-15". The old history
   that still held them is gone: the repo restarted from one root commit the same day
   (see "A fresh history"). Before any push, sweep again:
   `git ls-files -z | xargs -0 python3 -I tools/gate.py`.
4. **Panel gaps known today**:
   - No live send yet (task 2).
   - No live screen-reader pass: axe is clean in WebKit and Chrome, and the
     accessibility tree has been read, but VoiceOver needs Igor at the machine.
   - Safari the app has not been driven (WebKit through Playwright has).
   - Only one real account is configured (two fake ones were driven).
   - The Safari cookie reader is exercised by the suite, not by the panel.
5. **Left on the account from the 2026-12-12 incident** (unchanged, all awaiting Igor's
   per-item go-ahead): see the last bullet of Goal 1.
6. ~~The transport resends writes~~ — done 2026-12-14 (sent once), reversed 2026-12-17:
   writes retry like reads (docs/decisions/writes-without-gates-2026-12-17.md). Kept here
   so the numbering stays stable.
7. **Person-update routes lack the published params**: `POST /v1/accounts/{account}/
   persons/{person}` and `POST /v1/account/persons/{person}` carry only captured fields,
   so `verification[document][front]` and the rest have no form field and no link.
   Merging published params into these lap records is the same move `POST /v1/files`
   got, but for routes the lap already describes in part, so decide the merge rule first.
   Since 2026-12-17 the engine sends these fields anyway (`requirements.file_field`, the
   person gaps in `checkup`), and the panel marks them "Stripe may refuse this". The
   merge is still open: it would turn that note into a described field.
8. **Before publishing** — published 2026-12-16 at github.com/Kinark/strike (public),
   by Igor's order: the terms question was his call and he made it. Pre-push checks, all
   green: the gate over every tracked file and every commit message (the only message
   hits are the `Co-Authored-By` trailers), no `local/` or foundation file tracked, the
   fresh GitHub clone gates clean. Still his call, left as-is: the `LICENSE` copyright
   line ("the strike authors") and the commit author name the gate flags (see "A fresh
   history").

9. **The plain layer for agents**: `cases`, `checkup`, `situation` and `recourse` live
   in the engine, and only the panel reads them. A `look "situation"` address (and
   `look "cases"`) would give agents the same reading. Not done on 2026-12-16 because
   the MCP tool list sits at its byte cap; decide what to cut first.
10. **The plain panel's gaps**: Firefox, WebKit, axe and a screen-reader pass; more
    countries' outside bodies, each read from its own site; other languages.
    ~~A send through the fixer, replying to a case from the panel~~: done 2026-12-17
    on the fake wire (docs/decisions/panel-2026-12-17-answered-in-the-page.md).
11. **What the 2026-12-17 sends still rest on** (none was sent live):
    - The case reply: whether a closed case takes one, and how long Stripe's copy
      takes to show it. A reply is remembered in the server's memory only, so the
      "sent from here" mark is lost when the panel restarts before Stripe shows it.
    - `verification[document][front]` and `…[files]` come from the published spec,
      not a capture.
    - The four Dashboard `POST`s outside `/v1`, `/ajax` and the gateway: body shape
      and auth are assumed.
    - Three things still only link to the Dashboard from the plain pages: adding a
      person, adding a bank account, accepting the terms. Each has a route in the map
      (the raw form sends it); none has a plain form.
    - A retried reply or upload can land twice. The panel now shows the retry and
      lets the owner stop it, and asks before a repeat
      (docs/decisions/panel-2026-12-17-repeats-ask-first.md). An attempt already on
      the wire still cannot be recalled, and an agent's `call` has neither.
