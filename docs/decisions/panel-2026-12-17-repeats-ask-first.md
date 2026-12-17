# Repeats ask first, 2026-12-17: decisions of record

Igor, on a retried or repeated send landing twice: "to avoid double sending, we can just
give a rich feedback to the user like \"r u sure?\" or \"you just did that\" or \"it's
still uploading wanna cancel?\"". No live write was sent: driven on the fake-wire demo
and in tests.

This narrows one line of `writes-without-gates-2026-12-17.md` ("no confirm"): the panel
now asks one question, and only before a repeat. Nothing else about that record changes.
A write still needs no switch, and an agent's `call` is sent as before.

## Decisions

- **"You just did that."** The engine remembers each send for ten minutes
  (`REPEAT_WINDOW_S`) by the request's own print: the route, every value and each
  file's SHA-256. A reply is printed after `cases.reply_text`, so the same words laid
  out differently are the same message. `engine.repeat` answers what became of it:
  `sent` (Stripe took it), `unknown` (no answer came, or a 5xx) or `sending` (still on
  its way). A 4xx or a 429 is a refusal: nothing landed, so it is not a repeat.
- **"R u sure?" is asked by the caller, decided by the engine.** `engine.write`,
  `reply` and `attach` take `again`. With `again=False` (the panel's buttons) a repeat
  is not sent: the receipt is `sent: false` with `repeat` and the sentence to show
  (`plain.repeat_says`: no route, status code or id). The page draws it with "Leave it"
  (focused, primary) and "Send it again", which sends with `again: true`. The default is
  `again=True`, so agents, tests and the engine's own callers send as before.
- **"It's still uploading, wanna cancel?"** `transport.Watch` records, for the thread
  that set it (`transport.watched`), which attempt a non-read request is on, why the
  last one was repeated (`no answer`, `busy`, `error`), how many such requests have
  begun (`stage`: an attach is two) and whether anything left for Stripe. The panel
  server runs every send under one, by a name the page gives it, and serves it at
  `GET /api/sending`. After 2.5 s the page shows the sentence, the seconds and "Stop
  waiting".
- **Stopping ends the attempts, not the one already out.** `Watch.stop()` forbids the
  next attempt and ends the wait before it at once (`transport._pause`). A request on
  the wire runs to its answer or its 30 s timeout: `urllib` gives no handle to cut it,
  and cutting it would not un-send it anyway. So the page stops waiting at once and
  says which it was: "Nothing was sent" or "It had already left, so it may still
  arrive". The send is then remembered as `unknown`, and pressing it again asks.
- **A stop can come before its send or after it.** `POST /api/cancel` for a name the
  server has not seen yet is kept and stops that send when it arrives; for one that
  already ended it answers `done`, and the page waits for the answer that is on its way
  instead of calling it stopped.
- **Closing the dialog during a send stops it too.** Before, the page stopped
  listening and the server kept retrying.
- **Typed words survive a redraw.** Found while driving the stop: the reply box was
  only protected while the cursor was in it, and after a stop or a refusal the focus is
  on the status line, so the next redraw emptied the box. A box with typed, unsent
  words (`data-dirty`) is now never redrawn, nor is a page with a send in flight or a
  question open.
- **No answer is not "Not sent".** After three attempts with no answer the reply box
  and the plain dialog now say it may or may not have arrived, without the route the
  engine's error names.

## Not done

- Agents get no repeat notice and no stop: `tools.call` does not go through
  `engine.write`. The tool already says what changed since the same request was last
  made.
- A 429's pause inside the shared pacer is not stoppable (it is a rate clock shared by
  every caller, capped at 60 s).
- The memory is per run of the panel: a restart forgets what was sent.
- An idempotency key would be the real cure for a retry landing twice. The Dashboard's
  routes were not captured using one, so none is sent.

## Measured (fake wire, Chrome through agent-browser, 1440 and 390 px, light and dark)

- Same reply twice: the second press sent nothing and asked; "Leave it" sent nothing,
  "Send it again" sent one more.
- A reply answered after 7 s: at 4 s "Still sending your message. 4 s" with "Stop
  waiting"; the answer then drew as before.
- A reply never answered: at 6 s "Stripe did not answer. Trying again: attempt 2 of
  3"; stopped there, one attempt on record instead of three, the words still in the
  box 7 s later, and the next press asked ("…may or may not have arrived").
- A document: "The file is still uploading", then "Stripe has the file. Attaching it is
  taking a while"; the same file again asked; stopped on its second attempt; the dialog
  closed mid-send ended after one attempt.
- Sideways overflow 0, no console error, buttons 34 px tall.
- Tests: 449 engine (8 new), 46 page (2 new), 28 panel-server (2 new, 2 changed).
  19 mutations of the new code, each failed a test (two only after the tests were
  tightened).

## Not verified

- Live Stripe; Safari and Firefox; a screen reader on the status line.
- How a real slow upload behaves: the fake delays the answer, it does not trickle bytes.
