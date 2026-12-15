#!/usr/bin/env python3
"""The scrub gate as a command: prove it on planted values, then sweep paths.

    python3 -I tools/gate.py public agent-suite/data agent-suite/strike agent-suite/tests
    git log -1 --format=%B | python3 -I tools/gate.py -

The rules are build_portal's (`leaks`: GATE_RE, object ids, ids hidden in
base64, and the private terms file), the one definition the builds use.
`grep -E` cannot state them, so this is the gate to run by hand; CLAUDE.md
cites it. A private term is reported as `<private term>`, never echoed.
Without the private terms file (tools/local/private-terms.txt, or
$STRIKE_PRIVATE_TERMS) the sweep runs on the shape rules alone and says so.

Directories are walked (.git, node_modules and __pycache__ skipped: a .pyc
embeds the absolute path it was compiled from and never ships). A symlink in
a walk is swept as its link text, which is what git commits, and is not
followed; a symlink named on the command line is swept as both. Files are
read as UTF-8 with bad bytes replaced, so a binary cannot hide a match.

Exit: 0 clean, 1 a leak (each hit printed as path:line: match), 2 usage or a
failed self-test.
"""
from __future__ import annotations

import contextlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_portal as bp  # noqa: E402  (sibling module; -I drops the script dir)

SKIP_DIRS = {".git", "node_modules", "__pycache__"}


def sweep_file(path: str, hits: list[str]) -> None:
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError as exc:
        hits.append(f"{path}: unreadable ({exc.strerror}), so not proven clean")
        return
    hits += bp.gate_text(text, path, require_terms=False)


def sweep_link(path: str, hits: list[str]) -> None:
    # git commits a symlink as its target text, so the text is what ships
    try:
        target = os.readlink(path)
    except OSError as exc:
        hits.append(f"{path}: unreadable link ({exc.strerror}), so not proven clean")
        return
    hits += bp.gate_text(target, f"{path} (link text)", require_terms=False)


def walk(top: str, hits: list[str]) -> None:
    for dirpath, dirs, files in os.walk(top):
        for d in [d for d in dirs if os.path.islink(os.path.join(dirpath, d))]:
            sweep_link(os.path.join(dirpath, d), hits)  # not entered: it may leave the tree
        dirs[:] = sorted(d for d in dirs
                         if d not in SKIP_DIRS and not os.path.islink(os.path.join(dirpath, d)))
        for fn in sorted(files):
            fp = os.path.join(dirpath, fn)
            if os.path.islink(fp):
                sweep_link(fp, hits)
            elif os.path.isfile(fp):
                sweep_file(fp, hits)
            else:  # a FIFO or socket would block or fail; git cannot commit one anyway
                print(f"gate: {fp}: not a regular file, not swept", file=sys.stderr)


def sweep(path: str, hits: list[str]) -> None:
    """A path named on the command line is swept whatever it is: a link's
    text and what it points at, a directory's tree, or the bytes of a
    file, pipe or device (`-` is stdin)."""
    if path == "-":
        text = sys.stdin.buffer.read().decode("utf-8", errors="replace")
        hits += bp.gate_text(text, "<stdin>", require_terms=False)
        return
    if os.path.islink(path):
        sweep_link(path, hits)
        if not os.path.exists(path):
            print(f"gate: {path}: link target missing, only the link text swept", file=sys.stderr)
            return
    if os.path.isdir(path):
        walk(path, hits)
    else:
        sweep_file(path, hits)


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__.strip() if __doc__ else "usage: gate.py PATH…",
              file=sys.stdout if argv else sys.stderr)
        return 0 if argv else 2
    if argv.count("-") > 1:
        print("gate: stdin (-) can be swept once", file=sys.stderr)
        return 2
    missing = [p for p in argv if p != "-" and not os.path.lexists(p)]
    if missing:
        print(f"gate: no such path: {', '.join(missing)}", file=sys.stderr)
        return 2
    try:
        with contextlib.redirect_stdout(sys.stderr):  # stdout carries only hits
            bp.planted_leak_test()
    except SystemExit as exc:
        print(f"gate: self-test failed, nothing swept: {exc}", file=sys.stderr)
        return 2
    if bp.PRIVATE_TERMS is None:
        print(f"gate: no private terms file at {bp.PRIVATE_TERMS_FILE}; names, addresses "
              "and other listed values are not checked", file=sys.stderr)
    hits: list[str] = []
    for p in argv:
        sweep(p, hits)
    for h in hits:
        print(h)
    if hits:
        print(f"LEAK: {len(hits)} hit(s)", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
