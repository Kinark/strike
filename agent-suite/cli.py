#!/usr/bin/env python3
"""The agent-suite CLI: the MCP server's five verbs as one-shot commands for
clients and humans that don't speak MCP. Same class (strike/tools.py), same
gates, same session handling, same text.

    python3 -I agent-suite/cli.py look                       # the map
    python3 -I agent-suite/cli.py find "why are payouts paused"
    python3 -I agent-suite/cli.py find "" --within balances --only read,proven
    python3 -I agent-suite/cli.py look "GET /v1/payouts"     # a route card
    python3 -I agent-suite/cli.py look "POST /v1/account" --more params --grep address
    python3 -I agent-suite/cli.py call "GET /v1/payouts" --arg limit=3
    python3 -I agent-suite/cli.py look "r1.data[0]"          # inside the stored body
    python3 -I agent-suite/cli.py look r1 --grep 'failure|status'
    python3 -I agent-suite/cli.py keep "GET /v1/payouts" --note "status=failed filters"
    python3 -I agent-suite/cli.py keep "GET /v1/payouts" --name payouts-failed --arg status=failed
    python3 -I agent-suite/cli.py session            # who, which account, which browser
    python3 -I agent-suite/cli.py session forget     # drop the login strike learned

The raw-JSON commands stay for scripts: search, ask, get, groups, schema,
status, fetch-session, and `call --json` (reads and previews only: a write
is sent by the verb, which previews it against the live object and confirms
exactly that).

Read-only by default; writes need config opt-in, then --dry-run (the preview),
then --confirm with the same arguments. Exit 0 ok, 1 failure, 2 usage.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from strike import catalog as cat_mod        # noqa: E402
from strike import config as config_mod     # noqa: E402
from strike import session as sess_mod       # noqa: E402
from strike import transport as tr_mod       # noqa: E402
from strike import call_builder as cb_mod    # noqa: E402
from strike import semantic as sem_mod       # noqa: E402
from strike import tools as tools_mod        # noqa: E402


class Usage(Exception):
    """A command line that cannot be right: exit 2, with the usage line."""


def _kv(pairs: list[str]) -> dict:
    out = {}
    for p in pairs or []:
        if "=" not in p:
            raise Usage(f"--arg expects name=value, got {p!r}")
        k, v = p.split("=", 1)
        out[k] = _maybe_json(v)
    return out


def _files(pairs: list[str] | None) -> dict | None:
    """--file part=PATH: the path is taken as written (never JSON-typed)."""
    out = {}
    for p in pairs or []:
        k, sep, v = p.partition("=")
        if not sep or not k or not v:
            raise Usage(f"--file expects part=PATH, got {p!r}")
        out[k] = v
    return out or None


def _maybe_json(v: str):
    """--arg id=5 sends int 5; JSON scalars typed, else the raw string."""
    try:
        j = json.loads(v)
        if isinstance(j, (dict, list, int, float, bool)):
            return j
    except json.JSONDecodeError:
        pass
    return v


def _emit(text: str) -> int:
    """stdout, and a reader that left early (`… | head`) is not a failure:
    the rest goes to /dev/null so the flush at exit cannot fail again."""
    try:
        sys.stdout.write(text + "\n")
        sys.stdout.flush()
    except BrokenPipeError:
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
        os.close(devnull)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="the strike agent suite CLI")
    try:
        return _main(ap)
    except Usage as e:
        ap.error(str(e))            # usage line on stderr, exit 2
    except KeyboardInterrupt:
        sys.stderr.write("\n")
        return 130
    except Exception as e:  # noqa: BLE001 — one line, not a traceback, unless asked
        if os.environ.get("STRIKE_DEBUG"):
            traceback.print_exc()
        else:
            print(f"FAILED: internal error: {type(e).__name__}: {e} "
                  "(STRIKE_DEBUG=1 shows the traceback)", file=sys.stderr)
        return 1
    return 2


def _main(ap: argparse.ArgumentParser) -> int:
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status")
    s = sub.add_parser("search"); s.add_argument("q", nargs="?", default="")
    s.add_argument("--transport"); s.add_argument("--kind"); s.add_argument("--write",
                          action="store_true", default=None)
    s.add_argument("--group"); s.add_argument("--limit", type=int, default=20)
    a2 = sub.add_parser("ask"); a2.add_argument("q")
    a2.add_argument("--limit", type=int, default=20)
    a2.add_argument("--explain", metavar="ROUTE_ID")
    g = sub.add_parser("groups"); g.add_argument("--q"); g.add_argument("--limit", type=int, default=100)
    gt = sub.add_parser("get"); gt.add_argument("route")
    r = sub.add_parser("call"); r.add_argument("route")
    r.add_argument("--arg", action="append", metavar="name=value")
    r.add_argument("--var", action="append", metavar="name=value")
    r.add_argument("--file", action="append", metavar="part=PATH",
                   help="a multipart file part (POST /v1/files: --file file=/abs/doc.pdf)")
    r.add_argument("--document")
    r.add_argument("--dry-run", action="store_true")
    r.add_argument("--confirm", action="store_true")
    r.add_argument("--pick", metavar="PATH")
    r.add_argument("--budget", type=int)
    r.add_argument("--pages", type=int, metavar="N",
                   help="follow the list's cursor for up to N pages into one answer")
    r.add_argument("--each", action="append", metavar="param=SOURCE",
                   help="run the read once per value: SOURCE is a stored path "
                        "(r7.data[*].id) or a comma-separated list")
    r.add_argument("--json", action="store_true",
                   help="the raw result as JSON (not stored, not journalled; "
                        "reads and previews only)")
    f = sub.add_parser("find"); f.add_argument("q", nargs="?", default="")
    f.add_argument("--within"); f.add_argument("--only")
    f.add_argument("--limit", type=int, default=8)
    f.add_argument("--offset", type=int, default=0)
    lk = sub.add_parser("look"); lk.add_argument("at", nargs="?", default="")
    lk.add_argument("--more", choices=["params", "returns", "schema", "usedby",
                                       "example", "family", "links", "raw"])
    lk.add_argument("--grep"); lk.add_argument("--limit", type=int, default=40)
    lk.add_argument("--offset", type=int, default=0)
    lk.add_argument("--budget", type=int)
    kp = sub.add_parser("keep"); kp.add_argument("at", nargs="?", default="")
    kp.add_argument("--note"); kp.add_argument("--name")
    kp.add_argument("--arg", action="append", metavar="name=value")
    kp.add_argument("--var", action="append", metavar="name=value")
    kp.add_argument("--pick", metavar="PATH")
    kp.add_argument("--forget", action="store_true")
    kp.add_argument("--save", metavar="PATH",
                    help="write a stored answer (at=rN[.path]) to a file: .json .jsonl .csv")
    kp.add_argument("--overwrite", action="store_true")
    se = sub.add_parser("session")
    se.add_argument("action", nargs="?", default="status",
                    choices=["status", "refresh", "forget"])
    sc = sub.add_parser("schema"); sc.add_argument("field")
    fs = sub.add_parser("fetch-session")

    a = ap.parse_args()
    if a.cmd in ("find", "look", "keep", "session") or (a.cmd == "call" and not a.json):
        return _verbs(a)
    cat = cat_mod.Catalog()
    try:
        if a.cmd in ("status", "call", "fetch-session"):
            cfg = config_mod.load()
            mgr = sess_mod.SessionManager(cfg)
            mgr.ui = _CliUI()
            if a.cmd == "call" and not cfg.get("account_id"):
                sess_mod.discover_account(mgr)      # a new user's first call
            transport = tr_mod.Transport(mgr)
            builder = cb_mod.CallBuilder(cat, transport, cfg)
        else:
            mgr = transport = builder = None
        if a.cmd == "status":
            assert mgr is not None
            out = mgr.status()
            if not mgr.cfg.get("account_id"):
                out["probe"] = "not run: no account yet (the first call finds it)"
            else:
                try:
                    mgr.current()
                    out["probe"] = _probe_session(transport)
                except sess_mod.SessionError as e:
                    out["probe"] = f"failed: {e}"
        elif a.cmd == "fetch-session":
            assert mgr is not None
            mgr.refresh(reason="cli")
            out = mgr.status()
        elif a.cmd == "search":
            out = cat.search(a.q, limit=a.limit, transport=a.transport,
                             kind=a.kind, write=a.write, group=a.group)
        elif a.cmd == "ask":
            sem = sem_mod.Semantic()
            if a.explain:
                out = sem.explain(a.q, a.explain)
            else:
                out = sem.search(a.q, limit=a.limit)
        elif a.cmd == "groups":
            out = cat.group_list(a.q, limit=a.limit)
        elif a.cmd == "get":
            out = cat.full(a.route)
        elif a.cmd == "schema":
            out = _cli_schema(cat, a.field)
        elif a.cmd == "call":
            assert builder is not None
            if a.confirm and not a.dry_run:
                raise cb_mod.Refused("call --json does not send writes: drop --json — "
                                     "the verb previews against the live object and "
                                     "confirms exactly that")
            out = builder.build(a.route, args=_kv(a.arg),
                                variables=_kv(a.var), document=a.document,
                                dry_run=a.dry_run, confirm=a.confirm,
                                files=_files(a.file))
        else:
            raise Usage(f"unknown command {a.cmd}")
    except (tr_mod.Refused,) + tools_mod.Tools.ERRORS as e:
        print(f"FAILED: {e}", file=sys.stderr)
        return 1
    return _emit(json.dumps(out, ensure_ascii=True, indent=1))


def _each(items) -> dict | None:
    """--each param=r7.data[*].id or --each param=a,b,c → each= for the verb."""
    if not items:
        return None
    out = {}
    for item in items:
        k, sep, v = item.partition("=")
        if not sep or not k:
            raise Usage(f"--each wants param=SOURCE, got {item!r}")
        out[k] = v if re.match(r"^r\d+([.\[]|$)", v) else [x for x in v.split(",") if x]
    return out


def _progress(done: int, total: int, what: str) -> None:
    """A batch's progress on one terminal line (stderr, a TTY only)."""
    sys.stderr.write(f"\r\033[K{done}/{total} {what[:60]}")
    if done == total:
        sys.stderr.write("\r\033[K")
    sys.stderr.flush()


class _CliUI:
    """How a login wait reaches the human at a terminal: a line on stderr.
    Nothing is asked: the wait checks the browser by itself, and Ctrl-C
    stops it."""

    def notify(self, text: str) -> None:
        clear = "\r\033[K" if sys.stderr.isatty() else ""
        sys.stderr.write(f"{clear}strike: {text}\n")
        sys.stderr.flush()

    def ask(self, text: str):
        return None


def _verbs(a) -> int:
    """The five verbs: plain text on stdout, the failure on stderr."""
    try:
        t = tools_mod.Tools()
        t.use_ui(_CliUI())
        if a.cmd == "find":
            out = t.find(a.q, a.within, a.only, a.limit, a.offset)
        elif a.cmd == "look":
            out = t.look(a.at, a.more, a.grep, a.limit, a.offset, a.budget)
        elif a.cmd == "call":
            out = t.call(a.route, args=_kv(a.arg), variables=_kv(a.var) or None,
                         document=a.document, dry_run=a.dry_run, confirm=a.confirm,
                         pick=a.pick, budget=a.budget, files=_files(a.file),
                         pages=a.pages, each=_each(a.each),
                         progress=_progress if sys.stderr.isatty() else None)
        elif a.cmd == "keep":
            out = t.keep(a.at, note=a.note, name=a.name, args=_kv(a.arg) or None,
                         variables=_kv(a.var) or None, pick=a.pick, forget=a.forget,
                         save=a.save, overwrite=a.overwrite)
        else:
            out = t.session(a.action)
    except tools_mod.Tools.ERRORS as e:
        print(f"FAILED: {e}", file=sys.stderr)
        return 1
    return _emit(out)


def _probe_session(transport) -> dict:
    """A live read-only probe of the session via a gentle v1 read."""
    res = transport.call("GET", "/v1/account", "v1")
    return {"route": "GET /v1/account", "status": res["status"],
            "liveness": res.get("liveness", "")}


def _cli_schema(cat, field: str) -> dict:
    routes = [r["id"] for r in cat.rows
              if r.get("gwid") == field or r.get("manageField") == field]
    if not routes:
        raise cat_mod.NotFound(f"no route carries root field {field!r}")
    sig = None
    for rid in routes[:5]:
        rec = cat.full(rid)
        for key in ("sig1", "sig2"):
            if rec.get(key) and field in rec[key]:
                sig = rec[key]; break
        if sig: break
    return {"field": field, "routes": routes[:10], "signature": sig}


if __name__ == "__main__":
    sys.exit(main())
