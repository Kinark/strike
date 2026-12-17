"""The check-up: everything Stripe holds about the business, compared with
itself.

A review stops on one mismatch at a time and names only that one. The
account's own answers hold all of them at once: the same name spelled two
ways, an address in a second country, a person with a field missing, a bank
account under another name. This module reads four answers the engine already
holds and lists every such thing in one pass, so they can be fixed together.

    run(account, persons, banks, company) -> {"read", "items", "counts"}

Each item is one fact in plain words with a state:

    fix     Stripe's own record says it is missing, refused or contradictory
    check   two places disagree, or something a reviewer may ask about; it may
            be right as it is
    ok      on file and consistent

and, where a value can be changed, the `edits` that change it (route, path
arguments, fields). A field the route map does not carry for that route is
marked `known: False` by the engine: it is sent all the same, and the page
says Stripe may refuse it.

Pure. It compares; it never decides which of two values is the true one.
"""
from __future__ import annotations

import re

from . import plain, remedies

ACCOUNT = "GET /v1/account"
PERSONS = "GET /v1/accounts/{account}/persons"
BANKS = "GET /v1/accounts/{account}/external_accounts"
COMPANY = "GET /ajax/atlas/company"
SOURCES = (ACCOUNT, PERSONS, BANKS, COMPANY)

ACCOUNT_EDIT = "POST /v1/account"
PERSON_EDIT = "POST /v1/accounts/{account}/persons/{person}"
BANK_EDIT = "POST /v1/accounts/{account}/external_accounts/{id}"

FIX, CHECK, OK = "fix", "check", "ok"
ORDER = {FIX: 0, CHECK: 1, OK: 2}
ADDRESS_KEYS = ("line1", "line2", "city", "state", "postal_code", "country")
ADDRESS_NEEDED = ("line1", "city", "postal_code", "country")

# country → international dialling prefix, for the countries Stripe serves
DIAL = {
    "US": "1", "CA": "1", "GB": "44", "IE": "353", "FR": "33", "DE": "49", "ES": "34",
    "IT": "39", "PT": "351", "NL": "31", "BE": "32", "LU": "352", "AT": "43", "CH": "41",
    "SE": "46", "NO": "47", "DK": "45", "FI": "358", "PL": "48", "CZ": "420", "SK": "421",
    "HU": "36", "RO": "40", "BG": "359", "GR": "30", "HR": "385", "SI": "386", "EE": "372",
    "LV": "371", "LT": "370", "CY": "357", "MT": "356", "LI": "423", "GI": "350",
    "BR": "55", "MX": "52", "AU": "61", "NZ": "64", "JP": "81", "SG": "65", "HK": "852",
    "MY": "60", "TH": "66", "IN": "91", "AE": "971", "ID": "62", "PH": "63",
}


def _str(v) -> str:
    return v.strip() if isinstance(v, str) else ""


def _dict(v) -> dict:
    return v if isinstance(v, dict) else {}


def _items(body) -> list[dict]:
    data = _dict(body).get("data")
    return [x for x in data if isinstance(x, dict)] if isinstance(data, list) else []


def squash(s: str) -> str:
    """A value with case, spacing and punctuation taken out: two spellings
    that squash alike read the same to a person."""
    return re.sub(r"[^0-9a-z]+", "", s.casefold())


def address_line(addr) -> str:
    a = _dict(addr)
    return ", ".join(_str(a.get(k)) for k in ADDRESS_KEYS if _str(a.get(k)))


def _digits(s: str) -> str:
    return re.sub(r"\D+", "", s)


def _field(route: str, name: str, value, label: str = "", args: dict | None = None) -> dict:
    return {"route": route, "args": dict(args or {}), "n": name,
            "label": label or plain.label(name), "value": "" if value is None else str(value)}


def _edits(fields: list[dict]) -> list[dict]:
    """Fields grouped into one request per (route, path arguments)."""
    out: list[dict] = []
    for f in fields:
        hit = next((e for e in out if e["route"] == f["route"] and e["args"] == f["args"]), None)
        if not hit:
            hit = {"route": f["route"], "args": f["args"], "fields": []}
            out.append(hit)
        hit["fields"].append({"n": f["n"], "label": f["label"], "value": f["value"],
                              "known": True})
    return out


def _item(ident: str, group: str, state: str, title: str, why: str = "",
          values: list[dict] | None = None, fields: list[dict] | None = None,
          dash: str = "", same: bool = False, doc: dict | None = None) -> dict:
    """`doc`: the document that settles it ({route, args, field, key}: where a
    file's id is written, and the requirement it answers), when one does."""
    return {"id": ident, "group": group, "state": state, "title": title, "why": why,
            "values": values or [], "edits": _edits(fields or []), "dash": dash,
            "same": same, "doc": doc}


def _value(where: str, value, source: str, path: str) -> dict:
    return {"where": where, "value": "" if value is None else str(value),
            "source": source, "path": path}


# -- the business ----------------------------------------------------------------

def _legal_name(acct: dict, banks: list[dict], company: dict) -> dict | None:
    comp = _dict(acct.get("company"))
    ind = _dict(acct.get("individual"))
    legal = _str(comp.get("name")) or plain.person_name(ind)
    values, fields = [], []
    if _str(comp.get("name")):
        values.append(_value("Your business details", comp["name"], ACCOUNT, "company.name"))
        fields.append(_field(ACCOUNT_EDIT, "company[name]", comp["name"], "Legal business name"))
    elif legal:
        values.append(_value("Your personal details", legal, ACCOUNT, "individual"))
    if _str(company.get("name")):
        values.append(_value("Company registration", company["name"], COMPANY, "name"))
    for i, b in enumerate(banks):
        if b.get("object") != "bank_account" or not _str(b.get("account_holder_name")):
            continue
        bank = _str(b.get("bank_name")).title() or "Bank account"
        tail = f" ending {b['last4']}" if _str(b.get("last4")) else ""
        values.append(_value(f"{bank}{tail}: account holder", b["account_holder_name"],
                             BANKS, f"data[{i}].account_holder_name"))
        if _str(b.get("id")):
            fields.append(_field(BANK_EDIT, "account_holder_name", b["account_holder_name"],
                                 f"Account holder name at {bank}{tail}", {"id": b["id"]}))
    if not values:
        if acct.get("business_type") in ("company", "non_profit", "government_entity"):
            return _item("legal-name", "Business", FIX, "Your legal business name is missing",
                         "Stripe has no legal name for the business. Everything else is "
                         "checked against it.",
                         fields=[_field(ACCOUNT_EDIT, "company[name]", "", "Legal business name")],
                         dash="business")
        return None
    exact = {v["value"] for v in values}
    loose = {squash(v["value"]) for v in values}
    if len(loose) > 1:
        return _item("legal-name", "Business", FIX,
                     f"Your legal name is written {len(exact)} different ways",
                     "A reviewer, and a bank receiving a payout, compares these. They should "
                     "all be the name on your registration papers, letter for letter.",
                     values, fields, dash="business", same=True)
    if len(exact) > 1:
        return _item("legal-name", "Business", OK,
                     "Your legal name reads the same everywhere",
                     "The spellings differ only in capitals or punctuation.", values, fields,
                     same=True)
    return _item("legal-name", "Business", OK, "Your legal name is the same everywhere",
                 values=values, fields=fields, same=True)


def _addresses(acct: dict, company: dict) -> list[dict]:
    comp = _dict(acct.get("company"))
    reg = _dict(comp.get("address"))
    out = []
    values = []
    places = [("Registered business address", reg, ACCOUNT, "company.address"),
              ("Main place of business", _dict(comp.get("principal_place_of_business")),
               ACCOUNT, "company.principal_place_of_business"),
              ("Company registration", _dict(company.get("business_address")), COMPANY,
               "business_address")]
    for where, addr, source, path in places:
        if address_line(addr):
            values.append(_value(where, address_line(addr), source, path))
    if not address_line(reg) and acct.get("business_type") != "individual":
        out.append(_item("business-address", "Business", FIX,
                         "Your registered business address is missing",
                         "Stripe checks the business against this address.",
                         fields=[_field(ACCOUNT_EDIT, f"company[address][{k}]", "")
                                 for k in ADDRESS_NEEDED], dash="business"))
    elif values:
        missing = [k for k in ADDRESS_NEEDED if not _str(reg.get(k))]
        fields = [_field(ACCOUNT_EDIT, f"company[address][{k}]", _str(reg.get(k)))
                  for k in ADDRESS_KEYS]
        if missing:
            out.append(_item("business-address", "Business", FIX,
                             "Your registered business address is incomplete",
                             "Missing: " + ", ".join(plain.ADDRESS_PART[k] for k in missing) + ".",
                             values, fields, dash="business"))
        elif len({squash(v["value"]) for v in values}) > 1:
            out.append(_item("business-address", "Business", CHECK,
                             "Your business address is not the same everywhere",
                             "These are meant to be the same place. If one is out of date, "
                             "a review will stop on it.", values, fields, dash="business",
                             same=True))
        else:
            out.append(_item("business-address", "Business", OK,
                             "Your registered business address is the same everywhere",
                             values=values, fields=fields, same=True))

    phys = _dict(comp.get("physical_address"))
    rc, pc = _str(reg.get("country")), _str(phys.get("country"))
    if address_line(phys) and rc and pc and rc != pc:
        out.append(_item(
            "second-country", "Business", CHECK,
            f"Your business is registered in {rc} and works from {pc}",
            "Both can be true. A review looks at where a business really operates, and a "
            "second country on file is something it can stop on without saying so. Make sure "
            "each address is current, and be ready to explain the two in one sentence.",
            [_value("Registered business address", address_line(reg), ACCOUNT, "company.address"),
             _value("Address the business works from", address_line(phys), ACCOUNT,
                    "company.physical_address")],
            [_field(ACCOUNT_EDIT, f"company[physical_address][{k}]", _str(phys.get(k)))
             for k in ADDRESS_KEYS], dash="business"))
    return out


def _phone(acct: dict, company: dict) -> dict | None:
    comp = _dict(acct.get("company"))
    country = _str(acct.get("country"))
    values = []
    for where, v, source, path in (
            ("Business phone", comp.get("phone"), ACCOUNT, "company.phone"),
            ("Phone Stripe verified", _dict(acct.get("phone_verification")).get("number"),
             ACCOUNT, "phone_verification.number"),
            ("Company registration", company.get("phone_number"), COMPANY, "phone_number")):
        if _str(v):
            values.append(_value(where, v, source, path))
    if not values:
        return None
    fields = [_field(ACCOUNT_EDIT, "company[phone]", _str(comp.get("phone")), "Business phone")]
    if len({_digits(v["value"]) for v in values}) > 1:
        return _item("phone", "Contact", CHECK, "Your business phone is not the same everywhere",
                     "One of these may be an old number.", values, fields, dash="business",
                     same=True)
    code = DIAL.get(country)
    number = values[0]["value"]
    if code and number.startswith("+") and not _digits(number).startswith(code):
        return _item("phone", "Contact", CHECK,
                     f"Your business phone is not a {country} number",
                     f"The account is in {country} and the phone on file is from another "
                     "country. Nothing is wrong with that in itself; it is one of the things "
                     "a reviewer notices.", values, fields, dash="business")
    return _item("phone", "Contact", OK, "Your business phone is on file", values=values,
                 fields=fields)


def _registration(acct: dict, company: dict) -> list[dict]:
    comp = _dict(acct.get("company"))
    out = []
    if acct.get("business_type") in (None, "individual"):
        return out
    if comp.get("tax_id_provided") is False:
        out.append(_item("tax-id", "Business", FIX, "Your business tax ID is not on file",
                         "Stripe verifies the business with it.",
                         fields=[_field(ACCOUNT_EDIT, "company[tax_id]", "")], dash="business"))
    else:
        last4 = _str(comp.get("tax_id_last_4"))
        reg4 = _digits(_str(company.get("tax_id_number")))[-4:]
        if last4 and reg4 and last4 != reg4:
            out.append(_item(
                "tax-id", "Business", FIX,
                "The tax ID Stripe holds does not match your company registration",
                "The last four digits differ. One of the two is wrong.",
                [_value("Tax ID on the account, last 4", last4, ACCOUNT, "company.tax_id_last_4"),
                 _value("Company registration, last 4", reg4, COMPANY, "tax_id_number")],
                [_field(ACCOUNT_EDIT, "company[tax_id]", "")], dash="business"))
        elif comp.get("tax_id_provided"):
            out.append(_item("tax-id", "Business", OK, "Your business tax ID is on file"))
    a, b = _str(comp.get("registration_number")), _str(company.get("de_file_number"))
    if a and b and squash(a) != squash(b):
        out.append(_item(
            "registration-number", "Business", FIX,
            "Your company registration number is not the same everywhere", "",
            [_value("On the account", a, ACCOUNT, "company.registration_number"),
             _value("Company registration", b, COMPANY, "de_file_number")],
            [_field(ACCOUNT_EDIT, "company[registration_number]", a)], dash="business",
            same=True))
    ver = _dict(comp.get("verification"))
    status = _str(ver.get("status"))
    doc = _dict(ver.get("document"))
    if status and status != "verified":
        detail = _str(ver.get("details")) or _str(doc.get("details"))
        out.append(_item(
            "business-verification", "Business", FIX if status == "unverified" else CHECK,
            "Stripe has not verified your business" if status == "unverified"
            else "Stripe is still checking your business",
            detail or ("Stripe wants a registration document for the business."
                       if not doc.get("front") else ""), dash="business",
            doc={"route": ACCOUNT_EDIT, "args": {}, "field": "company[verification][document]",
                 "key": "company.verification.document"}))
    for flag, word in (("owners_provided", "owner"), ("directors_provided", "director"),
                       ("executives_provided", "executive")):
        if comp.get(flag) is False:
            out.append(_item(
                flag.replace("_", "-"), "People", FIX,
                f"Stripe has not been told the list of {word}s is complete",
                f"Until you confirm every {word} is listed, Stripe treats the list as "
                "unfinished.",
                fields=[_field(ACCOUNT_EDIT, f"company[{flag}]", "true",
                               f"Every {word} is listed (true)")], dash="business"))
    return out


def _public(acct: dict) -> list[dict]:
    bp = _dict(acct.get("business_profile"))
    out = []
    wanted = (("name", "business-name", "the name customers see"),
              ("url", "website", "a website"),
              ("product_description", "what-you-sell", "a description of what you sell"),
              ("mcc", "category", "a business category"),
              ("support_email", "support-email", "a customer support email"),
              ("support_phone", "support-phone", "a customer support phone"))
    missing = [(k, ident, words) for k, ident, words in wanted if not _str(bp.get(k))]
    for k, ident, words in missing:
        out.append(_item(ident, "Contact" if k.startswith("support") else "Business", FIX,
                         f"Your account has no {words.split(' ', 1)[1] if words.startswith(('a ', 'the ')) else words}",
                         "Stripe asks every business for this, and reviews it.",
                         fields=[_field(ACCOUNT_EDIT, f"business_profile[{k}]", "")],
                         dash="business"))
    desc = _str(bp.get("product_description"))
    if desc and len(desc) < 40:
        out.append(_item("what-you-sell", "Business", CHECK,
                         "Your description of what you sell is very short",
                         "A reviewer decides what kind of business this is from this text. "
                         "One or two full sentences: what you sell, to whom, and how they pay.",
                         [_value("What you sell", desc, ACCOUNT,
                                 "business_profile.product_description")],
                         [_field(ACCOUNT_EDIT, "business_profile[product_description]", desc)],
                         dash="business"))
    url = _str(bp.get("url"))
    if url and not url.lower().startswith(("https://", "http://")):
        out.append(_item("website", "Business", CHECK, "Your website has no https:// in front",
                         "", [_value("Website", url, ACCOUNT, "business_profile.url")],
                         [_field(ACCOUNT_EDIT, "business_profile[url]", url)], dash="business"))
    if acct.get("email_confirmed") is False:
        out.append(_item("email-confirmed", "Contact", FIX,
                         "Your account email is not confirmed",
                         "Stripe sent a confirmation link to it. Messages about the account "
                         "go to this address.",
                         [_value("Account email", _str(acct.get("email")), ACCOUNT, "email")],
                         dash="business"))
    if not _dict(acct.get("tos_acceptance")).get("date") and "tos_acceptance" in acct:
        out.append(_item("terms", "Business", FIX, "Stripe's terms are not accepted yet",
                         "Accepting them is done by you, in the Dashboard.", dash="status"))
    if not missing and not out:
        out.append(_item("public-details", "Business", OK,
                         "Your public business details are all on file",
                         values=[_value(plain.label(f"business_profile.{k}"), bp.get(k), ACCOUNT,
                                        f"business_profile.{k}") for k, _i, _w in wanted],
                         fields=[_field(ACCOUNT_EDIT, f"business_profile[{k}]", _str(bp.get(k)))
                                 for k, _i, _w in wanted]))
    return out


# -- the people ------------------------------------------------------------------

def _people(acct: dict, persons: list[dict], company: dict) -> list[dict]:
    out = []
    country = _str(acct.get("country"))
    if acct.get("business_type") == "individual":
        return out
    reps = [p for p in persons if _dict(p.get("relationship")).get("representative")]
    if not reps:
        out.append(_item("representative", "People", FIX,
                         "Nobody is named as the representative",
                         "Stripe wants exactly one person who answers for the account.",
                         dash="people"))
    elif len(reps) > 1:
        out.append(_item("representative", "People", CHECK,
                         f"{len(reps)} people are marked as the representative",
                         "Stripe expects one.",
                         [_value("Representative", plain.person_name(p), PERSONS, "data")
                          for p in reps], dash="people"))
    else:
        rep = reps[0]
        name = plain.person_name(rep)
        reg = _str(company.get("representative_name"))
        if reg and name and squash(reg) not in squash(name) and squash(name) not in squash(reg):
            out.append(_item("representative", "People", CHECK,
                             "The representative is not the same everywhere", "",
                             [_value("On the account", name, PERSONS, "data"),
                              _value("Company registration", reg, COMPANY,
                                     "representative_name")], dash="people", same=True))
        rc = _str(_dict(rep.get("address")).get("country"))
        if rc and country and rc != country:
            out.append(_item(
                "representative-country", "People", CHECK,
                f"Your representative lives in {rc}; the account is in {country}",
                "This is allowed for many businesses, and it is also something a review can "
                "stop on without telling you. If Stripe has ever mentioned the "
                "representative, this is the first thing to settle.",
                [_value(name or "Representative", address_line(rep.get("address")), PERSONS,
                        "data")], dash="people"))

    owned = 0.0
    for i, p in enumerate(persons):
        pid = _str(p.get("id"))
        name = plain.person_name(p) or "A person on the account"
        rel = _dict(p.get("relationship"))
        if isinstance(rel.get("percent_ownership"), (int, float)):
            owned += float(rel["percent_ownership"])
        addr = _dict(p.get("address"))
        def fld(n: str, value, label: str) -> dict:
            return _field(PERSON_EDIT, n, value, f"{name}: {label}", {"person": pid})

        # each gap with the fields that fill it; the address is one block, shown whole
        gaps = []
        fields: list[dict] = []
        if not _str(p.get("first_name")) or not _str(p.get("last_name")):
            gaps.append("full name")
            fields += [fld("first_name", _str(p.get("first_name")), "first name"),
                       fld("last_name", _str(p.get("last_name")), "last name")]
        dob = _dict(p.get("dob"))
        if not all(dob.get(k) for k in ("day", "month", "year")):
            gaps.append("date of birth")
            fields += [fld(f"dob[{k}]", dob.get(k) or "", f"date of birth, {k}")
                       for k in ("day", "month", "year")]
        missing_addr = [k for k in ADDRESS_NEEDED if not _str(addr.get(k))]
        gaps += [f"home address, {plain.ADDRESS_PART[k]}" for k in missing_addr]
        if missing_addr:
            fields += [fld(f"address[{k}]", _str(addr.get(k)), plain.LEAVES["address." + k])
                       for k in ADDRESS_KEYS]
        if not _str(p.get("email")):
            gaps.append("email")
            fields.append(fld("email", "", "email"))
        if not _str(p.get("phone")) and rel.get("representative"):
            gaps.append("phone")
            fields.append(fld("phone", "", "phone"))
        if p.get("id_number_provided") is False:
            gaps.append("government ID number")
            fields.append(fld("id_number", "", "government ID number"))
        if rel.get("representative") and not _str(rel.get("title")):
            gaps.append("job title")
            fields.append(fld("relationship[title]", "", "job title"))
        if not pid:
            fields = []
        ver = _dict(p.get("verification"))
        status = _str(ver.get("status"))
        if gaps:
            out.append(_item(f"person-{i}-gaps", "People", FIX,
                             f"{name}: {len(gaps)} thing{'s' if len(gaps) != 1 else ''} missing",
                             "Missing: " + ", ".join(gaps) + ".",
                             fields=fields, dash=f"person:{pid}" if pid else "people"))
        if status and status != "verified":
            code = _str(ver.get("details_code")) or _str(_dict(ver.get("document")).get("details_code"))
            detail = _str(ver.get("details")) or _str(_dict(ver.get("document")).get("details"))
            why = detail or (remedies.for_errors([code]).get("why", "") if code else "") \
                or "Stripe wants an identity document for this person."
            out.append(_item(f"person-{i}-identity", "People",
                             CHECK if status == "pending" else FIX,
                             f"{name}: identity {'being checked' if status == 'pending' else 'not verified'}",
                             why, dash=f"person:{pid}" if pid else "people",
                             doc={"route": PERSON_EDIT, "args": {"person": pid},
                                  "field": "verification[document]",
                                  "key": f"{pid}.verification.document"} if pid else None))
        elif not gaps:
            roles = [w for w in ("representative", "owner", "director", "executive")
                     if rel.get(w)]
            out.append(_item(f"person-{i}", "People", OK,
                             f"{name}: complete and verified",
                             ("Listed as " + ", ".join(roles) + ".") if roles else "",
                             [_value("Home address", address_line(addr), PERSONS,
                                     f"data[{i}].address")], fields))
    if owned > 100.5:
        out.append(_item("ownership", "People", FIX,
                         f"The owners' shares add up to {owned:g}%",
                         "They cannot add up to more than 100%.", dash="people"))
    comp = _dict(acct.get("company"))
    if comp.get("owners_provided") and persons \
            and not any(_dict(p.get("relationship")).get("owner") for p in persons) \
            and _str(comp.get("structure")) not in ("", "public_corporation", "public_company"):
        out.append(_item("owners", "People", CHECK,
                         "The owner list is marked complete, and nobody is listed as an owner",
                         "If someone owns 25% or more of the business, Stripe expects them here.",
                         dash="people"))
    return out


# -- the bank --------------------------------------------------------------------

def _bank(acct: dict, banks: list[dict], read: bool) -> list[dict]:
    out = []
    if not read:
        return out
    country, currency = _str(acct.get("country")), _str(acct.get("default_currency"))
    accounts = [b for b in banks if b.get("object") == "bank_account"]
    if not banks:
        return [_item("bank", "Bank", FIX, "No bank account is on file for payouts",
                      "Stripe has nowhere to send your money.", dash="bank")]
    for i, b in enumerate(accounts):
        bank = _str(b.get("bank_name")).title() or "Bank account"
        tail = f" ending {b['last4']}" if _str(b.get("last4")) else ""
        name = bank + tail
        status = _str(b.get("status"))
        req = _dict(b.get("requirements"))
        due = [x for k in ("past_due", "currently_due") for x in req.get(k) or []
               if isinstance(x, str)]
        if status in ("errored", "verification_failed", "tokenized_account_number_deactivated"):
            out.append(_item(f"bank-{i}-status", "Bank", FIX,
                             f"{name}: the bank rejected it",
                             "A payout to this account failed or its details could not be "
                             "verified. Check the numbers with your bank, or add the account "
                             "again.", [_value("Status", status, BANKS, f"data[{i}].status")],
                             dash="bank"))
        elif due:
            out.append(_item(f"bank-{i}-asks", "Bank", FIX,
                             f"{name}: Stripe asks for more about this account",
                             "Asked: " + ", ".join(plain.label(x) for x in due[:6]) + ".",
                             dash="bank"))
        elif _str(b.get("country")) and country and b["country"] != country:
            out.append(_item(f"bank-{i}-country", "Bank", CHECK,
                             f"{name} is in {b['country']}; the account is in {country}",
                             "Payouts to a bank in another country are slower and can be "
                             "refused.", dash="bank"))
        else:
            out.append(_item(f"bank-{i}", "Bank", OK, f"{name}: on file"
                             + (", verified" if status == "verified" else ""),
                             values=[_value("Currency", _str(b.get("currency")).upper(), BANKS,
                                            f"data[{i}].currency")]))
    if currency and accounts and not any(_str(b.get("currency")) == currency for b in banks):
        out.append(_item("bank-currency", "Bank", CHECK,
                         f"No bank account takes {currency.upper()}, your main currency",
                         "Stripe will convert every payout, at its rate.", dash="bank"))
    if acct.get("external_account_changes_disabled") is True:
        out.append(_item("bank-locked", "Bank", CHECK,
                         "Stripe has locked changes to your bank account",
                         "You cannot add or change a bank account until Stripe lifts this.",
                         dash="bank"))
    return out


# -- asked before -------------------------------------------------------------------

_CHECKABLE = ("company", "business_profile", "individual", "email", "business_type")
_ROLE = {"owners": "owner", "directors": "director", "executives": "executive",
         "representative": "representative"}


def _present(obj, dotted: str) -> bool:
    cur = obj
    for seg in dotted.split("."):
        if not isinstance(cur, dict):
            return False
        cur = cur.get(seg)
    return cur not in (None, "", [], {})


def _asked_before(acct: dict, persons: list[dict], shown: frozenset = frozenset()) -> dict | None:
    """Everything Stripe has ever asked this account for, checked again: a
    review that reopens goes back over the same list. A field in `shown` (asked
    for now, or already its own item) is counted but not listed again."""
    req = _dict(acct.get("requirements"))
    asked = [k for k in req.get("previously_due") or [] if isinstance(k, str)]
    if not asked:
        return None
    empty = []
    for key in asked:
        head, _, rest = key.partition(".")
        if head not in _ROLE and head not in _CHECKABLE:
            continue        # documents, people by id, settings Stripe fills itself
        if head in _ROLE:
            who = [p for p in persons if _dict(p.get("relationship")).get(_ROLE[head])]
            if who and rest and not all(_present(p, rest) or p.get(rest + "_provided")
                                        for p in who):
                empty.append(key)
            continue
        if not _present(acct, key) and not _present(acct, key + "_provided") \
                and not acct.get("company", {}).get(rest + "_provided"):
            empty.append(key)
    rest = [k for k in empty if plain_field(k) not in shown]
    if empty and not rest:
        return None         # each one is on the page already, under its own name
    if empty:
        also = len(empty) - len(rest)
        return _item("asked-before", "Business", FIX,
                     f"{len(empty)} of the {len(asked)} things Stripe asked for before "
                     f"{'is' if len(empty) == 1 else 'are'} empty now",
                     "Empty: " + ", ".join(plain.label(k) for k in rest[:12])
                     + ("…" if len(rest) > 12 else "") + "."
                     + (f" {also} more {'is' if also == 1 else 'are'} listed above." if also else ""),
                     fields=[_field(ACCOUNT_EDIT, plain_field(k), "") for k in rest
                             if k.partition(".")[0] not in _ROLE][:12], dash="business")
    return _item("asked-before", "Business", OK,
                 f"All {len(asked)} things Stripe has asked for so far are on file",
                 "A review that reopens goes back over this list. Nothing in it is empty.")


def _asked_now(item: dict, due: set) -> bool:
    """A missing field Stripe asks for now is shown as that ask, with its date."""
    names = [f["n"] for ed in item["edits"] for f in ed["fields"]]
    return item["state"] == FIX and bool(names) and all(n in due for n in names)


def plain_field(dotted: str) -> str:
    """`company.address.city` → `company[address][city]`."""
    head, *rest = dotted.split(".")
    return head + "".join(f"[{seg}]" for seg in rest)


# -- all of it -----------------------------------------------------------------------

def run(account, persons=None, banks=None, company=None, asked=None) -> dict:
    """The whole check-up. Any input may be None (that answer was not read):
    its checks are skipped, and `read` says so. `asked` holds the requirement
    keys Stripe asks for now: a missing field it names is that ask, so it is
    not said a second time here."""
    read = {"account": isinstance(account, dict), "persons": isinstance(persons, dict),
            "banks": isinstance(banks, dict), "company": isinstance(company, dict)}
    items: list[dict] = []
    if read["account"]:
        acct = account
        people = _items(persons)
        bank_list = _items(banks) if read["banks"] else _items(acct.get("external_accounts"))
        comp = _dict(company) if read["company"] else {}
        for found in (_legal_name(acct, bank_list, comp),):
            if found:
                items.append(found)
        items += _addresses(acct, comp)
        items += _registration(acct, comp)
        items += _public(acct)
        found = _phone(acct, comp)
        if found:
            items.append(found)
        if read["persons"]:
            items += _people(acct, people, comp)
        items += _bank(acct, bank_list, read["banks"] or "external_accounts" in acct)
        due = {plain_field(k) for k in asked or () if isinstance(k, str)}
        items = [it for it in items if not _asked_now(it, due)]
        shown = frozenset(due | {f["n"] for it in items if it["state"] == FIX
                                 for ed in it["edits"] for f in ed["fields"]})
        found = _asked_before(acct, people, shown)
        if found:
            items.append(found)
    seen: set[str] = set()
    unique = []
    for it in items:                      # one item per id: the first (most specific) wins
        if it["id"] not in seen:
            seen.add(it["id"])
            unique.append(it)
    unique.sort(key=lambda it: ORDER[it["state"]])
    return {"read": read, "items": unique,
            "counts": {s: sum(1 for it in unique if it["state"] == s) for s in ORDER}}
