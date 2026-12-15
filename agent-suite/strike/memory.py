"""What the suite remembers between calls, and where it keeps it.

Two stores with different lifetimes, on purpose:

  Memory         agent-suite/local/memory.json (gitignored, 0600) — durable,
                 per account: a journal of how every called route answered
                 (so search can rank what works on THIS account), the notes
                 the agent left on any address, and its pins (named places,
                 optionally a saved call). No response body is ever in it.

  ResponseStore  <session dir>/responses/ (0700, files 0600) — beside the
                 session, in /tmp, where account data that came off the wire
                 is allowed to live and die. Each call's body gets a handle
                 (r1, r2, …) so it can be read in parts instead of pasted
                 whole; the last body per (route, arguments) is what "changed
                 since last time" compares against. Capped, oldest evicted.
                 It also holds the write previews a confirm must match.

Both are safe with two processes at once (the MCP server and a CLI call):
every update is read-modify-write under an flock, written to a temp file in
the same directory, fsynced, then renamed.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from . import config as config_mod

VERSION = 1
RECENT_MAX = 40
NOTES_PER_ADDRESS = 6
STORE_MAX = 120          # response bodies kept
STORE_BYTES_MAX = 64 << 20  # and their bytes: a 96-read batch is ~2.6 MB
PREVIEW_TTL_S = 600      # a write preview is confirmable for ten minutes
PIN_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")


class MemoryError_(Exception):
    """A memory operation the caller got wrong (bad pin name, unknown handle)."""


@contextmanager
def _locked(path: Path):
    """Exclusive lock for a read-modify-write of `path` (lock file beside it)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(path) + ".lock", os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def _read(path: Path, default):
    """The JSON object in `path`, or `default` when it is missing. Every file
    here holds an object: anything else (a torn write, `null`, a list, bytes
    that are not UTF-8) must not take the tools down, so it is kept beside as
    `.corrupt` for inspection and the caller starts clean."""
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except FileNotFoundError:
        return default
    except (json.JSONDecodeError, UnicodeDecodeError):
        doc = None
    if isinstance(doc, dict):
        return doc
    try:
        os.replace(path, str(path) + ".corrupt")
    except OSError:
        pass
    return default


def _write(path: Path, obj) -> None:
    # ASCII on disk: a body may hold a lone surrogate ("\ud83d" is legal JSON),
    # which no UTF-8 writer can encode, and a failed save after a send would
    # lose the answer. mkstemp: O_EXCL, 0600, never through a planted symlink.
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="ascii") as fh:
            json.dump(obj, fh, ensure_ascii=True, separators=(", ", ": "))
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def signature(route: str, args: dict | None, variables: dict | None) -> str:
    """A stable name for one exact request: same route + same arguments."""
    blob = json.dumps([route, args or {}, variables or {}], sort_keys=True,
                      ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


def ago(ts: float, now: float | None = None) -> str:
    d = max(0, int((now if now is not None else time.time()) - ts))
    if d < 90:
        return f"{d}s ago"
    if d < 5400:
        return f"{d // 60}m ago"
    if d < 129600:
        return f"{d // 3600}h ago"
    return f"{d // 86400}d ago"


# -- durable memory ----------------------------------------------------------------

class Memory:
    def __init__(self, path: str | Path, account: str = "_"):
        self.path = Path(path)
        self.account = account or "_"
        self._cache: dict | None = None
        self._mtime: int = -1

    # one account's slice, re-read only when the file changed under us
    def _load(self) -> dict:
        try:
            mtime = self.path.stat().st_mtime_ns
        except FileNotFoundError:
            mtime = 0
        doc = self._cache
        if doc is None or mtime != self._mtime:
            doc = _read(self.path, {"v": VERSION, "accounts": {}})
            self._cache, self._mtime = doc, mtime
        return doc

    def _acct(self, doc: dict) -> dict:
        if not isinstance(doc.get("accounts"), dict):
            doc["accounts"] = {}
        a = doc["accounts"].get(self.account)
        if not isinstance(a, dict):
            a = doc["accounts"][self.account] = {}
        for key, kind in (("routes", dict), ("recent", list), ("notes", dict), ("pins", dict)):
            if not isinstance(a.get(key), kind):
                a[key] = kind()
        return a

    @contextmanager
    def _update(self):
        with _locked(self.path):
            doc = _read(self.path, {"v": VERSION, "accounts": {}})
            yield self._acct(doc)
            _write(self.path, doc)
            self._cache = None

    def view(self) -> dict:
        return self._acct(self._load())

    # -- journal -----------------------------------------------------------------

    def record_call(self, route: str, status: int, live: str, handle: str,
                    args: dict | None = None, variables: dict | None = None) -> None:
        now = int(time.time())
        with self._update() as a:
            r = a["routes"].setdefault(route, {"n": 0, "ok": 0})
            r["n"] += 1
            r["last"] = [now, status, live, handle]
            if 200 <= status < 300:
                r["ok"] += 1
                if args:
                    r["args"] = args
                if variables:
                    r["vars"] = sorted(variables)
            a["recent"].insert(0, [now, route, status, live, handle])
            del a["recent"][RECENT_MAX:]

    def record_batch(self, calls: list[tuple], label: str, handle: str,
                     status: int, live: str) -> None:
        """Many reads at once: each route's journal line, in one write, and ONE
        recent entry for the whole batch (a scan must not push everything else
        out of "recent"). calls: (route, status, live, handle, args)."""
        now = int(time.time())
        with self._update() as a:
            for route, st, lv, h, args in calls:
                r = a["routes"].setdefault(route, {"n": 0, "ok": 0})
                r["n"] += 1
                r["last"] = [now, st, lv, h]
                if 200 <= (st or 0) < 300:
                    r["ok"] += 1
                    if args:
                        r["args"] = args
            a["recent"].insert(0, [now, label, status, live, handle])
            del a["recent"][RECENT_MAX:]

    def route(self, route: str) -> dict | None:
        return self.view()["routes"].get(route)

    def recent(self, n: int = 8) -> list:
        return self.view()["recent"][:n]

    def max_handle(self) -> int:
        """The highest response number the journal cites. The store lives in
        /tmp and may start over; numbering continues above this, so a handle
        named in an old journal line never names a different answer."""
        a = self.view()
        hs = [e[4] for e in a["recent"] if len(e) > 4]
        hs += [r["last"][3] for r in a["routes"].values()
               if isinstance(r.get("last"), list) and len(r["last"]) > 3]
        nums = [int(m.group(1)) for h in hs
                if isinstance(h, str) and (m := re.fullmatch(r"r(\d+)", h))]
        return max(nums, default=0)

    # -- notes and pins ------------------------------------------------------------

    def note(self, at: str, text: str) -> int:
        text = " ".join((text or "").split())
        if not text:
            raise MemoryError_("an empty note is not a note")
        with self._update() as a:
            lst = a["notes"].setdefault(at, [])
            lst.append([int(time.time()), text[:600]])
            del lst[:-NOTES_PER_ADDRESS]
            return len(lst)

    def notes(self, at: str) -> list:
        return self.view()["notes"].get(at, [])

    def pin(self, name: str, at: str, args: dict | None = None,
            variables: dict | None = None, pick: str | None = None,
            note: str | None = None) -> None:
        if not PIN_RE.match(name or ""):
            raise MemoryError_("a pin name is lowercase letters, digits and dashes "
                               "(up to 40), e.g. 'payouts-failed'")
        entry: dict = {"at": at, "ts": int(time.time())}
        if args:
            entry["args"] = args
        if variables:
            entry["variables"] = variables
        if pick:
            entry["pick"] = pick
        if note:
            entry["note"] = " ".join(note.split())[:600]
        with self._update() as a:
            a["pins"][name] = entry

    def forget(self, key: str) -> str:
        """Remove a pin by name, or every note on an address. Returns what went."""
        with self._update() as a:
            if key in a["pins"]:
                del a["pins"][key]
                return f"pin {key!r}"
            if key in a["notes"]:
                n = len(a["notes"].pop(key))
                return f"{n} note(s) on {key}"
        raise MemoryError_(f"nothing kept under {key!r}")

    def pins(self) -> dict:
        return self.view()["pins"]

    def pins_at(self, at: str) -> list[str]:
        return [n for n, p in self.pins().items() if p.get("at") == at]


# -- the response store ------------------------------------------------------------

class ResponseStore:
    def __init__(self, directory: str | Path, floor=None):
        self.dir = Path(directory)
        self.index_path = self.dir / "index.json"
        # floor() → the highest handle cited elsewhere (the journal); new
        # handles are numbered above it
        self.floor = floor

    def _ensure(self) -> None:
        try:
            config_mod.private_dir(self.dir)
        except config_mod.ConfigError as e:
            raise MemoryError_(str(e)) from e

    def _index(self) -> dict:
        idx = _read(self.index_path, {})
        idx.setdefault("seq", 0)
        idx.setdefault("sig", {})        # request signature → latest handle
        idx.setdefault("order", [])      # handles, oldest first
        idx.setdefault("previews", {})   # request signature → preview time
        return idx

    def put(self, route: str, args: dict | None, variables: dict | None,
            result: dict) -> tuple[str, str | None]:
        """Store one call's outcome; returns (handle, the previous handle for
        the same route + arguments, if its body is still held)."""
        self._ensure()
        sig = signature(route, args, variables)
        with _locked(self.index_path):
            idx = self._index()
            low = 0
            if self.floor is not None:
                try:
                    low = int(self.floor())
                except (OSError, ValueError, TypeError, MemoryError_):
                    low = 0
            idx["seq"] = max(int(idx["seq"]), low) + 1
            handle = f"r{idx['seq']}"
            prev = idx["sig"].get(sig)
            if prev and not (self.dir / f"{prev}.json").exists():
                prev = None
            entry = {"h": handle, "route": route, "args": args or {},
                     "variables": variables or {}, "ts": int(time.time()),
                     "status": result.get("status"), "live": result.get("liveness", ""),
                     "ms": result.get("ms"),
                     "body": result["json"] if "json" in result else result.get("text", "")}
            # a batch's answers: body {key: answer}, parts {key: route, args,
            # status, live} — what attention reads back per answer
            for extra in ("parts", "paging"):
                if result.get(extra):
                    entry[extra] = result[extra]
            _write(self.dir / f"{handle}.json", entry)
            idx["sig"][sig] = handle
            idx["order"].append(handle)
            sizes = idx.setdefault("bytes", {})
            for h in idx["order"]:
                if h not in sizes:      # this answer, or an index older than sizes
                    try:
                        sizes[h] = (self.dir / f"{h}.json").stat().st_size
                    except OSError:
                        sizes[h] = 0
            total = sum(sizes.get(h, 0) for h in idx["order"])
            # oldest first, by count and by bytes; the answer just stored stays,
            # and so does the one it is about to be compared against (evicting
            # it here would fail the caller after the request was already sent)
            keep = {handle, prev}
            order = idx["order"]
            while len(order) > STORE_MAX or total > STORE_BYTES_MAX:
                old = next((h for h in order if h not in keep), None)
                if old is None:
                    break
                order.remove(old)
                total -= sizes.pop(old, 0)
                try:
                    os.unlink(self.dir / f"{old}.json")
                except OSError:
                    pass
            live = set(idx["order"])
            idx["sig"] = {s: h for s, h in idx["sig"].items() if h in live}
            idx["bytes"] = {h: n for h, n in sizes.items() if h in live}
            _write(self.index_path, idx)
        return handle, prev

    def get(self, handle: str) -> dict:
        if not re.fullmatch(r"r\d+", handle or ""):
            raise MemoryError_(f"{handle!r} is not a response handle (r1, r2, …)")
        entry = _read(self.dir / f"{handle}.json", None)
        if entry is None:
            raise MemoryError_(f"no stored response {handle} (the store keeps the "
                               f"last {STORE_MAX}, up to {STORE_BYTES_MAX >> 20} MB; "
                               "call the route again)")
        return entry

    def handles(self) -> list[str]:
        return list(self._index()["order"])

    def held(self) -> set[str]:
        """The handles whose bodies are still stored (empty if the store is unreadable)."""
        try:
            return set(self.handles())
        except (OSError, ValueError, MemoryError_):
            return set()

    def newest(self):
        """Every stored entry, newest first (a file evicted meanwhile is skipped)."""
        for h in reversed(self.handles()):
            entry = _read(self.dir / f"{h}.json", None)
            if entry is not None:
                yield entry

    # -- write previews: a confirm must match a preview that was actually shown ----

    @staticmethod
    def _preview_at(v) -> tuple[int, str]:
        # an entry is [time, digest of the previewed request]; older stores
        # held the bare time
        return (int(v[0]), str(v[1])) if isinstance(v, list) else (int(v), "")

    def preview_put(self, sig: str, digest: str = "") -> None:
        """Record that the request named `sig` was shown; `digest` names the
        exact wire request the preview showed, so a confirm in another process
        can tell whether it would still send the same thing."""
        self._ensure()
        now = int(time.time())
        with _locked(self.index_path):
            idx = self._index()
            idx["previews"] = {s: v for s, v in idx["previews"].items()
                               if now - self._preview_at(v)[0] < PREVIEW_TTL_S}
            idx["previews"][sig] = [now, digest]
            _write(self.index_path, idx)

    def preview_pop(self, sig: str) -> str | None:
        """Consume the live preview of exactly this request: its digest ('' if
        none was recorded), or None when there is no live preview."""
        if not self.index_path.exists():
            return None
        now = int(time.time())
        with _locked(self.index_path):
            idx = self._index()
            v = idx["previews"].pop(sig, None)
            _write(self.index_path, idx)
        if v is None:
            return None
        at, digest = self._preview_at(v)
        return digest if now - at < PREVIEW_TTL_S else None

    def preview_take(self, sig: str) -> bool:
        """True once for a live preview of exactly this request; it is consumed."""
        return self.preview_pop(sig) is not None
