#!/usr/bin/env python3
"""Build the agent-suite navigation index (agent-suite/data/nav.json).

The catalog says what every route IS; this index says how to get around:

  routes     {route id: [verb, family, needs, usedBy, probe statuses]}
             verb      list | get | read | create | update | delete | action |
                       write | query | mutation | page | external
             family    the collection a REST route belongs to (the path of its
                       list route), or the noun a gateway operation is about —
                       the CRUD neighbours of a route are its family
             needs     required inputs, transport headers removed: REST param
                       names, gateway `$variables` (v2Context is injected by
                       the suite and left out)
             usedBy    how many Dashboard operations use the route (centrality)
             probe     the HTTP statuses the 2026-12-12 probe census saw
  aliases    {route id: [other names people use for it]} — curated here
  landmarks  the curated, live-proven branches (agent-suite/strike/tree.py
             ESSENTIALS — the one canonical list; this is its derived copy,
             so navigation reads one prebuilt file). Every route id is
             checked against the catalog: a missing one fails the build.

Input: agent-suite/data/catalog.jsonl (already scrubbed and gated). Output is
re-scrubbed and re-gated. Deterministic: a rebuild is byte-identical.

Run:  python3 -I tools/build_nav.py     (after tools/build_agent_suite.py)
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_portal as bp  # scrub + gate, shared with the portal build

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "agent-suite" / "data"
SRC = DATA / "catalog.jsonl"
OUT = DATA / "nav.json"
TREE = ROOT / "agent-suite" / "strike" / "tree.py"

REST = ("v1", "ajax", "appm")
PLACEHOLDER_RE = re.compile(r"^\{[A-Za-z0-9_]+\}$")
VAR_RE = re.compile(r"\$([A-Za-z0-9_]+)\s*:\s*([^,$]+?)\s*(?:,|$)")
# gateway operation name → the noun it is about
GW_PREFIX_RE = re.compile(
    r"^(V2)?(List|Retrieve|Get|Fetch|Search|Create|Update|Delete|Archive|Unarchive|"
    r"Expire|Cancel|Remove|Add|Set|Upsert)(?=[A-Z])")
GW_SUFFIX_RE = re.compile(r"(Internal)?(Schema)?(Query|Mutation|Subscription)$")
# gateway param rows that describe the envelope, not an input
GW_ENVELOPE = {"operationName", "query", "variables"}
AUTO_VARS = {"v2Context"}


# Other names people use for a route, where no route vocabulary carries them
# ("who am i" shares no word with /ajax/current_user_retrieve). CURATED like the
# synonym map in build_semantic.py: short phrases, each a different name for
# the same thing; every route id is checked against the catalog. Matched as
# titles by nav.py, with the same weight as a landmark title.
ALIASES: dict[str, list[str]] = {
    "GET /ajax/current_user_retrieve": ["who am i", "current user", "logged in user"],
    "GET /v1/risk/account_status": ["account restricted", "account restrictions",
                                    "account status", "account under review"],
    "GET /ajax/two_factor_settings": ["two factor authentication", "mfa settings"],
    "POST /v1/account": ["statement descriptor", "business address", "business name",
                         "business profile", "support phone", "business website"],
    "GET /v1/account": ["account details", "account info", "charges enabled",
                        "payouts enabled"],
    "GET /ajax/verification_requirements": ["kyc", "verification requirements",
                                            "requirements due", "what stripe needs",
                                            "information needed", "missing information"],
    "GET /v1/accounts/{account}/persons": ["people on the account", "owners",
                                           "representatives", "directors"],
    "GET /v1/accounts/{account}/external_accounts": ["payout bank account",
                                                     "bank account for payouts"],
    "GET /v1/accounts/{account}/capabilities": ["account capabilities"],
    "GET /ajax/settings/payouts": ["payout schedule", "payout frequency"],
    "GET /v1/webhook_endpoints": ["webhooks"],
    # where things are recorded: an agent asked "what changed" and never found
    # these (2026-12-14) — the activity log lost to the IAM ActivityLog schemas
    "GET /v1/events": ["event log", "api events", "event history", "object history"],
    "GET /ajax/account/activities": ["account activity log", "activity log", "audit log",
                                     "account history", "change history",
                                     "who changed what"],
    "POST /graphql/multiregion?name=SearchSecurityEventsQuery": [
        "security history", "security events", "login history", "sign in history"],
    "GET /ajax/developers/apikeys": ["secret key", "publishable key", "restricted keys"],
    "GET /v1/charges": ["payments", "payment history"],
    "GET /v1/reserve/holds": ["reserves", "held funds"],
    "GET /ajax/saml/settings": ["sso", "saml"],
    # plain-words names an agent passes on from a user (2026-12-15): money on hand,
    # who is on the account, what Stripe is asking for
    "GET /v1/balance": ["how much money", "available balance", "money available",
                        "funds available"],
    "GET /ajax/users": ["who can log in", "who has access", "dashboard users",
                        "team access", "users"],
    # the one multipart route: every file_… id a form wants is made here
    "POST /v1/files": ["upload a file", "upload a document", "file upload",
                       "document upload"],
    "GET /v1/files": ["uploaded files", "my documents"],
    "GET /ajax/atlas/company": ["company details", "incorporation details",
                                "registered business address"],
}


def is_header(name: str) -> bool:
    """A param row that is a transport header (the suite sends those itself)."""
    return name[:1].isupper() or ("-" in name and "[" not in name)


def rest_shape(path: str) -> list[str]:
    return path.split("?")[0].strip("/").split("/")


def classify_rest(rec: dict, paths_get: set[str], paths_any: set[str]) -> tuple[str, str]:
    """(verb, family) for a REST route, from the shape of its path and the
    routes that exist beside it — never from a hand-written table."""
    path = rec["p"].split("?")[0].rstrip("/") or "/"
    segs = path.split("/")
    last = segs[-1]
    parent = "/".join(segs[:-1])
    m = rec["m"]
    if PLACEHOLDER_RE.match(last):                      # …/{id}
        verb = {"GET": "get", "DELETE": "delete"}.get(m, "update")
        return verb, parent
    has_items = any(p.startswith(path + "/{") for p in paths_any)
    on_item = len(segs) >= 2 and PLACEHOLDER_RE.match(segs[-2] or "")
    if m == "GET":
        return ("list" if has_items else "read"), (path if has_items or not on_item
                                                   else "/".join(segs[:-2]))
    if m == "DELETE":
        return "delete", (path if has_items or path in paths_get else "")
    if has_items:
        return "create", path
    if on_item:                                         # …/{id}/cancel
        return "action", "/".join(segs[:-2])
    # a write on a singleton: its family is its GET twin (settings objects);
    # sharing a parent namespace with other singletons is not kinship
    return "write", (path if path in paths_get else "")


def classify_gateway(rec: dict) -> tuple[str, str]:
    op = rec.get("gwop") or ""
    verb = "mutation" if rec.get("w") else "query"
    noun = GW_SUFFIX_RE.sub("", GW_PREFIX_RE.sub("", op))
    if noun.endswith("s") and not noun.endswith("ss"):
        noun = noun[:-1]
    return verb, ("gw:" + noun if noun else "")


def needs_of(rec: dict) -> list[str]:
    out: list[str] = []
    if rec["t"] == "gateway":
        # the call builder replays the captured variables as defaults, so a
        # required variable the capture already carries is not a need
        given = set(AUTO_VARS)
        try:
            ex = json.loads(rec["example"]) if isinstance(rec.get("example"), str) else None
        except json.JSONDecodeError:
            ex = None
        if isinstance(ex, dict) and isinstance(ex.get("variables"), dict):
            given |= set(ex["variables"])
        for row in rec.get("params") or []:
            if row and row[0] == "variables" and "GraphQL variables:" in (row[1] if len(row) > 1 else ""):
                decl = row[1].split("GraphQL variables:", 1)[1]
                for name, typ in VAR_RE.findall(decl):
                    if typ.strip().endswith("!") and name not in given:
                        out.append("$" + name)
        return out
    for row in rec.get("params") or []:
        if row and row[0] and not is_header(row[0]) and row[0] not in GW_ENVELOPE:
            out.append(row[0])
    return out


def load_landmarks(by_id: dict[str, dict]) -> list[dict]:
    """The engine's ESSENTIALS, validated: one canonical curation, two readers."""
    spec = importlib.util.spec_from_file_location("panel_tree_for_nav", TREE)
    if spec is None or spec.loader is None:
        raise SystemExit(f"cannot load {TREE}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    missing: list[str] = []
    out = []
    for b in mod.ESSENTIALS:
        leaves = []
        for title, rid, args in b["leaves"]:
            if rid not in by_id:
                missing.append(rid)
            leaves.append([title, rid, dict(args)])
        tasks = []
        for title, rid in b["tasks"]:
            if rid not in by_id:
                missing.append(rid)
            tasks.append([title, rid])
        out.append({"id": b["id"], "title": b["title"], "blurb": b["blurb"],
                    "leaves": leaves, "tasks": tasks})
    if missing:
        raise SystemExit(f"landmarks name routes that are not in the catalog: {missing}")
    return out


def main() -> int:
    recs = []
    with open(SRC, encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                recs.append(json.loads(line))
    by_id = {r["id"]: r for r in recs}
    rest = [r for r in recs if r["t"] in REST and not r.get("tp")]
    paths_any = {r["p"].split("?")[0].rstrip("/") or "/" for r in rest}
    paths_get = {r["p"].split("?")[0].rstrip("/") or "/" for r in rest if r["m"] == "GET"}

    routes: dict[str, list] = {}
    verbs: dict[str, int] = {}
    for r in recs:
        if r.get("tp"):
            verb, fam = "external", ""
        elif r["t"] in REST:
            verb, fam = classify_rest(r, paths_get, paths_any)
        elif r["t"] == "gateway":
            verb, fam = classify_gateway(r)
        else:
            verb, fam = "page", ""
        verbs[verb] = verbs.get(verb, 0) + 1
        sts = sorted((r.get("probe") or {}).get("sts") or [])
        routes[r["id"]] = [verb, fam, needs_of(r), len(r.get("usedBy") or []), sts]

    # a family of one is not a family
    fam_n: dict[str, int] = {}
    for row in routes.values():
        if row[1]:
            fam_n[row[1]] = fam_n.get(row[1], 0) + 1
    for row in routes.values():
        if row[1] and fam_n[row[1]] < 2:
            row[1] = ""

    landmarks = load_landmarks(by_id)
    off = [rid for rid in ALIASES if rid not in by_id]
    if off:
        raise SystemExit(f"aliases name routes that are not in the catalog: {off}")
    nav = bp.scrub_obj({
        "meta": {"routes": len(routes), "verbs": dict(sorted(verbs.items())),
                 "families": sum(1 for n in fam_n.values() if n >= 2),
                 "landmarks": sum(len(b["leaves"]) + len(b["tasks"]) for b in landmarks),
                 "buildUtc": "2026-12-12",
                 "source": "agent-suite/data/catalog.jsonl + agent-suite/strike/tree.py ESSENTIALS"},
        "routes": routes,
        "landmarks": landmarks,
        "aliases": ALIASES,
    })
    text = json.dumps(nav, ensure_ascii=True, separators=(", ", ": "))
    hits = bp.gate_text(text, str(OUT))  # before writing: a leak leaves the old file
    if hits:
        for h in hits[:20]:
            print("LEAK:", h)
        raise SystemExit(f"SCRUB GATE FAILED: {len(hits)} leaks in {OUT}; not written")
    tmp = OUT.with_suffix(".json.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, OUT)
    m = nav["meta"]
    print(f"nav.json: {m['routes']} routes, {m['families']} families, "
          f"{m['landmarks']} landmarks, verbs {m['verbs']}, "
          f"{OUT.stat().st_size / 1e6:.2f} MB — scrub gate clean")
    return 0


if __name__ == "__main__":
    sys.exit(main())
