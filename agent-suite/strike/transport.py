"""The transport layer for the agent-suite MCP server: correct headers per
transport, form vs JSON body, retries of reads on 5xx/timeouts, and the
session auto-refresh on 401 — the caller never constructs a header.

The auth matrix, as measured and recorded in the foundation:

  /v1/*         Authorization: Bearer uk_live…  + x-stripe-csrf-token
  /ajax/*       Bearer + cookie + x-stripe-csrf-token
  gateway       the literal `Authorization: STRIPE-V2-SIG` (never Bearer:
                Bearer is accepted but silently answers for the SANDBOX —
                measured 2026-12-04 on the same session) + Session-Key:
                uk_live… + cookie + csrf + Stripe-Version: <internal version>
                (without it the gateway answers no_version_specified)
  /appm/*       same as /ajax (Bearer + cookie + csrf)
  files.stripe.com  the /v1 recipe, multipart body (POST /v1/files — the one
                host besides the Dashboard's that Stripe's published spec
                serves an operation from; proven live 2026-12-14)

Rate: one request clock per process for every transport on it — 3 rps by
default, interactive calls ahead of background scans — and a 429 pauses the
whole clock for its Retry-After (capped) before a read is retried.

The write interlock: a request that writes (a non-GET REST call, a gateway
document holding a mutation or subscription that selects more than
__typename) leaves only inside `armed()` for exactly that method, path, body
and file digests — armed by a confirm, consumed by the one send. No code path
sends a write that was not previewed and confirmed: not the panel, not an
agent, not a script holding a Transport.

Every gateway answer is liveness-checked (livemode / wksp_ vs wksp_test_) and
the result carries a liveness marker, so a tool result never silently reports
a sandbox as production.

A write is sent once. A 5xx or a timeout on a write does not say whether it
landed, so it is never resent: the result (or the error) says so, and the
caller reads the object before deciding to try again. Only a 401 or a login
redirect (refused before processing) is sent again, with a fresh session.
"""
from __future__ import annotations

import json
import random
import re
import socket
import threading
import time
from contextlib import contextmanager
from email.utils import parsedate_to_datetime
import urllib.error
import urllib.parse
import urllib.request

from . import session as sess_mod
from . import upload as upload_mod

BASE = "https://dashboard.stripe.com"
# Hosts other than the Dashboard a call may go to: Stripe's own API hosts that
# the published spec names as an operation's server. Anything else is refused
# here, whatever the catalog says — the credentials never leave stripe.com.
API_HOSTS = frozenset({"files.stripe.com"})
UA = "strike-agent-suite/1.0 (full Dashboard API explorer)"
TIMEOUT = 30
MAX_ATTEMPTS = 3
RETRY_AFTER_CAP_S = 60.0
GW_LIVE_RE = re.compile(r"wksp_(?!test_)[A-Za-z0-9]+")


class TransportError(Exception):
    """`unsure`: a write left and its fate is unknown (a timeout) — it may
    have landed, so it must not be reported as "not sent"."""

    def __init__(self, msg: str, status: int = 0, retryable: bool = False,
                 unsure: bool = False):
        super().__init__(msg)
        self.status = status
        self.retryable = retryable
        self.unsure = unsure


class Refused(TransportError):
    """Blocked by the suite's own safety rules (read-only mode, session-surface
    quarantine, third-party route)."""


class SessionExpired(TransportError):
    """401/login-redirect: the manager refreshes and the call is retried."""


class Pacer:
    """One request clock: at most `rps` sends per second across every
    transport that shares it. Interactive callers reserve the next free slot
    at once; background callers (scans) take a slot only when it is due and no
    interactive caller is waiting, so a scan never sits in front of a click.
    `pause()` pushes every slot back (a 429's Retry-After)."""

    def __init__(self, rps: float):
        self.interval = 1.0 / rps
        self._cv = threading.Condition()
        self._next = 0.0
        self._fg = 0

    def wait(self, background: bool = False) -> None:
        with self._cv:
            if background:
                while True:
                    now = time.monotonic()
                    if not self._fg and now >= self._next:
                        break
                    self._cv.wait(0.25 if self._fg else self._next - now)
                self._next = now + self.interval
                return
            slot = max(time.monotonic(), self._next)
            self._next = slot + self.interval
            self._fg += 1
        try:
            delay = slot - time.monotonic()
            if delay > 0:
                time.sleep(delay)
        finally:
            with self._cv:
                self._fg -= 1
                self._cv.notify_all()

    def pause(self, seconds: float) -> None:
        with self._cv:
            self._next = max(self._next, time.monotonic() + seconds)
            self._cv.notify_all()


_PACERS: dict[float, Pacer] = {}
_PACERS_LOCK = threading.Lock()


def pacer(rps: float) -> Pacer:
    """The process's clock for this rate (one per distinct rate)."""
    with _PACERS_LOCK:
        if rps not in _PACERS:
            _PACERS[rps] = Pacer(rps)
        return _PACERS[rps]


def retry_after(headers) -> float | None:
    """Seconds from a Retry-After header (delta or HTTP date), capped."""
    v = (headers.get("Retry-After") if headers is not None else None) or ""
    v = v.strip()
    if not v:
        return None
    try:
        secs = float(v)
    except ValueError:
        try:
            secs = parsedate_to_datetime(v).timestamp() - time.time()
        except (TypeError, ValueError, IndexError, OverflowError):
            return None
    return max(0.0, min(secs, RETRY_AFTER_CAP_S))


_GQL_SKIP = re.compile(r'"""[\s\S]*?"""|"(?:\\.|[^"\\\n])*"|#[^\n\r]*')
_GQL_TOKEN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|[{}()]")


def gql_operations(doc: str) -> list[tuple[str, str]] | None:
    """[(keyword, top-level selection text)] for each definition in a GraphQL
    document — strings and comments ignored, braces inside variable
    definitions (input defaults) ignored. None when it does not balance."""
    s = _GQL_SKIP.sub(lambda m: " " if m.group().startswith("#") else '""', doc or "")
    ops: list[tuple[str, str]] = []
    depth = paren = 0
    kw: str | None = None
    start = 0
    for m in _GQL_TOKEN.finditer(s):
        t = m.group()
        if t == "(":
            paren += 1
        elif t == ")":
            paren -= 1
            if paren < 0:
                return None
        elif paren:
            continue
        elif t == "{":
            if depth == 0:
                kw = kw or "query"          # `{ … }` is the query shorthand
                start = m.end()
            depth += 1
        elif t == "}":
            depth -= 1
            if depth < 0:
                return None
            if depth == 0:
                ops.append((kw or "query", s[start:m.start()]))
                kw = None
        elif depth == 0 and kw is None and t in (
                "query", "mutation", "subscription", "fragment"):
            kw = t
    if depth or paren or not ops:
        return None
    return ops


def gql_writes(doc: str) -> bool:
    """True when a document could change something: it defines a mutation or
    subscription that selects anything but __typename (the defused shape
    selects nothing, so nothing resolves). Unparsable counts as a write."""
    ops = gql_operations(doc)
    if ops is None:
        return True
    return any(kw in ("mutation", "subscription") and body.split() != ["__typename"]
               for kw, body in ops)


def _unsure(files) -> str:
    """What a caller is told when a write's fate is unknown."""
    if files:
        return ("sent once, not resent: the upload may have landed; check GET /v1/files "
                "before trying again")
    return ("sent once, not resent: it may have landed; read the object it edits "
            "before trying again")


def is_wire_write(method: str, cls: str, body) -> bool:
    if cls == "gateway":
        doc = body.get("query", "") if isinstance(body, dict) else ""
        return gql_writes(doc if isinstance(doc, str) else "")
    return method != "GET"


def wire_key(method: str, path: str, body, files: dict | None = None) -> tuple:
    """What a confirm arms: the exact method, path, body and file digests."""
    stamps = tuple(sorted((k, u.sha256) for k, u in (files or {}).items()))
    return (method, path, json.dumps(body, sort_keys=True, default=str), stamps)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None  # a redirect means "not logged in"; surfaced, never chased


def liveness(body: dict, gateway: bool = True) -> str:
    """'live' | 'test' | '' from a parsed JSON answer (gateway objects carry
    wksp_…/wksp_test_ compartments; v1 objects answer livemode directly, and a
    v1 list's envelope has none: its items do). A list whose items are all
    test is the sandbox's; a live list may hold test objects of its own (the
    account's test API keys sit beside its live ones), so one live item makes
    it live.

    The compartment ids decide only a gateway answer (`gateway`), and a live
    one wins over a test one: a REST answer that merely names a sandbox
    (`GET /v1/sandboxes/fallback`, the Dashboard's preload) is not the
    sandbox answering, and the full read of 2026-12-15 called both TEST."""
    if not isinstance(body, dict):
        return ""
    if body.get("livemode") is True:
        return "live"
    if body.get("livemode") is False:
        return "test"
    items = body.get("data")
    modes = ({it.get("livemode") for it in items if isinstance(it, dict)} - {None}
             if isinstance(items, list) else set())
    if modes == {False}:
        return "test"
    if True in modes:
        return "live"
    if not gateway:
        return ""
    text = json.dumps(body)
    if GW_LIVE_RE.search(text):
        return "live"
    if "wksp_test_" in text:
        return "test"
    return ""


class Transport:
    def __init__(self, mgr: sess_mod.SessionManager, rate_rps: float = 3.0,
                 log=None, client: str = "agent-suite"):
        self.mgr = mgr
        self.cfg = mgr.cfg
        self.rate_rps = rate_rps
        self.client = client
        self._log = log or (lambda msg: None)
        self.opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), _NoRedirect())
        self._pacer = pacer(rate_rps) if rate_rps > 0 else None
        self._arm = threading.local()

    # -- header recipes -----------------------------------------------------

    def _headers(self, cls: str, s: sess_mod.Session, opname: str | None) -> dict:
        acct = self.cfg["account_id"]
        h = {
            "User-Agent": UA,
            "Accept": "application/json",
            "X-Requested-With": "XMLHttpRequest",
            "Stripe-Account": acct,
            "Stripe-Context": acct,
            "Stripe-Livemode": "true",
            "Cookie": s.cookie,
        }
        if cls in ("v1", "ajax", "appm"):
            h["Authorization"] = "Bearer " + s.uk
            h["x-stripe-csrf-token"] = s.csrf
            h["Stripe-Version"] = self.cfg["stripe_version_v1"]
            if cls != "v1":
                h["x-stripe-manage-client-revision"] = self.client
        else:  # gateway — the literal header; Bearer answers the sandbox
            h["Authorization"] = "STRIPE-V2-SIG"
            h["Session-Key"] = s.uk
            h["x-stripe-csrf-token"] = s.csrf
            h["Stripe-Version"] = self.cfg["stripe_version_gateway"]
            h["Content-Type"] = "application/json"
            if opname:
                h["X-Stripe-Graphql-Operation"] = opname
        return h

    # -- the write interlock ----------------------------------------------------

    @contextmanager
    def armed(self, method: str, path: str, body, files: dict | None = None):
        """Let exactly one write leave from this thread: the one whose method,
        path, body and file digests are given here. Disarmed on exit, sent
        or not."""
        self._arm.key = wire_key(method, path, body, files)
        try:
            yield
        finally:
            self._arm.key = None

    def _check_armed(self, method: str, path: str, body, files) -> None:
        armed = getattr(self._arm, "key", None)
        self._arm.key = None
        if armed != wire_key(method, path, body, files):
            raise Refused(f"{method} {path}: write interlock — this request was "
                          "not previewed and confirmed")

    # -- one wire call --------------------------------------------------------

    def _wire(self, method: str, path: str, cls: str, s: sess_mod.Session,
              data: bytes | None, headers: dict, base: str = BASE) -> tuple[int, bytes]:
        req = urllib.request.Request(base + path, data=data, method=method,
                                     headers=headers)
        with self.opener.open(req, timeout=TIMEOUT) as r:
            return r.status, r.read()

    def call(self, method: str, path: str, cls: str,
             body: dict | None = None, opname: str | None = None,
             form: bool = True, host: str | None = None,
             files: dict[str, upload_mod.Upload] | None = None,
             headers: dict | None = None, background: bool = False) -> dict:
        """One Stripe call with the right auth for its transport, automatic
        session refresh on 401, retry of a read on 5xx/timeout. Returns a
        result dict: {status, ms, liveness, body} — the body parsed when JSON,
        the raw text otherwise. The session never appears in it.

        `host` sends to one of API_HOSTS instead of the Dashboard; `files`
        makes the body multipart (the fields of `body` plus one file part
        each). A write (an upload too) is never resent on a 5xx or a timeout:
        it may have landed, and a second send is a second charge, case or
        file — the result carries `unsure` saying so. `headers` are laid over
        the recipe (a route that answers only under a beta version);
        `background` yields the clock to interactive callers. A write must be
        armed (see `armed`); a 429 is retried for reads only."""
        writes = is_wire_write(method, cls, body)
        if writes:
            self._check_armed(method, path, body, files)
        base = BASE
        if host and host != BASE.removeprefix("https://"):
            if host not in API_HOSTS:
                raise Refused(f"{method} {path}: {host} is not a Stripe API host this "
                              "suite sends credentials to")
            base = "https://" + host
        data = None
        ctype = None
        if files:
            data, ctype = upload_mod.encode(upload_mod.fields(body),
                                            list(files.values()))
        elif body is not None:
            if form:
                data = urllib.parse.urlencode(body, doseq=True).encode()
                ctype = "application/x-www-form-urlencoded"
            else:
                data = json.dumps(body).encode()
                ctype = "application/json"
        # a write that answered 5xx or timed out may have landed: never resend
        resend_ok = not writes

        refreshed: sess_mod.Session | None = None
        last_err: TransportError | None = None
        for attempt in range(MAX_ATTEMPTS):
            if self._pacer:
                self._pacer.wait(background)
            # a new user's first call opens the login wall too (session.py)
            s = refreshed or self.mgr.current(wall=True)
            # the credential fields come from the session of this attempt
            hdrs = self._headers(cls, s, opname)
            if headers:
                hdrs.update(headers)
            if ctype:
                hdrs["Content-Type"] = ctype
            t0 = time.monotonic()
            try:
                if base == BASE:
                    status, raw = self._wire(method, path, cls, s, data, hdrs)
                else:
                    status, raw = self._wire(method, path, cls, s, data, hdrs, base=base)
                return self._result(status, raw, t0, cls == "gateway")
            except urllib.error.HTTPError as e:
                try:
                    raw = e.read()
                finally:
                    e.close()           # it holds the socket until collected otherwise
                status = e.code
                if status in (401,) or (status == 302):
                    if refreshed is None:
                        self._log(f"401 on {method} {path} — refreshing session")
                        refreshed = self.mgr.refresh(reason=f"{method} {path}", stale=s)
                        continue
                    raise SessionExpired(
                        f"{method} {path} answered 401 after refresh") from e
                if status == 429:
                    wait = retry_after(e.headers)
                    if wait is None:
                        wait = 2.0 * (attempt + 1) + random.uniform(0, 0.5)
                    self._log(f"429 on {method} {path} — pausing {wait:.1f}s")
                    if self._pacer:
                        self._pacer.pause(wait)
                    # a 429 was refused before it was processed, but a write is
                    # still never resent here: the confirm that armed it is spent
                    if not writes and attempt < MAX_ATTEMPTS - 1:
                        if not self._pacer:
                            time.sleep(wait)
                        continue
                    return self._result(status, raw, t0, cls == "gateway")
                if 500 <= status < 600 and resend_ok and attempt < MAX_ATTEMPTS - 1:
                    time.sleep(1.5 * (attempt + 1))
                    continue
                out = self._result(status, raw, t0, cls == "gateway")
                if writes and status >= 500:
                    out["unsure"] = (f"{method} {path} answered {status} — " + _unsure(files))
                return out
            except (urllib.error.URLError, socket.timeout, TimeoutError) as e:
                last_err = TransportError(
                    f"{method} {path} unreachable: {getattr(e, 'reason', e)}"
                    + ("" if resend_ok else " — " + _unsure(files)),
                    retryable=resend_ok, unsure=writes)
                if resend_ok and attempt < MAX_ATTEMPTS - 1:
                    time.sleep(1.5 * (attempt + 1))
                    continue
                raise last_err
        raise last_err or TransportError("unreachable")

    # -- helpers ---------------------------------------------------------------

    def _sess(self) -> sess_mod.Session:
        return self.mgr.current(wall=True)

    def _result(self, status: int, raw: bytes, t0: float, gateway: bool) -> dict:
        ms = int((time.monotonic() - t0) * 1000)
        parsed = None
        text = raw.decode("utf-8", "replace")
        if text:
            try:
                parsed = json.loads(text)
            except json.JSONDecodeError:
                parsed = None
        out = {"status": status, "ms": ms,
               "liveness": liveness(parsed, gateway) if isinstance(parsed, dict) else ""}
        if parsed is not None:
            out["json"] = parsed
        else:
            out["text"] = text[:4000] if text else ""
        return out
