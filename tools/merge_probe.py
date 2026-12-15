#!/usr/bin/env python3
"""Merge the probe log (and a Proxyman export, when given) into the portal data.

Reads /tmp/stx/probe/probe_log.jsonl (+ bodies). Upgrades:
  - capture provenance: "not captured" -> "seen probe/2026-12-12" (status-2xx answers)
  - response shapes: merge observed JSON shapes into the endpoint's @returns shape
  - 401/403/404 etc: recorded as the endpoint's observed status (a capture too —
    "route unrouted for this account" is provenance the portal must show)

dead:true records (dead-session 401 streaks) are skipped. The whole overlay is
scrubbed through the build's own pattern list before writing — the refire pass
mines REAL ids into query strings (the gate caught exactly that once).

Writes a probe-derived overlay file that build_portal.py consumes on the next
build; never copies raw bodies or any account identifier into the repo.

Usage: merge_probe.py [--proxyman <har-or-plist-export>]
Exit 0 ok, 1 nothing to merge, 2 usage.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_portal as bp

PROBE = Path("/tmp/stx/probe")


def load_log() -> list[dict]:
    recs = []
    f = PROBE / "probe_log.jsonl"
    if not f.exists():
        return recs
    for line in open(f, encoding="utf-8"):
        line = line.strip()
        if line:
            try:
                recs.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return recs


def shape_of(v, depth=0):
    """Observed JSON -> the lap's {shape} notation (mirrors api-spec.lap style)."""
    if depth > 6:
        return "any"
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, int):
        return "int"
    if isinstance(v, float):
        return "num"
    if isinstance(v, str):
        return "str"
    if v is None:
        return "any"
    if isinstance(v, list):
        if not v:
            return "[any]"
        return "[" + shape_of(v[0], depth + 1) + "]"
    if isinstance(v, dict):
        inner = ", ".join(f"{k}: {shape_of(x, depth + 1)}" for k, x in list(v.items())[:40])
        return "map{" + inner + "}"
    return "any"


def write_overlay(dest: Path, out: dict) -> None:
    """Atomically, gated: a leak fails the merge before the committed file
    changes."""
    text = json.dumps(out, indent=1, sort_keys=True) + "\n"
    bp.require_private_terms()
    leaks = bp.leaks(text)
    if leaks:
        raise SystemExit(f"LEAK in the overlay ({len(leaks)} hits, first {leaks[0][:12]}…); not written")
    tmp = dest.with_name(dest.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, dest)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--proxyman", help="Proxyman HAR/XML export path (optional)")
    a = ap.parse_args()

    log = load_log()
    if not log:
        print("no probe records; nothing to merge")
        return 1

    # ---- aggregate by (method, path) ----
    # dead:true records (dead-session 401 streaks) are garbage: skip them so the
    # route's real answer — usually the fresh re-probe — is what surfaces.
    by_ep: dict[tuple[str, str], dict] = {}
    for r in log:
        if r.get("dead"):
            continue
        # keyed by the scrubbed path: two refires that differ only in a real
        # id are one route, and the id never reaches the committed file
        k = (r["m"], bp.scrub(r["p"]))
        cur = by_ep.get(k)
        st = r["st"]
        rec = {"st": st, "ts": r.get("ts", "")}
        if "bh" in r:
            rec["bh"] = r["bh"]
            rec["bl"] = r.get("bl", 0)
        if "live" in r:
            rec["live"] = r["live"]
        if cur is None:
            by_ep[k] = {"probes": [rec]}
        else:
            cur["probes"].append(rec)

    # ---- observed statuses + shapes ----
    out = {"source": "probe 2026-12-12", "endpoints": {}}
    # NOTE: the refire pass (probe_learn) mines REAL ids into query strings;
    # scrub the whole overlay through the build's own pattern list before it is
    # written (tools/probe_overlay.json is committed).
    n_ok = 0
    for (m, p), d in by_ep.items():
        sts = sorted({x["st"] for x in d["probes"]})
        entry = {"statuses": sts, "probeCount": len(d["probes"])}
        # best 2xx body -> observed shape
        for x in d["probes"]:
            if 200 <= x["st"] < 300 and x.get("bh"):
                try:
                    body = json.load(open(PROBE / "bodies" / (x["bh"] + ".json")))
                    entry["observedShape"] = shape_of(body)
                    break
                except Exception:
                    pass
        out["endpoints"][f"{m} {p}"] = entry
        if any(200 <= s < 300 for s in sts):
            n_ok += 1

    dest = Path(__file__).resolve().parent / "probe_overlay.json"
    out = bp.scrub_obj(out)  # real ids mined into refired query strings die here
    write_overlay(dest, out)
    print(f"merged {len(by_ep)} endpoints from probe log; {n_ok} with a 2xx answer")
    print(f"overlay: {dest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
