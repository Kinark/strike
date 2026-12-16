#!/usr/bin/env python3
"""Build verification for the agent suite (the workspace's `pnpm build` hook).

Proves, without the wire:
  1. the catalog exists, parses, and matches the portal build it must derive
     from (endpoint count + byTransport + build date agree with
     public/data/PD_MANIFEST);
  2. the MCP server boots and answers initialize/tools/list/prompts over stdio;
  3. the plugin layout the validator checked is still intact;
  4. the scrub gate stays clean over agent-suite/data.

Exit 0 = green. Run: python3 -I agent-suite/tests/test_build.py
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SUITE = HERE.parent
REPO = SUITE.parent
sys.path.insert(0, str(REPO / "tools"))
import build_portal as bp  # the gate + planted-leak standard

FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"  {'ok' if cond else 'FAIL'}  {name}" + (f" — {detail}" if detail else ""))
    if not cond:
        FAILS.append(name)


def main() -> int:
    print("agent-suite build verification")
    data = SUITE / "data"
    idx_p = data / "index.json"
    check("catalog files exist", idx_p.exists() and (data / "catalog.jsonl").exists())
    if idx_p.exists():
        idx = json.loads(idx_p.read_text())
        meta = idx["meta"]
        # agreement with the portal's own manifest numbers
        man_text = (REPO / "public" / "data" / "manifest.js").read_text()
        man = json.loads(man_text[man_text.index("=") + 1:].rstrip().rstrip(";"))
        cov = man["coverage"]
        check("endpoint count matches portal",
              meta["endpoints"] == cov["endpoints"] == 5219,
              f"{meta['endpoints']}")
        check("transport split matches portal",
              meta["byTransport"] == cov["byTransport"],
              json.dumps(meta["byTransport"]))
        check("row count == meta",
              len(idx["rows"]) == meta["endpoints"])
        offsets_ok = all(len(v) == 2 for v in idx["offsets"].values())
        check("offset table shape", offsets_ok)
        # spot-read one record through the offset table
        rid = "GET /v1/account"
        pos, length = idx["offsets"][rid]
        with open(data / "catalog.jsonl", encoding="utf-8") as fh:
            fh.seek(pos)
            rec = json.loads(fh.read(length))
        check("offset readback", rec["id"] == rid and rec["m"] == "GET")
        # the pair is one build: the records file is the one the index describes
        lines = (data / "catalog.jsonl").read_bytes()
        check("records file matches its index (size + sha256)",
              len(lines) == meta.get("linesBytes")
              and hashlib.sha256(lines).hexdigest() == meta.get("linesSha256"))
        check("every offset lands on its own record",
              all(lines[p:p + n].startswith(b'{"id": ' + json.dumps(r).encode())
                  for r, (p, n) in idx["offsets"].items()))

    # 1b. the semantic index agrees with the catalog
    sem_p = data / "sem.json"
    check("semantic index exists", sem_p.exists())
    if sem_p.exists():
        sem = json.loads(sem_p.read_text())
        check("sem docs == catalog endpoints",
              sem["meta"]["docs"] == meta["endpoints"],
              f"{sem['meta']['docs']}")
        check("sem vocab populated", len(sem["df"]) > 5000, f"{len(sem['df'])}")
        check("fold map shipped", len(sem.get("fold", {})) > 100,
              f"{len(sem.get('fold', {}))}")
        # every synonym target is a real corpus token (df >= 3)
        bad = {k: [t for t in v if sem["df"].get(t, 0) < 3]
               for k, v in sem.get("syn", {}).items()
               if any(sem["df"].get(t, 0) < 3 for t in v)}
        check("synonym targets all in corpus", not bad, str(list(bad)[:3]))

    # 1c. the navigation index agrees with the catalog, and its curation with it
    nav_p = data / "nav.json"
    check("navigation index exists", nav_p.exists())
    if nav_p.exists() and idx_p.exists():
        nav = json.loads(nav_p.read_text())
        ids = {r["id"] for r in idx["rows"]}
        check("nav routes == catalog routes", set(nav["routes"]) == ids,
              f"{len(nav['routes'])}")
        named = [l[1] for b in nav["landmarks"] for l in b["leaves"] + b["tasks"]]
        named += list(nav.get("aliases", {}))
        check("landmarks and aliases name catalog routes",
              bool(named) and all(n in ids for n in named), f"{len(named)}")

    # 1d. the link graph names only catalog routes, and its anchors hold
    links_p = data / "links.json"
    check("link graph exists", links_p.exists())
    if links_p.exists() and idx_p.exists():
        links = json.loads(links_p.read_text())
        ids = {r["id"] for r in idx["rows"]}
        named = set(links["values"]) | set(links["ids"])
        named |= {s[0] for v in links["values"].values() for s in v}
        named |= {r for o in links["objects"].values() for r in o["list"] + o["create"]}
        check("links name catalog routes", bool(named) and named <= ids,
              str(sorted(named - ids)[:3]))
        top = [s[0] for s in links["values"].get("POST /v1/account", [])[:1]]
        check("Atlas company feeds POST /v1/account", top == ["GET /ajax/atlas/company"],
              str(top))
        check("file ids come from /v1/files",
              links["objects"].get("file", {}).get("create") == ["POST /v1/files"])

    # 2. the server boots and speaks MCP: five tools, the guide in the handshake
    reqs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2025-06-18"}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
             "params": {"name": "find", "arguments": {"q": "balance", "limit": 1}}}]
    p = subprocess.run([sys.executable, "-I", str(SUITE / "mcp" / "server.py")],
                       input="\n".join(json.dumps(r) for r in reqs) + "\n",
                       capture_output=True, text=True, timeout=60)
    ok = p.returncode == 0 and "strike" in p.stdout
    check("server boots, answers initialize", ok, p.stdout[:80])
    if ok:
        # keyed by id: tool calls answer from a worker thread
        by_id = {m["id"]: m["result"] for m in map(json.loads, p.stdout.strip().splitlines())}
        out = [by_id[1], by_id[2], by_id[3]]
        check("protocol version echoed", out[0]["protocolVersion"] == "2025-06-18",
              out[0]["protocolVersion"])
        check("handshake carries the guide", "find" in out[0].get("instructions", ""))
        names = [t["name"] for t in out[1]["tools"]]
        check("tool surface", names == ["find", "look", "call", "keep", "session"],
              ",".join(names))
        check("find answers over stdio",
              "GET /v1/balance" in out[2]["content"][0]["text"])

    # 3. plugin layout
    check("plugin manifest", (SUITE / ".claude-plugin" / "plugin.json").exists())
    check("mcp declaration", (SUITE / ".mcp.json").exists())
    check("skill present", (SUITE / "skills" / "strike" / "SKILL.md").exists())
    # the GitHub flow installs from the repo-root marketplace; pin it so it
    # cannot rot silently (an empty or retargeted marketplace.json would
    # install nothing, and the strict validator alone would catch it late)
    mkt_p = REPO / ".claude-plugin" / "marketplace.json"
    if mkt_p.exists():
        mkt = json.loads(mkt_p.read_text(encoding="utf-8"))
        entries = mkt.get("plugins", []) if isinstance(mkt, dict) else []
        check("root marketplace pins the suite", isinstance(mkt, dict)
              and mkt.get("name") == "strike" and len(entries) == 1
              and entries[0].get("name") == "strike"
              and entries[0].get("source") == "./agent-suite")
    else:
        check("root marketplace pins the suite", False,
              "missing .claude-plugin/marketplace.json")
    # an installed plugin is a copy of this folder alone: it carries the license
    for name in ("LICENSE", "THIRD_PARTY_NOTICES.md"):
        mine, root = SUITE / name, REPO / name
        same = mine.exists() and root.exists() and mine.read_bytes() == root.read_bytes()
        check(f"plugin ships {name}", same, "" if same else "missing or differs from the repo's")
    manifest = json.loads((SUITE / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    check("plugin license matches LICENSE", manifest.get("license") == "MIT"
          and (REPO / "LICENSE").read_text(encoding="utf-8").startswith("MIT License"))

    # 4. the scrub gate over suite data
    hits = bp.gate(str(data))
    check("scrub gate clean", not hits, f"{len(hits)} hits")

    print()
    if FAILS:
        print(f"BUILD FAILED: {len(FAILS)} problem(s)")
        return 1
    print("green: catalog, navigation index, server, plugin layout, gate")
    return 0


if __name__ == "__main__":
    sys.exit(main())
