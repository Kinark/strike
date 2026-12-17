"""Stripe's field names in plain words.

Stripe names what it wants as dotted paths (`company.address.city`,
`person_….dob.day`, `business_profile.mcc`). The owner of a business does not
read paths. `label()` turns one into a few words; an exact entry wins, the
rest is composed from the parts, and a part nobody listed is read aloud as it
is (`foo_bar` → "foo bar"), so nothing is ever hidden behind a missing entry.

Also the sentence for a send that repeats one just made (`repeat_says`).

Pure; shared by the check-up, the asks and the review.
"""
from __future__ import annotations

import re

HEADS = {
    "company": "Business",
    "business_profile": "Public details",
    "individual": "You",
    "representative": "Representative",
    "owners": "Owners",
    "directors": "Directors",
    "executives": "Executives",
    "person": "Person",
    "settings": "Settings",
    "tos_acceptance": "Terms of service",
    "external_account": "Bank account",
    "documents": "Documents",
    "relationship": "Role",
}

EXACT = {
    "business_type": "Type of business",
    "business_dba": "Trading name",
    "email": "Account email",
    "external_account": "A bank account for payouts",
    "company.name": "Legal business name",
    "company.tax_id": "Business tax ID number",
    "company.phone": "Business phone",
    "company.owners_provided": "Confirmation that every owner is listed",
    "company.directors_provided": "Confirmation that every director is listed",
    "company.executives_provided": "Confirmation that every executive is listed",
    "company.registration_number": "Company registration number",
    "company.structure": "Legal structure of the business",
    "company.verification.document": "Business registration document",
    "company.verification.document.front": "Business registration document",
    "company.address": "Registered business address",
    "company.physical_address": "Address the business works from",
    "company.principal_place_of_business": "Main place of business",
    "business_profile.name": "Business name customers see",
    "business_profile.url": "Business website",
    "business_profile.mcc": "Business category",
    "business_profile.product_description": "Description of what you sell",
    "business_profile.support_email": "Customer support email",
    "business_profile.support_phone": "Customer support phone",
    "business_profile.support_url": "Customer support website",
    "business_profile.support_address": "Customer support address",
    "tos_acceptance.date": "Acceptance of Stripe's terms",
    "tos_acceptance.ip": "Acceptance of Stripe's terms",
    "settings.payments.statement_descriptor": "Name on customers' card statements",
    "settings.card_payments.statement_descriptor_prefix": "Short name on card statements",
    "settings.payouts.statement_descriptor": "Name on your bank statement for payouts",
    "settings.dashboard.display_name": "Name shown in the Dashboard",
    "documents.proof_of_address.files": "Proof of address document",
    "documents.company_license.files": "Company licence",
    "documents.bank_account_ownership_verification.files": "Proof that the bank account is yours",
    "default_account_holder_name": "Default name on bank accounts",
}

LEAVES = {
    "first_name": "first name",
    "last_name": "last name",
    "maiden_name": "previous name",
    "email": "email",
    "phone": "phone",
    "dob": "date of birth",
    "dob.day": "date of birth",
    "dob.month": "date of birth",
    "dob.year": "date of birth",
    "id_number": "government ID number",
    "ssn_last_4": "last 4 digits of the SSN",
    "nationality": "nationality",
    "address": "home address",
    "address.line1": "home address, street",
    "address.line2": "home address, second line",
    "address.city": "home address, city",
    "address.state": "home address, state or region",
    "address.postal_code": "home address, postal code",
    "address.country": "home address, country",
    "relationship.title": "job title",
    "relationship.representative": "role as representative",
    "relationship.owner": "role as owner",
    "relationship.director": "role as director",
    "relationship.executive": "role as executive",
    "relationship.percent_ownership": "share of ownership",
    "verification.document": "ID document",
    "verification.document.front": "ID document, front",
    "verification.document.back": "ID document, back",
    "verification.additional_document": "proof of address",
    "verification.additional_document.front": "proof of address",
    "verification.proof_of_liveness": "selfie check",
    "political_exposure": "political exposure declaration",
}

ADDRESS_PART = {"line1": "street", "line2": "second line", "city": "city",
                "state": "state or region", "postal_code": "postal code",
                "country": "country", "town": "town"}

_WORDS = {"id": "ID", "url": "URL", "mcc": "category code", "dba": "trading name",
          "ssn": "SSN", "vat": "VAT", "tos": "terms", "ip": "IP", "dob": "date of birth"}
PEOPLE = ("representative", "owners", "directors", "executives", "individual", "person")
_BRACKETS = re.compile(r"\[([^\]]*)\]")


def dotted(key: str) -> str:
    """`company[address][city]` → `company.address.city` (a dotted key stays)."""
    return _BRACKETS.sub(lambda m: "." + m.group(1), key).strip(".")


def _aloud(s: str) -> str:
    words = [_WORDS.get(w, w) for w in s.replace(".", " ").replace("_", " ").split()]
    return " ".join(words)


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:] if s else s


def label(key: str, who: str = "") -> str:
    """A field in a few words. `who` names the person a `person_…` key (or a
    key relative to a person, `dob.day`) is about; without it the key's own
    head is used."""
    k = dotted(key)
    if k in EXACT:
        return EXACT[k]
    head, _, rest = k.partition(".")
    if head.startswith("person_") or head in PEOPLE:
        owner = who or HEADS.get(head, "Person")
        return owner if not rest else f"{owner}: {LEAVES.get(rest) or _aloud(rest)}"
    if who and k in LEAVES:
        return f"{who}: {LEAVES[k]}"
    if not rest:
        return _cap(LEAVES.get(k) or _aloud(k))
    parent, _, leaf = k.rpartition(".")
    if parent in EXACT:
        return f"{EXACT[parent]}: {ADDRESS_PART.get(leaf) or _aloud(leaf)}"
    return f"{HEADS.get(head, _cap(_aloud(head)))}: {_aloud(rest)}"


def person_name(person: dict | None) -> str:
    if not isinstance(person, dict):
        return ""
    return " ".join(x for x in (person.get("first_name"), person.get("last_name"))
                    if isinstance(x, str) and x)


URGENCY = {
    "past_due": "Overdue",
    "currently_due": "Needed now",
    "eventually_due": "Needed later",
    "pending_verification": "Being checked by Stripe",
}


def ago(seconds: int) -> str:
    """How long ago, the way a person says it."""
    if seconds < 5:
        return "a moment ago"
    if seconds < 90:
        return f"{seconds} seconds ago"
    return f"{round(seconds / 60)} minutes ago"


_SAME = {"message": "this same message", "file": "this same file", "change": "exactly this"}
_TWICE = {"message": "Sending it again puts it in the case a second time.",
          "file": "Sending it again gives Stripe a second copy.",
          "change": "Sending it again sends the same thing a second time."}
_MAYBE = {"message": "Sending it again could put it in the case twice.",
          "file": "Sending it again could give Stripe a second copy.",
          "change": "Check your account again before sending it a second time."}


def repeat_says(state: str, what: str, seconds: int) -> str:
    """What to tell someone about to send what they just sent: `state` is
    what became of the first ("sent", "unknown": no answer came, "sending":
    still on its way), `what` is "message", "file" or "change"."""
    what = what if what in _SAME else "change"
    when = ago(seconds)
    if state == "sending":
        return (f"This is already on its way to Stripe: it left {when} and Stripe has "
                "not answered yet.")
    if state == "unknown":
        return (f"You sent {_SAME[what]} {when} and Stripe did not answer, so it may or "
                f"may not have arrived. {_MAYBE[what]}")
    return f"You sent {_SAME[what]} {when} and Stripe took it. {_TWICE[what]}"
