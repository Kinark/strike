"""Prepared fixes: the writes that answer Stripe's open requirements, filled
from what is already known, and previewed. Never sent.

Two sources, in order of trust:

  1. the user's saved details (vault.py), which the user typed or confirmed;
  2. the account's own reads that hold a field of the write by name
     (links.json), which are a lead, not a proof.

Each rule guards against a wrong fill:

  - A value found by name in another read fills only a business field
    (company[…], business_profile[…]) of POST /v1/account. Links match by
    name, and a business address must never become a person's home address.
  - A person's own details come only from the saved details, and only for the
    account's individual or the person marked as representative (the details
    page's "You").
  - Never prefilled: bank details, terms acceptance, documents, anything Stripe
    refused (the user corrects it), risk reviews (not form fields), and roles
    nobody fills yet (a person must be added first).

Pure functions: `plan` decides what may be filled and which reads to run,
`fill` takes those reads' answers and groups the values into writes.
"""
from __future__ import annotations

import json
import re

from . import cases as cases_mod
from . import remedies
from . import requirements as req_mod
from . import shape
from . import vault as vault_mod

BUSINESS_PREFIXES = ("company[", "business_profile[")
PERSONAL_PREFIXES = ("individual[", "representative[", "owners[", "directors[", "executives[")
DOC_RE = re.compile(r"^documents\[|\[(verification|documents?|additional_document|document)\]")
MAX_SOURCES = 2         # reads tried per field
MAX_READS = 8           # reads one prepare runs
MAX_VALUE = 500         # a longer string is not a form value


def _path_of(route: str) -> str:
    return route.split(" ", 1)[1] if " " in route else route


def _is_representative(person: dict | None) -> bool:
    rel = (person or {}).get("relationship")
    return isinstance(rel, dict) and rel.get("representative") is True


def _why_not(row: dict) -> str:
    """Why a requirement is never prefilled, or '' when it may be."""
    t = row["target"]
    field = t.get("field") or ""
    if t.get("intervention"):
        return (f"a risk review, not a form field: its open task is in {req_mod.RISK_STATUS_ROUTE}; "
                f"answer it there, in an open support case ({cases_mod.REPLY_ROUTE}, field "
                f"message) or in a new one ({remedies.CASE})")
    if row["errors"]:
        codes = [e["code"] for e in row["errors"] if e.get("code")]
        return (f"Stripe refused what was sent ({', '.join(codes) or 'no code'}): "
                + remedies.for_errors(codes)["why"] + " The user supplies a corrected value.")
    if t["route"] == req_mod.PERSON_CREATE_ROUTE:
        return (f"nobody fills the {t['what']} role yet: a person is added first "
                f"({req_mod.PERSON_CREATE_ROUTE}), and the user says who")
    if row["key"] == "external_account" or field.startswith("external_account"):
        return ("bank details come from the user and are never copied from another read "
                f"({req_mod.EXTERNAL_ACCOUNT_ROUTE})")
    if field.startswith("tos_acceptance"):
        return "accepting Stripe's terms is the user's own act; it is not prefilled"
    if DOC_RE.search(field):
        name, many = req_mod.file_field(field)
        return (f'a document: upload it with call "{remedies.FILES}" args={{"purpose": '
                f'"{req_mod.upload_purpose(row["key"]) or "account_requirement"}"}} '
                f'files={{"file": "/abs/path"}}, then pass the file_… id in {name}'
                + (" (a list)" if many else ""))
    return ""


def plan(rows: list[dict], details: dict, persons: dict, values_links: dict,
         readable) -> dict:
    """rows: requirements rows open now; details: the saved details' values;
    persons: id → person object; values_links: nav.values; readable(route) →
    whether prepare may run that read. → {items, left, reads}, where an item
    carries either its value or the reads that may hold it."""
    items: list[dict] = []
    left: list[tuple[str, str]] = []
    for row in rows:
        key, t = row["key"], row["target"]
        why = _why_not(row)
        if why:
            left.append((key, why))
            continue
        field = t.get("field") or ""
        route = t["route"]
        personal = route == req_mod.PERSON_ROUTE or field.startswith(PERSONAL_PREFIXES)
        if not personal:
            may_use_details = True
        elif route == req_mod.ACCOUNT_ROUTE and field.startswith("individual["):
            may_use_details = True          # an individual account: the user is the individual
        else:
            may_use_details = route == req_mod.PERSON_ROUTE and _is_representative(
                persons.get(t["args"].get("person")))
        item = {"key": key, "route": route, "path": dict(t.get("args") or {}), "field": field}
        vkey = vault_mod.match(field, _path_of(route)) if may_use_details else None
        if vkey and str(details.get(vkey) or "").strip():
            item["value"] = str(details[vkey]).strip()
            item["source"] = f"your saved details ({vkey})"
            items.append(item)
            continue
        if personal:
            left.append((key, "a person's own detail: the user supplies it"
                         + ("" if may_use_details else
                            " (saved details speak only for the representative)")))
            continue
        if route != req_mod.ACCOUNT_ROUTE or not field.startswith(BUSINESS_PREFIXES):
            left.append((key, f"no trusted source for {field or key}: the user supplies it"))
            continue
        cands = []
        for src, _score, pairs in values_links.get(route) or []:
            if not readable(src):
                continue
            for param, pick, _s in pairs:
                if param == field:
                    cands.append((src, pick))
                    break
            if len(cands) == MAX_SOURCES:
                break
        if not cands:
            left.append((key, "no read holds it by name and the saved details do not "
                         "have it: the user supplies it"))
            continue
        item["candidates"] = cands
        items.append(item)
    reads: list[str] = []
    for item in items:
        for src, _pick in item.get("candidates") or []:
            if src not in reads and len(reads) < MAX_READS:
                reads.append(src)
    return {"items": items, "left": left, "reads": reads}


def scalar(value):
    """A value a form field can take as found, or None."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        v = value.strip()
        return v if v and len(v) <= MAX_VALUE else None
    return None


def fill(planned: dict, answers: dict) -> dict:
    """answers: route → (body or None, address it is stored at). →
    {writes: [{route, path, fields: {field: (value, source)}, keys}], left}."""
    left = list(planned["left"])
    writes: dict[str, dict] = {}
    for item in planned["items"]:
        if "value" in item:
            value, source = item["value"], item["source"]
        else:
            found = []
            for src, pick in item["candidates"]:
                body, at = answers.get(src, (None, ""))
                if body is None:
                    continue
                try:
                    v = scalar(shape.pick(body, pick))
                except shape.PathError:
                    v = None
                if v is not None:
                    found.append((v, src, pick, at))
            if not found:
                tried = " or ".join(f"{src} → {pick}" for src, pick in item["candidates"])
                left.append((item["key"], f"not in {tried}: the user supplies it"))
                continue
            value, src, pick, at = found[0]
            source = f"{src} → {pick}" + (f" ({at})" if at else "")
            others = [f[0] for f in found[1:] if f[0] != value]
            if others:
                source += f"; {found[1][1]} says {json.dumps(others[0], ensure_ascii=False)}"
        k = item["route"] + " " + json.dumps(item["path"], sort_keys=True)
        w = writes.setdefault(k, {"route": item["route"], "path": item["path"],
                                  "fields": {}, "keys": []})
        if item["field"] not in w["fields"]:
            w["fields"][item["field"]] = (value, source)
        w["keys"].append(item["key"])
    return {"writes": list(writes.values()), "left": left}
