#!/usr/bin/env python3
"""The account panel's local server: your whole Stripe account as one tree,
read live through your own Dashboard session, with every write previewed and
confirmed before it is sent.

    python3 -I panel/server.py                 # read-only (default)
    python3 -I panel/server.py --allow-writes  # confirmed writes may be sent

Binds 127.0.0.1 only. The browser never holds a credential: it asks this
server, which holds the session (in the configured session dir, 0600) and
makes every call. Account data lives in this process's memory and nowhere
else; the only thing written to disk is 'Your details' (details.json in the
strike home, else panel/local/; 0600), and only when you save it.

The config is the engine's one config (agent-suite/strike/config.py says which
file wins: $STRIKE_CONFIG, the strike home, agent-suite/local/, panel/local/).
The write switch is this server's own: --allow-writes. The config's
allow_writes belongs to the agent front ends and never turns this one on.

Stdlib only. Run with -I (never from inside a data directory).
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HERE = Path(__file__).resolve().parent
ENGINE_ROOT = HERE.parent / "agent-suite"
if str(ENGINE_ROOT) not in sys.path:
    sys.path.insert(0, str(ENGINE_ROOT))

from strike import config as config_mod     # noqa: E402
from strike import engine as eng             # noqa: E402
from strike import forms, requirements, signals, tree as tree_mod, vault  # noqa: E402
from strike import catalog as cat_mod        # noqa: E402
from strike import semantic as sem_mod       # noqa: E402
from strike import nav as nav_mod             # noqa: E402
from strike import upload as upload_mod       # noqa: E402

STATIC = HERE / "static"
REQUIREMENT_SOURCES = ("GET /v1/account", "GET /v1/accounts/{account}/capabilities",
                       "GET /v1/accounts/{account}/persons")
MAX_BODY = 1 << 20


def log(msg: str) -> None:
    print(f"[panel {time.strftime('%H:%M:%S')}] {msg}", file=sys.stderr, flush=True)


class BadRequest(Exception):
    pass


class App:
    """Everything the handlers share. One engine per configured account,
    created on first use."""

    def __init__(self, cfg: dict, allow_writes: bool):
        self.cfg = cfg
        self.allow_writes = allow_writes
        self.cat = cat_mod.Catalog()
        self.tree = tree_mod.Tree(self.cat)
        try:
            self.sem = sem_mod.Semantic()
        except Exception as e:  # noqa: BLE001 — search degrades to substring
            log(f"semantic index unavailable ({e}); search falls back to substring")
            self.sem = None
        # the agents' ranking (trust, intent, landmarks, aliases): the panel's
        # find and the suite's `find` put the same route first
        try:
            self.nav = nav_mod.Nav(self.cat, self.sem) if self.sem else None
        except Exception as e:  # noqa: BLE001 — falls back to the text index
            log(f"navigation index unavailable ({e}); search ranks by text only")
            self.nav = None
        self.vault = vault.Vault(config_mod.details_path())
        self.accounts = cfg["accounts"]
        self._engines: dict[int, eng.Engine] = {}
        self._lock = threading.Lock()
        if self.tree.missing:
            log(f"essentials not in the catalog (skipped): {self.tree.missing}")

    def engine(self, ix: int) -> eng.Engine:
        if not 0 <= ix < len(self.accounts):
            raise BadRequest("unknown account")
        with self._lock:
            if ix not in self._engines:
                self._engines[ix] = eng.Engine(
                    self.cfg, self.accounts[ix], self.cat, self.tree,
                    self.allow_writes, primary=(ix == 0), log=log)
            return self._engines[ix]

    # -- shaping ---------------------------------------------------------------

    def slim(self, r: dict) -> dict:
        return {"id": r["id"], "m": r["m"], "p": r["p"], "t": r["t"],
                "kind": tree_mod.route_kind(r), "prov": r["prov"], "op": r["gwop"],
                "ar": r["ar"], "rs": r["rs"], "bulk": tree_mod.is_bulk_readable(r)}

    def latest(self, e: eng.Engine, route_id: str) -> dict | None:
        found = e.entries_of(route_id)
        return max(found, key=lambda x: x["at"]) if found else None

    def row(self, e: eng.Engine, r: dict) -> dict:
        out = self.slim(r)
        out["read"] = e.summary(self.latest(e, r["id"]))
        return out

    # -- endpoints -------------------------------------------------------------

    def state(self, ix: int) -> dict:
        e = self.engine(ix)
        att = e.attention()
        return {
            "accounts": [{"ix": i, "id": a["id"], "label": a["label"]}
                         for i, a in enumerate(self.accounts)],
            "account": ix,
            "writes": self.allow_writes,
            "meta": {"endpoints": self.cat.meta["endpoints"],
                     "snapshots": self.cat.meta["snapshots"],
                     "areas": len(self.tree.areas)},
            "session": e.session(),
            "scan": dict(e.scan_state),
            "attention": att["counts"],
            "nodes": att["nodes"],
            "standing": e.standing(),
            "changes": len(e.changes),
            "writesSent": len(e.writes),
            "seq": e._seq,
        }

    def tree_view(self, ix: int) -> dict:
        e = self.engine(ix)
        branches = []
        for b in self.tree.essentials:
            leaves = []
            for leaf in b["leaves"]:
                rec = self.cat.by_id[leaf["id"]]
                leaves.append({"title": leaf["title"], "id": leaf["id"], "args": leaf["args"],
                               "t": rec["t"], "prov": rec["prov"],
                               "read": e.summary(e.entry(leaf["id"], leaf["args"]))})
            branches.append({"id": b["id"], "title": b["title"], "blurb": b["blurb"],
                             "leaves": leaves, "tasks": b["tasks"]})
        read_by_area: dict[str, int] = {}
        sig_by_area: dict[str, int] = {}
        seen: set[str] = set()
        for ent in e.entries.values():
            ar = self.cat.by_id[ent["id"]]["ar"]
            if ent["id"] not in seen:
                seen.add(ent["id"])
                read_by_area[ar] = read_by_area.get(ar, 0) + 1
            sig_by_area[ar] = sig_by_area.get(ar, 0) + sum(
                1 for s in ent["signals"] if s["sev"] in (signals.CRITICAL, signals.HIGH))
        areas = []
        for a in self.tree.area_index():
            a["read"] = read_by_area.get(a["id"], 0)
            a["flags"] = sig_by_area.get(a["id"], 0)
            areas.append(a)
        return {"essentials": branches, "areas": areas}

    def area_view(self, ix: int, area_id: str) -> dict:
        e = self.engine(ix)
        a = self.tree.area(area_id)
        if not a:
            raise eng.NotFound(f"no area {area_id!r}")
        for res in a["resources"]:
            res["rows"] = [self.row(e, r) for r in sorted(
                res["rows"], key=lambda r: (r["p"], r["m"]))]
        return a

    def node(self, ix: int, route_id: str, args: dict, read: bool = False) -> dict:
        e = self.engine(ix)
        rec = self.cat.light(route_id)
        full = self.cat.full(rec["id"])
        kind = tree_mod.route_kind(rec)
        args = {k: v for k, v in args.items() if v not in (None, "")}
        if read:
            e.read(rec["id"], args)
        entry = e.entry(rec["id"], args) or (None if args else self.latest(e, rec["id"]))
        area = next((a for a in self.tree.areas if a["id"] == rec["ar"]), None)
        res_label = next((lbl for rid, lbl, _n in (area or {}).get("res", [])
                          if rid == rec["rs"]), rec["rs"])
        desc = e.form(rec["id"])
        related = {k: [self.row(e, r) for r in v] for k, v in self.tree.related(rec).items()}
        out = {
            "route": dict(self.slim(rec), stripeKind=rec["kind"], capture=rec["capture"],
                          auth=rec["auth"], perms=full.get("perms") or [],
                          field=rec["gwid"] or rec.get("manageField") or "",
                          dashop=rec["dashop"], host=rec["host"],
                          areaName=area["n"] if area else "", resLabel=res_label,
                          returns=full.get("returns") or [], errors=full.get("errors") or [],
                          example=full.get("example") if rec["t"] == "gateway" else None),
            "form": desc,
            "entry": entry,
            "variants": [{**(e.summary(x) or {}), "args": x["args"]} for x in e.entries_of(rec["id"])],
            "related": related,
            "suggest": e.suggestions(rec),
            "vault": {}, "prefill": {}, "twin": None,
        }
        if kind in ("write", "delete"):
            out["vault"] = vault.suggest(desc["fields"], rec["p"], self.vault.load()["values"])
            twin = e._twin(rec)
            if twin:
                params = [p for p in tree_mod.path_params(rec["p"])
                          if p not in tree_mod.AUTO_PARAMS]
                if all(args.get(p) for p in params):
                    targs = {p: args[p] for p in params}
                    # what was already read, never a read of its own: opening
                    # a page (an outside link included) sends nothing; the
                    # form offers the read as a button
                    te = e.entry(twin["id"], targs)
                    if te:
                        out["twin"] = {**(e.summary(te) or {}), "id": twin["id"], "args": targs}
                        if te["status"] == 200 and isinstance(te["body"], dict) \
                                and te["body"].get("object") != "list":
                            for f in desc["fields"]:
                                v = forms.lookup(te["body"], f["n"])
                                if v is not forms.MISSING and not isinstance(v, dict) \
                                        and v is not None:
                                    out["prefill"][f["n"]] = forms.wire_value(v)
        return out

    def search(self, ix: int, q: str, limit: int = 60) -> dict:
        e = self.engine(ix)
        q = q.strip()
        ids: list[str] = []
        if q and self.nav:
            ids = [r["id"] for _score, r, _mark in self.nav.rank(q)[0]]
        elif q:
            exact_first = "/" in q or (q[:1].isupper() and " " not in q)
            sub = [r["id"] for r in self.cat.search(q, limit=limit)["rows"]]
            sem = [r["id"] for r in self.sem.search(q, limit=limit)["rows"]] if self.sem else []
            for rid in (sub + sem) if exact_first else (sem + sub):
                if rid not in ids:
                    ids.append(rid)
        rows = [self.row(e, self.cat.by_id[i]) for i in ids[:limit] if i in self.cat.by_id]
        return {"q": q, "total": len(ids), "rows": rows}

    def requirements_view(self, ix: int, fresh: bool, missing: bool = False) -> dict:
        """The asks, from what has been read. Nothing is read unless the page
        asked: `fresh` re-reads the three sources, `missing` reads the ones
        never read (both are a click; opening the page reads nothing)."""
        e = self.engine(ix)
        bodies = []
        for rid in REQUIREMENT_SOURCES:
            ent = e.entry(rid)
            if fresh or (missing and not ent):
                try:
                    ent = e.read(rid)
                except (eng.TransportError, eng.Refused):
                    ent = None
            bodies.append(ent["body"] if ent and ent["status"] == 200
                          and isinstance(ent["body"], dict) else None)
        out = requirements.collect(*bodies)
        fields_of: dict[str, set] = {}
        values = self.vault.load()["values"]
        for row in out["rows"]:
            t = row["target"]
            if t["route"] not in fields_of:
                fields_of[t["route"]] = {f["n"] for f in e.form(t["route"])["fields"]} \
                    if t["route"] in self.cat.by_id else set()
            if t["field"] is None:      # answered through a conversation, not a field
                t["known"], t["fromDetails"] = False, False
                continue
            t["known"] = t["field"] in fields_of[t["route"]]
            key = vault.match(t["field"], self.cat.by_id[t["route"]]["p"]) \
                if t["route"] in self.cat.by_id else None
            t["fromDetails"] = bool(key and values.get(key))
        return out

    def scan(self, ix: int, scope: str, fresh: bool) -> dict:
        e = self.engine(ix)
        if scope == "essentials":
            plan = self.tree.essentials_plan()
        elif scope == "all":
            plan = self.tree.essentials_plan() + self.tree.area_plan(None)
        elif scope.startswith("branch:"):
            branch = next((b for b in self.tree.essentials if b["id"] == scope[7:]), None)
            if not branch:
                raise BadRequest("unknown branch")
            plan = [(leaf["id"], leaf["args"]) for leaf in branch["leaves"]]
        elif scope.startswith("area:"):
            if not self.tree.area(scope[5:]):
                raise BadRequest("unknown area")
            plan = self.tree.area_plan(scope[5:])
        else:
            raise BadRequest("unknown scan scope")
        return e.start_scan(scope, plan, fresh)

    def seed_details(self, ix: int) -> dict:
        e = self.engine(ix)
        bodies = []
        for rid in ("GET /v1/account", "GET /v1/accounts/{account}/persons"):
            ent = e.entry(rid) or e.read(rid)
            bodies.append(ent["body"] if ent["status"] == 200
                          and isinstance(ent["body"], dict) else None)
        return {"values": vault.seed(*bodies)}


class Handler(BaseHTTPRequestHandler):
    server_version = "panel"
    protocol_version = "HTTP/1.1"
    app: App

    def log_message(self, format: str, *args) -> None:  # noqa: A002 — request lines stay out of the terminal
        pass

    # -- gates -----------------------------------------------------------------

    def _gate(self, api: bool) -> bool:
        """Local-only by construction: the Host must be this server (DNS
        rebinding), cross-site fetches are refused, and every API call must
        carry the X-Panel header no cross-origin page can set without a
        preflight this server never answers."""
        host = (self.headers.get("Host") or "").lower()
        port = getattr(self.server, "server_port", None)   # HTTPServer sets it at bind
        if host not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            self._json(403, {"error": "this panel only answers on its own local address"})
            return False
        if self.headers.get("Sec-Fetch-Site") in ("cross-site", "same-site"):
            self._json(403, {"error": "cross-site requests are refused"})
            return False
        if api and self.headers.get("X-Panel") != "1":
            self._json(403, {"error": "missing X-Panel header"})
            return False
        return True

    # -- plumbing --------------------------------------------------------------

    def _send(self, status: int, body: bytes, ctype: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; img-src 'self' data:; "
                         "style-src 'self'; script-src 'self'; connect-src 'self'; "
                         "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, status: int, obj) -> None:
        self._send(status, json.dumps(obj, default=str).encode(), "application/json")

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_BODY:
            raise BadRequest("request body too large")
        raw = self.rfile.read(n) if n else b"{}"
        try:
            obj = json.loads(raw or b"{}")
        except json.JSONDecodeError as e:
            raise BadRequest("request body is not JSON") from e
        if not isinstance(obj, dict):
            raise BadRequest("request body must be a JSON object")
        return obj

    def _static(self, rel: str) -> None:
        target = (STATIC / rel).resolve()
        if STATIC not in target.parents or not target.is_file():
            self._json(404, {"error": "not found"})
            return
        ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "text/javascript"):
            ctype += "; charset=utf-8"
        self._send(200, target.read_bytes(), ctype)

    def _run(self, fn) -> None:
        try:
            self._json(200, fn())
        except (BadRequest, upload_mod.UploadError) as e:
            self._json(400, {"error": str(e)})
        except eng.NotFound as e:
            self._json(404, {"error": str(e)})
        except eng.Forbidden as e:
            self._json(403, {"error": str(e)})
        except eng.Refused as e:
            self._json(422, {"error": str(e)})
        except (eng.SessionError, eng.SessionExpired) as e:
            self._json(401, {"error": str(e), "session": True})
        except eng.TransportError as e:
            self._json(502, {"error": str(e), "unsure": bool(getattr(e, "unsure", False))})
        except Exception as e:  # noqa: BLE001 — never leak a traceback to the page
            log(f"internal error on {self.command} {self.path.split('?')[0]}: "
                f"{type(e).__name__}: {e}")
            self._json(500, {"error": f"the panel hit an internal error ({type(e).__name__})"})

    # -- routes ----------------------------------------------------------------

    def do_GET(self) -> None:  # noqa: N802
        url = urlparse(self.path)
        if not url.path.startswith("/api/"):
            if not self._gate(api=False):
                return
            if url.path in ("/", "/index.html"):
                return self._static("index.html")
            if url.path.startswith("/static/"):
                return self._static(url.path[len("/static/"):])
            return self._json(404, {"error": "not found"})
        if not self._gate(api=True):
            return
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        app = self.app

        def args_of() -> dict:
            try:
                a = json.loads(q.get("args") or "{}")
            except json.JSONDecodeError as e:
                raise BadRequest("args is not JSON") from e
            if not isinstance(a, dict):
                raise BadRequest("args must be an object")
            return a

        def limit() -> int:
            try:
                return max(1, min(300, int(q.get("limit") or 60)))
            except ValueError as e:
                raise BadRequest("bad limit") from e

        def ix() -> int:
            try:
                return int(q.get("a") or 0)
            except ValueError as e:
                raise BadRequest("bad account index") from e

        routes = {
            "/api/state": lambda: app.state(ix()),
            "/api/tree": lambda: app.tree_view(ix()),
            "/api/area": lambda: app.area_view(ix(), q.get("id", "")),
            "/api/node": lambda: app.node(ix(), q.get("id", ""), args_of()),
            "/api/search": lambda: app.search(ix(), q.get("q", ""), limit()),
            "/api/attention": lambda: app.engine(ix()).attention(),
            "/api/requirements": lambda: app.requirements_view(
                ix(), q.get("read") == "fresh", q.get("read") == "missing"),
            "/api/changes": lambda: {"rows": list(app.engine(ix()).changes),
                                     "writes": app.engine(ix()).writes},
            "/api/scan": lambda: dict(app.engine(ix()).scan_state),
            "/api/details": lambda: {"schema": vault.schema(), **app.vault.load()},
        }
        fn = routes.get(url.path)
        if not fn:
            return self._json(404, {"error": "not found"})
        self._run(fn)

    def _upload(self, url) -> dict:
        """A file picked in the page, previewed for the multipart route. The
        bytes come raw (not JSON, not base64) and are read once; the preview
        carries their digest, so the confirm sends exactly these bytes."""
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        if (self.headers.get("Content-Type") or "").split(";")[0].strip() \
                != "application/octet-stream":
            raise BadRequest("send the file as application/octet-stream")
        try:
            n = int(self.headers.get("Content-Length") or -1)
            a = int(q.get("a") or 0)
            args = json.loads(q.get("args") or "{}")
        except ValueError as e:
            raise BadRequest("bad length, account index or args") from e
        if n < 0:
            raise BadRequest("the upload needs a Content-Length")
        if n > upload_mod.MAX_BYTES:
            raise BadRequest(f"the file is {n} bytes; the panel sends at most "
                             f"{upload_mod.MAX_BYTES} in one part")
        if not isinstance(args, dict):
            raise BadRequest("args must be an object")
        data = self.rfile.read(n)
        if len(data) != n:
            raise BadRequest("the upload ended early")
        part = q.get("part") or "file"
        up = upload_mod.from_bytes(part, q.get("name") or "", data)
        return self.app.engine(a).preview(q.get("id") or "POST /v1/files", args,
                                          files={part: up})

    def do_POST(self) -> None:  # noqa: N802
        url = urlparse(self.path)
        if not self._gate(api=True):
            return
        app = self.app
        if url.path == "/api/upload":
            return self._run(lambda: self._upload(url))
        try:
            body = self._body()
        except BadRequest as e:
            return self._json(400, {"error": str(e)})

        def ix() -> int:
            v = body.get("a", 0)
            if not isinstance(v, int):
                raise BadRequest("bad account index")
            return v

        def args_of() -> dict:
            a = body.get("args") or {}
            if not isinstance(a, dict):
                raise BadRequest("args must be an object")
            return a

        def save_details() -> dict:
            vals = body.get("values")
            if not isinstance(vals, dict):
                raise BadRequest("values must be an object")
            return {"schema": vault.schema(), **app.vault.save(vals)}

        def discard() -> dict:
            # closing a review throws its one-time token away: nothing that
            # was not confirmed stays confirmable
            app.engine(ix()).discard(str(body.get("token", "")))
            return {"discarded": True}

        def clear_details() -> dict:
            app.vault.clear()
            return {"schema": vault.schema(), **app.vault.load()}

        routes = {
            "/api/read": lambda: app.node(ix(), str(body.get("id", "")), args_of(), read=True),
            "/api/scan": lambda: app.scan(ix(), str(body.get("scope", "")),
                                          bool(body.get("fresh"))),
            "/api/scan/stop": lambda: app.engine(ix()).stop_scan(),
            "/api/preview": lambda: app.engine(ix()).preview(str(body.get("id", "")), args_of()),
            "/api/confirm": lambda: app.engine(ix()).confirm(str(body.get("token", ""))),
            "/api/discard": lambda: discard(),
            "/api/details": save_details,
            "/api/details/seed": lambda: app.seed_details(ix()),
            "/api/details/clear": clear_details,
        }
        fn = routes.get(url.path)
        if not fn:
            return self._json(404, {"error": "not found"})
        self._run(fn)


def main() -> int:
    ap = argparse.ArgumentParser(description="The Stripe account panel (local).")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--allow-writes", action="store_true",
                    help="allow previewed-and-confirmed writes to be sent (default: read-only)")
    ns = ap.parse_args()
    try:
        cfg = config_mod.load()
    except config_mod.ConfigError as e:
        print(f"panel: {e}", file=sys.stderr)
        return 2
    if not cfg.get("account_id"):
        # the panel does not pick an account for the user: the agent suite
        # learns it at its first call, or the config names it
        print("panel: no account yet: run any agent-suite call once (it finds the "
              "account of your Dashboard login), or set account_id in the config "
              "(see agent-suite/config.example.json)", file=sys.stderr)
        return 2
    Handler.app = App(cfg, ns.allow_writes)
    httpd = ThreadingHTTPServer(("127.0.0.1", ns.port), Handler)
    httpd.daemon_threads = True
    mode = "WRITES ENABLED (each one previewed and confirmed)" if ns.allow_writes else "read-only"
    log(f"http://127.0.0.1:{ns.port} — {mode}; "
        f"{Handler.app.cat.meta['endpoints']} routes, {len(cfg['accounts'])} account(s); "
        f"config {config_mod.tilde(cfg['source']) if cfg['source'] else '(none: defaults)'}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
