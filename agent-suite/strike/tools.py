"""The five verbs an agent works the whole Dashboard API with.

    find      intent → ranked routes, one line each, callable as shown
    look      show any address: the map, an area, a route card, a stored response
    call      run a route; the body is stored, an outline comes back
    keep      notes and pins on any address — the agent's own organisation
    session   session facts, refresh, heartbeat

Every verb returns plain text sized for a context window (JSON is for
programs; this is for a reader who pays per token). Nothing here builds a
request or holds a credential: `call` goes through call_builder's gates and
the transport's auth matrix unchanged, and a REST write or an upload goes
through the account engine's one write path (the panel's): the preview
re-reads the object the write edits and keeps only what differs; the confirm
previews again, refuses if the wire request is not the one the user was
shown, and sends it once through the armed interlock. This module adds what
navigation needs around that — the response store, the journal, and the rule
that a write is confirmed only against a preview that was actually shown.

The MCP server (server.py) and the CLI (cli.py) are two front doors to this
one class.
"""
from __future__ import annotations

from typing import Any

import collections
import functools
import hashlib
import json
import re
import threading
import time
import urllib.parse
from pathlib import Path

from . import batch as batch_mod
from . import catalog as cat_mod
from . import call_builder as cb_mod
from . import config as config_mod
from . import engine as eng_mod
from . import export as export_mod
from . import forms as forms_mod
from . import health
from . import memory as mem_mod
from . import nav as nav_mod
from . import pages as pages_mod
from . import prepare as prepare_mod
from . import remedies
from . import requirements as req_mod
from . import semantic as sem_mod
from . import session as sess_mod
from . import shape
from . import signals as signals_mod
from . import transport as tr_mod
from . import tree as tree_mod
from . import verified as verified_mod
from . import vault as vault_mod

HANDLE_RE = re.compile(r"^(r\d+)(.*)$", re.S)
BODY_BUDGET = 1400
BUDGET_MAX = 40000
MAX_EACH = 100              # reads one each= call fans out to
REQUIREMENTS_FRESH_S = 300  # a stored answer younger than this is reused
BATCH_LINES = 25            # routes a batch lists by name; the rest are counted
RESERVED = ("start", "attention", "requirements", "prepare", "kept", "recent", "map")
PREPARE_URGENCY = ("past_due", "currently_due", "eventually_due")

GUIDE = (
    "The full Stripe Dashboard API (5,219 routes) behind five verbs. Sessions and "
    "auth are handled (a call may open the Stripe login and wait); never build a "
    "header.\n"
    '- find "<intent>" — ranked routes: verb, trust, needs, place. Lead with a verb '
    "(create, cancel…) for writes.\n"
    '- look "<address>" — "" the map; "start/<branch>"; "<area>[/<resource>]"; a path '
    'prefix; a route or op name (its card); "r7.data[0]" a stored answer; "kept"; '
    '"recent"; "attention" (what answers flag, why, the next step); "requirements" '
    '(what Stripe asks, the field for each); call "prepare" previews the writes that '
    "answer them, nothing sent.\n"
    '- call "<route>" — a route, path or URL (its ids fill the params), op or pin '
    "name: status, liveness, outline (lists as rows); the body is stored as rN: "
    'drill with look ("r7.data[20:]"), never re-call to read. "start" runs the 96 '
    "curated reads and says what changed. "
    'pages=N follows a list; each={"<param>": "r7.data[*].id"} runs a read per value. '
    "Secrets show redacted.\n"
    '- keep — notes, pins (saved calls), save="~/x.csv" exports an answer.\n'
    "A write's card says where its values and ids already live (more=\"links\"). "
    'Files: call "POST /v1/files" files={"file": "/abs/path"} gives the file_… id a '
    "write wants.\n"
    "History: GET /ajax/account/activities, GET /v1/events, "
    "SearchSecurityEventsQuery — read them before asking.\n"
    "Read-only unless the config allows writes: dry_run, show the preview, "
    "confirm with the same arguments; a write is sent once. Gateway "
    "mutations are defused unless hand-verified. TEST marks sandbox data."
)


class Monitor(threading.Thread):
    """Read-only session heartbeat at an interval."""

    def __init__(self, mgr, log, interval_s: int):
        super().__init__(daemon=True)
        self.mgr = mgr
        self.log = log
        self.interval_s = max(60, int(interval_s))
        self.stop_flag = threading.Event()

    def run(self):
        while not self.stop_flag.wait(self.interval_s):
            try:
                s = self.mgr.current()
                self.log(f"monitor: session ok, age {s.age_s:.0f}s, {s.email}")
            except sess_mod.SessionError as e:
                self.log(f"monitor: {e}")


def _origin(where) -> str:
    """Where a setting came from, as a suffix for the session status."""
    if not where or where == "default":
        return ""
    if where == "file":
        return " (config file)"
    if where == "learned":
        return " (learned at the first login; session action=forget starts over)"
    return f" ({where})"


def _with(note: str, text: str) -> str:
    return f"{note}\n{text}" if note else text


def _body_lines(body: str, budget: int) -> list[str]:
    """A request body as the person approving it reads it: a form body one
    decoded field per line, each value quoted exactly (a percent-encoded line
    hides what it sends); anything else verbatim. Cuts are marked."""
    if body[:1] not in "{[":
        try:
            pairs = urllib.parse.parse_qsl(body, keep_blank_values=True, strict_parsing=True)
        except ValueError:
            pairs = []
        if pairs:
            out = [f"  body     form-encoded · {len(pairs)} field{'s' * (len(pairs) != 1)} · "
                   f"{len(body.encode())} bytes"]
            used = 0
            for i, (k, v) in enumerate(pairs):
                line = _cut(f"           {k} = {json.dumps(v, ensure_ascii=False)}", 600)
                used += len(line)
                if used > budget:
                    out.append(f"           … +{len(pairs) - i} more fields not shown")
                    break
                out.append(line)
            return out
    return ["  body     " + _cut(body, budget)]


# at most n characters, and a cut that says it is one (a preview the user
# approves must never end silently short of what is sent)
_cut = health.cut

_SLICE_END = re.compile(r"\[(-?\d*):(-?\d*)\]$")


def _slice_start(path: str) -> int:
    """Where the slice a path ends with starts, so its rows keep their numbers."""
    m = _SLICE_END.search(path or "")
    if not m or not m.group(1) or m.group(1).startswith("-"):
        return 0
    return int(m.group(1))


def _size(n: int) -> str:
    return f"{n} B" if n < 1024 else (f"{n / 1024:.1f} KB" if n < 1 << 20 else f"{n / (1 << 20):.1f} MB")


def _redacted(fn):
    """A verb whose text may quote an answer: secrets shown redacted, and said so."""
    @functools.wraps(fn)
    def verb(self, *a, **kw):
        text, n = shape.redact(fn(self, *a, **kw))
        if n:
            text += (f"\n({n} secret value{'s' if n != 1 else ''} shown redacted; the stored "
                     "answer keeps them, and keep save= writes it to a file only you can read)")
        return text
    return verb


class Tools:
    def __init__(self, data_dir: str | Path | None = None, log=None,
                 memory_path: str | Path | None = None,
                 cfg: dict | None = None, transport=None,
                 store_dir: str | Path | None = None):
        self.data_dir = Path(data_dir) if data_dir else cat_mod.DEFAULT_DATA
        self._log = log or (lambda msg: None)
        self.cat = cat_mod.Catalog(self.data_dir)
        self.sem = sem_mod.Semantic(self.data_dir / "sem.json")
        # exploring works with no config; then memory is the shared "_" slice
        self.cfg = cfg
        self._cfg_error = ""
        if self.cfg is None:
            try:
                self.cfg = config_mod.load()
            except config_mod.ConfigError as e:
                self._cfg_error = str(e)
        account = (self.cfg or {}).get("account_id", "_")
        self.memory = mem_mod.Memory(memory_path or config_mod.memory_path(), account)
        self.nav = nav_mod.Nav(self.cat, self.sem, self.data_dir, memory=self.memory)
        self._transport = transport
        self._injected = transport is not None
        self._store_dir = Path(store_dir) if store_dir else None
        self._store: mem_mod.ResponseStore | None = None
        self._memory_path = memory_path
        self.mgr = None
        self._pmgr: sess_mod.SessionManager | None = None
        self.builder = None
        self.engine: eng_mod.Engine | None = None
        self.monitor: Monitor | None = None
        self._tree: tree_mod.Tree | None = None
        self.details_path: Path | None = None     # the saved details; config's by default
        self.ui: Any = None                       # the front end's way to tell the user
        self._wire_lock = threading.RLock()       # call/session and look may run at once

    def use_ui(self, ui) -> None:
        """How a login wall reaches the human for the next calls (see
        session.py): the MCP server passes progress + an elicitation per call,
        the CLI a line on stderr."""
        self.ui = ui
        for m in (self.mgr, self._pmgr):
            if m is not None:
                m.ui = ui

    # -- lazy wiring: only `call` and `session` need a config and a session -------

    def _session_mgr(self) -> sess_mod.SessionManager:
        """The engine's session manager, or before the engine exists one on
        the same config (status, refresh, forget and finding the account
        need no engine)."""
        if self.mgr is not None:
            return self.mgr
        if self.cfg is None:
            raise config_mod.ConfigError(self._cfg_error or "no config")
        if self._pmgr is None:
            self._pmgr = sess_mod.SessionManager(self.cfg, log=self._log)
        self._pmgr.ui = self.ui
        return self._pmgr

    def _wire(self) -> None:
        with self._wire_lock:
            if self.engine is not None:
                return
            if self.cfg is None:
                raise config_mod.ConfigError(self._cfg_error or "no config")
            if not self.cfg.get("account_id"):
                if self._injected:
                    raise config_mod.ConfigError("no account configured")
                # a new user's first call: the login (wall if need be), then
                # the login's one live account, remembered for next time
                sess_mod.discover_account(self._session_mgr())
            account = self.cfg["account_id"]
            if self.memory.account != account:
                self.memory = mem_mod.Memory(self._memory_path or config_mod.memory_path(),
                                             account)
                self.nav.memory = self.memory
            engine = eng_mod.Engine(
                self.cfg, {"id": account, "label": ""}, self.cat, None,
                allow_writes=bool(self.cfg.get("allow_writes")), log=self._log,
                transport=self._transport, client="agent-suite")
            self._transport = engine.tr
            self.mgr = self.mgr or engine.mgr
            if self.mgr is not None:
                self.mgr.ui = self.ui
            self.builder = engine.cb
            self.engine = engine

    def _unwire(self) -> None:
        """Forget the engine (after `session forget`): the next call builds
        one on the config as it now reads."""
        with self._wire_lock:
            if self.monitor:
                self.monitor.stop_flag.set()
                self.monitor = None
            self.engine = None
            self.builder = None
            self.mgr = None
            self._pmgr = None
            if not self._injected:
                self._transport = None
            try:
                self.cfg = config_mod.load()
                self._cfg_error = ""
            except config_mod.ConfigError as e:
                self.cfg, self._cfg_error = None, str(e)

    def store(self) -> mem_mod.ResponseStore:
        if self._store is None:
            d = self._store_dir
            if d is None:
                if self.cfg is None:
                    raise mem_mod.MemoryError_(
                        f"no stored responses: the config cannot be read ({self._cfg_error})")
                d = Path(self.cfg["session"]["dir"]) / "responses"
            self._store = mem_mod.ResponseStore(d, floor=self.memory.max_handle)
        return self._store

    def _held(self) -> set[str] | None:
        """Handles still stored, so journal lines never cite a body that is gone
        (the store lives in /tmp; the journal outlives it). None = unknown."""
        try:
            return self.store().held()
        except mem_mod.MemoryError_:
            return None

    def _cite(self, h: str, held: set[str] | None) -> str:
        return h if held is None or h in held else "gone"

    # ---------------------------------------------------------------------------
    # find
    # ---------------------------------------------------------------------------

    def find(self, q: str = "", within: str | None = None, only: str | None = None,
             limit: int = 8, offset: int = 0) -> str:
        self.nav.held = self._held()
        return self.nav.find(q or "", within, only, limit, offset)

    # ---------------------------------------------------------------------------
    # look
    # ---------------------------------------------------------------------------

    @_redacted
    def look(self, at: str = "", more: str | None = None, grep: str | None = None,
             limit: int = 40, offset: int = 0, budget: int | None = None) -> str:
        at = (at or "").strip()
        self.nav.held = self._held()
        m = HANDLE_RE.match(at)
        if m and (not m.group(2) or m.group(2)[0] in ".["):
            return self._look_response(m.group(1), m.group(2), grep,
                                       self._budget(budget, BODY_BUDGET))
        if at == "kept":
            return self._kept()
        if at == "recent":
            return self._recent(limit)
        if at == "attention":
            return self._attention(grep, limit, offset)
        if at == "requirements":
            return self._requirements()
        text = self.nav.look(at, more, grep, limit, offset, self._budget(budget, 1900))
        if not at or at in ("/", "map"):
            text += "\n" + self._root_tail()
        return text

    @staticmethod
    def _budget(budget, default: int) -> int:
        try:
            b = int(budget) if budget else default
        except (TypeError, ValueError):
            b = default
        return max(200, min(b, BUDGET_MAX))

    def _root_tail(self) -> str:
        lines = [""]
        pins = self.memory.pins()
        notes = self.memory.view()["notes"]
        if pins or notes:
            names = ", ".join(list(pins)[:10]) + (f" +{len(pins) - 10}" if len(pins) > 10 else "")
            lines.append("KEPT — " + (f"pins: {names}" if pins else "no pins")
                         + (f" · notes on {len(notes)} place{'s' if len(notes) != 1 else ''}"
                            if notes else "") + ' (look "kept")')
        rec = self.memory.recent(4)
        if rec:
            held = self.nav.held
            # stored answers only: a handle on the map must open
            items = [f"{h} {self._short(rid)} {status}{' ' + live if live else ''} "
                     f"{mem_mod.ago(ts)}" for ts, rid, status, live, h in rec
                     if self._cite(h, held) != "gone"]
            lines.append("RECENT — " + (" · ".join(items) if items else
                                        "no answer stored now (the store lives in /tmp)")
                         + ' (look "recent")')
        if self.cfg is None:
            lines.append(f"the config cannot be read — exploring works, calling does not: "
                         f"{self._cfg_error}")
        else:
            if not self.cfg.get("account_id"):
                lines.append("account: found at the first call (the browser's Stripe login, "
                             "opened for you if need be)")
            lines.append("writes: " + ("ON — every write is previewed, then confirmed"
                                       if self.cfg.get("allow_writes")
                                       else "off (read-only)"))
        lines.append('verbs: find "<intent>" · look "<address>" · call "<route>" · keep · session')
        return "\n".join(lines)

    def _short(self, rid: str) -> str:
        row = self.cat.by_id.get(rid)
        return self.nav.handle(row) if row else rid

    def _kept(self) -> str:
        pins = self.memory.pins()
        notes = self.memory.view()["notes"]
        if not pins and not notes:
            return ('nothing kept yet — keep at="<address>" note="…" leaves a note; '
                    'add name="<pin>" to pin a place or a saved call')
        lines = []
        if pins:
            lines.append(f"pins ({len(pins)}) — call \"<pin>\" runs a pinned route")
            for name, p in pins.items():
                lines.append(
                    f"  {name} → {self._short(p['at'])}"
                    + (f" args={json.dumps(p['args'], separators=(',', ':'))}" if p.get("args") else "")
                    + (f" variables={json.dumps(p['variables'], separators=(',', ':'))}"
                       if p.get("variables") else "")
                    + (f" pick={p['pick']}" if p.get("pick") else "")
                    + (f" — {p['note']}" if p.get("note") else ""))
        if notes:
            lines.append(f"notes ({sum(len(v) for v in notes.values())})")
            for at, lst in notes.items():
                for ts, text in lst:
                    lines.append(f"  {self._short(at)}: {text} ({mem_mod.ago(ts)})")
        return nav_mod.clip("\n".join(lines), 4000)

    def _recent(self, limit: int) -> str:
        rec = self.memory.recent(max(1, min(int(limit or 20), mem_mod.RECENT_MAX)))
        if not rec:
            return "no calls yet on this account"
        held = self.nav.held
        lines = [f"recent calls ({len(rec)}) — look \"rN\" reopens a body while it is "
                 "stored"]
        # calls whose bodies are gone (the store lives in /tmp, the journal
        # outlives it) say only what was called: one line per route and status
        gone: dict[tuple, list] = {}
        for ts, rid, status, live, h in rec:
            if self._cite(h, held) == "gone":
                g = gone.setdefault((rid, status, live), [ts, 0])
                g[1] += 1
                continue
            lines.append(f"  {h} {self._short(rid)} · {status}"
                         f"{' ' + live if live else ''} · {mem_mod.ago(ts)}")
        if gone:
            n = sum(c for _ts, c in gone.values())
            lines.append(f"no longer stored ({n}) — call again to read them:")
            for (rid, status, live), (ts, c) in list(gone.items())[:12]:
                lines.append(f"  {self._short(rid)} · {status}{' ' + live if live else ''}"
                             f"{f' × {c}' if c > 1 else ''} · latest {mem_mod.ago(ts)}")
            if len(gone) > 12:
                lines.append(f"  … {len(gone) - 12} more routes")
        return "\n".join(lines)

    def _look_response(self, handle: str, path: str, grep: str | None, budget: int) -> str:
        entry = self.store().get(handle)
        body = entry["body"]
        path = path[1:] if path.startswith(".") else path
        value = shape.pick(body, path) if path else body
        base = handle + ("" if not path else path if path.startswith("[") else "." + path)
        head = (f"{base} · {self._short(entry['route'])} · {entry['status']}"
                f"{' ' + entry['live'] if entry.get('live') else ''} · "
                f"{mem_mod.ago(entry['ts'])}")
        if grep:
            found, total, ngroups = shape.grep_groups(value, grep)
            lines = [f"{head} · grep /{grep}/: {total} match{'' if total == 1 else 'es'}"
                     + (f" in {ngroups} shapes" if ngroups < total else "")]
            for ln in found:
                sep = "" if ln.startswith("[") or ln.startswith(":") else "."
                lines.append(f"  {base}{sep}{ln}")
            if ngroups > len(found):
                lines.append(f"  … {ngroups - len(found)} more; narrow the pattern or the path")
            return nav_mod.clip("\n".join(lines), max(budget, 2400))
        if isinstance(value, str) and not path:      # a body that was not JSON
            text, whole = (value, True) if len(value) <= budget else (value[:budget], False)
        else:
            text, whole = shape.render(value, budget, base, _slice_start(path))
        tail = "" if whole else (f'\n(outline — drill: look "{handle}.<path>" · '
                                 f'look "{handle}" grep="<regex>" · budget=<chars> for more)')
        return f"{head}\n{text}{tail}"

    # ---------------------------------------------------------------------------
    # call
    # ---------------------------------------------------------------------------

    @_redacted
    def call(self, route: str, args: dict | None = None, variables: dict | None = None,
             document: str | None = None, dry_run: bool = False, confirm: bool = False,
             pick: str | None = None, budget: int | None = None,
             files: dict | None = None, pages: int | None = None,
             each: dict | None = None, progress=None) -> str:
        """progress(done, total, what), if given, hears a batch's progress."""
        self._wire()
        assert self.builder is not None and self.cfg is not None
        route = (route or "").strip()
        if route == "prepare":
            if args or variables or document or dry_run or confirm or files or pages or each:
                raise cb_mod.Refused('call "prepare" takes no arguments: it previews the writes '
                                     "that answer the open requirements, and sends nothing")
            return self._prepare(budget)
        if route == "start" or route.startswith("start/"):
            if args or variables or document or dry_run or confirm or files or pages or each:
                raise cb_mod.Refused(f'call "{route}" takes no arguments: it runs the '
                                     "curated reads as they are listed (look it first)")
            return self._start(route, budget, progress)
        args = dict(args or {})
        variables = dict(variables or {}) if variables else None
        # read once, here: the preview signature carries each file's digest, so
        # a confirm sends exactly the bytes the preview described
        uploads = cb_mod.load_files(files) if files else {}
        # a pin is a saved call: its arguments are defaults, the caller's win
        pin = self.memory.pins().get(route)
        if pin is not None:
            route = pin["at"]
            args = {**(pin.get("args") or {}), **args}
            if pin.get("variables"):
                variables = {**pin["variables"], **(variables or {})}
            pick = pick or pin.get("pick")
        rid, found = self.cat.match(route)
        resolved = ""
        if rid != route.strip() and (found or route.strip() not in self.cat.op_index):
            # an agent's spelling, made exact; ids in the path become arguments
            for k, v in found.items():
                if k in args and str(args[k]) != v:
                    raise cb_mod.Refused(f"{k} is {v!r} in the path and {args[k]!r} in args; "
                                         "give it once")
                args[k] = v
            resolved = f"(as {rid}" + "".join(f", {k}={v}" for k, v in found.items()) + ")"
        row = self.cat.by_id[rid]
        # the configured account fills its own path parameter
        for p in nav_mod.path_params(row["p"]):
            if p in nav_mod.AUTO_PARAMS and p not in args:
                args[p] = self.cfg["account_id"]
        missing = [p for p in nav_mod.path_params(row["p"])
                   if p not in args and not (isinstance(each, dict) and p in each)]
        if missing:
            # say where the id comes from, not only that it is missing
            p = missing[0]
            at = row["p"].find("/{" + p + "}")
            cand = self.cat.by_id.get("GET " + row["p"][:at]) if at > 0 else None
            lst = cand["id"] if cand and tree_mod.is_read(cand) else ""
            if not lst:
                src = self._source_of(rid, p)
                m = re.search(r'listed by "([^"]+)"', src)
                lst = m.group(1) if m else ""
            raise cb_mod.Refused(
                f"{rid} needs {', '.join(missing)} — args={{\"{p}\": \"<id>\"}}, or the id in "
                f"the path itself"
                + (f'; call "{lst}" lists them, then each={{"{p}": "rN.data[*].id"}} '
                   "reads every one" if lst and not row["w"] else
                   f'; call "{lst}" lists them' if lst else ""))
        sig_args = args if not uploads else {
            **args, "\x00files": {k: u.stamp() for k, u in sorted(uploads.items())}}
        sig = mem_mod.signature(rid, sig_args, variables)
        npages = self._pages_arg(pages)
        if npages > 1 or each:
            if row["w"]:
                raise cb_mod.Refused(f"{rid} is a write; pages= and each= run reads (a write "
                                     "is previewed and confirmed one request at a time)")
            if dry_run or confirm or uploads:
                raise cb_mod.Refused("pages= and each= run reads; dry_run, confirm and "
                                     "files do not apply")
            if each and npages > 1:
                raise cb_mod.Refused("use pages= or each=, not both in one call")
            if each:
                return _with(resolved, self._each(rid, row, args, variables, document, each,
                                                  budget, progress))
        listed = row["w"] and row["t"] == "gateway" and verified_mod.of(rid)
        if listed and document is not None:
            raise cb_mod.Refused(f"{rid} is a verified mutation: it sends its own listed "
                                 "document; pass its variables, never a document")
        if row["w"] and (row["t"] != "gateway" or listed):
            # REST writes, uploads and the verified mutations: the engine's write path
            res = self._write(rid, row, variables if listed else args, uploads, sig,
                              dry_run, confirm)
            if isinstance(res, str):
                return _with(resolved, res)     # a preview, or nothing to send
        else:
            if row["w"] and confirm and not dry_run and self.cfg.get("allow_writes"):
                # a gateway mutation: defused, and still confirmed only as previewed
                if not self.store().preview_take(sig):
                    raise cb_mod.Refused(self._needs_preview(rid, False))
            if npages > 1:
                res = self._paged(rid, row, args, variables, document, npages)
            else:
                res = self.builder.build(rid, args=args, variables=variables,
                                         document=document, dry_run=dry_run, confirm=confirm,
                                         headers=tree_mod.HEADER_OVERRIDES.get(rid),
                                         files=uploads or None)
            if res.get("dry_run"):
                if row["w"]:
                    self.store().preview_put(sig)
                return _with(resolved, self._render_preview(self.nav.handle(row), row,
                                                            res["request"]))
            if not row["w"] and self.engine is not None:
                self.engine.record(rid, variables if row["t"] == "gateway" else args, res)
        name = self.nav.handle(row)

        store_args = args if npages <= 1 else {**args, "(pages)": npages}
        handle, prev, kept = self._bookkeep(rid, store_args, variables, res, args)
        status = res.get("status", 0)
        live = res.get("liveness", "")
        body = res["json"] if "json" in res else res.get("text", "")
        raw_len = len(json.dumps(body)) if not isinstance(body, str) else len(body)
        mark = {"live": "live", "test": "TEST — sandbox data, not the live account",
                "": "sent live, answer unmarked"}.get(live, live)
        head = f"{handle} · {name} · {status} {mark} · {res.get('ms', '?')} ms · {_size(raw_len)}"
        b = self._budget(budget, BODY_BUDGET)
        lines = [head]
        if resolved:
            lines.append(resolved)
        if kept:
            lines.append(kept)
        if res.get("unsure"):
            twin = self.engine.twin(row) if self.engine is not None else None
            ids = [p for p in nav_mod.path_params(row["p"]) if p not in nav_mod.AUTO_PARAMS]
            lines.append("UNSURE: " + res["unsure"]
                         + (f' — call "{twin["id"]}"' + (" with the same path ids" if ids else "")
                            if twin else ""))
        if pick:
            try:
                value = shape.pick(body, pick)
                text, whole = shape.render(value, b, f"{handle}.{pick}", _slice_start(pick))
                lines.append(f"{handle}.{pick}:")
                lines.append(text)
                if not whole:
                    lines.append(f'(outline — look "{handle}.{pick}.<path>" drills on)')
            except shape.PathError as e:
                lines.append(f"pick failed: {e}")
                lines.append(shape.outline(body, b, handle))
        elif isinstance(body, str):
            lines.append(body[:b] + ("…" if len(body) > b else ""))
        else:
            text, whole = shape.render(body, b, handle)
            lines.append(text)
            if not whole:
                lines.append(f'(outline of {_size(raw_len)} — drill: look "{handle}.<path>" · '
                             f'look "{handle}" grep="<regex>")')
        old = self._prev_entry(prev) if 200 <= status < 300 else None
        if old is not None:
            d = shape.diff(old.get("body"), body, limit=12)
            if d["same"]:
                lines.append(f"Δ vs {prev} ({mem_mod.ago(old['ts'])}): identical")
            else:
                lines.append(f"Δ vs {prev} ({mem_mod.ago(old['ts'])}): {d['changed']} changed, "
                             f"{d['added']} added, {d['removed']} removed")
                lines += ["  " + ln for ln in d["lines"]]
                if d["more"]:
                    lines.append(f"  … {d['more']} more")
        if res.get("paging"):
            lines.append(self._paging_line(res["paging"], row["t"] == "gateway"))
        gql_failed = (row["t"] == "gateway" and isinstance(body, dict)
                      and bool(body.get("errors")) and not body.get("data"))
        if status >= 400 or gql_failed:
            lines += self._error_advice(rid, row, status, body, variables)
        if res.get("documentSource") == "defused":
            lines.append("defused: a mutation's document is never sent; this is the "
                         "validation shape only, nothing executed")
        return "\n".join(lines)

    def _bookkeep(self, rid: str, store_args: dict, variables: dict | None, res: dict,
                  args: dict) -> tuple[str, str | None, str]:
        """Store and journal an answer that already came off the wire:
        (handle, previous handle, a warning). Nothing here may fail the call,
        because the request was sent (a write may have changed the account), so
        a failure is reported beside the answer instead of replacing it."""
        try:
            handle, prev = self.store().put(rid, store_args, variables, res)
        except (OSError, ValueError, TypeError, mem_mod.MemoryError_) as e:
            return "r?", None, (f"note: the answer was received but not stored "
                                f"({type(e).__name__}: {str(e)[:160]}); it cannot be drilled")
        try:
            self.memory.record_call(rid, res.get("status", 0), res.get("liveness", ""),
                                    handle, args, variables)
        except (OSError, ValueError, TypeError) as e:
            return handle, prev, (f"note: not journaled ({type(e).__name__}: "
                                  f"{str(e)[:160]})")
        return handle, prev, ""

    def _prev_entry(self, prev: str | None) -> dict | None:
        """The stored answer a repeat compares against, or None when there is
        none (another process may have evicted it since)."""
        if not prev:
            return None
        try:
            return self.store().get(prev)
        except mem_mod.MemoryError_:
            return None

    def _error_advice(self, rid: str, row: dict, status: int, body,
                      variables: dict | None = None) -> list[str]:
        """What a failed call means and what to do, from Stripe's own error
        (its code, the parameter it names, the $variables it misses) and the
        catalog (the route's params, where a value or an id may already be)."""
        e = remedies.stripe_error(body)
        name = self.nav.handle(row)
        out = []
        head = " · ".join(x for x in (e["code"], e["param"]) if x)
        if head or e["message"]:
            out.append(f"error    {head}{' — ' if head and e['message'] else ''}"
                       f"{e['message']}"[:300])
        ids = [p for p in nav_mod.path_params(row["p"]) if p not in nav_mod.AUTO_PARAMS]
        if status == 403:
            perms = self.cat.full(rid).get("perms") or []
            out.append("why      this login's role lacks the permission"
                       + (f" ({', '.join(perms[:3])})" if perms else "")
                       + "; an admin can read it, or grant the role")
            out.append(f'next     call "{remedies.USERS}" lists the team and their roles')
            return out
        if status == 404:
            lst = self._list_route(row)
            if ids:
                out.append(f"why      no object with that {ids[-1]} on this account"
                           + ("" if e["code"] == "resource_missing" else
                              " — or the route is not routed for it"))
                if lst:
                    out.append(f'next     call "{lst}" lists the ids')
            else:
                out.append("why      not routed for this account (beta, Connect-platform-only "
                           "or retired)")
                out.append('next     find "<what you wanted>" — a sibling route may answer')
            return out
        if status == 429:
            out.append("why      Stripe asked to slow down" + ("" if row["w"] else
                       "; this read already waited and retried"))
            out.append("next     call again in a minute")
            return out
        if status >= 500:
            out.append("why      Stripe failed on its side" + ("" if row["w"] else
                       "; this read was retried 3 times"))
            out.append("next     try later; if it keeps failing, the route is broken for "
                       "this account")
            return out
        param = e["param"]
        if param:
            fields = {}
            try:
                fields = {f["n"]: f for f in forms_mod.describe(self.cat.full(rid))["fields"]}
            except Exception:  # noqa: BLE001 — a route without a param spec says less
                pass
            f = fields.get(param)
            if f:
                out.append(f"param    {param} ({f['ty']}{', required' if f.get('req') else ''}) "
                           "is one this route takes")
            else:
                out.append(f"param    {param} is not among the route's documented params "
                           "(the catalog can lag the Dashboard)")
            src = self._source_of(rid, param)
            if src:
                out.append(f"value    {src}")
        want = list(e["variables"])
        if want and row["t"] == "gateway":
            # a gateway names the first variable it missed; the catalog knows
            # every one the captured document needs, so name them all at once
            for n in self.nav.info.get(rid, (None, None, []))[2]:
                v = n[1:] if n.startswith("$") else n
                if n.startswith("$") and v not in want and v not in (variables or {}):
                    want.append(v)
        if want:
            out.append("vars     " + ", ".join("$" + v for v in want)
                       + " — pass variables={" + ", ".join(f'"{v}": …' for v in want)
                       + "}")
            out.append(f'next     look "{name}" shows each one\'s type (the vars line)')
            return out
        out.append(f'next     look "{name}" more="params" lists what this route takes')
        return out

    def _list_route(self, row: dict) -> str:
        """The list an item route's id comes from: the same path without its
        last {id} segment, when that is a read the catalog has."""
        p = row["p"]
        cut = p.rfind("/{")
        if cut <= 0:
            return ""
        cand = self.cat.by_id.get("GET " + p[:cut])
        return cand["id"] if cand and tree_mod.is_read(cand) else ""

    def _source_of(self, rid: str, param: str) -> str:
        """Where a write's value or id may already be (links.json), one line."""
        for src, _score, pairs in self.nav.values.get(rid) or []:
            for p, pick, _s in pairs:
                if p == param:
                    return f'may be in {self._short(src)} → {pick} (a name match: check it)'
        for p, obj in self.nav.ids.get(rid) or []:
            if p == param:
                o = self.nav.objects.get(obj) or {}
                lst = (o.get("list") or [""])[0]
                new = (o.get("create") or [""])[0]
                if lst or new:
                    return (f"a {obj} id: " + (f'listed by "{lst}"' if lst else "")
                            + (" · " if lst and new else "") + (f'new: "{new}"' if new else ""))
        return ""

    @staticmethod
    def _needs_preview(rid: str, uploads: bool) -> str:
        return (f"{rid}: confirm=true needs a preview of exactly this request — "
                "call it with dry_run=true first, show the user the preview, then "
                "confirm with the same arguments (a preview is good for 10 minutes, once)"
                + ("; a file whose bytes changed since the preview is a different "
                   "request" if uploads else "") + ".")

    @staticmethod
    def _digest(request: dict) -> str:
        return hashlib.sha256(json.dumps(request, sort_keys=True, default=str)
                              .encode()).hexdigest()[:32]

    def _write(self, rid: str, row: dict, args: dict, uploads: dict, sig: str,
               dry_run: bool, confirm: bool):
        """A REST write or an upload through the engine: the preview text, or
        the result of the one send."""
        assert self.engine is not None and self.builder is not None
        self.builder.gate(self.cat.light(rid), confirm, dry_run)
        if dry_run:
            p = self.engine.preview(rid, args, files=uploads or None, issue_token=False)
            if p["sendable"]:
                self.store().preview_put(sig, self._digest(p["request"]))
            return self._render_write_preview(self.nav.handle(row), row, p)
        want = self.store().preview_pop(sig)
        if want is None:
            raise cb_mod.Refused(self._needs_preview(rid, bool(uploads)))
        p = self.engine.preview(rid, args, files=uploads or None)
        if not p["token"]:
            raise cb_mod.Refused(f"{rid}: {p['why'] or 'nothing to send'}")
        if want and self._digest(p["request"]) != want:
            self.engine.discard(p["token"])
            raise cb_mod.Refused(
                f"{rid}: the request this would send is no longer the one the preview "
                "showed — the live object changed since. Preview again (dry_run=true) "
                "and show the user the new preview.")
        r = self.engine.confirm(p["token"])
        res = {"status": r["status"], "ms": r["ms"], "liveness": r["liveness"],
               "request": r["request"]}
        res["json" if r["isJson"] else "text"] = r["body"]
        if r.get("unsure"):
            res["unsure"] = r["unsure"]
        return res

    def _render_write_preview(self, name: str, row: dict, p: dict) -> str:
        lines = self._render_preview(name, row, p["request"]).split("\n")
        tail = lines.pop() if row["w"] else None
        if p.get("twin"):
            t = p["twin"]
            lines.append(f"  compared with {t['id']} read just now ({t['status'] or 'no answer'})")
        for c in p["changes"][:40]:
            before = "(not in the live object)" if not c["known"] else json.dumps(c["before"])
            lines.append(_cut(f"  change   {c['field']}: {before} → {json.dumps(c['after'])}",
                              600))
        if len(p["changes"]) > 40:
            lines.append(f"  … {len(p['changes']) - 40} more changes")
        if p["unchanged"]:
            names = ", ".join(p["unchanged"][:20])
            more = f" +{len(p['unchanged']) - 20}" if len(p["unchanged"]) > 20 else ""
            lines.append(f"  already live, not sent: {names}{more}")
        if p.get("verified"):
            v = p["verified"]
            lines.append(_cut(f"  verified mutation: {v['what']}", 600))
            if v.get("undo"):
                lines.append(f"  undone by {v['undo']}")
        if not p["sendable"]:
            lines.append(p["why"] or "nothing to send")
        elif tail:
            lines.append(tail)
        return "\n".join(lines)

    def _render_preview(self, name: str, row: dict, req: dict) -> str:
        lines = [f"PREVIEW (not sent) · {name}" + (" · WRITE" if row["w"] else ""),
                 f"  {req.get('method')} {req.get('url')}"]
        if req.get("headers"):
            lines.append("  headers  " + ", ".join(
                f"{k}={v}" if v == "<redacted>" or len(str(v)) <= 48 else f"{k}=…"
                for k, v in req["headers"].items()))
        if req.get("files") is not None:
            lines.append("  body     multipart/form-data")
            for k, v in req.get("fields") or []:
                lines.append(_cut(f"  field    {k}={v}", 600))
            for f in req["files"]:
                lines.append(f"  file     {f['part']} ← {f['path']}")
                lines.append(f"           sent as {f['filename']!r} · {f['type']} · "
                             f"{_size(f['size'])} · sha256 {f['sha256'][:16]}…")
        elif req.get("body"):
            # a write's body is what the user approves: cut late, and say so
            lines.extend(_body_lines(str(req["body"]), 6000 if row["w"] else 1200))
        if req.get("operation"):
            lines.append(f"  operation {req['operation']} · document: {req.get('documentSource')}")
            doc = req.get("document") or ""
            lines.append("  document " + (doc if len(doc) <= 400 else doc[:400] + "…"))
            lines.append("  variables " + _cut(json.dumps(req.get("variables") or {},
                                                         separators=(",", ":")), 2000))
        if row["w"]:
            lines.append("to send: show this to the user, then call again with "
                         "confirm=true and the same arguments (within 10 minutes)")
        return "\n".join(lines)

    # ---------------------------------------------------------------------------
    # many reads: pages, each, start
    # ---------------------------------------------------------------------------

    @staticmethod
    def _pages_arg(pages) -> int:
        if pages is None or pages is False or pages == "":
            return 1
        try:
            n = int(pages)
        except (TypeError, ValueError):
            raise cb_mod.Refused(f"pages={pages!r}: a number of pages, 1–"
                                 f"{pages_mod.MAX_PAGES}") from None
        if not 1 <= n <= pages_mod.MAX_PAGES:
            raise cb_mod.Refused(f"pages={n}: between 1 and {pages_mod.MAX_PAGES}")
        return n

    def _paged(self, rid: str, row: dict, args: dict, variables: dict | None,
               document: str | None, npages: int) -> dict:
        assert self.builder is not None
        full = self.cat.full(rid)
        names = {p[0] for p in (full.get("optional") or []) + (full.get("required") or [])}
        gateway = row["t"] == "gateway"
        doc = document or ""
        if gateway and not doc:
            try:
                ex = json.loads(full.get("example") or "{}")
                doc = (ex.get("query") or "") if isinstance(ex, dict) else ""
            except (TypeError, ValueError):
                doc = ""
        hdrs = tree_mod.HEADER_OVERRIDES.get(rid)

        def fetch(a: dict, v: dict | None) -> dict:
            assert self.builder is not None
            return self.builder.build(rid, args=a, variables=v, document=document,
                                      headers=hdrs)
        return pages_mod.walk(fetch, args, variables, gateway=gateway,
                              takes_page_var=bool(pages_mod.PAGE_VAR_RE.search(doc)),
                              takes_limit="limit" in names, pages=npages,
                              errors=self.ERRORS)

    @staticmethod
    def _paging_line(info: dict, gateway: bool) -> str:
        head = (f"pages {info['pages']} · {info['items']:,} item"
                f"{'s' if info['items'] != 1 else ''}")
        if info["complete"]:
            return head + " · complete" + (f" ({info['why']})" if info["why"] else "")
        line = f"{head} · NOT complete: {info['why']}"
        if info.get("next"):
            line += (" · continue with " + ("variables=" if gateway else "args=")
                     + json.dumps(info["next"], separators=(",", ":")))
        return line

    def _values_of(self, param: str, src) -> list:
        """each= values: a literal list, or a stored path that yields one."""
        if isinstance(src, str) and HANDLE_RE.match(src.strip()) \
                and src.strip()[1:2].isdigit():
            m = HANDLE_RE.match(src.strip())
            assert m is not None
            path = m.group(2)
            path = path[1:] if path.startswith(".") else path
            entry = self.store().get(m.group(1))
            src = shape.pick(entry["body"], path) if path else entry["body"]
        if not isinstance(src, list):
            src = [src] if isinstance(src, (str, int, float)) and not isinstance(src, bool) \
                else None
        if src is None:
            raise cb_mod.Refused(
                f'each={{"{param}": …}} takes a list of values or a stored path that '
                'gives one, e.g. "r7.data[*].id"')
        bad = [v for v in src if not isinstance(v, (str, int, float)) or isinstance(v, bool)]
        if bad:
            raise cb_mod.Refused(f'each "{param}": every value must be a string or a number '
                                 f"(got {shape._kind(bad[0])}); point the path at the ids, "
                                 "e.g. r7.data[*].id")
        return src

    def _each(self, rid: str, row: dict, args: dict, variables: dict | None,
              document: str | None, each, budget, progress) -> str:
        assert self.builder is not None and self.cfg is not None
        if not isinstance(each, dict) or not each:
            raise cb_mod.Refused('each= maps a parameter to its values: {"payout": '
                                 '"r7.data[*].id"} or {"payout": ["po_1", "po_2"]}')
        cols = {k: self._values_of(k, v) for k, v in each.items()}
        lengths = {len(v) for v in cols.values()}
        if len(lengths) != 1:
            raise cb_mod.Refused("each= lists are zipped, so they must be the same length: "
                                 + ", ".join(f"{k} {len(v)}" for k, v in cols.items()))
        combos: list[tuple] = []
        for combo in zip(*cols.values()):
            if combo not in combos:
                combos.append(combo)
        if not combos:
            raise cb_mod.Refused("each= resolved to no values")
        if len(combos) > MAX_EACH:
            raise cb_mod.Refused(f"each= resolved to {len(combos)} values; one call fans out to "
                                 f"at most {MAX_EACH} — slice the source, e.g. "
                                 f"r7.data[0:{MAX_EACH}][*].id, and call again for the rest")
        params = list(cols)
        gateway = row["t"] == "gateway"
        hdrs = tree_mod.HEADER_OVERRIDES.get(rid)
        jobs = []
        for combo in combos:
            vals = {k: str(v) if not gateway else v for k, v in zip(params, combo)}
            key = "|".join(str(v) for v in combo)
            if gateway:
                jobs.append((key, args, {**(variables or {}), **vals}, vals))
            else:
                jobs.append((key, {**args, **vals}, variables, vals))

        def fetch(job):
            assert self.builder is not None and self.engine is not None
            _key, a, v, _vals = job
            res = self.builder.build(rid, args=a, variables=v, document=document,
                                     headers=hdrs, background=True)
            self.engine.record(rid, v if gateway else a, res)
            return res

        def tick(done, total, job):
            if progress:
                progress(done, total, f"{self._short(rid)} {job[0]}")
        results, wall = batch_mod.run(jobs, fetch, progress=tick, errors=self.ERRORS,
                                      stop_on=(sess_mod.SessionError, tr_mod.SessionExpired))
        body, parts = {}, {}
        for (key, a, v, vals), r in zip(jobs, results):
            body[key] = r["json"] if "json" in r else (r.get("text") or r.get("error") or "")
            parts[key] = {"route": rid, "args": (v if gateway else a),
                          "status": r.get("status") or 0, "live": r.get("liveness", ""),
                          "ms": r.get("ms") or 0, "error": r.get("error", "")}
        live = batch_mod.liveness(results)
        ok = [r for r in results if 200 <= (r.get("status") or 0) < 300]
        res = {"status": 200 if ok else max((r.get("status") or 0) for r in results),
               "liveness": live, "ms": int(wall * 1000), "json": body, "parts": parts}
        handle, prev = self.store().put(rid, {**args, "(each)": each}, variables, res)
        self.memory.record_batch(
            [(rid, p["status"], p["live"], f'{handle}["{k}"]', p["args"])
             for k, p in parts.items()], rid, handle, res["status"], live)
        name = self.nav.handle(row)
        size = len(json.dumps(body, default=str))
        mark = {"live": "live", "test": "TEST — sandbox data, not the live account"}.get(live, "")
        lines = [f"{handle} · {name} × {len(jobs)} · {batch_mod.statuses(results)}"
                 + (f" · {mark}" if mark else "") + f" · {wall:.1f} s · {_size(size)}"]
        bad = [(k, p) for k, p in parts.items() if not 200 <= p["status"] < 300]
        for k, p in bad[:10]:
            why = p["error"] or signals_mod.error_message(body.get(k)) \
                or shape._brief(body.get(k))
            lines.append(_cut(f"  {k}: {p['status'] or 'not sent'} {why}", 220))
        if len(bad) > 10:
            lines.append(f"  … {len(bad) - 10} more failed")
        old_entry = self._prev_entry(prev)
        if old_entry is not None:
            old = old_entry.get("body") or {}
            changed = [k for k in body if k in old and not shape.diff(old[k], body[k], 1)["same"]]
            new = [k for k in body if k not in old]
            lines.append(f"Δ vs {prev}: {len(changed)} of {len(body)} changed"
                         + (f" ({', '.join(changed[:6])}{' …' if len(changed) > 6 else ''})"
                            if changed else "")
                         + (f", {len(new)} new" if new else ""))
        first = next((k for k, p in parts.items() if 200 <= p["status"] < 300), None)
        if first is not None:
            text, _whole = shape.render(body[first], self._budget(budget, 700),
                                        f'{handle}["{first}"]')
            lines.append(f'one answer, {handle}["{first}"]:')
            lines.append(text)
        lines.append(f'drill: look "{handle}[*].<field>" across all · '
                     f'look \'{handle}["<{params[0]}>"]\' one · '
                     f'keep at="{handle}" save="~/<name>.jsonl" exports')
        return "\n".join(lines)

    def tree(self) -> tree_mod.Tree:
        if self._tree is None:
            self._tree = tree_mod.Tree(self.cat)
        return self._tree

    def _start(self, route: str, budget, progress) -> str:
        """The curated reads, a branch or all of them, in one stored answer."""
        assert self.engine is not None
        t = self.tree()
        if route == "start":
            plan = t.essentials_plan()
        else:
            bid = route[len("start/"):]
            branch = next((b for b in t.essentials if b["id"] == bid), None)
            if branch is None:
                raise cat_mod.NotFound(f"no branch {bid!r}; branches: "
                                       + ", ".join(b["id"] for b in t.essentials))
            plan = [(leaf["id"], leaf["args"]) for leaf in branch["leaves"]]
        counts = collections.Counter(rid for rid, _a in plan)
        keys = [rid if counts[rid] == 1 else rid + " · " + "&".join(
                    f"{k}={v}" for k, v in sorted((a or {}).items())) for rid, a in plan]

        def fetch(job):
            assert self.engine is not None
            rid, a = job
            e = self.engine.read(rid, a, background=True)
            r = {"status": e["status"], "ms": e["ms"], "liveness": e["liveness"],
                 "error": e["error"]}
            r["json" if e["isJson"] else "text"] = e["body"]
            return r

        def tick(done, total, job):
            if progress:
                progress(done, total, self._short(job[0]))
        results, wall = batch_mod.run(plan, fetch, progress=tick, errors=self.ERRORS,
                                      stop_on=(sess_mod.SessionError, tr_mod.SessionExpired))
        body, parts = {}, {}
        for key, (rid, a), r in zip(keys, plan, results):
            body[key] = r["json"] if "json" in r else (r.get("text") or r.get("error") or "")
            parts[key] = {"route": rid, "args": a or {}, "status": r.get("status") or 0,
                          "live": r.get("liveness", ""), "ms": r.get("ms") or 0,
                          "error": r.get("error", "")}
        live = batch_mod.liveness(results)
        ok = sum(1 for r in results if 200 <= (r.get("status") or 0) < 300)
        res = {"status": 200 if ok else 0, "liveness": live, "ms": int(wall * 1000),
               "json": body, "parts": parts}
        handle, prev = self.store().put(route, {}, None, res)
        self.memory.record_batch(
            [(p["route"], p["status"], p["live"], f'{handle}["{k}"]', p["args"])
             for k, p in parts.items()], route, handle, res["status"], live)
        old_entry = self._prev_entry(prev)
        prev = prev if old_entry is not None else None
        old = (old_entry.get("body") or {}) if old_entry is not None else {}
        size = len(json.dumps(body, default=str))
        mark = {"live": "live", "test": "TEST — sandbox data, not the live account"}.get(live, "")
        lines = [f"{handle} · {route} · {len(plan)} read{'s' if len(plan) != 1 else ''} · "
                 f"{batch_mod.statuses(results)}" + (f" · {mark}" if mark else "")
                 + f" · {wall:.1f} s · {_size(size)}"]
        if prev:
            lines.append(f"  Δ against {prev}, the last run of {route}")
        rows, quiet, found = [], 0, []
        for key, p in parts.items():
            sigs = [s for s in signals_mod.scan(p["route"], p["status"], p["live"], body[key])
                    if s["sev"] != signals_mod.INFO]
            for s in sigs:
                found.append((s, key, p["route"]))
            delta = ""
            if key in old:
                d = shape.diff(old[key], body[key], 1)
                n = d["changed"] + d["added"] + d["removed"]
                delta = "" if d["same"] else f"Δ {n} changed"
            elif prev:
                delta = "new"
            worst = sigs[0]["sev"] if sigs else ""
            bad = not 200 <= p["status"] < 300
            if not (bad or delta or worst):
                quiet += 1
                continue
            mark_ = (f"{p['status']}{' ' + p['live'] if p['live'] else ''}" if p["status"]
                     else "not sent")
            note = " · ".join(x for x in (
                delta, f"{len(sigs)} finding{'s' if len(sigs) != 1 else ''} ({worst})"
                if sigs else "", p["error"][:80] if bad and p["error"] else "") if x)
            label = self._short(p["route"]) + key[len(p["route"]):]
            rows.append(f"  {label[:58]:<58} {mark_:<9} {note}")
        lines += rows[:BATCH_LINES]
        if len(rows) > BATCH_LINES:
            lines.append(f"  … {len(rows) - BATCH_LINES} more with news")
        if quiet:
            lines.append(f"  {quiet} more answered 2xx with nothing flagged"
                         + (" and nothing changed" if prev else ""))
        if found:
            # the widest finding first within a severity, so the same finding
            # from a narrower read (failed payouts inside the latest twenty)
            # folds into it instead of being listed twice
            found.sort(key=lambda f: (signals_mod.ORDER[f[0]["sev"]], -int(f[0].get("n") or 1)))
            rows_f, echoes = health.folded([
                dict(s, route=rid, at=health.drill(f'{handle}["{key}"]', s.get("path") or ""))
                for s, key, rid in found])
            lines.append(f"FINDINGS ({len(rows_f)})"
                         + (f" · {echoes} repeat{'s' if echoes != 1 else ''} from other reads "
                            "folded in as also:" if echoes else ""))
            for r in rows_f[:8]:
                detail = f" — {r['detail']}" if r.get("detail") else ""
                lines.append(_cut(health.dated(f"  {r['sev'].upper():<8} {r['label']}{detail}"),
                                  240))
                lines.append(f"           look {health.quote(r['at'])}")
                also = r.get("also") or []
                if also:
                    lines.append("           also: " + " · ".join(
                        f"look {health.quote(at)}" for _rt, at in also[:2])
                        + (f" · +{len(also) - 2}" if len(also) > 2 else ""))
                nxt = (r.get("fix") or {}).get("next")
                if nxt:
                    lines.append(_cut(f"           next: {nxt}", 420))
            if len(rows_f) > 8:
                lines.append(f'  … {len(rows_f) - 8} more: look "attention"')
        lines.append(f'drill: look \'{handle}["<route>"]\' · look "{handle}" grep="<regex>" · '
                     f'call "{route}" again shows what changed')
        return nav_mod.clip("\n".join(lines), self._budget(budget, 6000))

    # ---------------------------------------------------------------------------
    # the account at a glance: attention, requirements
    # ---------------------------------------------------------------------------

    def _attention(self, grep: str | None, limit: int, offset: int) -> str:
        if self.cfg is None and self._store_dir is None:
            return ("attention is computed from the answers of calls, and the config "
                    f"cannot be read: {self._cfg_error}")
        account = (self.cfg or {}).get("account_id", "")
        ans = health.answers(self.store(), self.cat, account)
        return health.attention_text(ans, self._short, self.tree().essentials_plan(),
                                     account, grep, limit, offset)

    def _auto(self, row: dict, args: dict) -> dict:
        out = dict(args)
        for p in nav_mod.path_params(row["p"]):
            if p in nav_mod.AUTO_PARAMS and p not in out:
                out[p] = (self.cfg or {}).get("account_id")
        return out

    def _fresh(self, rids: list[str]) -> dict[str, dict]:
        """The newest answer of each read (account-only arguments): a stored
        one younger than REQUIREMENTS_FRESH_S, else read now and stored.
        route → {status, live, body, ts, at, fresh} or {error}."""
        assert self.builder is not None and self.cfg is not None
        account = self.cfg["account_id"]
        have = {a["route"]: a for a in health.answers(self.store(), self.cat, account)
                if not a["args"]}
        now = time.time()
        stale = [rid for rid in rids
                 if rid not in have or now - have[rid]["ts"] > REQUIREMENTS_FRESH_S]

        def fetch(rid):
            assert self.builder is not None
            return self.builder.build(rid, args=self._auto(self.cat.by_id[rid], {}),
                                      headers=tree_mod.HEADER_OVERRIDES.get(rid))
        results, _wall = batch_mod.run(stale, fetch, errors=self.ERRORS,
                                       stop_on=(sess_mod.SessionError, tr_mod.SessionExpired))
        out: dict[str, dict] = {}
        for rid, res in zip(stale, results):
            if res.get("error") and not res.get("status"):
                out[rid] = {"error": res["error"][:80]}
                continue
            args = self._auto(self.cat.by_id[rid], {})
            h, _prev = self.store().put(rid, args, None, res)
            self.memory.record_call(rid, res.get("status", 0), res.get("liveness", ""), h, args)
            if self.engine is not None:
                self.engine.record(rid, args, res)
            out[rid] = {"status": res.get("status", 0), "live": res.get("liveness", ""),
                        "body": res.get("json"), "ts": now, "at": h, "fresh": True}
        for rid in rids:
            if rid not in out:
                a = have.get(rid)
                out[rid] = dict(a, fresh=False) if a else {"error": "not read"}
        return out

    @staticmethod
    def _usable(a: dict) -> dict | None:
        """A body worth reading: answered 200 with JSON, and not the sandbox."""
        if a.get("live") == "test" or a.get("status") != 200:
            return None
        return a["body"] if isinstance(a.get("body"), dict) else None

    def _requirement_bodies(self) -> tuple[dict, dict]:
        got = self._fresh(list(health.REQUIREMENT_READS))
        bodies: dict[str, dict | None] = {}
        where: dict[str, str] = {}
        for rid in health.REQUIREMENT_READS:
            a = got[rid]
            bodies[rid] = self._usable(a) if "error" not in a else None
            if "error" in a:
                where[rid] = "not read" if a["error"] == "not read" else f"not read ({a['error']})"
            elif a.get("live") == "test":
                where[rid] = f"{a['at']} is SANDBOX data — not used"
            else:
                age = "read just now" if a["fresh"] else health.ago(a["ts"])
                where[rid] = f"{a['at']}, {age}" + (
                    "" if bodies[rid] is not None else f", answered {a['status']}")
        return bodies, where

    def _form_fields(self, route: str) -> set:
        return {f["n"] for f in forms_mod.describe(self.cat.full(route))["fields"]}

    def _requirements(self) -> str:
        self._wire()
        bodies, where = self._requirement_bodies()
        return health.requirements_text(bodies, where, self.nav, self._short,
                                        self._form_fields)

    def _prepare(self, budget) -> str:
        """The writes that answer open requirements, filled from what the
        user saved and what the account's reads already hold, each one
        previewed. Nothing is sent; a confirm is the user's, as always."""
        self._wire()
        assert self.cfg is not None and self.engine is not None
        bodies, where = self._requirement_bodies()
        got = req_mod.collect(*(bodies[r] for r in health.REQUIREMENT_READS))
        rows = [r for r in got["rows"] if not r["future"] and r["urgency"] in PREPARE_URGENCY]
        src_note = " · ".join(f"{n} {where[r]}" for n, r in zip(
            ("account", "capabilities", "persons"), health.REQUIREMENT_READS))
        if not rows:
            return (f"prepare — nothing open to fill · from {src_note}\n"
                    'look "requirements" lists what Stripe asks, pending verification included')
        details = vault_mod.Vault(self.details_path or config_mod.details_path()).load()["values"]
        persons = {p.get("id"): p for p in req_mod._items(bodies[health.REQUIREMENT_READS[2]])}
        plan = prepare_mod.plan(rows, details, persons, self.nav.values,
                                lambda rid: self._readable_source(rid))
        reads = self._fresh(plan["reads"]) if plan["reads"] else {}
        prepared = prepare_mod.fill(plan, {rid: (self._usable(a) if "error" not in a else None,
                                                 a.get("at", ""))
                                           for rid, a in reads.items()})
        writes, left = prepared["writes"], prepared["left"]
        n_keys = sum(len(w["keys"]) for w in writes)
        lines = [f"prepare — {len(writes)} write{'s' if len(writes) != 1 else ''} prepared for "
                 f"{n_keys} of {len(rows)} open requirement{'s' if len(rows) != 1 else ''} · "
                 "nothing sent", f"  from {src_note}"]
        can_send = bool(self.cfg.get("allow_writes"))
        for w in writes:
            lines.append("")
            lines.append(f"{w['route']}" + (" args=" + json.dumps(w["path"]) if w["path"] else "")
                         + " — answers " + ", ".join(w["keys"][:8])
                         + (f" +{len(w['keys']) - 8}" if len(w["keys"]) > 8 else ""))
            for field, (value, source) in w["fields"].items():
                lines.append(f"  {field} = {json.dumps(value, ensure_ascii=False)}  ← {source}"[:300])
            args = {**w["path"], **{f: v for f, (v, _src) in w["fields"].items()}}
            try:
                if can_send:
                    text = self.call(w["route"], args=args, dry_run=True)
                else:
                    p = self.engine.preview(w["route"], args, issue_token=False)
                    text = self._render_write_preview(self.nav.handle(self.cat.by_id[w["route"]]),
                                                      self.cat.by_id[w["route"]], p)
            except self.ERRORS as e:
                lines.append(f"  preview failed: {e}")
                continue
            body = [ln for ln in text.split("\n") if not ln.startswith("to send:")]
            lines += body
            if any(ln.startswith("  change ") for ln in body) and can_send:
                lines.append(f'  to send: show the user this preview, then call "{w["route"]}" '
                             f"args={json.dumps(args, ensure_ascii=False)} confirm=true "
                             "(within 10 minutes, once)")
            elif not can_send:
                lines.append('  read-only: "allow_writes" is off in the strike config, so this '
                             "preview cannot be confirmed; it shows what would be sent")
        if left:
            lines.append("")
            lines.append(f"NOT PREPARED ({len(left)}) — the user supplies these, or Stripe does")
            for key, why in left[:30]:
                lines.append(f"  {key} — {why}"[:300])
            if len(left) > 30:
                lines.append(f'  … {len(left) - 30} more: look "requirements"')
        if any(" → " in src for w in writes for _v, src in w["fields"].values()):
            lines.append("a value found by name in another read is a lead, not proof: the "
                         "user checks each one in the preview before confirming")
        return nav_mod.clip("\n".join(lines), self._budget(budget, 8000))

    def _readable_source(self, rid: str) -> bool:
        """A read prepare may run on its own: REST, proven, no id beyond the
        account's."""
        row = self.cat.by_id.get(rid)
        if not row or not tree_mod.is_read(row) or row["t"] not in ("v1", "ajax", "appm"):
            return False
        if row.get("tp") or row.get("sess"):
            return False
        return all(p in nav_mod.AUTO_PARAMS for p in nav_mod.path_params(row["p"]))

    # ---------------------------------------------------------------------------
    # keep
    # ---------------------------------------------------------------------------

    def _canonical(self, at: str) -> str:
        """An address worth keeping something on, in its one spelling."""
        at = (at or "").strip()
        if not at:
            raise mem_mod.MemoryError_('keep needs at="<address>" (a route, an area, a branch)')
        if HANDLE_RE.match(at) and at[1:2].isdigit():
            raise mem_mod.MemoryError_(
                "a stored response is temporary; keep the route (and a pick path) instead, "
                'or write it to a file with save="/abs/path.json"')
        if at in self.cat.by_id or at in self.cat.op_index:
            return self.cat.resolve(at)
        self.nav.look(at)       # raises NotFound for a place that does not exist
        return at

    @_redacted
    def keep(self, at: str = "", note: str | None = None, name: str | None = None,
             args: dict | None = None, variables: dict | None = None,
             pick: str | None = None, forget: bool = False,
             save: str | None = None, overwrite: bool = False) -> str:
        if save is not None:
            return self._save(at, save, overwrite)
        if forget:
            key = (name or at or "").strip()
            if key in self.cat.op_index:
                key = self.cat.resolve(key)
            return "forgot " + self.memory.forget(key)
        at = self._canonical(at)
        if name:
            if name.strip().lower() in RESERVED:
                raise mem_mod.MemoryError_(f"{name!r} is an address of its own; pick another "
                                           "pin name")
            if (args or variables or pick) and at not in self.cat.by_id:
                raise mem_mod.MemoryError_("only a route can be pinned with arguments")
            self.memory.pin(name, at, args, variables, pick, note)
            saved = at in self.cat.by_id
            return (f"pinned {name} → {self._short(at)}"
                    + (f' — call "{name}" runs it' if saved else f' — look "{at}" opens it'))
        if not note:
            raise mem_mod.MemoryError_('keep needs note="…" (a note) or name="<pin>" (a pin)')
        n = self.memory.note(at, note)
        return f"noted on {self._short(at)} ({n} note{'s' if n != 1 else ''} there)"

    def _save(self, at: str, path: str, overwrite: bool) -> str:
        at = (at or "").strip()
        m = HANDLE_RE.match(at)
        if not (m and at[1:2].isdigit() and (not m.group(2) or m.group(2)[0] in ".[")):
            raise export_mod.ExportError(
                f'save= writes a stored answer: at="r7" or at="r7.data" (got {at!r}); '
                "call the route first, then keep its handle")
        entry = self.store().get(m.group(1))
        sub = m.group(2)
        sub = sub[1:] if sub.startswith(".") else sub
        value = shape.pick(entry["body"], sub) if sub else entry["body"]
        out = export_mod.save(value, path, overwrite=bool(overwrite))
        live = entry.get("live") or ""
        warn = " · TEST data (sandbox), not the live account" if live == "test" else ""
        return (f"saved {at} ({self._short(entry['route'])}, {mem_mod.ago(entry['ts'])}) → "
                f"{out['path']} · {out['note']} · {_size(out['bytes'])} · mode 0600{warn}")

    # ---------------------------------------------------------------------------
    # session
    # ---------------------------------------------------------------------------

    def session(self, action: str = "status", interval_s: int = 3600) -> str:
        action = (action or "status").strip().lower()
        if action not in ("status", "refresh", "watch", "unwatch", "forget"):
            raise sess_mod.SessionError(
                f"session action {action!r}: use status, refresh, watch, unwatch or forget")
        if self._injected:
            self._wire()
            if self.mgr is None:
                raise sess_mod.SessionError("no session manager (running on an injected transport)")
        mgr = self._session_mgr()
        head_note = ""
        if action == "refresh":
            mgr.refresh(reason="session tool")
            head_note = "refreshed from the browser's own login"
        elif action == "forget":
            gone = mgr.forget()
            self._unwire()
            head_note = ("forgot " + " and ".join(gone) if gone else "nothing to forget") + \
                "; the next call reads the browser's login afresh"
            mgr = self._session_mgr() if self.cfg is not None else mgr
        elif action == "watch":
            if not (self.monitor and self.monitor.is_alive()):
                self.monitor = Monitor(mgr, self._log, interval_s)
                self.monitor.start()
        elif action == "unwatch":
            if self.monitor:
                self.monitor.stop_flag.set()
                self.monitor = None
        st = mgr.status()
        alive = bool(self.monitor and self.monitor.is_alive())
        sess = st.get("session")
        if isinstance(sess, dict):
            age = sess.get("age_s")
            head = (f"session — {sess.get('email')} ({sess.get('user_id')}) · fetched "
                    f"{sess.get('fetched_at')}"
                    + (f" · {mem_mod.ago(0, now=float(age))}" if age is not None else ""))
        else:
            head = f"session — {sess}"
        lines = [head,
                 f"  account   {st.get('account_id')}{_origin(st.get('account_from'))}",
                 f"  user      {st.get('expected_email')}{_origin(st.get('email_from'))}",
                 f"  browser   {st.get('browser')}",
                 f"  config    {st.get('config')}",
                 f"  writes    {'ON (preview, then confirm)' if st.get('allow_writes') else 'off (read-only)'}",
                 f"  heartbeat {'every ' + str(self.monitor.interval_s) + ' s' if alive and self.monitor else 'off'}"]
        if head_note:
            lines.insert(0, head_note)
        return "\n".join(lines)

    def close(self) -> None:
        """Release the catalog's file handle (a long-lived server never needs to)."""
        self.cat.close()

    # -- the errors every front door reports the same way --------------------------

    ERRORS = (cat_mod.NotFound, cat_mod.Stale, tr_mod.TransportError, cb_mod.Refused,
              sess_mod.SessionError, config_mod.ConfigError, eng_mod.Forbidden,
              mem_mod.MemoryError_, shape.PathError, export_mod.ExportError)
