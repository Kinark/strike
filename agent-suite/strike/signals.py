"""The attention scanner: every response the panel reads is walked for the
things an account holder must not miss — requirements due, disabled reasons,
restricted capabilities, paused payouts, open risk tasks, failed objects, a
sandbox answering where production was asked.

These are POINTERS, not a filter. The panel always shows the full response;
a signal only says "look here first" and carries the JSON path it came from.
Rules are keyed on field names and shapes measured live (2026-12-12), and are
deliberately generous: a false pointer costs a glance, a missed one costs an
account.

Each signal also carries `fix`: its usual cause and the next steps
(remedies.py), so the panel and an agent read the same advice.

Pure functions — unit-tested without a session.
"""
from __future__ import annotations

import re
import time

from . import remedies

# severity ladder, most urgent first
CRITICAL, HIGH, MEDIUM, INFO = "critical", "high", "medium", "info"
ORDER = {CRITICAL: 0, HIGH: 1, MEDIUM: 2, INFO: 3}

REQUIREMENT_LISTS = {
    "past_due": (CRITICAL, "Past due"),
    "currently_due": (HIGH, "Due now"),
    "eventually_due": (MEDIUM, "Due eventually"),
    "pending_verification": (INFO, "Pending verification"),
}

# booleans that mean trouble when FALSE
MUST_BE_TRUE = {
    "charges_enabled": (CRITICAL, "Charges are disabled"),
    "payouts_enabled": (CRITICAL, "Payouts are disabled"),
    "details_submitted": (HIGH, "Account details not submitted"),
}

# booleans that mean trouble when TRUE (matched as whole words in the key)
TROUBLE_WORD = re.compile(
    r"(?:^|_)(paused|blocked|restricted|suspended|rejected|sanctioned|"
    r"in_remediation|under_review|quarantined|delinquent|disabling_payments|"
    r"disabling_payouts|payouts_disabled|charges_disabled|is_disabled|"
    r"transition_out|email_bounced|negative_balance|disabled)(?:_|$)")

# object-typed status rules: (object, status) → severity
STATUS_BY_OBJECT = {
    "dispute": {"needs_response": HIGH, "warning_needs_response": HIGH,
                "under_review": INFO, "warning_under_review": INFO},
    "payout": {"failed": HIGH, "canceled": INFO},
    "invoice": {"uncollectible": MEDIUM},
    "subscription": {"past_due": MEDIUM, "unpaid": MEDIUM, "incomplete": INFO},
    "review": {},
    "radar.early_fraud_warning": {},
}
# statuses that are a warning on any object
STATUS_ANY = {
    "restricted": HIGH, "restricted_soon": HIGH, "rejected": CRITICAL,
    "under_review": MEDIUM, "suspended": CRITICAL, "blocked": HIGH,
    "paused": HIGH, "action_required": HIGH, "requires_action": MEDIUM,
    "needs_response": HIGH, "disabled": MEDIUM, "errored": MEDIUM,
}
# counts that mean something is waiting when > 0
COUNT_KEYS = {"disabled_count": HIGH, "new_count": MEDIUM, "unanswered_count": HIGH,
              "paused_count": HIGH, "failed_count": MEDIUM}

# routes whose whole answer is a notice: any content in them is a signal
NOTICE_ROUTE = re.compile(r"/(alert|alerts|notices?|incidents|banner|account_status_banner)(/|$|_)")

# objects whose keys are flag names: their `…_blocked: true` is a flag's value
# (78 findings from one feature-flag answer in the full read of 2026-12-15)
FLAG_TABLES = {"evaluated_feature_flags"}
FLAG_TABLE_MIN = 24

# lists of options Stripe says are not available, each with its reason
# (`GET /v1/valid_ua_configs` → invalid_configs[n].disabled_reason): a catalog of
# what cannot be chosen, not something that was switched off
OPTION_LIST = re.compile(r"(?:^|\.)(?:invalid|unsupported|ineligible|unavailable)_[a-z_]+\[")

MAX_PER_RESPONSE = 200
MAX_RAW = 4000
MAX_PATHS = 40
MAX_DEPTH = 14


def _day(val) -> str:
    """A Unix deadline as its UTC day (so deadlines on one day group)."""
    if isinstance(val, (int, float)) and not isinstance(val, bool) and 946684800 < val < 4102444800:
        return "by " + time.strftime("%Y-%m-%d", time.gmtime(val)) + " (UTC)"
    return str(val)


def _short(v, n: int = 140) -> str:
    if isinstance(v, str):
        s = v
    elif isinstance(v, (list, tuple)):
        s = ", ".join(str(x) if not isinstance(x, (dict, list)) else "…" for x in v[:12])
        if len(v) > 12:
            s += f", … (+{len(v) - 12})"
    else:
        s = str(v)
    return s if len(s) <= n else s[: n - 1] + "…"


def _owner(parents: list, path: str) -> str:
    """Name the object a field belongs to: the nearest ancestor with an id,
    else where in the response it sits."""
    for node in reversed(parents):
        if isinstance(node, dict):
            ident = node.get("id") or node.get("token")
            if isinstance(ident, str) and ident:
                return ident
    return path


def scan(route_id: str, status: int, liveness: str, body) -> list[dict]:
    """All signals in one response. Each: {sev, label, detail, path, rule}."""
    out: list[dict] = []

    def add(sev: str, label: str, detail: str = "", path: str = "", rule: str = "",
            owner: str = "", codes: list | None = None) -> None:
        if len(out) < MAX_RAW:
            out.append({"sev": sev, "label": label, "detail": detail,
                        "path": path, "rule": rule, "owner": owner, "codes": codes or []})

    # -- transport-level facts --------------------------------------------
    if liveness == "test":
        # the alarm is a sandbox answering for the account: any gateway answer
        # (Bearer there answers the sandbox) or a REST object that is itself
        # test-mode. A REST list whose items are all test-mode is a fact about
        # those objects (the full read of 2026-12-15: crypto onramp parties)
        gateway = route_id.split("?")[0].split(" ")[-1].startswith("/graphql")
        whole = isinstance(body, dict) and body.get("livemode") is False
        if gateway or whole:
            add(CRITICAL, "This answer came from the sandbox, not the live account",
                "The response carries test-mode markers. Treat every value in it as test data.",
                "", "sandbox")
        else:
            add(MEDIUM, "Only sandbox objects in this list",
                "Sent to the live account; every object in the answer is test-mode.",
                "", "sandbox")
    if status == 403:
        add(INFO, "Permission-gated for this login", _error_message(body), "", "http")
    elif status == 404:
        add(INFO, "Not routed for this account", _error_message(body), "", "http")
    elif status == 400:
        add(INFO, "Stripe refused this request (400)", _error_message(body), "", "http")
    elif status >= 500:
        add(MEDIUM, f"Stripe answered {status}", _error_message(body), "", "http")
    if status >= 400:
        return _advised(_grouped(out), route_id)

    if isinstance(body, dict) and isinstance(body.get("errors"), list) and body["errors"] \
            and "data" not in body:
        first = body["errors"][0]
        add(INFO, "Answered with errors",
            _short(first.get("message", "") if isinstance(first, dict) else first),
            "errors", "graphql")
        return _advised(_grouped(out), route_id)

    if isinstance(body, dict) and isinstance(body.get("errors"), list) and body["errors"]:
        first = body["errors"][0]
        n = len(body["errors"])
        add(INFO, f"Answered in part, with {n} error{'s' if n != 1 else ''}",
            _short(first.get("message", "") if isinstance(first, dict) else first),
            "errors", "graphql")
        body = {k: v for k, v in body.items() if k != "errors"}

    if NOTICE_ROUTE.search(route_id.split("?")[0]):
        items = _notice_items(body)
        if items:
            add(HIGH, f"{len(items)} active notice{'s' if len(items) != 1 else ''}",
                _short([_headline(i) for i in items]), "", "notice")

    _walk(body, "", [], add, 0)
    _name_flags(out, route_id)
    return _advised(_grouped(out), route_id)


def _name_flags(raw: list[dict], route_id: str) -> None:
    """A bare flag (`paused: true`) says nothing alone: name its subject, the
    object key it sits under, else the route's last literal segment
    (GET /ajax/banking/payouts_paused → "Payouts paused")."""
    segs = [x for x in route_id.split("?")[0].split(" ")[-1].split("/")
            if x and not x.startswith("{")]
    for s in raw:
        if s["rule"] != "flag":
            continue
        parts = [x.split("[")[0] for x in s["path"].split(".") if x]
        key = parts[-1] if parts else ""
        if not (TROUBLE_WORD.fullmatch(key) or re.fullmatch(r"is_[a-z]+", key)):
            continue        # already says what it is about (payouts_disabled …)
        subject = parts[-2] if len(parts) > 1 else (segs[-1] if segs else "")
        if not subject:
            continue
        word = key.removeprefix("is_")
        text = subject if word in subject else f"{subject} {word}"
        s["label"] = text.replace("_", " ").capitalize()


def _advised(signals: list[dict], route_id: str) -> list[dict]:
    """Every signal with its fix: {why, steps, next} — `next` the steps as
    an agent passes them on, filled with the finding's own ids."""
    for g in signals:
        a = remedies.for_signal(g, route_id)
        # the read the finding came from is already done
        a = {"why": a["why"], "steps": [s for s in a["steps"]
                                        if not (s["verb"] == "call" and s["at"] == route_id)]}
        why, nxt = remedies.render(a, g)
        g["fix"] = {"why": why, "steps": a["steps"], "next": nxt}
    return signals


def _grouped(raw: list[dict]) -> list[dict]:
    """The same finding on many objects is ONE signal naming them all: thirty
    failed payouts read as a line, not a wall. Every path is kept."""
    groups: dict[tuple, dict] = {}
    for s in raw:
        key = (s["sev"], s["rule"], s["label"], s["detail"])
        g = groups.get(key)
        if not g:
            g = groups[key] = {"sev": s["sev"], "rule": s["rule"], "label": s["label"],
                               "detail": s["detail"], "path": s["path"],
                               "paths": [], "owners": [], "codes": [], "n": 0}
        g["n"] += 1
        for c in s.get("codes") or []:
            if c not in g["codes"]:
                g["codes"].append(c)
        if len(g["paths"]) < MAX_PATHS:
            g["paths"].append(s["path"])
        # the account itself is the default subject; naming it adds nothing
        if s["owner"] and not s["owner"].startswith("acct_") \
                and s["owner"] not in g["owners"] and len(g["owners"]) < MAX_PATHS:
            g["owners"].append(s["owner"])
    out = list(groups.values())
    for g in out:
        if g["owners"] and g["n"] == len(g["owners"]) <= 3:
            g["label"] += " · " + ", ".join(_short(o, 48) for o in g["owners"])
        elif g["n"] > 1:
            g["label"] += f" · {g['n']} places"
    out.sort(key=lambda s: (ORDER[s["sev"]], -s["n"]))
    return out[:MAX_PER_RESPONSE]


def _error_message(body) -> str:
    if isinstance(body, dict):
        err = body.get("error")
        if isinstance(err, dict):
            return _short(err.get("message") or err.get("code") or "")
        if isinstance(err, str):
            return _short(err)
    return ""


error_message = _error_message      # Stripe's own words for a failed answer


def _notice_items(body) -> list:
    if isinstance(body, list):
        return body
    if isinstance(body, dict):
        for k in ("data", "notices", "incidents", "alerts", "banners", "tasks"):
            v = body.get(k)
            if isinstance(v, list):
                return v
    return []


def _headline(item) -> str:
    if isinstance(item, dict):
        for k in ("header", "title", "headline", "name", "message", "type", "id"):
            v = item.get(k)
            if isinstance(v, str) and v:
                return v
    return _short(item, 60)


def _reason_family(val) -> str:
    """`compliance_disabled_for:cps_…` names one decision per capability: the
    family before the colon groups them (the ids stay at the paths)."""
    text = str(val).strip()
    return text.split(":", 1)[0] if ":" in text else _short(text, 80)


def _reason_sev(reason: str, scope: str) -> str:
    """How loud a disabled_reason is, by what it disables (`account`,
    `capability` or `other`). The account itself disabled is critical whatever
    the reason; one capability of many is critical only when it is past due, and
    a payment method Stripe is still onboarding is not an alarm (seven criticals
    for minor payment methods buried the account's own restriction). Any other
    object (a configuration Stripe lists as invalid, a payment-method setting)
    is worth a look: the full read of 2026-12-15 found a reference table of
    configurations ranked critical, five times."""
    if scope == "account":
        return CRITICAL
    if reason == "requirements.past_due":
        return CRITICAL if scope == "capability" else HIGH
    if scope == "other":
        return MEDIUM
    if reason.startswith(("pending.", "rejected.unsupported_business")) \
            or reason == "requirements.pending_verification":
        return MEDIUM
    return HIGH


def _is_flag_table(node: dict) -> bool:
    """A map of many booleans and nothing else is a table of flags or settings
    (feature-flag evaluations hold ~1,000), not an object with a state."""
    return len(node) >= FLAG_TABLE_MIN and all(isinstance(v, bool) for v in node.values())


def _walk(node, path: str, parents: list, add, depth: int) -> None:
    if depth > MAX_DEPTH:
        return
    if isinstance(node, list):
        for i, item in enumerate(node):
            if isinstance(item, (dict, list)):
                _walk(item, f"{path}[{i}]", parents, add, depth + 1)
        return
    if not isinstance(node, dict):
        return

    obj = node.get("object") if isinstance(node.get("object"), str) else ""
    if obj in FLAG_TABLES or _is_flag_table(node):
        return      # flag names, not states: `…_disabled: true` is a setting here
    owner = _owner(parents + [node], path)
    # a bare `status` only speaks for an object that is one: it has an id or
    # an object type, or sits at the top of the response
    is_object = bool(obj or node.get("id")) or path.count(".") == 0

    for key, val in node.items():
        if key == "previous_attributes":
            continue        # an event's record of what the object WAS: not news
        here = f"{path}.{key}" if path else key

        if key in REQUIREMENT_LISTS and isinstance(val, list) and val:
            sev, label = REQUIREMENT_LISTS[key]
            add(sev, f"{label}: {len(val)} requirement{'s' if len(val) != 1 else ''}",
                _short(val), here, "requirements", owner)
        elif key == "disabled_reason" and val and not OPTION_LIST.search(here):
            reason = _reason_family(val)
            on_cap = "capabilit" in here or any(
                isinstance(p, dict) and p.get("object") == "capability" for p in parents + [node])
            # the reason is the label (one line says it once); remedies read it
            # from codes. The account is never named as an owner (it is the
            # default subject), so its own reason says what it disables
            subject = "Account disabled" if not on_cap and owner.startswith("acct_") \
                else "Disabled"
            on_acct = not on_cap and (owner.startswith("acct_") or any(
                isinstance(p, dict) and p.get("object") == "account" for p in parents + [node]))
            scope = "capability" if on_cap else "account" if on_acct else "other"
            add(_reason_sev(reason, scope), f"{subject}: {reason}", "", here,
                "disabled_reason", owner, codes=[reason])
        elif key == "current_deadline" and val:
            add(HIGH, "Deadline set", _day(val), here, "deadline", owner)
        elif key == "errors" and isinstance(val, list) and val and \
                all(isinstance(e, dict) and "requirement" in e for e in val):
            # Stripe's requirement errors are {code, reason, requirement}; other
            # `errors` lists (error groups, a gateway's own) are not verification
            add(HIGH, f"{len(val)} verification error{'s' if len(val) != 1 else ''}",
                _short([e.get("reason") or e.get("code") or "" for e in val]),
                here, "errors", owner,
                codes=[str(e["code"]) for e in val if e.get("code")])
        elif key in MUST_BE_TRUE and val is False:
            sev, label = MUST_BE_TRUE[key]
            add(sev, label, "", here, "enabled", owner)
        elif val is True and TROUBLE_WORD.search(key):
            add(HIGH, key.replace("_", " ").capitalize(), "", here, "flag", owner)
        elif key in COUNT_KEYS and isinstance(val, int) and not isinstance(val, bool) and val > 0:
            add(COUNT_KEYS[key], f"{key.replace('_', ' ').capitalize()}: {val}", "",
                here, "count", "")
        elif key == "tasks" and isinstance(val, list) and val and \
                all(isinstance(t, dict) for t in val):
            for i, task in enumerate(val):
                urgency = str(task.get("urgency") or "")
                add(CRITICAL if urgency in ("urgent", "past_due") else HIGH,
                    f"Open task: {_headline(task)}",
                    _short(" · ".join(x for x in (
                        f"urgency {urgency}" if urgency else "",
                        f"due {_day(task['due_date'])}" if task.get("due_date") else "",
                        str(task.get("resolution_status") or "")) if x)),
                    f"{here}[{i}]", "task", "")
        elif key == "status" and isinstance(val, str) and is_object:
            sev = STATUS_BY_OBJECT.get(obj or "", {}).get(val) or STATUS_ANY.get(val)
            if obj == "capability":
                if val in ("active", "unrequested"):
                    sev = None
                elif val == "pending":
                    sev = MEDIUM if node.get("requested") else None
                else:
                    sev = HIGH if node.get("requested") else INFO
            if sev:
                # the object's own reason rides on the finding: failure_code
                # and Stripe's message, where the object carries them
                code = node.get("failure_code")
                msg = node.get("failure_message")
                detail = (obj or "") + (f" · {code}" if isinstance(code, str) and code else "") + (
                    f": {msg}" if isinstance(msg, str) and msg else "")
                add(sev, f"Status {val}", _short(detail), here, "status", owner,
                    codes=[code] if isinstance(code, str) and code else None)

        if isinstance(val, (dict, list)):
            _walk(val, here, parents + [node], add, depth + 1)


def summarize(signals: list[dict]) -> dict:
    """Counts per severity plus the worst one — what a tree row shows."""
    counts = {CRITICAL: 0, HIGH: 0, MEDIUM: 0, INFO: 0}
    for s in signals:
        counts[s["sev"]] += 1
    worst = next((sev for sev in (CRITICAL, HIGH, MEDIUM, INFO) if counts[sev]), "")
    return {"worst": worst, "counts": counts}
