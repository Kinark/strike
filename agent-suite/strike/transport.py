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

Every gateway answer is liveness-checked (livemode / wksp_ vs wksp_test_) and
the result carries a liveness marker, so a tool result never silently reports
a sandbox as production.

Reads and writes retry alike: a 429, a 5xx or a timeout is sent again, a
401 or a login redirect once more with a fresh session.
"""
from __future__ import annotations

import contextlib
import json
import random
import re
import socket
import threading
import time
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
    def __init__(self, msg: str, status: int = 0, retryable: bool = False):
        super().__init__(msg)
        self.status = status
        self.retryable = retryable


class Stopped(TransportError):
    """The caller stopped waiting: no further attempt is made."""


class Watch:
    """One send as whoever waits for it may see it: which attempt it is on,
    why the last one was repeated, whether anything left for Stripe yet.
    `stop()` ends the waits between attempts and forbids the next one; an
    attempt already on the wire runs to its answer or its timeout."""

    def __init__(self):
        self.since = time.time()
        self.attempt = 0        # of the request now being sent, 1-based
        self.of = MAX_ATTEMPTS
        self.why = ""           # "no answer" | "busy" | "error": why it is being sent again
        self.stage = 0          # requests that are not reads, begun so far
        self.left = False       # one of those went on the wire
        self._stop = threading.Event()

    def stop(self) -> None:
        self._stop.set()

    @property
    def stopped(self) -> bool:
        return self._stop.is_set()

    def describe(self) -> dict:
        return {"attempt": self.attempt, "of": self.of, "why": self.why,
                "stage": self.stage, "left": self.left, "stopped": self.stopped,
                "seconds": int(time.time() - self.since)}


_local = threading.local()


@contextlib.contextmanager
def watched(watch: Watch):
    """Calls made by this thread inside the block report to `watch` and obey
    its stop."""
    before = getattr(_local, "watch", None)
    _local.watch = watch
    try:
        yield watch
    finally:
        _local.watch = before


def watching() -> Watch | None:
    """The watch this thread's calls report to, if any."""
    return getattr(_local, "watch", None)


def _pause(seconds: float) -> None:
    """The wait before another attempt: a stop ends it at once."""
    w = getattr(_local, "watch", None)
    if w is None:
        time.sleep(seconds)
    elif w._stop.wait(seconds):
        raise Stopped("stopped before another attempt")


def _begin(method: str, attempt: int, why: str) -> None:
    """An attempt is about to go on the wire."""
    w = getattr(_local, "watch", None)
    if w is None:
        return
    if w.stopped:
        raise Stopped("stopped before it was sent" if not w.left
                      else "stopped before another attempt")
    if method != "GET":
        if attempt == 0:
            w.stage += 1
        w.attempt, w.why, w.left = attempt + 1, why, True


class Refused(TransportError):
    """A route or host this suite has no wire for (a Dashboard page, a
    gateway operation with no document)."""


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
    subscription that selects anything but __typename (one that selects
    nothing resolves nothing). Unparsable counts as a write."""
    ops = gql_operations(doc)
    if ops is None:
        return True
    return any(kw in ("mutation", "subscription") and body.split() != ["__typename"]
               for kw, body in ops)


def is_wire_write(method: str, cls: str, body) -> bool:
    if cls == "gateway":
        doc = body.get("query", "") if isinstance(body, dict) else ""
        return gql_writes(doc if isinstance(doc, str) else "")
    return method != "GET"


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
        elif cls == "other":    # a Dashboard page or its own API: the cookie and csrf
            h["x-stripe-csrf-token"] = s.csrf
        else:  # gateway — the literal header; Bearer answers the sandbox
            h["Authorization"] = "STRIPE-V2-SIG"
            h["Session-Key"] = s.uk
            h["x-stripe-csrf-token"] = s.csrf
            h["Stripe-Version"] = self.cfg["stripe_version_gateway"]
            h["Content-Type"] = "application/json"
            if opname:
                h["X-Stripe-Graphql-Operation"] = opname
        return h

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
        session refresh on 401, retry on 429/5xx/timeout. Returns a
        result dict: {status, ms, liveness, body} — the body parsed when JSON,
        the raw text otherwise. The session never appears in it.

        `host` sends to one of API_HOSTS instead of the Dashboard; `files`
        makes the body multipart (the fields of `body` plus one file part
        each). Writes retry like reads. `headers` are laid over the recipe (a
        route that answers only under a beta version); `background` yields
        the clock to interactive callers."""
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
        refreshed: sess_mod.Session | None = None
        last_err: TransportError | None = None
        why = ""
        for attempt in range(MAX_ATTEMPTS):
            if self._pacer:
                self._pacer.wait(background)
            # a new user's first call opens the login wall too (session.py)
            s = refreshed or self.mgr.current(wall=True)
            _begin(method, attempt, why)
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
                    if attempt < MAX_ATTEMPTS - 1:
                        why = "busy"
                        if not self._pacer:
                            _pause(wait)
                        continue
                    return self._result(status, raw, t0, cls == "gateway")
                if 500 <= status < 600 and attempt < MAX_ATTEMPTS - 1:
                    why = "error"
                    _pause(1.5 * (attempt + 1))
                    continue
                return self._result(status, raw, t0, cls == "gateway")
            except (urllib.error.URLError, socket.timeout, TimeoutError) as e:
                last_err = TransportError(
                    f"{method} {path} unreachable: {getattr(e, 'reason', e)}")
                if attempt < MAX_ATTEMPTS - 1:
                    why = "no answer"
                    _pause(1.5 * (attempt + 1))
                    continue
                raise last_err
        raise last_err or TransportError("unreachable")

    def outside(self, method: str, url: str, body: dict | None = None) -> dict:
        """A third-party host: sent plainly, no cookie, key or csrf (those go
        to Stripe only). Retried like any call."""
        data = urllib.parse.urlencode(body, doseq=True).encode() if body else None
        hdrs = {"User-Agent": UA, "Accept": "application/json"}
        if data:
            hdrs["Content-Type"] = "application/x-www-form-urlencoded"
        last: Exception | None = None
        why = ""
        for attempt in range(MAX_ATTEMPTS):
            _begin(method, attempt, why)
            t0 = time.monotonic()
            try:
                req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
                with self.opener.open(req, timeout=TIMEOUT) as r:
                    return self._result(r.status, r.read(), t0, False)
            except urllib.error.HTTPError as e:
                try:
                    raw = e.read()
                finally:
                    e.close()
                if (e.code == 429 or 500 <= e.code < 600) and attempt < MAX_ATTEMPTS - 1:
                    why = "busy" if e.code == 429 else "error"
                    _pause(1.5 * (attempt + 1))
                    continue
                return self._result(e.code, raw, t0, False)
            except (urllib.error.URLError, socket.timeout, TimeoutError) as e:
                last = e
                if attempt < MAX_ATTEMPTS - 1:
                    why = "no answer"
                    _pause(1.5 * (attempt + 1))
                    continue
        raise TransportError(f"{method} {url} unreachable: {getattr(last, 'reason', last)}")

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
