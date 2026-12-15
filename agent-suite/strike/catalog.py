"""Route catalog access for the agent-suite MCP server.

Loads data/index.json (light rows, offsets, op index, groups) at boot and reads
full records from data/catalog.jsonl by byte offset on demand — one seek per
get_route, no scanning, the 14 MB of heavy detail never touches RAM.

The data is built by tools/build_agent_suite.py from the scrubbed portal data
(public/data) and passed the scrub gate. This module never reads the
foundation.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_DATA = HERE.parent / "data"

TRANSPORTS = ("v1", "ajax", "appm", "gateway", "other")

_METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD")
_ROUTE_RE = re.compile(r"^(" + "|".join(_METHODS) + r")\s+(\S+)$", re.IGNORECASE)
_URL_RE = re.compile(r"^https?://(?:dashboard|files)\.stripe\.com(?=/)", re.IGNORECASE)


class NotFound(LookupError):
    """A route id / op name that is not in the catalog."""


class Stale(RuntimeError):
    """catalog.jsonl does not match the index this process loaded."""


class Catalog:
    def __init__(self, data_dir: str | Path = DEFAULT_DATA):
        data_dir = Path(data_dir)
        self.lines_path = data_dir / "catalog.jsonl"
        # The records file is opened here, beside the index, and held for the
        # life of the process: a rebuild replaces both files (new inodes), and
        # this process keeps reading the pair it booted with. Opening it lazily
        # once paired an old index with a new file — every offset after the
        # first changed record pointed mid-line (2026-12-14, a live session).
        for attempt in range(5):
            with open(data_dir / "index.json", encoding="utf-8") as fh:
                idx = json.load(fh)
            fd = os.open(self.lines_path, os.O_RDONLY | os.O_CLOEXEC)
            want = idx["meta"].get("linesBytes")
            if want is None or os.fstat(fd).st_size == want:
                break
            os.close(fd)        # caught between the build's two renames
            time.sleep(0.2)
        else:
            raise Stale(f"{self.lines_path} does not match index.json "
                        f"(a build still running?) — run the build again")
        self._fd = fd
        self._lock = threading.Lock()   # only for the no-pread fallback
        self.meta = idx["meta"]
        self.rows = idx["rows"]
        self.by_id = {r["id"]: r for r in self.rows}
        self.op_index = idx["opIndex"]      # gateway op name → route id
        self.groups = idx["groups"]          # [{name, count, t:{transport: n}}]
        self.offsets = idx["offsets"]        # route id → [pos, len]
        self._folded: dict[str, str] | None = None
        self._tpl: dict[int, list[tuple[str, list[str], str]]] | None = None

    # -- lookup -----------------------------------------------------------

    def resolve(self, key: str) -> str:
        """A route id, or a gateway operation name, → route id."""
        if key in self.by_id:
            return key
        if key in self.op_index:
            return self.op_index[key]
        return self.match(key)[0]

    def match(self, key: str) -> tuple[str, dict[str, str]]:
        """What an agent typed → (route id, path params it carried).

        Exact ids and op names first. Then the spellings a first guess takes:
        an op name in another case, a method in lower case, a path without
        its method (only a read is chosen that way; a write must be named),
        a full dashboard URL, and a path with real ids in it
        (`GET /v1/payouts/po_…` → `GET /v1/payouts/{payout}`, payout=po_…;
        literal segments beat placeholders, a tie is refused). Anything else
        is NotFound with the nearest names."""
        key = (key or "").strip()
        if key in self.by_id:
            return key, {}
        if key in self.op_index:
            return self.op_index[key], {}
        op = self._ops_folded().get(key.lower())
        if op:
            return self.op_index[op], {}
        m = _ROUTE_RE.match(key)
        method, path = (m.group(1).upper(), m.group(2)) if m else (None, key)
        path = _URL_RE.sub("", path).split("?")[0].split("#")[0]
        if len(path) > 1:
            path = path.rstrip("/")
        if path.startswith("/"):
            hit = self._match_path(method, path, key)
            if hit:
                return hit
        raise NotFound(self._not_found(key))

    def _ops_folded(self) -> dict[str, str]:
        if self._folded is None:
            seen: dict[str, str | None] = {}
            for name in self.op_index:
                k = name.lower()
                seen[k] = None if k in seen else name   # ambiguous fold → none
            self._folded = {k: v for k, v in seen.items() if v}
        return self._folded

    def _templates(self) -> dict[int, list[tuple[str, list[str], str]]]:
        """REST routes by segment count: (method, segments, route id)."""
        if self._tpl is None:
            tpl: dict[int, list[tuple[str, list[str], str]]] = {}
            for r in self.rows:
                rid = r["id"]
                meth, _, p = rid.partition(" ")
                if not p.startswith("/") or "?" in p or r.get("host"):
                    continue
                segs = p.strip("/").split("/")
                tpl.setdefault(len(segs), []).append((meth, segs, rid))
            self._tpl = tpl
        return self._tpl

    def _match_path(self, method: str | None, path: str,
                    key: str) -> tuple[str, dict[str, str]] | None:
        from urllib.parse import unquote
        if method and f"{method} {path}" in self.by_id:
            return f"{method} {path}", {}
        segs = path.strip("/").split("/")
        best: list[tuple[int, str, dict[str, str]]] = []
        for meth, tsegs, rid in self._templates().get(len(segs), ()):
            if method and meth != method:
                continue
            params: dict[str, str] = {}
            literal = 0
            for want, got in zip(tsegs, segs):
                if want.startswith("{") and want.endswith("}"):
                    if not got or got.startswith("{"):
                        break
                    params[want[1:-1]] = unquote(got)
                elif want == got:
                    literal += 1
                else:
                    break
            else:
                best.append((literal, rid, params))
        if not best:
            return None
        top = max(b[0] for b in best)
        best = [b for b in best if b[0] == top]
        if method is None:
            reads = [b for b in best if not self.by_id[b[1]].get("w")]
            if len(reads) == 1:
                return reads[0][1], reads[0][2]
            names = " · ".join(sorted(b[1] for b in best))
            raise NotFound(f"{key!r} names no method; say which: {names}")
        if len(best) == 1:
            return best[0][1], best[0][2]
        names = " · ".join(sorted(b[1] for b in best))
        raise NotFound(f"{key!r} fits more than one route; name one: {names}")

    def nearest(self, key: str, n: int = 3) -> list[str]:
        """Route ids and op names spelled close to `key` (a typo, a plural)."""
        import difflib
        low = {name.lower(): name for name in list(self.by_id) + list(self.op_index)}
        return [low[m] for m in difflib.get_close_matches(key.lower(), list(low), n=n,
                                                          cutoff=0.8)]

    def _not_found(self, key: str) -> str:
        near = self.nearest(key)
        words = " ".join(w for w in re.split(r"[^A-Za-z0-9]+", key)
                         if w and w.upper() not in _METHODS and w not in ("v1", "ajax"))
        hint = f'find "{words}"' if words else 'find "<what you want>"'
        if near:
            return (f"no route or gateway operation named {key!r}; nearest: "
                    + " · ".join(near) + f" — or {hint}")
        return f"no route or gateway operation named {key!r} — {hint}"

    def light(self, key: str) -> dict:
        rid = self.resolve(key)
        return self.by_id[rid]

    def full(self, key: str) -> dict:
        """The complete record for one route, read from disk by offset."""
        rid = self.resolve(key)
        pos, length = self.offsets[rid]
        # positional read: no shared file offset, so the panel's request
        # threads can read records concurrently
        if hasattr(os, "pread"):
            raw = os.pread(self._fd, length, pos)
        else:
            with self._lock:
                os.lseek(self._fd, pos, os.SEEK_SET)
                raw = os.read(self._fd, length)
        try:
            rec = json.loads(raw)
        except ValueError:
            rec = None
        if not isinstance(rec, dict) or rec.get("id") != rid:
            raise Stale(f"the catalog record for {rid} does not match its index: "
                        f"{self.lines_path.name} changed under this process — "
                        f"restart the server (MCP: reconnect) to load the new build")
        return rec

    def close(self) -> None:
        """Release the records file (a long-lived server never needs to)."""
        if self._fd >= 0:
            os.close(self._fd)
            self._fd = -1

    # -- queries -----------------------------------------------------------

    def search(self, query: str, limit: int = 20, transport: str | None = None,
               kind: str | None = None, write: bool | None = None,
               group: str | None = None, offset: int = 0) -> dict:
        """Case-insensitive substring over id, operation names, group and manage
        field. Filters compose. Returns a page + the total match count."""
        q = (query or "").lower()
        hits = []
        for r in self.rows:
            if transport and r["t"] != transport:
                continue
            if kind and not r["kind"].lower().startswith(kind.lower()):
                continue
            if write is not None and bool(r["w"]) != write:
                continue
            if group and r["group"] != group:
                continue
            if q and not any(q in s.lower() for s in (
                    r["id"], r["gwop"], r["gwid"], r["dashop"], r["group"],
                    r["kind"], r.get("host") or "",
                    r.get("manageField") or "")):
                continue
            hits.append(r)
        total = len(hits)
        return {"total": total, "offset": offset,
                "rows": hits[offset:offset + limit]}

    def group_list(self, query: str | None = None, limit: int = 100) -> dict:
        q = (query or "").lower()
        gs = [g for g in self.groups if not q or q in g["name"].lower()]
        return {"total": len(gs), "groups": gs[:limit]}
