---
paths:
  - "agent-suite/**"
---

# Engine and agent-suite rules

- **Logic lives here, pure and tested without a network**, so the panel, the MCP server
  and the CLI cannot disagree. `mcp/server.py` is protocol only; `cli.py` and it both
  call `strike/tools.py`.
- **Stdlib only, Python 3.9** (`/usr/bin/python3`): no newer syntax or stdlib.
- **Transport**: `/v1` Bearer + csrf; `/ajax` cookie + csrf; gateway cookie + the literal
  `STRIPE-V2-SIG`, never Bearer; a Dashboard path outside all three cookie + csrf and no
  `Authorization` (assumed, not measured). Every answer is liveness-checked. Credentials go only to
  the Dashboard and `transport.API_HOSTS`; a third-party route goes to its own host
  without them.
- **Writes** are sent when called (`dry_run` only shows one), every value as given, and
  retried on 429/5xx/timeout like reads. `engine.write(again=False)` is for a person at
  a button: it holds a repeat of the last ten minutes and returns `repeat`. The default
  sends. A retry wait goes through `transport._pause`, never `time.sleep`, so a
  `Watch` can stop it.
- **Gateway mutations send their captured document**; the hand-checked list in
  `strike/verified.py` sends its own checked document instead, undo named.
- **Every route builds.** A gateway address with no captured document takes the caller's
  (`document=`; the operation name is read from it) and is refused before sending without
  one. Dashboard pages are called like reads and answer HTML.
- **A case reply and a document have one path each**: `engine.reply` (text collapsed by
  `cases.reply_text`, remembered until Stripe's copy shows it) and `engine.attach` (upload,
  then the file id into `requirements.file_field`). Front ends call these, never the two
  routes by hand.
- **Session routes and third-party hosts are callable.** Scans skip them (a session
  route signs the scan out; a third-party host is not the account).
- **No secret in any output, log or stored file.** Stripe's own secrets in answers are
  shown redacted.
- **MCP surface is test-pinned**: five verbs (`find`, `look`, `call`, `keep`, `session`),
  tool list ≤ 6,000 bytes, handshake guide ≤ 1,600 characters. Every rendering has a
  character budget and says what it cut.
- **`agent-suite/data/` is generated.** Change `tools/` and run `pnpm build`.
- **After a ranking change**, the only honest number is a new query set scored once
  (`tests/nav_queries.py`).
- **Check with** `pnpm --filter @strike/agent-suite check`. Live: `call "GET /v1/account"`
  must answer 200 live.
- Update `agent-suite/README.md` and the skill in the same change.

Records: `docs/decisions/agent-suite.md`, `one-engine.md`, `fix-instructions.md`,
`agents-chair-audit.md`, `new-users.md`, `which-browser.md`.
