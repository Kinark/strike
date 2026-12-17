# Writes without gates (2026-12-17)

Igor: "ditch every \"non write\" rule from everywhere here. No confirmations".

## What went

- **The opt-in.** `allow_writes` (config, agents) and `--allow-writes` (panel) are gone,
  with the read-only mode they guarded and its 403.
- **The confirm.** No preview-then-confirm step. An agent's `call` on a write sends it
  (`dry_run=true` still only shows it); `confirm` is gone from the MCP tool, the CLI and
  `prepare`'s output. The panel's button sends the change and opens on the receipt;
  `/api/confirm` and `/api/discard` are replaced by `/api/write`.
- **The interlock.** The transport no longer refuses a write that a confirm did not arm
  (`armed`, `wire_key` removed). A query route no longer refuses a mutation document.
- **Defusing.** A gateway mutation is sent with its captured document, or with one the
  caller passes. `verified.py` stays, as checked documents with their undo, not as a gate.
- **The rules.** CLAUDE.md hard rules 5 (a live write only on Igor's order), 8's read-only
  default, 9's preview and confirm and 10 (mutations never replayed) are gone; the rest
  are renumbered. `.claude/rules/panel.md` and `engine.md`, the READMEs, the skill, the
  plugin descriptions, `docs/background.md`, the design system and the portal copy say
  the same.

## Then the rest (same day)

Igor: "ditch those remaining rules as well". Gone with them:

- **Sent once, never resent; "unsure".** A write retries on 429, 5xx and timeout like a
  read. The `unsure` field, the `UNSURE:` line and the panel's Unsure stamp are removed; a
  write that never answered is recorded with status 0 and shown as Failed.
- **Only what differs.** A write sends every value given. The live object is still read
  beside it, to show what changes and what was already live.
- **The SRC account and "an account merely seen".** No longer hard rules. The SRC account's
  name stays in the private terms list: rule 1 still scrubs it from what is committed.
- **Session routes.** Callable like any route on their transport. A scan still skips them,
  since one signs the scan out mid-sweep.
- **Third-party hosts.** Callable, sent to their own host by `Transport.outside()` with no
  cookie, key or csrf: Stripe's credentials still go only to Stripe (rule 4). Scans skip
  them too.
- **The probe census.** `tools/probe_routes.py` replays gateway mutations with their
  captured document; `tools/probe_learn.py` refires DELETEs and mutations.

What remains is rule 1 to 4 (public repo, foundation, gate, secrets), and what has no wire:
a Dashboard page answers HTML, and the gateway's own address has no document.

## Checks

`cd agent-suite && pnpm test` (all nine files), `pnpm --filter @strike/panel check` (44 page
tests, 23 server tests, lint, types). The rewritten tests pin the new contract: a write is
sent when called, every value; writes retry like reads; session and third-party routes
build (third-party with no credentials); an unlisted mutation goes out as captured.

Not verified: a live write (none was sent); the panel's send in a real browser against
the fake wire was not driven after this change.

## Later the same day

The panel asks one question after all, and only before a repeat: see
`panel-2026-12-17-repeats-ask-first.md`. Agents' calls are unchanged.
