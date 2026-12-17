#!/usr/bin/env python3
"""Build the agent-suite route catalog (goal 2) from the published portal data.

Input: public/data/*.js — the scrubbed, gate-checked portal chunks emitted by
build_portal.py (the same foundation parse, already pattern-scrubbed). Deriving
from public/ means the portal and the suite can never disagree about a route,
and this tool never reads the foundation.

Output (agent-suite/data/):
  catalog.jsonl  one full record per endpoint (5,219), one per line
  index.json     the light fields of every row (search runs over this in RAM),
                 byte offsets for on-demand get_route reads, op-name → id,
                 group list, meta

Serialized with spaced separators: the scrub gate's `csrf[^ ]*=` pattern is
line-based; compact JSON lets the word `csrf` in one value run into an `=` in
another across syntax with no space between, and the gate rightly fires. A space
at every boundary keeps the pattern honest for what it exists to catch: a real
csrf token's value.

Re-scrubbed by pattern and re-run through the scrub gate (imported from
build_portal) before the output is trusted.

Run:  python3 -I tools/build_agent_suite.py     (after tools/build_portal.py)
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_portal as bp  # scrub + gate, shared with the portal build


def atomic_write(path: Path, data: bytes) -> None:
    """Temp file in the same directory, fsync, rename: a reader sees the old
    file or the new one, never a half-written one."""
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with open(tmp, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise

ROOT = Path(__file__).resolve().parent.parent
SRC_DATA = ROOT / "public" / "data"
OUT_DIR = ROOT / "agent-suite" / "data"
OUT_LINES = OUT_DIR / "catalog.jsonl"
OUT_INDEX = OUT_DIR / "index.json"
# The engine's own code ships in the plugin, so it is swept by the gate too.
ENGINE_DIR = ROOT / "agent-suite" / "strike"


def gate_sources(root: Path) -> list[str]:
    """The gate over shipped source: every .py under root. Interpreter caches
    are skipped — a .pyc embeds the absolute path it was compiled from, and it
    is gitignored, never shipped. (bp.gate once walked only directories; handed
    a single file, os.walk yielded nothing and the file passed unswept — the
    old fetcher twin was never actually gated.)"""
    hits = []
    for path in sorted(root.rglob("*.py")):
        if "__pycache__" in path.parts or path.is_symlink():
            continue
        hits += bp.gate_text(path.read_text(encoding="utf-8", errors="replace"), str(path),
                             require_terms=False)
    return hits


def gate_sources_selftest() -> None:
    """A planted value must be found, or the sweep proves nothing."""
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "planted.py").write_text(
            'x = "' + "acct_" + "PLANTED0000" + '"\n', encoding="utf-8")
        cache = Path(d) / "__pycache__"
        cache.mkdir()
        (cache / "planted.pyc").write_text("/Users/" + "someone/x\n", encoding="utf-8")
        hits = gate_sources(Path(d))
    if len(hits) != 1 or "planted.py:" not in hits[0]:
        raise SystemExit(f"source gate self-test failed: {hits}")

NAME_RE = re.compile(r"[?]name=([A-Za-z0-9_]+)")
HOST_RE = re.compile(r"^([a-z0-9.-]+\.[a-z]{2,}):")
WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
WRITE_KINDS = ("Write", "Delete")
WRITE_KIND_PREFIXES = ("GraphQL mutation", "GraphQL subscription")
# Session-surface routes (the rule and its history live in build_portal):
# callable, skipped by scans, warned about by the portal.
SESS_RE = bp.SESS_RE


def load_chunk(path: Path):
    """public/data chunks are `window.PD["slug"]=<json>;` — recover the JSON."""
    text = path.read_text(encoding="utf-8")
    i = text.index("=")
    return json.loads(text[i + 1:].rstrip().rstrip(";"))


def gateway_op_of(path: str) -> str:
    m = NAME_RE.search(path)
    return m.group(1) if m else ""


def is_write(rec: dict) -> bool:
    """The per-call gate: anything that can mutate. Gateway queries are POSTs
    but cannot write; the kind decides there. Captured examples of mutations
    are never auto-replayed by the server (2026-12-12 incident: eleven
    all-optional-argument mutations EXECUTED on replay)."""
    k = rec["k"]
    if k.startswith(WRITE_KIND_PREFIXES) or k in WRITE_KINDS:
        return True
    if rec["t"] == "gateway":
        return False  # a gateway POST that isn't a mutation is a query
    return rec["m"] in WRITE_METHODS


def transform(rec: dict) -> dict:
    """A public record → a catalog record with explicit names and the pieces the
    MCP server needs to build a call without any further lookup."""
    out = {
        "id": rec["m"] + " " + rec["p"],
        "m": rec["m"],
        "p": rec["p"],
        "t": rec["t"],              # v1 | ajax | appm | gateway | other
        "group": rec["g"],
        "kind": rec["k"],
        "capture": rec["cap"],
        "captureN": rec["capN"],
        "schemaOnly": rec["so"],
        "routeAssumed": rec["ra"],
        "auth": rec["a"],
        "dashop": rec["op"],        # the Dashboard operation (REST side; may be "X (+2)")
        "gwop": gateway_op_of(rec["p"]) if rec["t"] == "gateway" else "",
        "gwid": rec["gw"],          # gateway root field
        "w": is_write(rec),
    }
    host = HOST_RE.match(rec["k"])
    out["host"] = host.group(1) if host else ""
    # third-party endpoint: catalogued, not callable — unless Stripe's
    # published spec serves this very operation from that host (files.stripe.com
    # for uploads): then it is Stripe's API, called with the /v1 auth recipe
    out["tp"] = bool(out["host"]) and rec.get("srv") != out["host"]
    if rec.get("enc"):
        out["enc"] = rec["enc"]     # "multipart": fields and file parts, not a form
    out["sess"] = bool(SESS_RE.search(rec["p"]))
    # the portal's product-area taxonomy and provenance letter ride along, so
    # every consumer (the panel's account tree) organises routes the same way
    out["ar"] = rec.get("ar", "")
    out["rs"] = rec.get("rs", "")
    out["prov"] = bp.prov_code(rec)
    for src, dst in (("df", "manageField"), ("perm", "perms"), ("sig1", "sig1"),
                     ("sig2", "sig2"), ("req", "params"), ("opt", "optional"),
                     ("ret", "returns"), ("err", "errors"), ("ex", "example"),
                     ("probe", "probe"), ("obs", "observed"), ("pub", "published"),
                     ("route", "gatewayRoute"), ("usedBy", "usedBy")):
        if src in rec:
            out[dst] = rec[src]
    return out


def light_row(rec: dict) -> dict:
    """The fields search and listing need — everything heavy stays on disk."""
    row = {
        "id": rec["id"], "m": rec["m"], "p": rec["p"], "t": rec["t"],
        "group": rec["group"], "kind": rec["kind"], "capture": rec["capture"],
        "capN": rec["captureN"], "auth": rec["auth"], "gwop": rec["gwop"],
        "gwid": rec["gwid"], "dashop": rec["dashop"],
        "manageField": rec.get("manageField", ""),
        "w": rec["w"], "tp": rec["tp"], "sess": rec["sess"],
        "host": rec.get("host", ""),
        "ar": rec["ar"], "rs": rec["rs"], "prov": rec["prov"],
    }
    if rec.get("enc"):              # rare: only the rows that need it carry it
        row["enc"] = rec["enc"]
    return row


def main() -> int:
    if not SRC_DATA.exists():
        print("no public/data: run tools/build_portal.py first", file=sys.stderr)
        return 1

    manifest = load_chunk(SRC_DATA / "manifest.js")

    records = []
    for fn in sorted(os.listdir(SRC_DATA)):
        if not (fn.startswith("g-") and fn.endswith(".js")):
            continue
        for pub in load_chunk(SRC_DATA / fn):
            records.append(transform(pub))
    ids = {r["id"] for r in records}
    assert len(ids) == len(records), "duplicate (method, path) ids in catalog"

    gw_named = [r for r in records if r["gwop"]]
    op_to_ids: dict[str, list[str]] = {}
    for r in gw_named:
        op_to_ids.setdefault(r["gwop"], []).append(r["id"])
    dupes = {op: ids_ for op, ids_ in op_to_ids.items() if len(ids_) > 1}
    if dupes:
        print(f"note: {len(dupes)} gateway op names resolve to >1 route "
              f"(server picks the live-proven one): {sorted(dupes)[:4]}")

    # op index picks the non-route-assumed row first (the live-proven route)
    op_index: dict[str, str] = {}
    for op, ids_ in op_to_ids.items():
        by_id = {r["id"]: r for r in records if r["id"] in set(ids_)}
        best = sorted(ids_, key=lambda i: (by_id[i]["routeAssumed"], by_id[i]["id"]))[0]
        op_index[op] = best

    groups: dict[str, dict] = {}
    for r in records:
        g = groups.setdefault(r["group"], {"name": r["group"], "count": 0, "t": {}})
        g["count"] += 1
        g["t"][r["t"]] = g["t"].get(r["t"], 0) + 1

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    offsets: dict[str, list[int]] = {}
    chunks: list[bytes] = []
    pos = 0
    for r in records:
        line = (json.dumps(r, ensure_ascii=True, separators=(", ", ": ")) + "\n").encode("utf-8")
        offsets[r["id"]] = [pos, len(line)]
        chunks.append(line)
        pos += len(line)
    lines = b"".join(chunks)

    meta = {
        "endpoints": len(records),
        "groups": len(groups),
        "byTransport": manifest["coverage"]["byTransport"],
        "snapshots": manifest["coverage"]["snapshots"],
        "gatewayOps": manifest["coverage"]["gatewayOps"],
        "restWrappers": manifest["coverage"]["restWrappers"],
        "writes": sum(1 for r in records if r["w"]),
        "areas": manifest["areas"],
        "dupGatewayOps": sorted(dupes),
        "buildUtc": "2026-12-12",
        "source": "public/data (portal build, scrubbed)",
        # the records file this index points into; a reader checks the size
        "linesBytes": len(lines),
        "linesSha256": hashlib.sha256(lines).hexdigest(),
    }
    index = bp.scrub_obj({
        "meta": meta,
        "rows": [light_row(r) for r in records],
        "offsets": offsets,
        "opIndex": op_index,
        "groups": sorted(groups.values(), key=lambda g: -g["count"]),
    })
    index_text = json.dumps(index, ensure_ascii=True, separators=(", ", ": "))

    # The gate, before anything is written: a leak fails the build with the
    # old files in place. The engine is shipped code, so it is swept too; the
    # later stages gate what they write, and test_build sweeps the whole dir.
    gate_sources_selftest()
    hits = (gate_sources(ENGINE_DIR) + bp.gate_text(lines.decode("utf-8"), str(OUT_LINES))
            + bp.gate_text(index_text, str(OUT_INDEX)))
    if hits:
        for h in hits[:20]:
            print("LEAK:", h)
        raise SystemExit(f"SCRUB GATE FAILED: {len(hits)} leaks in {OUT_DIR} or {ENGINE_DIR}; "
                         "nothing written")
    # Running MCP servers read the records by offset: the file is replaced,
    # never rewritten in place, and replaced before the index that points
    # into it.
    atomic_write(OUT_LINES, lines)
    atomic_write(OUT_INDEX, index_text.encode("utf-8"))
    print(f"catalog: {len(records)} endpoints, {meta['groups']} groups, "
          f"{len(op_index)} named gateway ops, {meta['writes']} write-flagged "
          f"-> {OUT_DIR}/ ({OUT_LINES.stat().st_size/1e6:.1f} MB records + "
          f"{OUT_INDEX.stat().st_size/1e6:.1f} MB index)")
    print(f"scrub gate: clean over {OUT_LINES.name}, {OUT_INDEX.name} and the engine source")
    return 0


if __name__ == "__main__":
    sys.exit(main())
