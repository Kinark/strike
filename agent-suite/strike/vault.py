"""'Your details' — the facts Stripe asks for again and again, kept once.

Stripe's forms ask for the same business name, address, representative and
support contact on route after route. The vault holds one copy; every form in
the panel can be filled from it, field by field, with each filled value shown
before anything is sent.

Scope is deliberate: plain identifying facts only. Government ids, tax ids,
bank numbers and anything secret are NOT vault fields — they are typed where
they are needed and never stored. The file lives in panel/local/ (gitignored,
0600); nothing here is ever sent anywhere but into a form the user reviews.

`match()` and `seed()` are pure and unit-tested.
"""
from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path

from . import forms

ADDRESS_KEYS = ("line1", "line2", "city", "state", "postal_code", "country")

# (key, label, section) — the order is the order the details page shows
FIELDS: list[tuple[str, str, str]] = [
    ("business.legal_name", "Legal business name", "Business"),
    ("business.dba", "Doing business as", "Business"),
    ("business.url", "Website", "Business"),
    ("business.product_description", "What you sell", "Business"),
    ("business.mcc", "Merchant category code", "Business"),
    ("business.email", "Business email", "Business"),
    ("business.phone", "Business phone", "Business"),
    ("business.statement_descriptor", "Statement descriptor", "Business"),
    *[(f"business.address.{k}", lbl, "Business address") for k, lbl in (
        ("line1", "Address line 1"), ("line2", "Address line 2"), ("city", "City"),
        ("state", "State or region"), ("postal_code", "Postal code"), ("country", "Country code"))],
    ("support.email", "Support email", "Customer support"),
    ("support.phone", "Support phone", "Customer support"),
    ("support.url", "Support website", "Customer support"),
    *[(f"support.address.{k}", lbl, "Customer support address") for k, lbl in (
        ("line1", "Address line 1"), ("line2", "Address line 2"), ("city", "City"),
        ("state", "State or region"), ("postal_code", "Postal code"), ("country", "Country code"))],
    ("person.first_name", "First name", "You (representative)"),
    ("person.last_name", "Last name", "You (representative)"),
    ("person.title", "Job title", "You (representative)"),
    ("person.email", "Email", "You (representative)"),
    ("person.phone", "Phone", "You (representative)"),
    ("person.dob.day", "Birth day", "You (representative)"),
    ("person.dob.month", "Birth month", "You (representative)"),
    ("person.dob.year", "Birth year", "You (representative)"),
    *[(f"person.address.{k}", lbl, "Your address") for k, lbl in (
        ("line1", "Address line 1"), ("line2", "Address line 2"), ("city", "City"),
        ("state", "State or region"), ("postal_code", "Postal code"), ("country", "Country code"))],
]
KEYS = {k for k, _, _ in FIELDS}

PERSON_ROOTS = {"individual", "person", "people", "representative", "owner", "owners",
                "director", "directors", "executive", "executives", "cardholder"}
BUSINESS_ADDRESS_PARENTS = {"address", "physical_address", "principal_place_of_business",
                            "registered_address", "business_address"}
YOU_CONTEXT = {"conversation_params", "contact", "requester"}


def match(field_name: str, route_path: str) -> str | None:
    """The vault key a wire field corresponds to, or None. Conservative: an
    ambiguous field gets no suggestion rather than a wrong one."""
    segs = forms.bracket_path(field_name)
    if not segs:
        return None
    tail = segs[-1]
    parent = segs[-2] if len(segs) > 1 else ""
    personish = "/person" in route_path or segs[0] in PERSON_ROOTS \
        or any(s in PERSON_ROOTS for s in segs[:-1])

    if tail in ADDRESS_KEYS and parent:
        if parent == "support_address":
            return f"support.address.{tail}"
        if parent in BUSINESS_ADDRESS_PARENTS:
            return f"person.address.{tail}" if personish else f"business.address.{tail}"
        return None
    if parent == "dob" and tail in ("day", "month", "year"):
        return f"person.dob.{tail}"
    if tail in ("first_name", "last_name"):
        return f"person.{tail}"
    if tail == "title" and parent == "relationship":
        return "person.title"
    if tail == "support_email":
        return "support.email"
    if tail == "support_phone":
        return "support.phone"
    if tail == "support_url":
        return "support.url"
    if tail == "email":
        if personish or parent in YOU_CONTEXT:
            return "person.email"
        return "business.email" if len(segs) == 1 else None
    if tail == "phone":
        if personish or parent in YOU_CONTEXT:
            return "person.phone"
        return "business.phone" if parent in ("", "company") else None
    if field_name in ("company[name]", "business_name", "legal_name", "company_name"):
        return "business.legal_name"
    if field_name in ("business_dba", "dba", "business_profile[name]"):
        return "business.dba"
    if field_name in ("business_profile[url]", "business_url", "website", "url") \
            and "webhook" not in route_path:
        return "business.url"
    if tail == "product_description":
        return "business.product_description"
    if tail == "mcc":
        return "business.mcc"
    if tail == "statement_descriptor" and not personish:
        return "business.statement_descriptor"
    return None


def suggest(fields: list[dict], route_path: str, values: dict) -> dict:
    """field name → {key, value} for every form field the vault can fill."""
    out = {}
    for f in fields:
        key = match(f["n"], route_path)
        if key and values.get(key) not in (None, ""):
            out[f["n"]] = {"key": key, "value": values[key]}
    return out


def _get(obj, *path):
    cur = obj
    for p in path:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(p)
    return cur


def seed(account: dict | None, persons: dict | None) -> dict:
    """Vault values read from the live account and its persons list — the
    account already knows most of what the forms will ask."""
    out: dict[str, str] = {}

    def put(key: str, v) -> None:
        # a fact is one scalar; a list or an object is not a detail to keep
        if v in (None, "", [], {}) or isinstance(v, (list, dict)):
            return
        w = forms.wire_value(v)
        if isinstance(w, str):
            out[key] = w

    a = account or {}
    put("business.legal_name", _get(a, "company", "name"))
    put("business.dba", a.get("business_dba") or _get(a, "business_profile", "name"))
    put("business.url", _get(a, "business_profile", "url"))
    put("business.product_description", _get(a, "business_profile", "product_description"))
    put("business.mcc", _get(a, "business_profile", "mcc"))
    put("business.email", a.get("email"))
    put("business.phone", _get(a, "company", "phone"))
    put("business.statement_descriptor",
        _get(a, "settings", "payments", "statement_descriptor"))
    put("support.email", _get(a, "business_profile", "support_email"))
    put("support.phone", _get(a, "business_profile", "support_phone"))
    put("support.url", _get(a, "business_profile", "support_url"))
    for k in ADDRESS_KEYS:
        put(f"business.address.{k}", _get(a, "company", "address", k))
        put(f"support.address.{k}", _get(a, "business_profile", "support_address", k))

    people = (persons or {}).get("data") if isinstance(persons, dict) else None
    if isinstance(people, list) and people:
        rep = next((p for p in people if isinstance(p, dict)
                    and _get(p, "relationship", "representative")), None) or people[0]
        if isinstance(rep, dict):
            for k in ("first_name", "last_name", "email", "phone"):
                put(f"person.{k}", rep.get(k))
            put("person.title", _get(rep, "relationship", "title"))
            for k in ("day", "month", "year"):
                put(f"person.dob.{k}", _get(rep, "dob", k))
            for k in ADDRESS_KEYS:
                put(f"person.address.{k}", _get(rep, "address", k))
    return out


class Vault:
    def __init__(self, path: Path):
        self.path = path

    def load(self) -> dict:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {"values": {}, "updated": None}
        vals = raw.get("values") if isinstance(raw, dict) else None
        vals = {k: v for k, v in (vals or {}).items() if k in KEYS and isinstance(v, str)}
        return {"values": vals, "updated": raw.get("updated")}

    def save(self, values: dict) -> dict:
        clean = {k: str(v).strip() for k, v in values.items()
                 if k in KEYS and str(v).strip() != ""}
        doc = {"v": 1, "updated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
               "values": clean}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # temp file beside it (mkstemp: O_EXCL, 0600), fsync, rename
        fd, tmp = tempfile.mkstemp(prefix=self.path.name + ".", suffix=".tmp",
                                   dir=self.path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(doc, fh, indent=1, ensure_ascii=True)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
        return {"values": clean, "updated": doc["updated"]}

    def clear(self) -> None:
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass


def schema() -> list[dict]:
    return [{"key": k, "label": lbl, "section": sec} for k, lbl, sec in FIELDS]
