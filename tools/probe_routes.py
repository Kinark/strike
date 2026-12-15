#!/usr/bin/env python3
"""Probe of every uncaptured route in the foundation.

Igor's order of 2026-12-12: capture every uncaptured route, no exclusions.
Every request+response is logged to /tmp/stx/probe (0700) for the merge step.
Never prints a secret. Never sends anything to the SRC account.

The SWEEP itself never performs a valid write: GETs are plain reads; writes
are ELICITED — empty form bodies, and for gateway mutations a defused query
document (signature kept, selection set replaced by `{ __typename }` — 200
capture, nothing resolves). Sanctioned writes (form-refires per Igor's order,
cleanup deletes) live in probe_learn.py and the tier-3 cleanup records, never
here.

Session handling (Igor's order of 2026-12-12, after the probe killed one):
when the auto-refresh fails, do NOT abort — popup Firefox in front of Igor
with the login page, watch for the completed login (poll the session
fetcher), and resume exactly where the sweep left off, re-probing the
garbage-401 streak the dead session left behind.

Gateway mutations are never replayed with their example document: on
2026-12-12 eleven all-optional-argument mutations EXECUTED on replay (one
deleted our own IAM token and killed the session). They are elicited with
operationName + an empty query instead: the gateway's validation error names
what is missing, and an empty document cannot execute anything.

Exit: 0 done, 1 usage, 2 no session at startup.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import socket
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_portal as bp  # the foundation parser

BASE = "https://dashboard.stripe.com"
OUT = Path("/tmp/stx/probe")
AUTH = Path("/tmp/stx/auth")
UA = "strike-probe/2026-12-12-r2 (read-only surface census; owner-approved)"
STRIPE_VERSION_V1 = "2025-06-30.basil"
STRIPE_VERSION_GW = "2026-12-02-19.internal"
RATE_SEC = 0.35          # ~3 calls/s ceiling, gentle on a live account
TIMEOUT = 30
MAX_RETRIES = 2

# gateway query text for uncaptured operations comes from the @example_request in
# the lap where present; operations without one are sent with operationName only
# and the gateway's validation error names what is missing (also a capture).


def fail(msg: str) -> None:
    print(msg, file=sys.stderr)
    sys.exit(2)


def load_session() -> dict:
    try:
        # prefer whichever session is fresher (probe of 2026-12-12 killed one
        # profile's browser session at the sessions surface; another took over)
        cand = [p for p in AUTH.glob("*_sess.json") if p.exists()]
        if not cand:
            fail(f"no session in {AUTH}; run fetch_session.py first")
        pick = max(cand, key=lambda p: json.loads(p.read_text()).get("ts", 0))
        sess = json.loads(pick.read_text())
        cookie = (AUTH / f"{pick.stem.replace('_sess', '')}_curl.txt").read_text().strip()
    except (OSError, ValueError, AttributeError) as e:
        fail(f"no usable session in {AUTH}: {type(e).__name__}; run fetch_session.py first")
        raise  # fail() exits; this keeps the names bound for the checker
    if not cookie or not sess.get("uk") or not sess.get("csrf"):
        fail("session file incomplete")
    return {"cookie": cookie, "uk": sess["uk"], "csrf": sess["csrf"]}


def account_id() -> str:
    """The account header value, read from the foundation's own observed values."""
    lap = open(os.path.join(bp.FOUNDATION, "api-spec.lap"), encoding="utf-8").read()
    m = re.search(r"stripe-account: str=(acct_[A-Za-z0-9]+)", lap)
    if not m:
        fail("account id not found in foundation")
        raise SystemExit(2)
    return m.group(1)


def classify(path: str) -> str:
    if path.startswith("/v1"):
        return "v1"
    if path.startswith("/ajax"):
        return "ajax"
    if path.startswith("/appm"):
        return "appm"
    if "/graphql" in path:
        return "gateway"
    return "other"


def headers_for(cls: str, sess: dict, acct: str, opname: str | None = None) -> dict:
    h = {
        "Cookie": sess["cookie"],
        "User-Agent": UA,
        "Accept": "application/json",
        "X-Requested-With": "XMLHttpRequest",
        "Stripe-Account": acct,
        "Stripe-Context": acct,
        "Stripe-Livemode": "true",
    }
    if cls in ("v1", "ajax", "appm", "other"):
        h["Authorization"] = "Bearer " + sess["uk"]
        h["x-stripe-csrf-token"] = sess["csrf"]
        h["Stripe-Version"] = STRIPE_VERSION_V1
        if cls != "v1":
            h["x-stripe-manage-client-revision"] = "probe"
    else:  # gateway: literal STRIPE-V2-SIG — Bearer here answers for the sandbox
        h["Authorization"] = "STRIPE-V2-SIG"
        h["Session-Key"] = sess["uk"]
        h["x-stripe-csrf-token"] = sess["csrf"]
        h["Stripe-Version"] = STRIPE_VERSION_GW
        h["Content-Type"] = "application/json"
        if opname:
            h["X-Stripe-Graphql-Operation"] = opname
    return h


def probe_profiles() -> list[str]:
    """The session-fetcher profiles to try, in order, from $STRIKE_PROBE_PROFILES
    (comma-separated, as fetch_session.py names them). Nobody is built in: the
    people whose browsers hold a session are the operator's to name."""
    names = [w.strip() for w in os.environ.get("STRIKE_PROBE_PROFILES", "").split(",")]
    names = [w for w in names if w]
    if not names:
        fail("set STRIKE_PROBE_PROFILES to the fetch_session.py profile(s) to refresh from, "
             "e.g. STRIKE_PROBE_PROFILES=alice,bob")
    return names


def refetch_session() -> bool:
    """Re-run fetch_session.py for every profile; True if a fresh session landed."""
    ok = False
    for who in probe_profiles():
        r = subprocess.run(
            ["python3", "-I", os.path.join(bp.FOUNDATION, "fetch_session.py"), who],
            capture_output=True, text=True, timeout=90)
        ok = ok or r.returncode == 0
    return ok


LOGIN_URL = "https://dashboard.stripe.com/login"


def popup_login_and_wait(who: str) -> bool:
    """Igor's order of 2026-12-12: when the auto-refresh fails, put Firefox in
    front of the operator with the login page and watch for the completed login.

    Polls fetch_session.py every ~10s (it reads the browser cookies); the sweep
    resumes the moment a fresh session lands. No timeout: the operator logs in
    when they log in. Returns True on success, False only if interrupted (Ctrl-C).
    """
    print(f"  session refresh failed — opening login for you ({who})", flush=True)
    try:
        subprocess.run(
            ["open", "-a", "Firefox", LOGIN_URL],
            check=False, timeout=30)
    except (OSError, subprocess.SubprocessError):
        print(f"  could not raise Firefox — log in at {LOGIN_URL}", flush=True)
    waited = 0
    while True:
        r = subprocess.run(
            ["python3", "-I", os.path.join(bp.FOUNDATION, "fetch_session.py"), who],
            capture_output=True, text=True, timeout=90)
        if r.returncode == 0:
            print(f"  login detected after {waited}s — resuming", flush=True)
            return True
        time.sleep(10)
        waited += 10


DEFUSE_RE = re.compile(r"^(mutation|query|subscription)\s+\w+\s*(\([^)]*\))?\s*\{", re.S)


def defused_query(example) -> str:
    """Rewrite a captured gateway document so it CANNOT execute anything:
    keep the operation keyword, name and variable declarations, replace the
    selection set with `{ __typename }`. For ops that declare variables the
    gateway's unused-variable validation error names every param — a capture —
    and no field is ever resolved, so nothing runs. Ops that declare none get a
    clean 200 with just the root __typename. Empty string = defusal impossible
    (malformed/anonymous document): caller falls back to the empty document."""
    try:
        ex = json.loads(example) if isinstance(example, str) else example
    except (json.JSONDecodeError, TypeError):
        return ""
    if not isinstance(ex, dict):
        return ""
    q = ex.get("query") or ""
    m = DEFUSE_RE.match(q)
    if not m:
        return ""
    return m.group(0) + " __typename }"


class Probe:
    def __init__(self) -> None:
        self.sess = load_session()
        self.acct = account_id()
        # Direct connections, system proxy bypassed (Igor, after the Proxyman capture
        # window closed on 2026-12-12 06:30Z: "proxyman off, lets use your probe").
        # The probe records everything itself; no proxy, no MITM CA needed.
        self.opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            _NoRedirect(),
        )
        OUT.mkdir(parents=True, exist_ok=True)
        os.chmod(OUT, 0o700)
        self.log = open(OUT / "probe_log.jsonl", "a", encoding="utf-8")
        os.chmod(OUT / "probe_log.jsonl", 0o600)
        self.n_ok = self.n_err = self.n_401 = 0

    def call(self, method: str, path: str, cls: str, opname: str | None = None,
             body: dict | None = None, form: bool = False) -> dict:
        url = BASE + path
        data = None
        h = headers_for(cls, self.sess, self.acct, opname)
        if body is not None:
            if form:
                # /v1 and /ajax read form-encoded bodies (the charter's "two
                # transports": form unless a JSON example exists)
                data = urllib.parse.urlencode(body).encode()
                h["Content-Type"] = "application/x-www-form-urlencoded"
            else:
                data = json.dumps(body).encode()
        last = None
        for attempt in range(MAX_RETRIES + 1):
            req = urllib.request.Request(url, data=data, headers=h, method=method)
            t0 = time.monotonic()
            try:
                with self.opener.open(req, timeout=TIMEOUT) as r:
                    raw = r.read()
                    rec = {"m": method, "p": path, "st": r.status,
                           "ms": int((time.monotonic() - t0) * 1000)}
                    self._body(rec, raw)
                    self.n_ok += 1
                    return rec
            except urllib.error.HTTPError as e:
                raw = e.read()
                rec = {"m": method, "p": path, "st": e.code,
                       "ms": int((time.monotonic() - t0) * 1000)}
                self._body(rec, raw)
                if e.code == 401:
                    self.n_401 += 1
                    # A 401 here is usually route-specific auth (e.g. the customer-data
                    # challenge surface), not session death: the session was just proven
                    # valid, and a login redirect would have come as a 302 (suppressed).
                    # Only treat as session death if a route that previously answered 2xx
                    # starts answering 401 -- checked at resume time, not per-call.
                self.n_err += 1
                return rec
            except (urllib.error.URLError, TimeoutError, socket.timeout) as e:
                last = str(getattr(e, "reason", e))
                time.sleep(1.5 * (attempt + 1))
        self.n_err += 1
        return {"m": method, "p": path, "st": 0, "err": last}

    def _body(self, rec: dict, raw: bytes) -> None:
        """Keep response bodies in /tmp (0600, size-capped) — never in the repo.
        The merge step reads them to upgrade provenance and response shapes."""
        MAX = 512 * 1024
        if not raw:
            return
        h = hashlib.sha1((rec["m"] + " " + rec["p"]).encode() + raw[:64]).hexdigest()[:16]
        sub = OUT / "bodies"
        sub.mkdir(exist_ok=True)
        with open(sub / f"{h}.json", "wb") as f:
            f.write(raw[:MAX])
            if len(raw) > MAX:
                f.write(b'\n{"TRUNCATED": true}')
        rec["bh"] = h
        rec["bl"] = len(raw)
        rec["live"] = liveness(raw)

    def logrec(self, rec: dict, extra: dict | None = None) -> None:
        rec["ts"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        if extra:
            rec.update(extra)
        self.log.write(json.dumps(rec) + "\n")
        self.log.flush()


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None  # a redirect means not logged in; record it, never chase it


def liveness(body: bytes) -> dict:
    """Extract the liveness markers the charter requires checking on every gateway answer."""
    out = {}
    try:
        j = json.loads(body)
        if isinstance(j, dict):
            if "livemode" in j:
                out["livemode"] = j["livemode"]
            for k, v in j.items():
                if isinstance(v, dict) and "livemode" in v:
                    out[f"{k}.livemode"] = v["livemode"]
    except Exception:
        out["parse"] = "not-json"
    return out


def probe_target(p: Probe, t: dict) -> dict:
    """Probe one route with the transport-correct, read-only-safe request.

    Gateway rules (incident of 2026-12-12, 11 executed mutations — see module
    docstring):
      - QUERIES: replay the lap's own example document verbatim (captures
        real responses; a query cannot write).
      - MUTATIONS/SUBSCRIPTIONS: operationName only, EMPTY query. The gateway's
        validation error names what is missing — that is the capture. An empty
        document cannot execute anything, ever.
    """
    m = t["method"]
    cls = classify(t["path"])
    if cls == "gateway":
        opname = t.get("operation") or ""
        if not opname and "name=" in t["path"]:
            opname = t["path"].split("name=")[-1]  # /graphql?name=<Op>
        ex = t.get("example")
        kind = (t.get("kind") or "").lower()
        is_mutation = "mutation" in kind or "subscription" in kind
        # kind can be missing (catch-all rows parsed off @group lines): the op
        # name itself says what it is — the Dashboard names mutations …Mutation
        if not kind and opname:
            is_mutation = opname.endswith("Mutation") or "Mutation" in opname
        if not is_mutation and not opname:
            # no name, no kind, can't prove it's a query: treat as mutation
            # (empty document) — never assume a write is safe to replay
            is_mutation = True
        if ex and not is_mutation:
            try:
                body = json.loads(ex) if isinstance(ex, str) else ex
            except json.JSONDecodeError:
                body = {}
            opname = body.get("operationName") or opname
            return p.call("POST", t["path"], cls, opname=opname,
                          body={"operationName": opname,
                                "query": body.get("query", ""),
                                "variables": body.get("variables", {})})
        # mutation (or query without example): defused elicitation — the doc's
        # own variable declarations name its params; the selection set cannot
        # resolve anything. Fall back to the empty document when there is no
        # example to defuse.
        q = defused_query(ex) if ex else ""
        return p.call("POST", t["path"], cls, opname=opname,
                      body={"operationName": opname, "query": q, "variables": {}})
    if m == "GET":
        return p.call("GET", t["path"], cls)
    # write verb on a form transport: empty body only — the refusal names params
    return p.call(m, t["path"], cls, body={})


def probe_full(p: Probe, targets: list[dict]) -> None:
    """Every uncaptured route, ALL methods, no exclusions (Igor's rule)."""
    streak: list[dict] = []  # routes answered 401 since the wall started
    i = 0
    n = len(targets)
    while i < n:
        t = targets[i]
        rec = probe_target(p, t)
        if rec["st"] == 401:
            streak.append(t)
            p.logrec(rec, {"group": t["group"], "kind": t["kind"], "tier": 0,
                           "dead": True})
            if len(streak) >= 10:
                print(f"  session wall at {t['path']} ({i+1}/{n}) — auto-refetching", flush=True)
                refreshed = refetch_session()
                if not refreshed:
                    refreshed = popup_login_and_wait(probe_profiles()[0])
                if not refreshed:
                    print(f"  ABORT: interrupted while waiting for login; {i+1}/{n} done", flush=True)
                    raise SystemExit(3)
                p.sess = load_session()
                # the whole streak was answered by a dead session: garbage data.
                # Re-probe every streak route now, with the fresh session; each
                # result is logged fresh (the dead records stay, marked dead:true,
                # and the merge step prefers the latest record per route).
                print(f"  session refreshed; re-probing {len(streak)} garbage-401 routes", flush=True)
                for t2 in streak:
                    rec2 = probe_target(p, t2)
                    p.logrec(rec2, {"group": t2["group"], "kind": t2["kind"], "tier": 0,
                                    "reprobe": True})
                    time.sleep(RATE_SEC)
                streak = []
                time.sleep(10)
        else:
            streak = []
            p.logrec(rec, {"group": t["group"], "kind": t["kind"], "tier": 0})
        if rec["st"] < 400:
            p.n_ok += 1
        else:
            p.n_err += 1
        if rec["st"] == 401:
            p.n_401 = getattr(p, "n_401", 0) + 1
        if (i + 1) % 50 == 0:
            print(f"  full {i+1}/{n}: ok={p.n_ok} err={p.n_err} 401={p.n_401}", flush=True)
        time.sleep(RATE_SEC * (0.75 + 0.5 * (sum(map(ord, t['path'])) % 100) / 100.0))
        i += 1


def main() -> int:
    eps, _ = bp.parse_lap(os.path.join(bp.FOUNDATION, "api-spec.lap"))
    mode = sys.argv[1] if len(sys.argv) > 1 else "full"

    if mode == "tier1":
        targets = [e for e in eps if e["capture"] == "not captured" and e["method"] == "GET"
                   and not (e.get("required") or [])]
        tier_tag = 1
    else:
        targets = [e for e in eps if e["capture"] == "not captured"]  # ALL of them
        tier_tag = 0
    print(f"probe mode={mode}: {len(targets)} routes")

    done = set()
    if (OUT / "probe_log.jsonl").exists():
        latest: dict[tuple[str, str], dict] = {}
        for line in open(OUT / "probe_log.jsonl", encoding="utf-8"):
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if r.get("tier", 1) == tier_tag:
                latest[(r["m"], r["p"])] = r
        # A route is done when its LATEST record is a real answer. A 401 is
        # never done: it may be a dead-session artifact (the 2026-12-12 wall),
        # so every 401'ing route is re-probed on the fresh session.
        done = {k for k, r in latest.items() if r["st"] != 401}
    todo = [e for e in targets if (e["method"], e["path"]) not in done]
    # sessions-surface LAST: probing /ajax/sessions* killed a whole browser session
    # on 2026-12-12 (session-role introspection invalidates the key and cookie)
    # Session-surface routes kill the session (proven 2x on 2026-12-12: /ajax/sessions
    # killed one profile's cookie; /ajax/invalidate_session killed another's 464 calls in). They
    # go to the very END of the run in one contiguous block, so everything real is
    # captured first and the dead-man zone only ever costs the tail.
    DANGER = ("session", "login", "auth_challenge", "/auth")
    danger_zone = [e for e in todo if any(d in e["path"].lower() for d in DANGER)]
    todo = [e for e in todo if not any(d in e["path"].lower() for d in DANGER)]
    todo = todo + danger_zone
    print(f"quarantined {len(danger_zone)} session-surface routes to the end")
    skipped = len(targets) - len(todo)
    if skipped:
        print(f"resuming: {skipped} already probed, {len(todo)} to go")
    todo_backup = list(todo)
    p = Probe()
    probe_full(p, todo)
    print(f"sweep done: ok={p.n_ok} err={p.n_err} 401={p.n_401} (of {len(todo)} this run)")

    # retry pass: transport failures (st=0) and 5xx (transient server errors), once each,
    # 10s apart, session auto-refreshed if needed. 4xx are final answers, never retried.
    if mode == "full":
        retry = []
        for line in open(OUT / "probe_log.jsonl", encoding="utf-8"):
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if r.get("tier") == 0 and (r["st"] == 0 or 500 <= r["st"] < 600):
                retry.append((r["m"], r["p"]))
        retry = sorted(set(retry))
        if retry:
            print(f"retry pass: {len(retry)} failed/5xx routes, 10s apart", flush=True)
            if refetch_session():
                p.sess = load_session()
            for k, (m, path) in enumerate(retry):
                for e in todo_backup:
                    if e["method"] == m and e["path"] == path:
                        rec = p.call(m, path, classify(path))
                        p.logrec(rec, {"group": e["group"], "kind": e["kind"],
                                       "tier": 0, "retry": True})
                        break
                if (k + 1) % 25 == 0:
                    print(f"  retry {k+1}/{len(retry)}", flush=True)
                time.sleep(10)
    print(f"done: ok={p.n_ok} err={p.n_err} 401={p.n_401}")
    print(f"log: {OUT}/probe_log.jsonl")
    return 0


if __name__ == "__main__":
    sys.exit(main())
