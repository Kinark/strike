"""What needs attention on the account, and what Stripe still asks of it.

Both views are computed from the answers already in the response store, the
one place bodies live: a single call, a paged list, a fan-out and a batch all
count, newest answer per (route, arguments) wins. Nothing here calls the
wire; the verbs decide when a fresh read is worth it.

The rules themselves are the panel's (signals.py for findings,
requirements.py for the requirement list), so an agent and the panel read
the same account the same way.
"""
from __future__ import annotations

import calendar
import json
import re
import time

from . import requirements as req_mod
from . import signals
from . import tree as tree_mod

AUTO = ("account", "account_id")
REQUIREMENT_READS = ("GET /v1/account", "GET /v1/accounts/{account}/capabilities",
                     "GET /v1/accounts/{account}/persons")
SUPPORT_CASE_ROUTE = "POST /ajax/support/create_case"
SEV_ORDER = (signals.CRITICAL, signals.HIGH, signals.MEDIUM, signals.INFO)



def _due(val, now: float | None = None) -> str:
    """A deadline as its UTC day, and how far it is from now: an agent reading
    "by 2026-12-11" on the 15th should not have to do the date math."""
    day = signals._day(val)
    if not (isinstance(val, (int, float)) and not isinstance(val, bool) and day != str(val)):
        return day
    days = int(val // 86400 - (time.time() if now is None else now) // 86400)  # UTC days
    when = ("today" if days == 0 else f"in {days} day{'s' * (days != 1)}" if days > 0
            else f"{-days} day{'s' * (days != -1)} ago")
    return f"{day[:-1]}, {when})"


_BY_DAY = re.compile(r"\bby (\d{4})-(\d{2})-(\d{2}) \(UTC\)")


def dated(text: str, now: float | None = None) -> str:
    """Every "by <day> (UTC)" a finding carries, with how far that day is.
    Findings keep the bare day (they group and diff on it); views add the
    distance when they render, so it is never stale. A day that is not a
    date (response text can say anything) is left as it was."""
    def one(m: re.Match) -> str:
        try:
            return _due(calendar.timegm((int(m[1]), int(m[2]), int(m[3]), 0, 0, 0)), now)
        except ValueError:
            return m[0]
    return _BY_DAY.sub(one, text)


def cut(text: str, n: int) -> str:
    """At most n characters, and a cut that says it is one."""
    if len(text) <= n:
        return text
    return text[:n] + f"… (+{len(text) - n} chars not shown)"

def node_args(args: dict | None, account_id: str) -> dict:
    """Arguments as a node is named by: the account's own id and the call
    markers ("(pages)") are not part of what was read."""
    return {k: v for k, v in (args or {}).items()
            if not k.startswith("(") and not (k in AUTO and v == account_id)}


def node_key(route: str, args: dict) -> str:
    return route + (" " + json.dumps(args, sort_keys=True, separators=(",", ":"))
                    if args else "")


def quote(at: str) -> str:
    """An address as a reader passes it on: r1["GET /v1/x"].a stays readable
    in single quotes; anything else is a JSON string."""
    if '"' in at and "'" not in at:
        return f"'{at}'"
    return json.dumps(at)


def drill(at: str, path: str) -> str:
    if not path:
        return at
    return at + (path if path.startswith("[") else "." + path)


def answers(store, cat, account_id: str) -> list[dict]:
    """Newest stored answer per (route, arguments), reads only:
    {route, args, status, live, body, ts, at} where `at` is the address that
    opens it (r12, or r21["GET /v1/balance"] inside a batch)."""
    out: list[dict] = []
    seen: set[str] = set()

    def take(route, args, status, live, body, ts, at):
        row = cat.by_id.get(route)
        if row is None or not tree_mod.is_read(row):
            return
        a = node_args(args, account_id)
        key = node_key(route, a)
        if key in seen:
            return
        seen.add(key)
        out.append({"route": route, "args": a, "status": status or 0, "live": live or "",
                    "body": body, "ts": ts or 0, "at": at})

    for e in store.newest():
        parts = e.get("parts")
        if isinstance(parts, dict) and isinstance(e.get("body"), dict):
            for k, meta in parts.items():
                if isinstance(meta, dict) and meta.get("route"):
                    take(meta["route"], meta.get("args"), meta.get("status"),
                         meta.get("live"), e["body"].get(k), e.get("ts"),
                         f'{e["h"]}["{k}"]')
            continue
        take(e.get("route"), e.get("args"), e.get("status"), e.get("live"),
             e.get("body"), e.get("ts"), e.get("h"))
    return out


def ago(ts: float, now: float | None = None) -> str:
    s = max(0, int((now or time.time()) - ts))
    if s < 90:
        return f"{s}s ago"
    if s < 5400:
        return f"{s // 60} min ago"
    if s < 172800:
        return f"{s // 3600} h ago"
    return f"{s // 86400} days ago"


# -- attention -------------------------------------------------------------------

def findings(ans: list[dict]) -> list[dict]:
    rows = []
    for a in ans:
        for s in signals.scan(a["route"], a["status"], a["live"], a["body"]):
            rows.append(dict(s, route=a["route"], args=a["args"], ts=a["ts"],
                             at=drill(a["at"], s.get("path") or "")))
    rows.sort(key=lambda r: (signals.ORDER[r["sev"]], -r["ts"]))
    return rows


def folded(rows: list[dict], addr=None) -> tuple[list[dict], int]:
    """(rows, how many folded): a finding already reported (same rule, label
    and detail) about the same objects is an echo from another answer: it
    becomes an `also` address on the one that names them. The answer naming the
    most objects leads, so ten failed payouts from a short list fold into the
    sixteen of a longer one, whatever order they were read in; the lead takes
    the place of the earliest row it absorbed (rows come newest first within a
    severity). `addr(row)` is what an `also` entry records (default: the
    agents' (route, look address) pair; the panel records [route id, args])."""
    def agents_addr(r: dict):
        return (r["route"], r["at"])
    if addr is None:
        addr = agents_addr
    def key(r: dict) -> tuple:
        return (r["sev"], r.get("rule"), r["label"].split(" · ")[0], r.get("detail") or "")

    groups: dict[tuple, list[int]] = {}
    for i, r in enumerate(rows):
        groups.setdefault(key(r), []).append(i)
    place: dict[int, int] = {}
    n = 0
    for members in groups.values():
        owners = {i: set(rows[i].get("owners") or []) for i in members}
        leads: list[int] = []
        covered: set = set()
        for i in sorted(members, key=lambda i: -len(owners[i])):       # stable
            o = owners[i]
            if leads and (o <= covered if o else not covered):
                lead = max(leads, key=lambda j: len(owners[j] & o))     # first on ties
                rows[lead].setdefault("also", []).append(addr(rows[i]))
                place[lead] = min(place[lead], i)
                n += 1
                continue
            leads.append(i)
            place[i] = i
            covered |= o
    return [rows[i] for i in sorted(place, key=lambda i: (place[i], i))], n


def attention_text(ans: list[dict], short, curated: list[tuple[str, dict]],
                   account_id: str, grep: str | None = None, limit: int = 40,
                   offset: int = 0) -> str:
    total_curated = len(curated)
    have = {node_key(a["route"], a["args"]) for a in ans}
    got = sum(1 for rid, args in curated if node_key(rid, node_args(args, account_id)) in have)
    if not ans:
        return (f'nothing read on this account yet — call "start" runs the {total_curated} '
                "curated reads (about 35 s) and this view lists what needs attention. "
                "Every read feeds it, single calls included.")
    rows = findings(ans)
    rx = None
    if grep:
        try:
            rx = re.compile(grep, re.I)
        except re.error as e:
            return f"grep {grep!r} is not a regex: {e}"
        rows = [r for r in rows if rx.search(" ".join(
            (r["sev"], r["label"], r["detail"] or "", r["route"])))]
    rows, echoes = folded(rows)
    newest = max(a["ts"] for a in ans)
    oldest = min(a["ts"] for a in ans)
    head = (f"attention — {len(rows)} finding{'s' if len(rows) != 1 else ''} "
            + (f"matching /{grep}/ " if grep else "")
            + f"in {len(ans)} stored answer{'s' if len(ans) != 1 else ''} "
            f"(newest {ago(newest)}, oldest {ago(oldest)})"
            + (f" · {echoes} repeat{'s' if echoes != 1 else ''} from other answers folded "
               "in as also:" if echoes else ""))
    lines = [head]
    if got < total_curated:
        lines.append(f'  curated reads stored: {got} of {total_curated} — call "start" reads '
                     "the rest (about 35 s); a finding is only as fresh as its answer")
    info = [r for r in rows if r["sev"] == signals.INFO]
    main = [r for r in rows if r["sev"] != signals.INFO] if not grep else rows
    offset = max(0, int(offset or 0))
    limit = max(1, int(limit or 40))
    page = main[offset:offset + limit]
    told: dict[tuple, str] = {}
    for sev in SEV_ORDER:
        group = [r for r in page if r["sev"] == sev]
        if not group:
            continue
        lines.append(f"{sev.upper()} ({sum(1 for r in main if r['sev'] == sev)})")
        for r in group:
            detail = f" — {r['detail']}" if r["detail"] else ""
            lines.append(cut(dated(f"  {r['label']}{detail}"), 260))
            lines.append(f"      {short(r['route'])} · look {quote(r['at'])} · {ago(r['ts'])}")
            also = r.get("also") or []
            if also:
                lines.append("      also: " + " · ".join(
                    f"look {quote(at)} ({short(rt)})" for rt, at in also[:3])
                    + (f" · +{len(also) - 3}" if len(also) > 3 else ""))
            lines += fix_lines(r, told)
    if offset + len(page) < len(main):
        lines.append(f"… {len(main) - offset - len(page)} more — offset={offset + len(page)}, "
                     "or narrow with grep=")
    if not grep and info:
        kinds: dict[str, int] = {}
        for r in info:
            kinds[r["label"].split(" · ")[0]] = kinds.get(r["label"].split(" · ")[0], 0) + 1
        lines.append(f"INFO ({len(info)}): " + " · ".join(
            f"{n} {k[0].lower() + k[1:]}" for k, n in sorted(kinds.items(), key=lambda x: -x[1])[:4])
            + ' — look "attention" grep="info" lists them')
    if not rows:
        lines.append("  nothing flagged" + (" (try a wider pattern)" if grep else ""))
    return "\n".join(lines)


def fix_lines(r: dict, told: dict) -> list[str]:
    """A finding's why and next steps — once per view: a finding whose advice
    was already given points back to the first one that got it."""
    fix = r.get("fix") or {}
    why, nxt = fix.get("why") or "", fix.get("next") or ""
    if not (why or nxt):
        return []
    key = (why, nxt)
    if key in told:
        return [f"      fix: as for {told[key]}"]
    name = r["label"].split(" · ")[0]
    if r.get("detail") and r.get("rule") in ("disabled_reason", "status", "flag"):
        name += " — " + r["detail"]
    told[key] = json.dumps(name[:70], ensure_ascii=False)
    out = [cut(f"      why: {why}", 300)] if why else []
    if nxt:
        out.append(cut(f"      next: {nxt}", 420))
    return out


# -- requirements ------------------------------------------------------------------

def _sources(nav, route: str, field: str | None, short) -> str:
    if not field:
        return ""
    found = []
    for src, _score, pairs in (getattr(nav, "values", {}) or {}).get(route) or []:
        for param, pick, _s in pairs:
            if param == field:
                found.append(f"{short(src)} → {pick}")
                break
        if len(found) == 2:
            break
    return " · value may be in " + " or ".join(found) if found else ""


def requirements_text(bodies: dict[str, dict | None], where: dict[str, str], nav, short,
                      form_fields) -> str:
    """bodies: the three reads' JSON (None when unread or not 200); where:
    route → how it was obtained ('r40, read just now'); form_fields(route) →
    the set of field names a write takes."""
    out = req_mod.collect(bodies.get(REQUIREMENT_READS[0]), bodies.get(REQUIREMENT_READS[1]),
                          bodies.get(REQUIREMENT_READS[2]))
    names = {REQUIREMENT_READS[0]: "account", REQUIREMENT_READS[1]: "capabilities",
             REQUIREMENT_READS[2]: "persons"}
    src = " · ".join(f"{names[r]} {where.get(r, 'not read')}" for r in REQUIREMENT_READS)
    rows = out["rows"]
    now_rows = [r for r in rows if not r["future"]]
    lines = [f"requirements — {len(now_rows)} open now, "
             f"{len(rows) - len(now_rows)} future · from {src}"]
    for h in out["headlines"]:
        who = h["source"]["kind"] + (f" {h['source']['id']}" if h["source"]["kind"] != "account"
                                     and h["source"].get("id") else "")
        value = _due(h["value"]) if h["kind"] == "deadline" else h["value"]
        lines.append(f"  {'future ' if h['future'] else ''}{h['kind']:<9} {value} ({who})")
    if not rows:
        lines.append("  Stripe asks nothing of this account right now"
                     + ("" if all(out["read"].values()) else
                        " (as far as the answers read show — some were not readable)"))
        return "\n".join(lines)
    fields_cache: dict[str, set] = {}

    def where_to(t: dict) -> str:
        if t.get("intervention"):
            return (f"      → a risk review, not a form field: its open task is in "
                    f"{short(t['route'])}; answer it there or through a support case "
                    f"({short(SUPPORT_CASE_ROUTE)})")
        route = t["route"]
        if route not in fields_cache:
            try:
                fields_cache[route] = form_fields(route)
            except Exception:  # noqa: BLE001 — a missing route just shows less
                fields_cache[route] = set()
        known = t["field"] in fields_cache[route]
        args = "" if not t.get("args") else " args=" + json.dumps(t["args"], separators=(",", ":"))
        return (f"      → {short(route)}{args} field {t['field']}"
                + ("" if known else " (not among the route's documented params)")
                + _sources(nav, route, t["field"], short))

    for future in (False, True):
        for urgency in req_mod.URGENCY:
            group = [r for r in rows if r["future"] == future and r["urgency"] == urgency]
            if not group:
                continue
            title = ("future " if future else "") + urgency.replace("_", " ")
            if urgency in ("eventually_due", "pending_verification") or future:
                keys = ", ".join(r["key"] for r in group[:20])
                more = f" +{len(group) - 20}" if len(group) > 20 else ""
                lines.append(f"{title.upper()} ({len(group)}): {keys}{more}")
                continue
            lines.append(f"{title.upper()} ({len(group)})")
            for r in group:
                srcs = ", ".join(s["kind"] + (f" {s['id']}" if s["kind"] != "account" else "")
                                 for s in r["sources"][:3])
                extra = f" · deadline {_due(r['deadline'])}" if r["deadline"] else ""
                lines.append(f"  {r['key']} ({srcs}){extra}"[:240])
                for err in r["errors"][:2]:
                    lines.append(f"      error {err['code']}: {err['reason']}"[:240])
                lines.append(where_to(r["target"])[:320])
    if any(not r["future"] and r["target"].get("field") for r in rows):
        lines.append('call "prepare" fills what the reads above already hold and previews '
                     "the writes (nothing is sent); what it cannot fill, it says why")
    lines.append("a write here is sent when called (dry_run=true only shows it); read "
                 "the value source before passing it")
    return "\n".join(lines)
