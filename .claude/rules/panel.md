---
paths:
  - "panel/**"
  - ".interface-design/**"
---

# Panel rules

- **Plain pages first, raw data under the hood.** The plain pages (`home`, `fix`, `cases`,
  `outside`) never show a route, a status code or an id.
- **A finding states what the record shows and what it does to the owner, never why Stripe
  does it.** Every claim carries the counts and dates it rests on.
- **Opening a page reads nothing.** A read is a click. The one exception is the first
  check on a fresh start.
- **The panel has no logic of its own.** What to say is decided in `agent-suite/strike/`
  (`cases`, `checkup`, `situation`, `recourse`, `plain`). The page draws
  `GET /api/situation`.
- **A change is sent when the owner presses its button.** No switch, no confirm. The
  review still shows what Stripe has now and what it will become, and the receipt.
- **The one question is before a repeat.** The same thing sent in the last ten minutes
  asks before it goes again, in the engine's words (`receipt.repeat.says`). A send that
  takes over 2.5 s says what it is doing and which attempt it is on, with "Stop waiting".
  Every send goes through `ui/sending.js`; never call `write`, `reply`, `upload` or
  `attach` around it.
- **"Stopped" never means "not sent"** unless nothing had left. Say which.
- **What Stripe asks for is answered in the page.** A field, a document (picked, uploaded
  and attached in one press) and a message in a support case are all sent from the plain
  pages. A field the map does not list is offered too, with a note that Stripe may refuse
  it. A link to the Stripe Dashboard is the alternative, never the only way, except for
  the three things the engine has no call for yet (`panel/README.md`, "Not there yet").
- **A reply the owner sent is shown at once, marked as not in Stripe's copy yet.** Stripe
  shows it late, so the engine remembers it (`engine.reply`); the page never pretends
  Stripe has confirmed it and never refills the box while one is pending.
- **No dependencies, no bundler, no `innerHTML`.** The CSP allows no inline style: set
  styles through CSSOM. Links out are `https:` or `mailto:` only (`routes.outsideLink`).
- **Values live in `css/tokens.css` only.** Follow `.interface-design/system.md`.
- **A page with an editor or a draft open is never redrawn under the owner.**
- **Check with** `pnpm --filter @strike/panel check` and `build`, then drive the change in
  a real browser: no console errors, no horizontal overflow at 390 px, light and dark.
- Update `panel/README.md` in the same change.

Records: `docs/decisions/panel-2026-12-17-repeats-ask-first.md` (the repeat question, the
watched send), `panel-2026-12-17-answered-in-the-page.md` (replies, documents and
every other missing send), `panel-2026-12-17-one-screen.md` (the layout: rows that open one at
a time, side by side, a fact said once), `panel-2026-12-16-plain.md` (today's panel), then the older
`panel-*.md` files for the write path, uploads and verified mutations.
