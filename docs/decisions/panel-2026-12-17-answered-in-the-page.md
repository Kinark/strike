# Answered in the page, 2026-12-17: decisions of record

Igor: "Why can't I reply to support cases right in the panel", then "implement that and
every other missing write route/op/path/req". No live write was sent: everything below
was driven on the fake-wire demo and in the unit tests. What rests on the published
spec or on an assumption is marked.

## What was missing

A dry run over all 5,219 routes found what could not be sent or was not offered:

- A reply to a support case: the route was in the map, the plain pages only said where
  to paste the draft.
- A document Stripe asks for: the plain page linked to the raw upload form and to the
  Dashboard. Nothing put the uploaded file where the request wanted it.
- A field the route map does not list (a person's date of birth, a document's side):
  drawn disabled, "This one can only be changed in the Stripe Dashboard."
- A person with something missing, in the check-up: a link to the Dashboard.
- Seven gateway write addresses captured without their document, and the gateway's own
  two addresses: refused, with no way to pass a document from the panel.
- Four Dashboard `POST`s outside `/v1`, `/ajax` and the gateway: filed as pages, never
  built.
- The 27 Dashboard pages (`GET`, HTML): refused as "not an API call".

## Decisions

- **A reply is one engine call.** `engine.reply(case, text)` sends
  `POST /ajax/support/copilot/support_conversations/{support_conversation}` with
  `message`. The capture (2/13) shows Stripe storing the message with its line breaks
  collapsed, so `cases.reply_text` joins paragraphs with ` ¶ ` and lines with a space
  before the panel sends. An agent's `call` sends its value as given.
- **A sent reply is shown at once and marked.** The capture also shows the new message
  missing from the response and from an immediate re-read. The engine keeps what it
  sent per case, and `cases.analyse` adds it to the case as `pending` until a message
  of the owner's dated no earlier than five minutes before the send starts with the
  same 60 characters. The page draws it as a dashed bubble that says "sent from here,
  not in Stripe's copy yet". It is kept in the server's memory only: a restart before
  Stripe shows it loses the mark, not the message.
- **Every read case has a reply box**, not only the one the draft is for. The draft
  still goes in one case; the other boxes start empty. A box is never refilled with the
  draft while a reply is pending, so the same text is not sent twice by habit.
- **A refusal keeps the text.** The box is emptied only when Stripe accepted the
  message. The status line under the button says what happened and takes focus.
- **A document is picked, uploaded and attached in one press.** `engine.attach` uploads
  with the purpose `requirements.upload_purpose` gives the requirement, then writes the
  file id into `requirements.file_field`: `…[document]` becomes `…[document][front]`, a
  `…[files]` slot is a list. It stops after a failed upload and says which of the two
  steps failed. The field names come from the published spec, not from a capture.
- **A field the map lacks is offered and sent.** `forms.normalize` already passed
  unknown names through; the page no longer disables them. One note per request says
  Stripe may refuse it. An unmapped field is sent only once the owner changed it.
- **The check-up's person gaps carry their fields** (name, date of birth, address,
  email, phone, id number, title), and an unverified identity or business carries the
  document it takes, so both are fixed in place.
- **A gateway address without a document takes the caller's.** `document=` for agents,
  a "GraphQL document" field in the panel's raw form. The operation name is read from
  the document. Without one the call is refused before anything is sent: there is
  nothing to send.
- **The four other Dashboard `POST`s are writes**, sent form-encoded with cookie + csrf
  and no `Authorization`. Neither their body shape nor their auth was captured: both
  are assumed, and the README says so.
- **Dashboard pages are called like reads.** They answer HTML; the answer is stored as
  text. The panel lists them and does not read them.
- **A support-only requirement points at the case reply.** A risk review has no field;
  the plain page and `prepare` now name the reply as the way to answer it.

## Not done

- Adding a person, adding a bank account and accepting the terms still only link to the
  Dashboard from the plain pages. Each has a route the raw form sends.
- The complaint to an outside body is still copied and pasted: there is nowhere to send
  it from here.

## Measured (fake wire, Chrome through agent-browser)

- Reply from the draft's case, from a closed case and from the list page: one request
  each, the pending bubble appears, the box is emptied, focus on the status line. A
  refused reply (404) keeps the text and shows Stripe's words.
- "Send the document": two requests (the upload, then the person write), receipt
  "Attached", no id on the plain page.
- A date of birth (three unmapped fields): one request, receipt "Sent".
- The raw form for a document-less operation, for `POST /graphql` and for a
  conversations route: drawn and sent.
- 1440 and 390 px, light and dark: no sideways overflow, no console error.
- Dry run: 5,218 routes build (7 need `document=`); the upload needs a file.
- Tests: 441 engine, 44 page, 26 panel-server.

## Not verified

- No live write. The reply route's behaviour on a closed case and the time Stripe takes
  to show a message are unknown.
- Safari and Firefox.
- A retried reply or upload can land twice (writes retry like reads since the same
  day's `writes-without-gates` record). The panel's answer to that came the same day:
  `panel-2026-12-17-repeats-ask-first.md`.
