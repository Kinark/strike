"""The account engine: one account, read and written through the strike
catalog, session manager, transport and call builder — so the panel, the MCP
server and the CLI can never disagree about a route, a header or an auth rule.

What it adds on top of the transport:

  * a read store — every response kept whole (in memory only; account data is
    never written to disk), hashed, scanned for attention signals, and diffed
    against the previous read of the same node;
  * the one write path every front end uses: `write()` sends every value given
    at once, beside a read of the object it edits (`preview()` only shows it);
  * scans in the background lane of the request clock, three reads in flight
    (the pacer's rate), so an interactive read never waits behind one.

Wire calls run outside the engine's lock (the session manager and the clock
are thread-safe); the lock guards the store and the pending previews.

Gateway mutations are sent like REST writes: a mutation on the hand-checked
list in `verified.py` sends its listed document, any other its captured one.
"""
from __future__ import annotations

import collections
import hashlib
import json
import re
import secrets
import threading
import time

from . import call_builder as cb_mod
from . import catalog as cat_mod
from . import cases as cases_mod
from . import checkup as checkup_mod
from . import forms, health, signals, standing as standing_mod, tree as tree_mod
from . import plain as plain_mod
from . import recourse, requirements as req_mod, situation as situation_mod
from . import session as sess_mod
from . import transport as tr_mod
from . import verified as verified_mod

Refused = tr_mod.Refused
SessionError = sess_mod.SessionError
SessionExpired = tr_mod.SessionExpired
TransportError = tr_mod.TransportError
NotFound = cat_mod.NotFound

PREVIEW_TTL_S = 600
MAX_PENDING = 40
REPEAT_WINDOW_S = 600           # how long a send is remembered, to name its repeat
UPLOAD_ROUTE = "POST /v1/files"
DOCUMENT_ARG = "$document"      # a gateway address with no captured document
MAX_CHANGES = 400
MAX_DIFF_ROWS = 120
MAX_FLAT = 6000
SCAN_SKIP_FRESH_S = 180
SCAN_WORKERS = 3           # the transport's pacer holds 3 rps; more would only queue

# what "where do I stand" is made of: ten reads, then one per support case
CAPABILITIES = "GET /v1/accounts/{account}/capabilities"
SITUATION_READS: tuple[tuple[str, dict], ...] = (
    (standing_mod.ACCOUNT, {}), (standing_mod.BALANCE, {}), (standing_mod.PAUSED, {}),
    (standing_mod.BANNER, {}), (standing_mod.RISK, {}), (checkup_mod.PERSONS, {}),
    (CAPABILITIES, {}), (checkup_mod.BANKS, {}), (checkup_mod.COMPANY, {}),
    (cases_mod.LIST_ROUTE, tree_mod.SUPPORT_CASES_ARGS),
)
DASHBOARD = "https://dashboard.stripe.com"
# the Dashboard's own pages for what the route map has no field for
DASH_PAGES = {"business": "/{account}/settings/business-details",
              "people": "/{account}/settings/update/summary",
              "person": "/{account}/settings/update/summary/persons/{person}",
              "status": "/{account}/account/status"}


is_wire_write = tr_mod.is_wire_write


class _PreviewOnly:
    """A transport that can describe a request and has no way to send one."""

    def __init__(self, real, cfg: dict):
        self._real = real
        self.cfg = cfg

    def _headers(self, cls, s, opname):
        return self._real._headers(cls, s, opname)

    def _sess(self):
        return self._real._sess()

    def call(self, *a, **k):
        raise Refused("the preview transport cannot send")


def node_key(route_id: str, args: dict | None) -> str:
    if not args:
        return route_id
    return route_id + " " + json.dumps(args, sort_keys=True, separators=(",", ":"))


def flatten(v, prefix: str = "", out: dict | None = None) -> dict:
    """JSON → {path: scalar}; bounded, for diffing two reads of one node."""
    out = {} if out is None else out
    if len(out) >= MAX_FLAT:
        return out
    if isinstance(v, dict):
        if not v and prefix:
            out[prefix] = "{}"
        for k, x in v.items():
            flatten(x, f"{prefix}.{k}" if prefix else str(k), out)
    elif isinstance(v, list):
        if not v and prefix:
            out[prefix] = "[]"
        for i, x in enumerate(v):
            flatten(x, f"{prefix}[{i}]", out)
    else:
        out[prefix] = v
    return out


def gql_variables(args: dict, example: str | None = None) -> dict:
    """Form text → GraphQL variables. The form only produces strings, but a
    variable may be a list, an object, a number or a boolean. A value that
    parses as JSON of one of those kinds is sent as that — unless the captured
    request shows the same variable as a string (an all-digit id stays a
    string). Anything else stays the text that was typed; empty is left out."""
    try:
        known = (json.loads(example) or {}).get("variables") or {} if example else {}
    except (ValueError, AttributeError):
        known = {}
    out = {}
    for k, v in (args or {}).items():
        if v == "" or v is None:
            continue
        if isinstance(v, str) and not isinstance(known.get(k), str) and (
                v[:1] in "[{" or v in ("true", "false", "null")
                or re.fullmatch(r"-?\d+(\.\d+)?", v)):
            try:
                v = json.loads(v)
            except ValueError:
                pass
        out[k] = v
    return out


def diff_bodies(before, after) -> list[dict]:
    a, b = flatten(before), flatten(after)
    rows = []
    for path in sorted(set(a) | set(b)):
        if a.get(path, forms.MISSING) != b.get(path, forms.MISSING):
            rows.append({"path": path,
                         "before": a.get(path) if path in a else None,
                         "after": b.get(path) if path in b else None,
                         "kind": "changed" if path in a and path in b
                         else ("added" if path in b else "removed")})
            if len(rows) >= MAX_DIFF_ROWS:
                break
    return rows


def items_of(body) -> list[dict]:
    """The list a response is about, if it is about one: [{id, label}]."""
    seq = None
    if isinstance(body, list):
        seq = body
    elif isinstance(body, dict):
        for k in ("data", "nodes", "items", "results", "rows"):
            if isinstance(body.get(k), list):
                seq = body[k]
                break
        if seq is None:
            lists = [v for v in body.values()
                     if isinstance(v, list) and v and isinstance(v[0], dict)]
            if len(lists) == 1:
                seq = lists[0]
    out = []
    for it in seq or []:
        if not isinstance(it, dict):
            continue
        ident = it.get("id") or it.get("token")
        if not isinstance(ident, str) or not ident:
            continue
        label = ""
        for k in ("name", "nickname", "display_name", "email", "description", "url",
                  "bank_name", "status", "type"):
            v = it.get(k)
            if isinstance(v, str) and v:
                label = v
                break
        if not label and it.get("first_name"):
            label = " ".join(x for x in (it.get("first_name"), it.get("last_name")) if x)
        out.append({"id": ident, "label": label[:80]})
        if len(out) >= 200:
            break
    return out


class Engine:
    def __init__(self, cfg: dict, account: dict, catalog, tree: tree_mod.Tree | None,
                 primary: bool = True, log=None,
                 transport=None, client: str = "panel"):
        self.account_id = account["id"]
        self.label = account.get("label") or ""
        self.cat = catalog
        self.tree = tree
        self.client = client
        self._log_out = log or (lambda msg: None)
        self.notice = ""

        c = dict(cfg)
        c["account_id"] = self.account_id
        if not primary:
            # one session file per account: a key fetched for one account is
            # never reused for another
            c["session"] = dict(c["session"],
                                name=f"{c['session']['name']}-{self.account_id[-6:]}")
        self.cfg = c
        if transport is None:
            self.mgr = sess_mod.SessionManager(c, log=self._log)
            transport = tr_mod.Transport(self.mgr, log=self._log, client=client)
        else:
            self.mgr = getattr(transport, "mgr", None)
        self.tr = transport
        self.cb = cb_mod.CallBuilder(catalog, self.tr, c, log=self._log)
        # previews: a builder whose transport cannot send anything
        self.cb_preview = cb_mod.CallBuilder(catalog, _PreviewOnly(self.tr, c), c, log=self._log)

        self.lock = threading.RLock()
        self.entries: dict[str, dict] = {}
        self.changes: collections.deque = collections.deque(maxlen=MAX_CHANGES)
        self.writes: list[dict] = []
        self._pending: dict[str, dict] = {}
        self._seq = 0
        self.scan_state = {"running": False, "scope": "", "done": 0, "total": 0,
                           "current": "", "errors": 0, "error": "", "started": 0.0,
                           "finished": 0.0, "skipped": 0}
        self._scan_stop = threading.Event()
        self._scan_thread: threading.Thread | None = None
        self._field_names: dict[str, set] = {}
        # replies sent to support cases from here: {case id: [{at, text}]}. Stripe's
        # copy shows one late, so the case shows it as pending until then.
        self._replies: dict[str, list] = {}
        # what was sent a moment ago, by the request's own print, so the same
        # thing sent twice can be said to be a repeat: {print: {at, state}}
        self._sent: dict[str, dict] = {}
        self._situation: tuple | None = None

    def _log(self, msg: str) -> None:
        # the suite's log lines never carry a secret; the login wall's line is
        # the one the user must see
        if "login wall" in msg or "refresh" in msg:
            self.notice = msg
        self._log_out(msg)

    # -- helpers ---------------------------------------------------------------

    def _auto_args(self, rec: dict, args: dict) -> dict:
        out = dict(args)
        if rec["t"] != "gateway":
            for p in tree_mod.path_params(rec["p"]):
                if p in tree_mod.AUTO_PARAMS and not out.get(p):
                    out[p] = self.account_id
        return out

    def session(self) -> dict:
        if self.mgr is None:
            return {"session": "injected transport", "browser": "", "notice": self.notice}
        st = self.mgr.status()
        return {"session": st.get("session"), "browser": st.get("browser"),
                "notice": self.notice}

    # -- reads -----------------------------------------------------------------

    def read(self, route_id: str, args: dict | None = None,
             background: bool = False) -> dict:
        """Run one read and store its whole answer. Raises NotFound, Refused
        (not a read), SessionError/SessionExpired, TransportError."""
        rec = self.cat.light(route_id)
        if not tree_mod.is_read(rec):
            raise Refused(f"{rec['id']} is not a read — open it as a form instead")
        args = {k: v for k, v in (args or {}).items() if v not in (None, "")}
        call_args = self._auto_args(rec, args)
        wire = {"headers": tree_mod.HEADER_OVERRIDES.get(rec["id"]),
                "background": background}
        try:
            if rec["t"] == "gateway":
                res = self.cb.build(rec["id"], variables=gql_variables(
                    call_args, self.cat.full(rec["id"]).get("example")) or None, **wire)
            else:
                res = self.cb.build(rec["id"], args=call_args, **wire)
        except Refused as e:
            res = {"status": 0, "ms": 0, "liveness": "", "error": str(e)}
        with self.lock:
            self.notice = ""
            return self._store(rec, args, res)

    def record(self, route_id: str, args: dict | None, res: dict) -> dict:
        """Store an answer another front end already fetched (an agent's
        read), so every reader of this engine sees it."""
        rec = self.cat.light(route_id)
        with self.lock:
            return self._store(rec, {k: v for k, v in (args or {}).items()
                                     if v not in (None, "")}, res)

    def _store(self, rec: dict, args: dict, res: dict) -> dict:
        key = node_key(rec["id"], args)
        is_json = "json" in res
        body = res.get("json") if is_json else res.get("text", "")
        raw = json.dumps(body, sort_keys=True, default=str)
        digest = hashlib.sha1(raw.encode()).hexdigest()
        sigs = signals.scan(rec["id"], res["status"], res.get("liveness", ""), body) \
            if not res.get("error") else []
        if isinstance(body, dict) and isinstance(body.get("id"), str) \
                and body["id"].startswith("acct_") and body["id"] != self.account_id \
                and rec["id"] in ("GET /v1/account", "GET /v1/accounts/{account}"):
            sigs.insert(0, {"sev": signals.CRITICAL, "rule": "identity", "path": "id",
                            "label": "This answer is for a different account",
                            "detail": "The account id in the response is not the one "
                                      "this panel is configured for."})
        prev = self.entries.get(key)
        self._seq += 1
        entry = {
            "key": key, "id": rec["id"], "args": args, "status": res["status"],
            "ms": res.get("ms", 0), "liveness": res.get("liveness", ""),
            "at": time.time(), "isJson": is_json, "body": body, "bytes": len(raw),
            "hash": digest, "signals": sigs, "error": res.get("error", ""),
            "request": res.get("request"), "items": items_of(body) if is_json else [],
            "seq": self._seq, "changedAt": prev.get("changedAt") if prev else None,
            "reads": (prev["reads"] + 1) if prev else 1,
        }
        if prev and prev["hash"] != digest:
            entry["changedAt"] = entry["at"]
            self.changes.appendleft({
                "key": key, "id": rec["id"], "args": args, "at": entry["at"],
                "prevAt": prev["at"], "statusBefore": prev["status"],
                "statusAfter": entry["status"],
                "rows": diff_bodies(prev["body"], body)})
        self.entries[key] = entry
        return entry

    def summary(self, entry: dict | None) -> dict | None:
        """An entry without its body — what tree rows carry."""
        if not entry:
            return None
        return {"key": entry["key"], "status": entry["status"], "at": entry["at"],
                "ms": entry["ms"], "liveness": entry["liveness"], "bytes": entry["bytes"],
                "count": len(entry["items"]) if entry["items"] else None,
                "sig": signals.summarize(entry["signals"]), "error": entry["error"],
                "changedAt": entry["changedAt"]}

    def entry(self, route_id: str, args: dict | None = None) -> dict | None:
        return self.entries.get(node_key(route_id, {k: v for k, v in (args or {}).items()
                                                    if v not in (None, "")}))

    def entries_of(self, route_id: str) -> list[dict]:
        return [e for e in self.entries.values() if e["id"] == route_id]

    def suggestions(self, rec: dict) -> dict:
        """For each path parameter of a route: ids already seen in the list it
        belongs to (the read of the path up to that parameter)."""
        out: dict[str, list[dict]] = {}
        if rec["t"] == "gateway" or self.tree is None:
            return out
        segs = rec["p"].strip("/").split("/")
        for i, seg in enumerate(segs):
            if not (seg.startswith("{") and seg.endswith("}")):
                continue
            name = seg[1:-1]
            if name in tree_mod.AUTO_PARAMS:
                continue
            list_path = "/" + "/".join(segs[:i])
            found: list[dict] = []
            for row in self.tree.by_path.get(list_path, []):
                for e in self.entries_of(row["id"]):
                    for it in e["items"]:
                        if all(f["id"] != it["id"] for f in found):
                            found.append(it)
            if found:
                out[name] = found[:60]
        return out

    # -- attention ---------------------------------------------------------------

    def attention(self) -> dict:
        """Every finding of every stored answer, most serious first. The same
        finding read from several answers (three payout lists naming the same
        failed payouts) is one row, led by the answer naming the most objects;
        the others ride on it as `also` [route id, args] — the fold the agents'
        `look "attention"` uses (health.folded)."""
        with self.lock:
            entries = list(self.entries.values())
        rows = []
        for e in entries:
            for s in e["signals"]:
                rows.append(dict(s, key=e["key"], id=e["id"], args=e["args"], at=e["at"]))
        rows.sort(key=lambda r: (signals.ORDER[r["sev"]], r["id"], r["key"], r["label"]))
        rows, folded = health.folded(rows, addr=lambda r: [r["id"], r["args"]])
        counts = {sev: sum(1 for r in rows if r["sev"] == sev) for sev in signals.ORDER}
        return {"rows": rows, "counts": counts, "nodes": len(entries), "folded": folded}

    def standing(self) -> dict:
        """The account's standing from the answers already held (standing.py);
        `at` maps each source route to when it was read."""
        bodies, at = [], {}
        with self.lock:
            for rid in standing_mod.SOURCES:
                e = self.entries.get(node_key(rid, {}))
                ok = bool(e) and e["status"] == 200 and e["isJson"] \
                    and isinstance(e["body"], dict) and e["liveness"] != "test"
                bodies.append(e["body"] if ok and e else None)
                if e:
                    at[rid] = e["at"]
        out = standing_mod.of(*bodies)
        out["at"] = at
        return out

    # -- the situation -------------------------------------------------------------

    def _held(self, route_id: str, args: dict | None = None):
        """(body, read at) of a live 200 answer the engine holds, else (None, at)."""
        e = self.entries.get(node_key(route_id, args or {}))
        if not e:
            return None, 0.0
        ok = e["status"] == 200 and e["isJson"] and isinstance(e["body"], dict) \
            and e["liveness"] != "test"
        return (e["body"] if ok else None), e["at"]

    def situation_plan(self) -> list[tuple[str, dict]]:
        return [(rid, dict(args)) for rid, args in SITUATION_READS if rid in self.cat.by_id]

    def case_plan(self) -> list[tuple[str, dict]]:
        """One read per support case the list names (cases.wanted)."""
        if cases_mod.CASE_ROUTE not in self.cat.by_id:
            return []
        with self.lock:
            body, _at = self._held(cases_mod.LIST_ROUTE, tree_mod.SUPPORT_CASES_ARGS)
        return [(cases_mod.CASE_ROUTE, {cases_mod.CASE_PARAM: cid})
                for cid in cases_mod.wanted(body)]

    def _knows(self, route_id: str, field: str) -> bool:
        """Whether the route map carries this field for this route."""
        names = self._field_names.get(route_id)
        if names is None:
            names = {f["n"] for f in self.form(route_id)["fields"]} \
                if route_id in self.cat.by_id else set()
            self._field_names[route_id] = names
        return field in names

    def dash_link(self, key: str) -> str:
        """A Dashboard page for something no form here can change."""
        if not key:
            return ""
        if key == "bank":
            return DASHBOARD + "/settings/payouts"
        name, _, ident = key.partition(":")
        if name == "person" and not ident:
            name = "people"
        path = DASH_PAGES.get(name)
        if not path or ("GET " + path) not in self.cat.by_id:
            return DASHBOARD
        return DASHBOARD + path.replace("{account}", self.account_id).replace("{person}", ident)

    def situation(self, now: float | None = None) -> dict:
        """What is going on, from the answers already held: nothing is read.
        The same answer for as long as no read lands (memo on the read
        counter), so a poll costs nothing."""
        now = time.time() if now is None else now
        memo = (self._seq, int(now // 3600))
        if self._situation and self._situation[0] == memo:
            return self._situation[1]
        at: dict[str, float] = {}
        bodies: dict[str, dict | None] = {}
        with self.lock:
            for rid, args in SITUATION_READS:
                bodies[rid], when = self._held(rid, args)
                if when:
                    at[rid] = when
            convs = {}
            for e in self.entries_of(cases_mod.CASE_ROUTE):
                cid = e["args"].get(cases_mod.CASE_PARAM)
                if cid and e["status"] == 200 and isinstance(e["body"], dict):
                    convs[cid] = e["body"]
        account = bodies[standing_mod.ACCOUNT]
        persons = bodies[checkup_mod.PERSONS]
        with self.lock:
            sent = {k: list(v) for k, v in self._replies.items()}
        case_out = cases_mod.analyse(bodies[cases_mod.LIST_ROUTE], convs, now, sent)
        reqs = req_mod.collect(account, bodies[CAPABILITIES], persons)
        due = [r["key"] for r in reqs["rows"]
               if not r["future"] and r["urgency"] in ("past_due", "currently_due")]
        check = checkup_mod.run(account, persons, bodies[checkup_mod.BANKS],
                                bodies[checkup_mod.COMPANY], asked=due)
        for it in check["items"]:
            it["dashUrl"] = self.dash_link(it["dash"])
            for ed in it["edits"]:
                for f in ed["fields"]:
                    f["known"] = self._knows(ed["route"], f["n"])
        out = situation_mod.build(
            now, self.account_id, account=account, balance=bodies[standing_mod.BALANCE],
            paused=bodies[standing_mod.PAUSED], banner=bodies[standing_mod.BANNER],
            risk=bodies[standing_mod.RISK], requirements=reqs, cases=case_out,
            checkup=check, persons=persons, known=self._knows)
        for row in out["asks"]:
            row["dashUrl"] = self.dash_link(row["dash"])
        facts = out["facts"]
        out["cases"] = case_out
        out["checkup"] = check
        out["doors"] = recourse.doors(facts["country"], facts["state"])
        out["letter"] = recourse.letter(facts)
        out["record"] = recourse.record(facts, case_out["cases"])
        out["at"] = at
        out["writes"] = True
        self._situation = (memo, out)
        return out

    # -- scans -------------------------------------------------------------------

    def start_scan(self, scope: str, plan: list[tuple[str, dict]], fresh: bool = False,
                   follow=None) -> dict:
        """`follow()` returns a second plan once the first has run: reads that
        depend on an answer of the first (one conversation per listed case)."""
        with self.lock:
            if self.scan_state["running"]:
                return dict(self.scan_state)
            self._scan_stop.clear()
            self.scan_state = {"running": True, "scope": scope, "done": 0,
                               "total": len(plan), "current": "", "errors": 0,
                               "error": "", "started": time.time(), "finished": 0.0,
                               "skipped": 0}
        self._scan_thread = threading.Thread(
            target=self._run_scan, args=(plan, fresh, follow), name="panel-scan", daemon=True)
        self._scan_thread.start()
        return dict(self.scan_state)

    def stop_scan(self) -> dict:
        self._scan_stop.set()
        return dict(self.scan_state)

    def _run_scan(self, plan: list[tuple[str, dict]], fresh: bool, follow=None) -> None:
        """SCAN_WORKERS reads in flight, taken in plan order. A dead session
        stops every worker (the reads not yet started are not sent); Stop lets
        the reads in flight finish and starts no more."""
        st = self.scan_state
        try:
            self._run_plan(plan, fresh)
            if follow and not self._scan_stop.is_set():
                more = follow()
                st["total"] += len(more)
                self._run_plan(more, fresh)
        finally:
            st["running"] = False
            st["current"] = ""
            st["finished"] = time.time()

    def _run_plan(self, plan: list[tuple[str, dict]], fresh: bool) -> None:
        st = self.scan_state
        jobs = iter(plan)
        take = threading.Lock()

        def worker() -> None:
            while not self._scan_stop.is_set():
                with take:
                    job = next(jobs, None)
                if job is None:
                    return
                route_id, args = job
                st["current"] = route_id
                have = self.entry(route_id, args)
                if have and not fresh and time.time() - have["at"] < SCAN_SKIP_FRESH_S:
                    with take:
                        st["skipped"] += 1
                        st["done"] += 1
                    continue
                try:
                    self.read(route_id, args, background=True)
                except (SessionError, SessionExpired) as e:
                    st["error"] = str(e)
                    self._scan_stop.set()
                    return
                except (TransportError, NotFound, Refused):
                    with take:
                        st["errors"] += 1
                with take:
                    st["done"] += 1

        n = max(1, min(SCAN_WORKERS, len(plan)))
        threads = [threading.Thread(target=worker, name=f"panel-scan-{i}", daemon=True)
                   for i in range(n)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

    # -- writes ------------------------------------------------------------------

    def form(self, route_id: str) -> dict:
        full = self.cat.full(route_id)
        desc = forms.describe(full)
        ex = full.get("example")
        desc["jsonBody"] = False
        if full["t"] != "gateway" and isinstance(ex, str) and ex.lstrip().startswith("{"):
            # the Dashboard sent this route JSON; the panel form-encodes (as the
            # suite does) — say so rather than hide the difference
            desc["jsonBody"] = True
        listed = verified_mod.of(full["id"]) if full["t"] == "gateway" else None
        if listed:
            desc["fields"] = verified_mod.form_fields(listed)
        desc["verified"] = verified_mod.describe(listed) if listed else None
        # a gateway address with no captured document takes one typed in; the
        # gateway's own address takes one in place of what was captured there
        desc["needsDocument"] = bool(full["t"] == "gateway" and not listed and not ex)
        if desc["needsDocument"] or tree_mod.is_gateway_itself(full):
            desc["fields"] = [{"n": DOCUMENT_ARG, "ty": "str", "top": DOCUMENT_ARG,
                               "req": desc["needsDocument"], "list": False, "long": True,
                               "label": "GraphQL document",
                               "note": "The document to send. Every other field is one of "
                                       "its variables; add the ones it declares."}] \
                + [f for f in desc["fields"] if f["n"] != DOCUMENT_ARG]
        twin = self._twin(full)
        desc["twin"] = twin["id"] if twin else None
        return desc

    def twin(self, rec: dict) -> dict | None:
        """The read that shows what a write edits (None when there is none)."""
        return self._twin(rec)

    def _twin(self, rec: dict) -> dict | None:
        """The read on the same path — the live object a POST/PUT edits."""
        if rec["t"] == "gateway" or rec["m"] not in ("POST", "PUT", "PATCH") \
                or rec.get("enc") == "multipart":       # an upload creates, never edits
            return None
        twin = self.cat.by_id.get("GET " + rec["p"])
        return twin if twin and tree_mod.is_read(twin) else None

    def preview(self, route_id: str, args: dict | None, files: dict | None = None,
                issue_token: bool = True) -> dict:
        """The exact request a write would send and the live values it would
        change, with a token `confirm()` sends it by (`write()` does both).
        Sends nothing but (when the route has one) a fresh read of the object
        it edits. `files` ({part: Upload}) only for the multipart route;
        `issue_token` False only describes."""
        rec = self.cat.light(route_id)
        kind = tree_mod.route_kind(rec)
        if kind not in ("write", "delete", "gateway") and not (kind == "upload" and files):
            raise Refused(f"{rec['id']} is not a write")
        desc = self.form(rec["id"])
        # '' is kept: emptying a field that holds a live value is a change
        # (minimal_patch drops it again when there was nothing live to clear)
        client_args = {k: v for k, v in (args or {}).items() if v is not None and v != []}
        files = dict(files or {})
        out = {"id": rec["id"], "kind": kind, "writesEnabled": True,
               "token": None, "sendable": False, "why": "", "changes": [],
               "unchanged": [], "twin": None, "target": {}}

        if rec["t"] == "gateway":
            listed = verified_mod.of(rec["id"])
            if listed:
                return self._preview_verified(rec, listed, client_args, out, issue_token)
            document = client_args.pop(DOCUMENT_ARG, None) or None
            variables = gql_variables(client_args, self.cat.full(rec["id"]).get("example")) or None
            built = self.cb_preview.build(rec["id"], variables=variables, document=document,
                                          dry_run=True)
            out["request"] = built["request"]
            out["changes"] = [{"field": k, "before": None, "after": v, "known": False}
                              for k, v in (variables or {}).items()]
            out["sendable"] = True
            if issue_token:
                out["token"] = self._issue({"id": rec["id"], "args": variables or {},
                                            "files": {}, "request": out["request"],
                                            "body": built["body"], "document": document})
            return out

        path_params = desc["pathParams"]
        missing = [p for p in path_params
                   if p not in tree_mod.AUTO_PARAMS and not client_args.get(p)]
        if missing:
            raise Refused("fill the path parameter"
                          + ("s " if len(missing) > 1 else " ") + ", ".join(missing))
        wire = forms.normalize(self._auto_args(rec, client_args), desc["fields"], path_params)
        # the object this request acts on, as previewed
        out["target"] = {p: wire[p] for p in path_params if p not in tree_mod.AUTO_PARAMS}

        twin = self._twin(rec)
        live = None
        if twin:
            try:
                e = self.read(twin["id"], {p: wire[p] for p in path_params
                                           if p not in tree_mod.AUTO_PARAMS})
                out["twin"] = {"id": twin["id"], "status": e["status"], "at": e["at"]}
                if e["status"] == 200 and e["isJson"] and isinstance(e["body"], dict) \
                        and e["body"].get("object") != "list":
                    live = e["body"]
            except (TransportError, Refused):
                out["twin"] = {"id": twin["id"], "status": 0, "at": time.time()}
        # the live read only describes: every value given is sent
        patch = forms.minimal_patch(wire, path_params, live)
        out["changes"] = patch["changes"]
        out["unchanged"] = patch["unchanged"]
        send = wire

        out["request"] = self.cb_preview.build(rec["id"], args=send, files=files or None,
                                               dry_run=True)["request"]
        out["sendable"] = True
        if not issue_token:
            return out
        out["token"] = self._issue({"id": rec["id"], "args": send, "files": files,
                                    "request": out["request"]})
        return out

    def _issue(self, pend: dict) -> str:
        """A single-use token for exactly this previewed request. An upload's
        bytes ride in its preview, so only the newest upload preview is kept."""
        token = secrets.token_urlsafe(18)
        with self.lock:
            self._prune_pending()
            if pend.get("files"):
                for t in [t for t, p in self._pending.items() if p.get("files")]:
                    del self._pending[t]
            self._pending[token] = dict(pend, at=time.time())
        return token

    def _preview_verified(self, rec: dict, listed, client_args: dict, out: dict,
                          issue_token: bool) -> dict:
        """A listed gateway mutation: its own document, only its own variables,
        each checked; the read that shows the object it acts on, read now."""
        try:
            variables = verified_mod.check(listed, client_args)
        except verified_mod.Invalid as e:
            raise Refused(str(e)) from e
        built = self.cb_preview.build(rec["id"], variables=variables, dry_run=True,
                                      verified=True)
        out["request"] = built["request"]
        out["verified"] = verified_mod.describe(listed)
        out["changes"] = [{"field": k, "before": None, "after": v, "known": False}
                          for k, v in variables.items()]
        # the object it acts on
        out["target"] = {v.name: variables[v.name] for v in listed.variables
                         if v.ids_from and isinstance(variables.get(v.name), str)}
        after, var = listed.after
        if after and var and variables.get(var) and after in self.cat.by_id:
            try:
                e = self.read(after, {var: variables[var]})
                out["twin"] = {"id": after, "status": e["status"], "at": e["at"]}
            except (TransportError, Refused):
                out["twin"] = {"id": after, "status": 0, "at": time.time()}
        out["sendable"] = True
        if issue_token:
            out["token"] = self._issue({"id": rec["id"], "args": variables, "files": {},
                                        "request": out["request"], "body": built["body"],
                                        "verified": True})
        return out

    def discard(self, token: str) -> None:
        """Drop a preview that will not be confirmed."""
        with self.lock:
            self._pending.pop(token, None)

    def _prune_pending(self) -> None:
        now = time.time()
        for t in [t for t, p in self._pending.items() if now - p["at"] > PREVIEW_TTL_S]:
            del self._pending[t]
        while len(self._pending) >= MAX_PENDING:
            del self._pending[next(iter(self._pending))]

    def _confirm_gateway(self, rec: dict, pend: dict) -> dict:
        """Send a gateway mutation as previewed: its listed document when it is
        on the verified list, its captured one otherwise. Sent once."""
        verified = bool(pend.get("verified"))
        listed = verified_mod.of(rec["id"]) if verified else None
        try:
            res = self.cb.build(rec["id"], variables=pend["args"] or None, verified=verified,
                                document=pend.get("document"))
        except TransportError:
            with self.lock:
                self.writes.append({"at": time.time(), "id": rec["id"], "status": 0})
            raise
        body = res.get("json") if "json" in res else res.get("text", "")
        # a gateway answers 200 with `errors` when the mutation was refused
        refused = isinstance(body, dict) and body.get("errors") and not any(
            (body.get("data") or {}).values())
        ok = 200 <= res["status"] < 300 and not refused
        with self.lock:
            self.writes.append({"at": time.time(), "id": rec["id"], "status": res["status"],
                                "refused": bool(refused)})
        self._log_out(f"write sent: {rec['id']} -> {res['status']}"
                      + (" (refused by the gateway)" if refused else ""))
        out = {"status": res["status"], "ok": ok, "ms": res.get("ms", 0),
               "liveness": res.get("liveness", ""), "request": res.get("request"),
               "body": body, "isJson": "json" in res, "reread": None}
        after, var = listed.after if listed else ("", "")
        if ok and after and var and pend["args"].get(var) and after in self.cat.by_id:
            try:
                out["reread"] = self.summary(self.read(after, {var: pend["args"][var]}))
            except (TransportError, Refused, SessionError):
                pass
        return out

    @staticmethod
    def _print(route_id: str, args: dict | None, files: dict | None) -> str:
        """One request's print: the route, every value and each file's digest."""
        parts = sorted((k, getattr(u, "sha256", "")) for k, u in (files or {}).items())
        raw = json.dumps([route_id, args or {}, parts], sort_keys=True, default=str)
        return hashlib.sha256(raw.encode()).hexdigest()

    def repeat(self, route_id: str, args: dict | None, files: dict | None = None,
               now: float | None = None) -> dict | None:
        """The same request, sent from here within the last REPEAT_WINDOW_S,
        when it landed, may have landed or is still on its way: {state, ago,
        what, says}. None when it was never sent or Stripe refused it."""
        if route_id == cases_mod.REPLY_ROUTE:
            args = dict(args or {})
            args["message"] = cases_mod.reply_text(str(args.get("message") or ""))
        now = time.time() if now is None else now
        with self.lock:
            for k in [k for k, v in self._sent.items() if now - v["at"] > REPEAT_WINDOW_S]:
                del self._sent[k]
            was = self._sent.get(self._print(route_id, args, files))
        if not was or was["state"] == "refused":
            return None
        what = ("message" if route_id == cases_mod.REPLY_ROUTE
                else "file" if route_id == UPLOAD_ROUTE else "change")
        ago = max(0, int(now - was["at"]))
        return {"state": was["state"], "ago": ago, "what": what,
                "says": plain_mod.repeat_says(was["state"], what, ago)}

    def _remember(self, key: str, state: str) -> dict | None:
        """Record what became of a send; returns what was recorded before."""
        with self.lock:
            was = self._sent.get(key)
            self._sent[key] = {"at": time.time(), "state": state}
        return was

    def _forget(self, key: str, was: dict | None) -> None:
        """A send that never left: the record reads as it did before it."""
        with self.lock:
            if was is None:
                self._sent.pop(key, None)
            else:
                self._sent[key] = was

    def write(self, route_id: str, args: dict | None, files: dict | None = None,
              again: bool = True) -> dict:
        """Send a write now, every value as given; the live object is read
        beside it only to show what changes. A reply to a support case is
        sent as Stripe will store it, and remembered until its copy shows it.

        `again` False is for a person at a button: the same request sent a
        moment ago is not sent a second time; the receipt carries `repeat`
        (what happened to the first) and `sent` False, and the caller asks."""
        reply = route_id == cases_mod.REPLY_ROUTE
        if reply:
            args = dict(args or {})
            args["message"] = cases_mod.reply_text(str(args.get("message") or ""))
            if not args["message"]:
                raise Refused("write the message first")
        before = self.repeat(route_id, args, files)
        if before and not again:
            return {"sent": False, "ok": False, "status": 0, "why": before["says"],
                    "repeat": before, "request": None, "changes": [], "unchanged": [],
                    "body": None, "isJson": False, "reread": None, "ms": 0, "liveness": ""}
        p = self.preview(route_id, args, files=files)
        if not p["token"]:
            return {"sent": False, "ok": False, "status": 0, "why": p["why"],
                    "request": p.get("request"), "changes": p["changes"],
                    "unchanged": p["unchanged"], "body": None, "isJson": False,
                    "reread": None, "ms": 0, "liveness": ""}
        key = self._print(route_id, args, files)
        was = self._remember(key, "sending")
        try:
            r = self.confirm(p["token"])
        except (Refused, tr_mod.SessionExpired):
            self._forget(key, was)          # refused before it left, or signed out
            raise
        except TransportError:
            # no answer: it may have arrived all the same, unless it never left
            w = tr_mod.watching()
            if w is None or w.left:
                self._remember(key, "unknown")
            else:
                self._forget(key, was)
            raise
        # a 5xx is Stripe failing on its side: what it did with the request is not known
        self._remember(key, "sent" if r["ok"] else "unknown" if r["status"] >= 500 else "refused")
        if before:
            r = dict(r, repeat=before)
        if reply and r["ok"]:
            with self.lock:
                self._replies.setdefault(str(args.get(cases_mod.CASE_PARAM) or ""), []).append(
                    {"at": int(time.time()), "text": args["message"]})
                self._seq += 1          # the case reads differently now: pages draw it again
        return dict(r, sent=True, changes=p["changes"], unchanged=p["unchanged"],
                    id=p["id"], kind=p["kind"], twin=p["twin"])

    def reply(self, case_id: str, text: str, again: bool = True) -> dict:
        """Answer a support case: the Dashboard's own reply route."""
        return self.write(cases_mod.REPLY_ROUTE,
                          {cases_mod.CASE_PARAM: case_id, "message": text}, again=again)

    def attach(self, route_id: str, args: dict | None, field: str, key: str,
               upload, again: bool = True) -> dict:
        """Answer a document requirement in one step: upload the file (the
        purpose Stripe names for that requirement), then write the id it
        answers into the field that asked. Returns the second write's receipt
        with the file's id; the upload's own receipt when it did not land."""
        purpose = req_mod.upload_purpose(key) or "account_requirement"
        up = self.write(UPLOAD_ROUTE, {"purpose": purpose}, files={upload.part: upload},
                        again=again)
        body = up.get("body")
        file_id = body.get("id") if isinstance(body, dict) else None
        if not up.get("ok") or not isinstance(file_id, str):
            return dict(up, step="upload")
        name, many = req_mod.file_field(field)
        out = self.write(route_id, dict(args or {}, **{name: [file_id] if many else file_id}))
        return dict(out, step="attach", file=file_id, purpose=purpose)

    def confirm(self, token: str) -> dict:
        """Send the previewed request, once. Refuses an unknown, expired or used
        token."""
        with self.lock:
            self._prune_pending()
            pend = self._pending.pop(token, None)
        if not pend:
            raise Refused("that preview has expired or was already used — "
                          "review the request again")
        rec = self.cat.light(pend["id"])
        if rec["t"] == "gateway":
            return self._confirm_gateway(rec, pend)
        files = pend.get("files") or None
        try:
            res = self.cb.build(rec["id"], args=pend["args"], files=files)
        except TransportError:
            with self.lock:
                self.writes.append({"at": time.time(), "id": rec["id"], "status": 0})
            raise
        ok = 200 <= res["status"] < 300
        with self.lock:
            self.writes.append({"at": time.time(), "id": rec["id"], "status": res["status"]})
        self._log_out(f"write sent: {rec['id']} -> {res['status']}")
        out = {"status": res["status"], "ok": ok, "ms": res.get("ms", 0),
               "liveness": res.get("liveness", ""), "request": res.get("request"),
               "body": res.get("json") if "json" in res else res.get("text", ""),
               "isJson": "json" in res, "reread": None}
        twin = self._twin(rec)
        if ok and twin:
            try:
                params = tree_mod.path_params(rec["p"])
                e = self.read(twin["id"], {p: pend["args"][p] for p in params
                                           if p not in tree_mod.AUTO_PARAMS})
                out["reread"] = self.summary(e)
            except (TransportError, Refused, SessionError):
                pass
        return out
