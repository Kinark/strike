#!/usr/bin/env python3
"""Learn-and-refire pass over the probe log.

The server's 4xx bodies teach the rules the schema doesn't carry:
  "Missing required param: time_period"
  "CurrentMerchantRadarSettingsAtTime requires one of either time, charge, or payment_intent"
This pass parses those messages, fills the named params with values already at
hand (ids mined from our OWN 200 captures; gentle scalars otherwise — Igor:
"use the same values already there"), and refires once. GETs refire on the
query string; POST/PUT refire form-encoded (Igor's order of 2026-12-12) — the
2xx answers are audited for executed writes before merge. DELETE is NEVER
refired: a delete with a valid id destroys the object it names. Gateway
mutations are never replayed (see probe_routes.py — the 2026-12-12 incident).
Every refire is logged with what was learned.

Run after (or beside) the sweep: python3 -I tools/probe_learn.py [--dry]
"""
from __future__ import annotations

import collections
import glob
import json
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import probe_routes as pr
import build_portal as bp

PROBE = Path("/tmp/stx/probe")
LOG = PROBE / "probe_log.jsonl"
BODIES = PROBE / "bodies"

# ---- error-message grammar -------------------------------------------------

PATTERNS = [
    # "Missing required param: X" / "Missing required parameter: X"
    re.compile(r"[Mm]issing required param(?:eter)?:\s*([A-Za-z0-9_.\[\]-]+)"),
    # "X is required" / "X is required."
    re.compile(r"(?:^|[ \"])([a-z][a-z0-9_]{2,40}) is required", re.I),
    # "requires one of either A, B, or C" (also "one of A, B, or C")
    re.compile(r"requires one of either ([A-Za-z0-9_, ]+?)(?:[.\"]|$)"),
    re.compile(r"requires one of ([A-Za-z0-9_, ]+?)(?:[.\"]|$)"),
]

# Stripe object-id smells: param name fragment -> id prefix
ID_HINTS = {
    "charge": "ch_", "payment_intent": "pi_", "customer": "cus_",
    "invoice": "in_", "subscription": "sub_", "refund": "re_",
    "payout": "po_", "transfer": "tr_", "dispute": "dp_",
    "payment_method": "pm_", "card": "card_", "bank": "ba_",
    "price": "price_", "product": "prod_", "coupon": "coupon_",
    "file": "file_", "event": "evt_", "session": "cs_",
    "account": "acct_", "person": "person_", "terminal": "tm_",
    "radar": "rdr_", "webhook": "we_", "user": "usr_",
}

GENTLE = {
    "limit": "1", "time": str(int(time.time()) - 86400),
    "starting_after": "", "ending_before": "", "page": "1",
    "page_number": "1", "offset": "0", "period": "day",
    "time_period": "day", "interval": "day", "currency": "usd",
    "country": "US", "count": "1", "size": "1",
}


def mine_ids() -> dict[str, str]:
    """One real id per prefix, mined from the 200 bodies we captured."""
    found: dict[str, str] = {}
    pat = re.compile(r"\b([a-z]{2,10})_([A-Za-z0-9]{10,})\b")
    for f in glob.glob(str(BODIES / "*.json")):
        try:
            txt = open(f, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        for m in pat.finditer(txt):
            found.setdefault(m.group(1), m.group(0))  # 10+ body chars: no word fragments
        if len(found) > 400:
            break
    return found


def learn_from_error(body: dict) -> dict:
    """Extract the required-params rule an error body teaches.

    Returns {"oneOf": [...]} or {"required": [name, ...]} or {}.
    """
    err = body.get("error") or {}
    msg = err.get("message") or ""
    if not msg:
        return {}
    for p in PATTERNS[3:]:  # one-of forms first: they carry the richer rule
        m = p.search(msg)
        if m:
            alts = [re.sub(r"^(?:either\s+|or\s+)", "", a.strip().strip("`\"'"))
                    for a in re.split(r",\s*|\s+or\s+", m.group(1))]
            alts = [a.rstrip(".") for a in alts if re.fullmatch(r"[A-Za-z0-9_.-]+", a)]
            if len(alts) == 1:
                # "one of either X" split badly: re-split the raw capture on commas + ' or '
                alts = [re.sub(r"^(?:either\s+|or\s+)", "", a.strip())
                        for a in re.split(r",\s*|\s*,?\s*or\s+", m.group(1).strip("`\"'"))]
                alts = [a.rstrip(".") for a in alts if re.fullmatch(r"[A-Za-z0-9_.-]+", a)]
            if alts:
                return {"oneOf": alts}
    for p in PATTERNS[:2]:
        m = p.search(msg)
        if m:
            return {"required": [m.group(1).rstrip(".")] }
    return {}


def value_for(name: str, ids: dict[str, str]) -> str | None:
    """Pick a value for a learned param: real id if we have one, gentle default
    otherwise. None when we genuinely have nothing plausible."""
    n = name.lower().rstrip("_id").rstrip("s")
    for frag, pref in ID_HINTS.items():
        if frag in n and pref[:-1] in ids:
            return ids[pref[:-1]]
    for k, v in GENTLE.items():
        if n == k or n.endswith("_" + k) or ("_" + k + "_") in ("_" + n + "_"):
            return v
    if n.endswith("_id") or n.endswith("id"):
        # generic id: any mined id of a matching-ish smell beats nothing
        return ids.get("ch") or ids.get("pi") or None
    return "1"  # scalar-shaped names: the gentlest value; the error refines it


def main() -> int:
    dry = "--dry" in sys.argv
    ids = mine_ids()
    print(f"mined {len(ids)} id kinds from captures (e.g. "
          f"{ {k: ids[k] for k in list(ids)[:4]} })")

    # collect refire targets: latest record per (m, p) that taught something
    latest: dict[tuple[str, str], dict] = {}
    for line in open(LOG, encoding="utf-8"):
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        latest[(r["m"], r["p"])] = r
    # gateway refires need the operation's own document: index the lap's examples.
    # NEVER a mutation — replaying a mutation example is the 2026-12-12 incident;
    # mutations answer the defused/empty doc in the main sweep and are skipped here.
    gw_example: dict[str, dict] = {}  # "POST /graphql?name=Op" -> parsed example body
    eps, _ = bp.parse_lap(os.path.join(bp.FOUNDATION, "api-spec.lap"))
    for e in eps:
        if e["method"] == "POST" and "/graphql" in e["path"] and e.get("example"):
            opname = e["path"].split("name=")[-1] if "name=" in e["path"] else e.get("operation", "")
            if "Mutation" in opname or "mutation" in (e.get("kind") or "").lower():
                continue
            try:
                ex = json.loads(e["example"]) if isinstance(e["example"], str) else e["example"]
                if isinstance(ex, dict):
                    gw_example[e["path"]] = ex
            except json.JSONDecodeError:
                pass
    refire = []
    skipped_delete = 0
    for (m, p), r in latest.items():
        if r["st"] not in (400, 404) or "bh" not in r:
            continue
        if m == "DELETE":
            # DELETE stays skipped (Igor, 2026-12-12): a delete refire with a
            # valid id would destroy the object it names — never, ever.
            skipped_delete += 1
            continue
        try:
            body = json.load(open(BODIES / (r["bh"] + ".json")))
        except Exception:
            continue
        rule = learn_from_error(body)
        if rule:
            refire.append((m, p, rule))
    print(f"learned rules for {len(refire)} routes "
          f"({sum(1 for *_, r in refire if 'oneOf' in r)} one-of, "
          f"{sum(1 for *_, r in refire if 'required' in r)} missing-param); "
          f"skipped {skipped_delete} DELETE routes (a delete refire would delete)")

    if dry:
        for m, p, rule in refire[:20]:
            print(" would refire:", m, p, "->", rule)
        return 0

    p_ = pr.Probe()
    for k, (m, path, rule) in enumerate(refire):
        names = rule.get("oneOf") or rule.get("required") or []
        if pr.classify(path) == "gateway":
            # replay the operation's own document with the learned variables
            ex = gw_example.get(path) or {}
            opname = ex.get("operationName") or ""
            variables = dict(ex.get("variables") or {})
            for n in names:
                v = value_for(n, ids)
                if v is not None:
                    variables[n] = v
            if not variables:
                continue
            rec = p_.call("POST", path, "gateway", opname=opname,
                         body={"operationName": opname,
                               "query": ex.get("query", ""),
                               "variables": variables})
        elif m in ("POST", "PUT"):
            # Igor, 2026-12-12: same mined/gentle values, now as a form body —
            # "the values are already there". Only the server-NAMED required
            # params are sent, nothing else; a write that still refuses (404
            # no-such-object, 403, invalid value) is the capture.
            form = {}
            for n in names:
                v = value_for(n, ids)
                if v is not None:
                    form[n] = v
            if not form:
                continue
            rec = p_.call(m, path, pr.classify(path), body=form, form=True)
        else:  # GET: learned params go on the query string
            qs = []
            for n in names:
                v = value_for(n, ids)
                if v is not None:
                    qs.append(f"{n}={v}")
            if not qs:
                continue
            url = path + ("&" if "?" in path else "?") + "&".join(qs)
            rec = p_.call(m, url, pr.classify(path))
        p_.logrec(rec, {"tier": 2, "learned": rule, "triedParams": dict(
            (n, value_for(n, ids)) for n in names)})
        if (k + 1) % 25 == 0:
            print(f"  learn-refire {k+1}/{len(refire)}", flush=True)
        time.sleep(pr.RATE_SEC)
    print(f"learn pass done: {len(refire)} routes refired with learned params")
    return 0


if __name__ == "__main__":
    sys.exit(main())
