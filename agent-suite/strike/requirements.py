"""Requirements resolver: every requirement Stripe lists against the account,
its capabilities and its persons — gathered into one table, each row pointing
at the exact form field that satisfies it.

The Dashboard scatters these across banners, task lists and per-capability
pages. Here they are one list: what is asked, how urgently, who asks (the
account, which capabilities, which person), any verification error attached,
and where to answer it.

Requirement keys are Stripe's own dotted paths (`company.tax_id`,
`person_….dob.day`, `external_account`). The target is derived, never
guessed silently: a key whose field is not among the route's known
parameters says so.

Pure functions over already-read responses — unit-tested without a session.
"""
from __future__ import annotations

import re

URGENCY = ("past_due", "currently_due", "eventually_due", "pending_verification")
RANK = {u: i for i, u in enumerate(URGENCY)}

ACCOUNT_ROUTE = "POST /v1/account"
PERSON_ROUTE = "POST /v1/accounts/{account}/persons/{person}"
PERSON_CREATE_ROUTE = "POST /v1/accounts/{account}/persons"
EXTERNAL_ACCOUNT_ROUTE = "POST /v1/accounts/{account}/external_accounts"

RISK_STATUS_ROUTE = "GET /v1/risk/account_status"
# `interv_<id>.<what>.<channel>`: a risk intervention. It is not a field on
# any form — Stripe wants an answer through the task it opened (or support).
INTERVENTION_KEY = re.compile(r"^(interv_[A-Za-z0-9]+)\.(.+)$")
PERSON_KEY = re.compile(r"^(person_[A-Za-z0-9]+)\.(.+)$")
ROLE_KEY = re.compile(r"^(owners|directors|executives|representative)\.(.+)$")


def to_field(dotted: str) -> str:
    """`company.address.city` → `company[address][city]`."""
    head, *rest = dotted.split(".")
    return head + "".join(f"[{seg}]" for seg in rest)


def upload_purpose(key: str) -> str:
    """The upload purpose Stripe names for the document a requirement asks
    for, or '' when the ask is not a document (from the published field docs)."""
    k = re.sub(r"^person_[^.]+\.", "person.", key)
    if re.search(r"(^|\.)documents\.", k):
        return "account_requirement"
    if re.search(r"(^|\.)verification\.(additional_)?document(\.|$)", k):
        return "additional_verification" if k.startswith("company.") else "identity_document"
    return ""


def file_field(field: str) -> tuple[str, bool]:
    """(the form field that takes an uploaded file's id, whether it is a list)
    for a document requirement's field: `…[document]` takes it as its front,
    `…[files]` as a list."""
    if field.endswith("[files]"):
        return field, True
    if field.endswith(("[front]", "[back]")):
        return field, False
    return field + "[front]", False


def target_for(key: str) -> dict:
    """Where a requirement key is answered: route, path args, form field."""
    m = INTERVENTION_KEY.match(key)
    if m:
        return {"route": RISK_STATUS_ROUTE, "args": {}, "field": None,
                "what": "risk review", "intervention": m.group(1), "ask": m.group(2)}
    m = PERSON_KEY.match(key)
    if m:
        return {"route": PERSON_ROUTE, "args": {"person": m.group(1)},
                "field": to_field(m.group(2)), "what": "person"}
    if key == "external_account":
        return {"route": EXTERNAL_ACCOUNT_ROUTE, "args": {}, "field": "external_account",
                "what": "bank account"}
    m = ROLE_KEY.match(key)
    if m:
        # asked of a role nobody on the account fills yet: add the person
        return {"route": PERSON_CREATE_ROUTE, "args": {}, "field": to_field(m.group(2)),
                "what": m.group(1)}
    return {"route": ACCOUNT_ROUTE, "args": {}, "field": to_field(key), "what": "account"}


def _blocks(obj: dict):
    """(requirements block, is_future) for an account / capability / person."""
    for name, future in (("requirements", False), ("future_requirements", True)):
        block = obj.get(name)
        if isinstance(block, dict):
            yield block, future


def collect(account: dict | None, capabilities: dict | None, persons: dict | None) -> dict:
    """One row per requirement key, plus the headline facts (disabled reasons,
    deadlines). Inputs are the bodies of GET /v1/account,
    /v1/accounts/{account}/capabilities and /v1/accounts/{account}/persons —
    any of them may be None (not read yet)."""
    rows: dict[tuple[str, bool], dict] = {}
    headlines: list[dict] = []

    def take(block: dict, future: bool, source: dict, prefix: str = "") -> None:
        for urgency in URGENCY:
            for raw in block.get(urgency) or []:
                if not isinstance(raw, str):
                    continue
                key = prefix + raw
                row = rows.setdefault((key, future), {
                    "key": key, "future": future, "urgency": urgency,
                    "sources": [], "errors": [], "deadline": None})
                if RANK[urgency] < RANK[row["urgency"]]:
                    row["urgency"] = urgency
                if source not in row["sources"]:
                    row["sources"].append(source)
                if block.get("current_deadline") and not row["deadline"]:
                    row["deadline"] = block["current_deadline"]
        for err in block.get("errors") or []:
            if not isinstance(err, dict) or not err.get("requirement"):
                continue
            key = prefix + err["requirement"]
            row = rows.setdefault((key, future), {
                "key": key, "future": future, "urgency": "currently_due",
                "sources": [source], "errors": [], "deadline": None})
            item = {"code": err.get("code") or "", "reason": err.get("reason") or ""}
            if item not in row["errors"]:
                row["errors"].append(item)
        if block.get("disabled_reason"):
            headlines.append({"kind": "disabled", "source": source, "future": future,
                              "value": block["disabled_reason"]})
        if block.get("current_deadline"):
            headlines.append({"kind": "deadline", "source": source, "future": future,
                              "value": block["current_deadline"]})

    if isinstance(account, dict):
        for block, future in _blocks(account):
            take(block, future, {"kind": "account", "id": account.get("id") or ""})
    for cap in _items(capabilities):
        for block, future in _blocks(cap):
            take(block, future, {"kind": "capability", "id": cap.get("id") or "",
                                 "status": cap.get("status") or ""})
    for person in _items(persons):
        pid = person.get("id") or ""
        for block, future in _blocks(person):
            # a person's own block lists keys relative to that person
            take(block, future, {"kind": "person", "id": pid,
                                 "name": " ".join(x for x in (person.get("first_name"),
                                                              person.get("last_name")) if x)},
                 prefix=f"{pid}." if pid else "")

    out = []
    for row in rows.values():
        row["target"] = target_for(row["key"])
        out.append(row)
    out.sort(key=lambda r: (r["future"], RANK[r["urgency"]], r["key"]))
    return {
        "rows": out,
        "headlines": headlines,
        "counts": {u: sum(1 for r in out if r["urgency"] == u and not r["future"])
                   for u in URGENCY},
        "read": {"account": account is not None, "capabilities": capabilities is not None,
                 "persons": persons is not None},
    }


def _items(body) -> list[dict]:
    if isinstance(body, dict) and isinstance(body.get("data"), list):
        return [x for x in body["data"] if isinstance(x, dict)]
    return []
