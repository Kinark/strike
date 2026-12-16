"""The account engine: one account, read and written through the strike
catalog, session manager, transport and call builder — so the panel, the MCP
server and the CLI can never disagree about a route, a header or an auth rule.

What it adds on top of the transport:

  * a read store — every response kept whole (in memory only; account data is
    never written to disk), hashed, scanned for attention signals, and diffed
    against the previous read of the same node;
  * the one write path every front end uses: a preview re-reads the object a
    write edits and keeps only what differs; a confirm needs writes enabled AND
    a preview's one-time token AND that the request rebuilt at confirm time is
    identical to the one previewed; then it arms the transport's interlock for
    exactly that request (file digests included) and sends it once;
  * scans in the background lane of the request clock, three reads in flight
    (the pacer's rate), so an interactive read never waits behind one.

Wire calls run outside the engine's lock (the session manager, the clock and
the interlock are thread-safe); the lock guards the store and the pending
previews.

Gateway mutations are shown in full and never sent from here — the standing
rule of the 2026-12-12 replay incident — except the few on the hand-checked
list in `verified.py`, which take the same preview → token → confirm path as
REST, with the interlock armed for their exact document and variables.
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
from . import forms, health, signals, standing as standing_mod, tree as tree_mod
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
MAX_CHANGES = 400
MAX_DIFF_ROWS = 120
MAX_FLAT = 6000
SCAN_SKIP_FRESH_S = 180
SCAN_WORKERS = 3           # the transport's pacer holds 3 rps; more would only queue


class Forbidden(Exception):
    """A write was asked of a read-only front end."""


is_wire_write = tr_mod.is_wire_write
wire_key = tr_mod.wire_key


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
                 allow_writes: bool, primary: bool = True, log=None,
                 transport=None, client: str = "panel"):
        self.account_id = account["id"]
        self.label = account.get("label") or ""
        self.cat = catalog
        self.tree = tree
        self.allow_writes = bool(allow_writes)
        self.client = client
        self._log_out = log or (lambda msg: None)
        self.notice = ""

        c = dict(cfg)
        c["account_id"] = self.account_id
        c["allow_writes"] = self.allow_writes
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
        # previews: a builder that is allowed to *describe* writes and whose
        # transport cannot send anything
        self.cb_preview = cb_mod.CallBuilder(
            catalog, _PreviewOnly(self.tr, c), dict(c, allow_writes=True), log=self._log)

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

    # -- scans -------------------------------------------------------------------

    def start_scan(self, scope: str, plan: list[tuple[str, dict]], fresh: bool = False) -> dict:
        with self.lock:
            if self.scan_state["running"]:
                return dict(self.scan_state)
            self._scan_stop.clear()
            self.scan_state = {"running": True, "scope": scope, "done": 0,
                               "total": len(plan), "current": "", "errors": 0,
                               "error": "", "started": time.time(), "finished": 0.0,
                               "skipped": 0}
        self._scan_thread = threading.Thread(
            target=self._run_scan, args=(plan, fresh), name="panel-scan", daemon=True)
        self._scan_thread.start()
        return dict(self.scan_state)

    def stop_scan(self) -> dict:
        self._scan_stop.set()
        return dict(self.scan_state)

    def _run_scan(self, plan: list[tuple[str, dict]], fresh: bool) -> None:
        """SCAN_WORKERS reads in flight, taken in plan order. A dead session
        stops every worker (the reads not yet started are not sent); Stop lets
        the reads in flight finish and starts no more."""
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

        try:
            n = max(1, min(SCAN_WORKERS, len(plan)))
            threads = [threading.Thread(target=worker, name=f"panel-scan-{i}", daemon=True)
                       for i in range(n)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
        finally:
            st["running"] = False
            st["current"] = ""
            st["finished"] = time.time()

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
        twin = self._twin(full)
        desc["twin"] = twin["id"] if twin else None
        return desc

    def _read_only(self) -> str:
        """Why nothing can be sent, in the words of the switch this front end
        has (the panel's flag never turns on an agent's writes, nor back)."""
        if self.client == "panel":
            return ("This panel is running read-only. Restart it with --allow-writes "
                    "to be able to send this request.")
        return ('Read-only: writes are off for agents. "allow_writes": true in the '
                "strike config turns them on; until then nothing can be sent.")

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
        """The exact request a write would send, the live values it would
        change, and a one-time token to confirm exactly that. Sends nothing
        but (when the route has one) a fresh read of the object it edits.
        `files` ({part: Upload}) only for the multipart route; `issue_token`
        False describes without leaving anything confirmable behind."""
        rec = self.cat.light(route_id)
        kind = tree_mod.route_kind(rec)
        if kind not in ("write", "delete") and not (kind == "upload" and files):
            raise Refused(f"{rec['id']} is not a write")
        desc = self.form(rec["id"])
        # '' is kept: emptying a field that holds a live value is a change
        # (minimal_patch drops it again when there was nothing live to clear)
        client_args = {k: v for k, v in (args or {}).items() if v is not None and v != []}
        files = dict(files or {})
        out = {"id": rec["id"], "kind": kind, "writesEnabled": self.allow_writes,
               "token": None, "sendable": False, "why": "", "changes": [],
               "unchanged": [], "twin": None, "target": {}}

        if rec["t"] == "gateway":
            listed = verified_mod.of(rec["id"])
            if listed:
                return self._preview_verified(rec, listed, client_args, out, issue_token)
            out["request"] = self.cb_preview.build(
                rec["id"], variables=gql_variables(
                    client_args, self.cat.full(rec["id"]).get("example")) or None,
                dry_run=True)["request"]
            out["why"] = ("This gateway mutation is not on the verified list, so it is "
                          "shown, never sent. Replaying captured mutations executed real "
                          "writes on 2026-12-12; a mutation is sent only once its document "
                          "has been checked by hand and listed (verified.py). Look for a "
                          "REST route that does the same thing under 'Around it'.")
            return out

        path_params = desc["pathParams"]
        missing = [p for p in path_params
                   if p not in tree_mod.AUTO_PARAMS and not client_args.get(p)]
        if missing:
            raise Refused("fill the path parameter"
                          + ("s " if len(missing) > 1 else " ") + ", ".join(missing))
        wire = forms.normalize(self._auto_args(rec, client_args), desc["fields"], path_params)
        # the object this request acts on, as previewed: what a delete's
        # typed confirmation must match (never the form as it is now)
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
        patch = forms.minimal_patch(wire, path_params, live)
        out["changes"] = patch["changes"]
        out["unchanged"] = patch["unchanged"]
        send = patch["send"]
        body_fields = [k for k in send if k not in path_params]
        had_fields = [k for k in wire if k not in path_params]

        out["request"] = self.cb_preview.build(rec["id"], args=send, files=files or None,
                                               dry_run=True)["request"]
        if had_fields and not body_fields and not files:
            out["why"] = ("Every value already equals what is live on the account — "
                          "there is nothing to send.")
            return out
        if not self.allow_writes:
            out["why"] = self._read_only()
        else:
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
        # the object it acts on, typed back at the confirm (the decided shape:
        # a verified mutation needs --allow-writes AND its target's id typed)
        out["target"] = {v.name: variables[v.name] for v in listed.variables
                         if v.ids_from and isinstance(variables.get(v.name), str)}
        after, var = listed.after
        if after and var and variables.get(var) and after in self.cat.by_id:
            try:
                e = self.read(after, {var: variables[var]})
                out["twin"] = {"id": after, "status": e["status"], "at": e["at"]}
            except (TransportError, Refused):
                out["twin"] = {"id": after, "status": 0, "at": time.time()}
        if not self.allow_writes:
            out["why"] = self._read_only()
        else:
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

    def _confirm_verified(self, rec: dict, pend: dict) -> dict:
        """Send a listed gateway mutation exactly as previewed: same document,
        same variables, the interlock armed for that body alone, sent once."""
        listed = verified_mod.of(rec["id"])
        if not listed or not pend.get("verified"):
            raise Refused(f"{rec['id']} is not on the verified list; it is never sent")
        again = self.cb_preview.build(rec["id"], variables=pend["args"], dry_run=True,
                                      verified=True)
        if again["request"] != pend["request"] or again["body"] != pend["body"]:
            raise Refused("the request changed since it was previewed — review it again")
        try:
            with self.tr.armed("POST", rec["p"], again["body"]):
                res = self.cb.build(rec["id"], variables=pend["args"], confirm=True,
                                    verified=True)
        except TransportError as e:
            if getattr(e, "unsure", False):
                with self.lock:
                    self.writes.append({"at": time.time(), "id": rec["id"], "status": 0,
                                        "unsure": True})
            raise
        body = res.get("json") if "json" in res else res.get("text", "")
        # a gateway answers 200 with `errors` when the mutation was refused
        refused = isinstance(body, dict) and body.get("errors") and not any(
            (body.get("data") or {}).values())
        ok = 200 <= res["status"] < 300 and not refused
        with self.lock:
            self.writes.append({"at": time.time(), "id": rec["id"], "status": res["status"],
                                "unsure": bool(res.get("unsure")), "refused": bool(refused)})
        self._log_out(f"write sent: {rec['id']} -> {res['status']}"
                      + (" (refused by the gateway)" if refused else ""))
        out = {"status": res["status"], "ok": ok, "ms": res.get("ms", 0),
               "liveness": res.get("liveness", ""), "request": res.get("request"),
               "body": body, "isJson": "json" in res, "reread": None,
               "unsure": res.get("unsure", "")}
        after, var = listed.after
        if ok and after and var and pend["args"].get(var) and after in self.cat.by_id:
            try:
                out["reread"] = self.summary(self.read(after, {var: pend["args"][var]}))
            except (TransportError, Refused, SessionError):
                pass
        return out

    def confirm(self, token: str) -> dict:
        """Send exactly the previewed request. Refuses when the server is
        read-only, the token is unknown/expired/used, the route is a gateway
        mutation, or the request no longer rebuilds identically."""
        if not self.allow_writes:
            raise Forbidden(self._read_only())
        with self.lock:
            self._prune_pending()
            pend = self._pending.pop(token, None)
        if not pend:
            raise Refused("that preview has expired or was already used — "
                          "review the request again")
        rec = self.cat.light(pend["id"])
        if rec["t"] == "gateway":
            return self._confirm_verified(rec, pend)
        files = pend.get("files") or None
        again = self.cb_preview.build(rec["id"], args=pend["args"], files=files,
                                      dry_run=True)["request"]
        if again != pend["request"]:
            raise Refused("the request changed since it was previewed — "
                          "review it again")
        path, extra = cb_mod.fill_placeholders(rec["p"], pend["args"])
        try:
            with self.tr.armed(rec["m"], path, extra or None, files):
                res = self.cb.build(rec["id"], args=pend["args"], confirm=True, files=files)
        except TransportError as e:
            if getattr(e, "unsure", False):     # it left and may have landed: on the record
                with self.lock:
                    self.writes.append({"at": time.time(), "id": rec["id"], "status": 0,
                                        "unsure": True})
            raise
        ok = 200 <= res["status"] < 300
        with self.lock:
            self.writes.append({"at": time.time(), "id": rec["id"], "status": res["status"],
                                "unsure": bool(res.get("unsure"))})
        self._log_out(f"write sent: {rec['id']} -> {res['status']}")
        out = {"status": res["status"], "ok": ok, "ms": res.get("ms", 0),
               "liveness": res.get("liveness", ""), "request": res.get("request"),
               "body": res.get("json") if "json" in res else res.get("text", ""),
               "isJson": "json" in res, "reread": None,
               "unsure": res.get("unsure", "")}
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
