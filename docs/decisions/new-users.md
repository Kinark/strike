# New users, 2026-12-15 — decisions of record

A record of decisions, moved out of `CLAUDE.md` on 2026-12-17. It is history: where a later record or the code disagrees, the later one wins.

Igor asked how the suite behaves for a new user getting logged in and having cookies
read. Seven problems were found by simulation (a real `Server` with the browser, Stripe and
`open` faked). Igor's answer: "fix them all".

- **The login page opened only after a 401.** A first call with no login answered at
  once with "log in first" and raised nothing, although the README and skill promised
  the login page. Now `fetcher` raises `LoginNeeded` for "no cookies" and "login
  expired", and `SessionManager.current(wall=True)` (the transport's call) waits on the
  login wall exactly like `refresh`. The Monitor heartbeat still never walls. Nothing
  waits when logging in would not help: `WrongUser`, `BrowserUnreadable` (Full Disk
  Access, Keychain denied, a browser never run, an unsupported platform) and an
  unreachable Stripe (`fetcher.Unreachable`: network or 5xx) answer at once. Only a
  timeout or a decline is remembered for the 60 s fail-fast; a cancelled call
  (`session.Cancelled`) is not.
- **Nobody was told during the wall, and every other tool waited behind it.** The wall
  logged to `mcp.log` only, and the MCP server ran tools one at a time, so `find` and
  `look` hung for up to 300 s. Now:
  - The wall speaks through a `ui` the front end hands in (`notify`, `ask`,
    `cancelled`; contract in `session.py`'s docstring).
  - The MCP server sends a progress note with a message on the call's token, a
    `notifications/message` (it declares `logging`, honours `logging/setLevel`), and a
    form elicitation ("log in …, then Accept"; empty schema). It asks only clients
    that declare form elicitation on 2025-06-18.
    - accept: fetch now; decline: stop with "nothing was called"; cancel or no
      answer: keep checking every 10 s.
    - An unanswered question is withdrawn with `notifications/cancelled` when the
      login lands.
  - Client responses (an `id` and no `method`) are routed to the waiting question and
    never answered; before, the server would have answered them with -32600.
  - Two worker lanes: `wire` (call, session, `look "requirements"`, which may re-read)
    and `local` (find, look, keep). A login wait no longer blocks the catalog.
  - A call cancelled by the client, or stdin closing, ends the wait.
  - The CLI prints the notes on stderr and never asks.
- **Measured**: Claude Code 2.1.346 in `-p` mode answers every elicitation with
  `cancel` at once (throwaway plugin, logged JSON-RPC). That is why "cancel" keeps
  polling instead of stopping. The interactive dialog has **not** been seen yet. CC
  also sends a `server/discover` request before `initialize`; it gets -32601, which CC
  accepts.
- **Config lived where a marketplace update deletes it.** `${CLAUDE_PLUGIN_ROOT}` is
  replaced on update, so `agent-suite/local/` was the wrong home for an installed
  plugin. Now:
  - The plugin has `userConfig` settings (`browser`, `account_id`,
    `expected_email`; strings, none required). `.mcp.json` passes them as
    `STRIKE_BROWSER`, `STRIKE_ACCOUNT_ID` and `STRIKE_EXPECTED_EMAIL`.
  - `config.load()` layers them over the file and tracks each key's origin (`file`,
    `env STRIKE_…`, `learned`, `default`) so errors name the right place to change.
    An empty value, or an unexpanded `${user_config…}`, counts as unset.
  - `$CLAUDE_PLUGIN_DATA/config.json` is read (third, after `$STRIKE_CONFIG` and the
    strike home), and state lives in `$CLAUDE_PLUGIN_DATA` unless a strike home exists
    or an older install already keeps `memory.json`/`identity.json` in
    `agent-suite/local/` (Igor's does, so nothing moved).
  - Measured with a throwaway plugin: an unset string setting arrives as `""`; an unset
    boolean with default false arrives as `"false"`. So `allow_writes` is **not** a
    plugin setting: unset and "no" cannot be told apart. Writes still need the file.
- **The account id and email were typed by hand**, and there was no way to start without
  a file. Now nothing is required:
  - The first login's email is trusted and remembered (trust on first use) in
    `identity.json` (0600, atomic, beside the memory). After that a different login is
    `WrongUser`, whose text names who is logged in and how to change the expectation:
    the file key, the plugin setting, or `session action=forget` for a learned one.
  - The account comes from `GET /ajax/current_user_retrieve` (cookie only; measured
    live): `fetcher.accounts` reads only the `token` ids and sandbox flags, never the
    names. Exactly one live account is used and learned. With several (Igor's login has
    two, one of them the off-limits account) or none, the call refuses, gives the count,
    never an id or a name, and says where to set it. `/ajax/preloaded` carries no account
    id (measured: `merchant` is `{}`).
  - `session action=forget` drops the saved session and the learned identity. A
    configured value stays. The panel needs an account and says how to get one (any
    suite call), exit 2.
- **Safari without Full Disk Access was an internal error** that told the "terminal" to
  get access, though the responsible app can be Claude or an editor. It is now
  `BrowserUnreadable`, naming the app from `__CFBundleIdentifier` (Terminal, iTerm,
  Ghostty, Warp, kitty, WezTerm, VS Code, Claude, else the bundle id) and the way out.
- **Chrome, Chromium, Brave, Edge, Arc and Vivaldi** (`fetcher.CHROMIUM`):
  - The cookie key comes from the Keychain (`/usr/bin/security find-generic-password -w`,
    which makes macOS ask the user; 120 s timeout). It is turned into a key with
    PBKDF2-SHA1 (`saltysalt`, 1003 rounds, 16 bytes) and held in memory only.
  - Values are decrypted with AES-128-CBC through CommonCrypto by `ctypes` (no
    dependency), with the `v10` prefix and, for DB version ≥ 24, the leading
    `sha256(host)` stripped.
  - Partitioned (`top_frame_site_key`) and expired cookies are skipped. Profiles are
    taken newest first.
  - The Keychain is asked only when a profile holds Stripe cookies. A key that
    decrypts nothing is dropped, so the next call asks again instead of failing for
    the process's life.
  - `browser: "auto"` (the new default) was the macOS default browser from the
    LaunchServices plist; Linux uses Firefox. Since "Which browser" (below) it finds
    the browser holding the Dashboard login, default first.
  - **Never run against Igor's Keychain.** It is tested on synthetic encrypted DBs
    only (`tests/test_login.py`).
- **macOS-only was unstated**: Linux reads Firefox (`~/.mozilla`, snap, flatpak) and
  opens the login with `xdg-open`; any other browser there, or any other OS, is
  `BrowserUnreadable` with that said. The README and skill state the matrix.
- **Tests**: `tests/test_login.py` (30, no wire). `tests/_guard.py` is imported first by
  every suite test module: it unsets the `STRIKE_*` settings and `CLAUDE_PLUGIN_DATA`,
  and replaces every cookie reader, the Keychain, `preloaded`, `accounts`, the default
  browser, the login page and `identity.json` with hard failures, so no test reaches the
  developer's browser or Stripe. A mutation check (the login page not opened; a client
  response not routed) fails two tests, so they are not restatements. Existing fakes
  moved to the new contract: `current(wall=False)`, `LoginNeeded` for a dead login.
- **Found on the way**: the gate's public-mail exemption was case-sensitive, so
  `A@Example.com` in a test was flagged as a private address. Domains are
  case-insensitive; the exemption is now `(?i:…)`, with `Ops@Example.COM` added to the
  self-test's lookalikes (17). Private addresses in any case are still caught. Build
  output unchanged.
- **Verified**: `pnpm check` green (suite 355 = 69 + 79 + 58 + 55 + 31 + 33 + 30, portal
  20, panel 15), `pnpm build` green with no drift in `public/` or `agent-suite/data`,
  the whole tree sweeps clean, pyright 0 errors (engine, server, CLI, tools),
  `claude plugin validate --strict` passes. Handshake guide 1,525 chars (cap 1,600, the
  login sentence included). Live, reads only:
  - Igor's config: `session` shows each value's origin; `GET /v1/account` answered
    200 live.
  - A throwaway config in `/tmp` (no account, no email, `STRIKE_HOME` in `/tmp`): the
    first call learned the email (`identity.json`, 0600) and refused with "2
    accounts", naming none.
  - Same config with `STRIKE_ACCOUNT_ID`: 200 live.
  - With `STRIKE_EXPECTED_EMAIL` set to another address: `WrongUser` naming the
    setting, and no browser opened.
  - `session forget` dropped the session and the learned email. The throwaway was
    removed.
  - **Not verified live**: the wall opening a real browser (Igor's Firefox login was
    not logged out on purpose), the elicitation dialog in an interactive Claude Code
    session, Chromium decryption against a real Keychain, Linux.
