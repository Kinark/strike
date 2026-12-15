#!/usr/bin/env python3
"""Build the agent-suite link graph (agent-suite/data/links.json): for every
write, where the values it asks for already live, and which routes list or
create the objects its id parameters name.

An agent filling `POST /v1/account` should not have to know that the
company's legal name, EIN, phone and business address are already in
`GET /ajax/atlas/company` (an Atlas company), or that a
`documents[proof_of_address][files]` id comes from `GET /v1/files` (where
Atlas put its packet) or `POST /v1/files`. The catalog knows; this makes
it say so.

  values   {write id: [[read id, score, [[param, pick, score]…]]…]}
           param  the write's wire name: company[address][line1]
           pick   where the value sits in the read's answer, in the
                  suite's pick grammar: business_address.line1
           A pair is made when every meaningful word of the param's leaf
           (address, line1) names the response leaf, and every word of its
           context (company) appears around it — in the leaf's parents or
           in the read's own path. A top-level param with no context needs
           the write's own noun nearby instead, so `email` on a customer
           write is not "found" in the current user's email. Words weigh by
           rarity across all readable answers; a leaf full of other words
           scores lower. List items are skipped: many objects, not this one.
           The write's own read twin (same path) is left out: its card's
           family line already points there.
  ids      {write id: [[param, object]…]} — the params that take an object's
           id: a `customer` or `customer_id`, `default_payment_method`, and
           the file slots (FILE_SLOTS, below).
  objects  {object: {"list": [read ids], "create": [write ids]}}

Sources are the reads a scan may run unattended: callable, proven 2xx (organic
capture or probe), needing no id beyond the account. Gateway mutations are
never sent, so they get no links.

Input: agent-suite/data/catalog.jsonl (scrubbed, gated). Output re-scrubbed and
re-gated. Deterministic: a rebuild is byte-identical.

Run:  python3 -I tools/build_links.py     (after tools/build_agent_suite.py)
"""
from __future__ import annotations

import json
import math
import os
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_portal as bp  # scrub + gate, shared with the portal build

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "agent-suite" / "data"
SRC = DATA / "catalog.jsonl"
OUT = DATA / "links.json"

CALLABLE = ("v1", "ajax", "appm", "gateway")
REST = ("v1", "ajax", "appm")
AUTO = {"account", "account_id"}
PH_RE = re.compile(r"\{([A-Za-z0-9_]+)\}")
KEY_RE = re.compile(r"\s*([A-Za-z_$][A-Za-z0-9_\-.$]*)[!?]?\s*:\s*")
CAMEL_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
PICK_SAFE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

# words that say nothing about which value a field holds
WEAK = {"number", "id", "value", "data", "info", "detail", "object", "current", "the"}
# path words every route has: a match on them is no context at all
ROUTE_NOISE = {"v1", "v2", "ajax", "appm", "graphql", "multiregion", "query", "get",
               "retrieve", "list", "setting", "internal"}

PAIR_MIN = 0.6        # a weaker pair is a coincidence of words, not a value
SOURCES_MAX = 5       # per write
PAIRS_MAX = 10        # per write and source
OBJ_ROUTES_MAX = 3

# Params that take a file id (`file_…`, from POST /v1/files) under a name that
# does not say "file". CURATED from Stripe's published spec (2026-11-18.endive):
# the properties it describes as "ID of a file upload" / "returned by a file
# upload". leaf → the parents it must sit under ("" = anywhere).
FILE_SLOTS = {
    "files": ("",),
    "front": ("document", "additional_document", "front_back", "id_document"),
    "back": ("document", "additional_document", "front_back", "id_document"),
    "icon": ("branding",),
    "logo": ("branding",),
    "additional_documentation": ("",),
    "cancellation_policy": ("evidence",),
    "customer_communication": ("evidence",),
    "customer_signature": ("evidence",),
    "duplicate_charge_documentation": ("evidence",),
    "receipt": ("evidence",),
    "refund_policy": ("evidence",),
    "service_documentation": ("evidence",),
    "shipping_documentation": ("evidence",),
    "uncategorized_file": ("evidence",),
    "supporting_files": ("",),
}


# ---------------------------------------------------------------------------
# words
# ---------------------------------------------------------------------------

def toks(seg: str) -> list[str]:
    out = []
    for part in re.split(r"[_\-.\s/{}?=\[\]]+", seg):
        for p in CAMEL_RE.split(part):
            p = p.lower()
            if len(p) >= 2 or p.isdigit():
                out.append(p)
    return out


def fold(t: str) -> str:
    if t.endswith("ies") and len(t) > 4:
        return t[:-3] + "y"
    if t.endswith("sses"):
        return t[:-2]
    if t.endswith("s") and not t.endswith(("ss", "us", "is")) and len(t) > 3:
        return t[:-1]
    return t


def ftoks(seg: str) -> list[str]:
    return [fold(t) for t in toks(seg)]


# ---------------------------------------------------------------------------
# shapes and params
# ---------------------------------------------------------------------------

def _close(s: str, i: int) -> int:
    """Index of the bracket that closes the one at s[i]."""
    d = 0
    for j in range(i, len(s)):
        c = s[j]
        if c in "{[(":
            d += 1
        elif c in "}])":
            d -= 1
            if d == 0:
                return j
    return len(s) - 1


def shape_paths(shape: str, prefix: tuple = (), out: list | None = None,
                depth: int = 0) -> list[tuple[tuple, str]]:
    """Every key of a `{k: t, m: map{…}, l: [map{…}]}` shape as (path, type
    head); a key holding a list ends in `[]`."""
    if out is None:
        out = []
    s = shape.strip()
    if not s.startswith("{"):
        return out
    end = _close(s, 0)
    i = 1
    while i < end:
        m = KEY_RE.match(s, i)
        j = m.end() if m else i
        k, d = j, 0
        while k < end:
            c = s[k]
            if c in "{[(":
                d += 1
            elif c in "}])":
                d -= 1
            elif c == "," and d == 0:
                break
            k += 1
        if m:
            typ = s[j:k].strip()
            b = typ.find("{")
            head = (typ[:b] if b >= 0 else typ).strip()
            p = prefix + (m.group(1) + ("[]" if head.startswith("[") else ""),)
            out.append((p, head))
            if b >= 0 and depth < 8:
                shape_paths(typ[b:_close(typ, b) + 1], p, out, depth + 1)
        i = k + 1
    return out


def is_container(t: str) -> bool:
    return t.lstrip("[").startswith("map")


def param_leaves(rec: dict) -> list[tuple[tuple, str]]:
    """The write's fields down to their leaves: (path, type head)."""
    out = []
    for kind in ("params", "optional"):
        for row in rec.get(kind) or []:
            if not row or bp.is_header_param(row[0]):
                continue
            base = tuple(x for x in re.split(r"[\[\]]+", row[0]) if x)
            spec = (row[1] if len(row) > 1 else "").split("#")[0].strip()
            typ = spec.split("=")[0].strip()
            b = typ.find("{")
            if b >= 0 and is_container(typ[:b]):
                for p, t in shape_paths(typ[b:_close(typ, b) + 1]):
                    if not is_container(t):
                        out.append((base + p, t))
            else:
                out.append((base, typ))
    return out


def wire(path: tuple) -> str:
    """('company', 'address', 'line1') → company[address][line1]; a list
    segment names its first item, the way Stripe's form parser reads it."""
    out = ""
    for i, s in enumerate(path):
        name = s.removesuffix("[]")
        out += name if i == 0 else f"[{name}]"
        if s.endswith("[]"):
            out += "[0]"
    return out


def pick(path: tuple) -> str:
    out = ""
    for s in path:
        out += ("." + s if out else s) if PICK_SAFE.match(s) else f'["{s}"]'
    return out


def response_leaves(rec: dict) -> list[tuple[tuple, str]]:
    for ret in rec.get("returns") or []:
        if str(ret.get("status", "")).startswith("2"):
            return [(p, t) for p, t in shape_paths(ret.get("shape") or "")
                    if not is_container(t)]
    return []


def needs_id(rec: dict) -> bool:
    return any(p not in AUTO for p in PH_RE.findall(rec["p"].split("?")[0]))


def bare_path(rec: dict) -> str:
    return rec["p"].split("?")[0]


def route_words(rec: dict) -> set[str]:
    src = rec["gwop"] if (rec["t"] == "gateway" and rec["gwop"]) else PH_RE.sub("", bare_path(rec))
    return {fold(t) for t in toks(src)} - ROUTE_NOISE


def is_source(rec: dict) -> bool:
    return (not rec["w"] and not rec["tp"] and not rec["sess"] and rec["t"] in CALLABLE
            and rec["prov"] in ("c", "p") and not needs_id(rec))


def is_target(rec: dict) -> bool:
    return rec["w"] and not rec["tp"] and not rec["sess"] and rec["t"] in REST


# ---------------------------------------------------------------------------
# objects: who lists them, who creates them, which params take their ids
# ---------------------------------------------------------------------------

def collection_of(rec: dict) -> tuple[str, str]:
    """(namespace, object) when the route is a Stripe object collection —
    `/v1/<objects>` or `/v1/<namespace>/<objects>` — else ('', '')."""
    segs = [s for s in bare_path(rec).split("/") if s]
    if not (2 <= len(segs) <= 3) or segs[0] != "v1" or PH_RE.fullmatch(segs[-1]):
        return "", ""
    raw = "_".join(toks(segs[-1]))
    obj = "_".join(ftoks(segs[-1]))
    if not obj or obj == raw:           # a singular last segment is a thing, not a list
        return "", ""
    return (segs[1] if len(segs) == 3 else ""), obj


def lists_ids(rec: dict) -> bool:
    """The answer is a list of objects with ids — or the shape is unknown."""
    leaves = {p for p, _t in shape_paths(next(
        (r.get("shape") or "" for r in rec.get("returns") or []
         if str(r.get("status", "")).startswith("2")), ""))}
    return not leaves or ("data[]", "id") in leaves


def object_routes(recs: list[dict]) -> dict[str, dict[str, list[str]]]:
    """{object key: {"list": [...], "create": [...]}}; a namespaced object's
    key is `<namespace>/<object>` (issuing/card is not a card token)."""
    lists: dict[str, list[dict]] = defaultdict(list)
    makes: dict[str, list[dict]] = defaultdict(list)
    for r in recs:
        if r["tp"] or r["sess"] or r["t"] != "v1" or needs_id(r):
            continue
        ns, obj = collection_of(r)
        if not obj:
            continue
        key = f"{ns}/{obj}" if ns else obj
        if r["m"] == "GET" and not r["w"] and lists_ids(r):
            lists[key].append(r)
        elif r["m"] == "POST" and r["w"]:
            makes[key].append(r)

    def order(rs: list[dict]) -> list[str]:
        rs = sorted(rs, key=lambda r: (r["prov"] not in ("c", "p"), len(bare_path(r)), r["id"]))
        return [r["id"] for r in rs[:OBJ_ROUTES_MAX]]

    return {key: {"list": order(rs), "create": order(makes.get(key, []))}
            for key, rs in sorted(lists.items())}


def id_object(path: tuple, typ: str, objects: dict, near: set[str]) -> str:
    """The object whose id this param takes, or ''. `near` = the words of the
    write's path and of the param's parents: a namespaced object counts only
    when its namespace is among them."""
    if not (typ.startswith("str") or typ.startswith("[str")):
        return ""
    leaf = path[-1].removesuffix("[]")
    parents = {p.removesuffix("[]") for p in path[:-1]}
    slot = FILE_SLOTS.get(leaf)
    if slot and ("" in slot or parents & set(slot)):
        return "file"
    words = ftoks(leaf)
    if words and words[0] == "default":
        words = words[1:]
    if not words or all(w in WEAK for w in words):
        return ""
    if len(words) > 1 and words[-1] == "id":
        words = words[:-1]                  # customer_id → customer; tax_id → tax
    obj = "_".join(words)
    if obj in objects:
        return obj
    for key in sorted(objects):
        ns, _, o = key.rpartition("/")
        if ns and o == obj and set(ftoks(ns)) <= near:
            return key
    return ""


# ---------------------------------------------------------------------------
# values
# ---------------------------------------------------------------------------

class Index:
    """Every readable answer's leaves, searchable by leaf word."""

    def __init__(self, sources: list[dict]):
        self.leaves: dict[str, list[tuple[tuple, set, set]]] = {}
        self.ctx: dict[str, set[str]] = {}
        self.post: dict[str, set[tuple[str, int]]] = defaultdict(set)
        self.path: dict[str, str] = {}
        self.trust: dict[str, int] = {}
        df: Counter = Counter()
        for r in sources:
            rows, seen = [], set()
            for p, t in response_leaves(r):
                if any(s.endswith("[]") for s in p) or p[0] in ("errors", "extensions"):
                    continue
                if t.startswith(("bool", "int", "float")):
                    continue            # every param that reaches here is text
                lt = set(ftoks(p[-1]))
                pt = {x for s in p[:-1] for x in ftoks(s)}
                rows.append((p, lt, pt))
                seen |= lt | pt
            if not rows:
                continue
            rid = r["id"]
            self.leaves[rid] = rows
            self.ctx[rid] = route_words(r)
            self.path[rid] = bare_path(r)
            self.trust[rid] = 0 if r["prov"] == "c" else 1
            for i, (_p, lt, _pt) in enumerate(rows):
                for x in lt:
                    self.post[x].add((rid, i))
            df.update(seen | self.ctx[rid])
        self.n = len(self.leaves)
        self._idf = {t: math.log(1 + self.n / (1 + c)) for t, c in df.items()}
        # a word in more than 1 answer in 20 (name, type, status, currency…)
        # names nothing in particular: alone, it must be the whole leaf
        self.generic = {t for t, c in df.items() if c >= 0.05 * self.n}

    def idf(self, t: str) -> float:
        return self._idf.get(t, math.log(1 + self.n))

    def values_for(self, w: dict, ids: set[tuple]) -> list:
        wpath = bare_path(w)
        wctx = route_words(w)
        found: dict[str, list[tuple[str, str, float]]] = defaultdict(list)
        for p, t in param_leaves(w):
            if p in ids or t.startswith(("bool", "int", "float", "file")):
                continue
            leaf = ftoks(p[-1])
            strong = [x for x in leaf if x not in WEAK]
            if not strong:
                continue                    # `id`, `number`: no meaning to match on
            generic = len(strong) == 1 and strong[0] in self.generic
            ctx = [x for s in p[:-1] for x in ftoks(s) if x not in WEAK]
            if generic and not ctx:
                continue                    # a bare `status` or `currency` is everywhere
            cands = None
            for x in strong:
                hits = self.post.get(x, set())
                cands = hits if cands is None else cands & hits
            best: dict[str, tuple[float, tuple]] = {}
            for rid, i in sorted(cands or ()):
                if self.path[rid] == wpath:
                    continue
                q, lt, pt = self.leaves[rid][i]
                around = lt | pt | self.ctx[rid]
                if ctx:
                    if not all(x in around for x in ctx):
                        continue
                elif not (wctx & (pt | self.ctx[rid])):
                    continue
                extra_leaf = [x for x in lt if x not in strong and x not in WEAK and x not in ctx]
                if generic and extra_leaf:
                    continue                # `type` is not `business_type`
                extra_par = [x for x in pt if x not in ctx and x not in WEAK and x not in strong]
                base = sum(self.idf(x) for x in strong + ctx)
                s = base / (base + 0.5 * sum(self.idf(x) for x in extra_leaf)
                            + 0.8 * sum(self.idf(x) for x in extra_par))
                if s >= PAIR_MIN and s > best.get(rid, (0.0, ()))[0]:
                    best[rid] = (s, q)
            for rid, (s, q) in best.items():
                found[rid].append((wire(p), pick(q), round(s, 2)))
        ranked = []
        for rid, pairs in found.items():
            pairs.sort(key=lambda x: (-x[2], x[0]))
            total = round(sum(x[2] for x in pairs), 2)
            ranked.append((-total, self.trust[rid], rid, pairs))
        ranked.sort()
        return [[rid, -neg, [list(x) for x in pairs[:PAIRS_MAX]]]
                for neg, _tr, rid, pairs in ranked[:SOURCES_MAX]]


# ---------------------------------------------------------------------------

def main() -> int:
    t0 = time.monotonic()
    recs = [json.loads(line) for line in SRC.open(encoding="utf-8")]
    objects = object_routes(recs)
    index = Index([r for r in recs if is_source(r)])

    values: dict[str, list] = {}
    ids: dict[str, list] = {}
    slot_hits: Counter = Counter()
    for w in recs:
        if not is_target(w):
            continue
        id_params: set[tuple] = set()
        refs = []
        in_path = set(PH_RE.findall(bare_path(w)))
        wwords = {fold(t) for t in toks(PH_RE.sub("", bare_path(w)))}
        for p, t in param_leaves(w):
            if len(p) == 1 and p[0] in in_path:
                continue        # the path's own id: the card's `needs` line covers it
            near = wwords | {x for s in p[:-1] for x in ftoks(s)}
            obj = id_object(p, t, objects, near)
            if obj:
                id_params.add(p)
                refs.append([wire(p), obj])
                if obj == "file":
                    slot_hits[p[-1].removesuffix("[]")] += 1
        if refs:
            ids[w["id"]] = sorted({tuple(x) for x in refs})
        v = index.values_for(w, id_params)
        if v:
            values[w["id"]] = v
    dead = sorted(k for k in FILE_SLOTS if not slot_hits[k])
    if len(dead) == len(FILE_SLOTS):
        raise SystemExit("FILE_SLOTS matched no param in the catalog — the table is stale")
    used = {o for refs in ids.values() for _p, o in refs}
    objects = {o: v for o, v in objects.items() if o in used}

    links: dict = bp.scrub_obj({
        "meta": {"writes": len(values), "withIds": len(ids), "objects": len(objects),
                 "sources": index.n, "pairs": sum(len(p) for v in values.values() for _r, _s, p in v),
                 "buildUtc": "2026-12-14",
                 "source": "agent-suite/data/catalog.jsonl"},
        "values": dict(sorted(values.items())),
        "ids": {k: [list(x) for x in v] for k, v in sorted(ids.items())},
        "objects": objects,
    })
    text = json.dumps(links, ensure_ascii=True, separators=(", ", ": "))
    hits = bp.gate_text(text, str(OUT))  # before writing: a leak leaves the old file
    if hits:
        for h in hits[:20]:
            print("LEAK:", h)
        raise SystemExit(f"SCRUB GATE FAILED: {len(hits)} leaks in {OUT}; not written")
    tmp = OUT.with_suffix(".json.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, OUT)
    m = links["meta"]
    print(f"links.json: {m['writes']} writes with value sources ({m['pairs']} pairs from "
          f"{m['sources']} readable answers), {m['withIds']} with id params over "
          f"{m['objects']} objects; file slots unmatched here: {', '.join(dead) or 'none'} · "
          f"{OUT.stat().st_size / 1e6:.2f} MB · {time.monotonic() - t0:.1f} s")
    print("scrub gate: clean over", OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
