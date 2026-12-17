# A fresh history, 2026-12-15 — decisions of record

A record of decisions, moved out of `CLAUDE.md` on 2026-12-17. It is history: where a later record or the code disagrees, the later one wins.

Igor, on the old history (27 commits, every one authored with a personal address, the
old outputs holding real object ids, the SRC account's name and an account-id fragment):
"overwrite the git history and clean it up from ignored files and personal info", then
"fuck the history, trash everything and simply start a new git". Done that way: the old
`.git` was archived outside the repo (0700, in `/tmp`, so it dies on reboot), removed,
and the tree was committed as one root commit. The repo-local `user.email` is the
owner's GitHub noreply address, so no personal mailbox is in the commit metadata; the
author name is the owner's full name, and the gate flags both (the surname is a private
term). Keeping them is Igor's call (`git config user.name …` then `git commit --amend
--reset-author` changes them). No remote existed, so nothing was pushed or overwritten
anywhere else. The archive of the old `.git` holds the old ids; delete it with
`rm -rf /tmp/strike-old-git` once it is not needed (a reboot also clears it).

- **`.gitignore`, rewritten before the commit**: the foundation (`/foundation-resources`,
  no trailing slash, so a symlink is covered too), every `local/` directory (configs,
  memory, details, the private terms file), session files, `.env*` except
  `.env.example`, keys and certificates, `.claude/settings.local.json` and worktrees,
  interpreter and tool caches, logs, and OS litter. Checked with the user's global
  excludes off: no tracked file is ignored, 17 planted private paths are ignored, and 9
  lookalikes that must ship (`config.example.json`, `catalog.jsonl`, `probe_overlay.json`,
  `.env.example`, `.claude/settings.json`, …) are not.
- **What the commit was checked against**: every file it holds (602) swept by
  `tools/gate.py` with the private terms (0 hits), plus a hand grep for the account
  holder's handle and surname, local hostnames and the absolute repo path (none). The
  private terms file holds the household's names, address, phone numbers, the business
  names and the SRC account, taken from the account's own answers by a script that never
  printed them. It does not hold the owner's first name: he signs this file.
- **The gate passed what it did not read, until the same day.** `tools/gate.py`
  returned 0 for a symlink, stdin or a pipe named on its command line, without reading
  it, so the first check of the root commit's message (piped to `/dev/stdin`, a
  symlink) proved nothing. Now a named path is swept whatever it is (a symlink as its
  link text and its target, `-` as stdin, a pipe read through), and a symlink met in a
  walk is swept as its link text, which is what git commits, and is not followed; a
  FIFO or socket in a walk is named on stderr as not swept. Tested on a planted value
  each way. Re-run: the message's one hit is the attribution trailer, and every
  tracked file still sweeps clean (the tree has no symlinks, so the file sweep was
  never affected).
- **The gate got fast** (the build had gone from 9 s to 26 s with the wider rules: four
  stages each re-swept all of `agent-suite/data`, 21.8 MB, line by line). A profile
  showed three costs: decoding 180k base64 candidates (37,676 unique — now cached), a
  per-line, per-term substring loop, and one case-insensitive alternation over the text
  (1.6 s for 21.8 MB; now `str.find` plus the token-boundary test decides whether the
  term pattern runs at all). `gate_text` checks a file whole and splits it into lines
  only to say where a hit is (`csrf[^ \n]*=` keeps the per-line meaning, and no other
  rule crosses a line break; the result is the same as per line, test-planted).
  `gate()` takes a file as well as a directory: it once yielded nothing for a file.
  **Each stage now gates the text it is about to write, before writing it**: a leak
  fails the build with the old file in place, where before the leaking file was written
  first and gated after. `test_build` still sweeps the whole data directory at the end.
  Build 26 s → 10.6 s, two builds byte-identical (480 files).
