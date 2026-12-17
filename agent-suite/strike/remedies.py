"""What to do next: the usual cause of a finding or an error, and the steps
that lead to its fix.

Curated like the essentials: a step is a verb and an address an agent can
pass as written, every route named here exists in the catalog, and every rule
the attention scanner has is covered (both pinned by test). Advice, never
action: a step reads or looks; a write is named with dry_run=true, so calling
it as written shows it, and calling it without dry_run sends it. The causes are Stripe's published
meanings (the disabled_reason and requirement-error enums of the 2026-11-18
spec), said plainly.

Pure functions: no wire, no store.
"""
from __future__ import annotations

import json
import re

RISK = "GET /v1/risk/account_status"
CASE = "POST /ajax/support/create_case"
PAYOUTS_PAUSED = "GET /ajax/banking/payouts_paused"
BANKS = "GET /v1/accounts/{account}/external_accounts"
CAPS = "GET /v1/accounts/{account}/capabilities"
CAP = "GET /v1/accounts/{account}/capabilities/{capability}"
CAP_REQUEST = "POST /v1/accounts/{account}/capabilities/{capability}"
FILES = "POST /v1/files"
PERSONS = "GET /v1/accounts/{account}/persons"
USERS = "GET /ajax/users"
BALANCE = "GET /v1/balance"

# every route a step may name, for the test that pins them to the catalog
ROUTES = (RISK, CASE, PAYOUTS_PAUSED, BANKS, CAPS, CAP, CAP_REQUEST, FILES, PERSONS,
          USERS, BALANCE, "GET /v1/payouts/{payout}", "GET /v1/disputes/{dispute}",
          "POST /v1/disputes/{dispute}", "GET /v1/invoices/{invoice}",
          "GET /v1/subscriptions/{subscription_exposed_id}", "GET /v1/reviews/{review}")
# addresses `look` and `call` take besides routes
PLACES = ("requirements", "attention", "prepare")
MAX_IDS = 5         # owner ids a step names inline; the rest are counted


def look(at: str, why: str = "") -> dict:
    return {"verb": "look", "at": at, "why": why}


def read(route: str, why: str = "", fill: str = "") -> dict:
    """`fill`: the path parameter the finding's owner ids go into."""
    return {"verb": "call", "at": route, "why": why, "fill": fill}


def write(route: str, why: str = "", fill: str = "") -> dict:
    return {"verb": "write", "at": route, "why": why, "fill": fill}


PREPARE = {"verb": "call", "at": "prepare",
           "why": "fills what can be found and previews the writes; nothing is sent"}
REQUIREMENTS = look("requirements", "each item with its form field and where its value may be")
RISK_READ = read(RISK, "Stripe's open reviews and tasks on the account")
CASE_WRITE = write(CASE, "a support case reaches the people who decide")


def _advice(why: str, *steps: dict) -> dict:
    return {"why": why, "steps": list(steps)}


# -- disabled_reason: the published enums, account and capability -----------------

_RISK_REVIEW = _advice(
    "Stripe is reviewing the account; its open tasks say what it wants, and "
    "nothing in a form clears it.", RISK_READ, CASE_WRITE)
_REJECTED = _advice(
    "Stripe rejected it; only Stripe can reverse that, through support.",
    RISK_READ, CASE_WRITE)
_PLATFORM = _advice(
    "The Connect platform the account belongs to did this; the platform has to "
    "undo it.", RISK_READ)
DISABLED = {
    "requirements.past_due": _advice(
        "Required information is past due.", REQUIREMENTS, PREPARE),
    "requirements.fields_needed": _advice(
        "The capability needs more information.", REQUIREMENTS, PREPARE),
    "requirements.pending_verification": _advice(
        "Stripe is verifying what was sent; nothing to send while it does, unless "
        "a verification error appears.", REQUIREMENTS),
    "action_required.requested_capabilities": _advice(
        "A capability has to be requested before the account can work.",
        read(CAPS, "which capabilities are requested and active"),
        write(CAP_REQUEST, "requested=true asks for one")),
    "pending.onboarding": _advice(
        "The capability's onboarding is not finished: its requirements say what "
        "is missing.", REQUIREMENTS, read(CAP, "the capability's own requirements",
                                          fill="capability")),
    "pending.review": _advice(
        "Stripe is reviewing the capability; nothing to send unless it asks.",
        read(CAP, "the capability's status and requirements", fill="capability"), RISK_READ),
    "under_review": _RISK_REVIEW,
    "listed": _advice(
        "The account matched a restricted-party list and Stripe is reviewing it.",
        RISK_READ, CASE_WRITE),
    "rejected.incomplete_verification": _advice(
        "Stripe rejected it because verification was never completed.",
        REQUIREMENTS, RISK_READ, CASE_WRITE),
    "rejected.unsupported_business": _advice(
        "Stripe does not support this business for this capability.", CASE_WRITE),
    "paused.inactivity": _advice(
        "Paused for inactivity.", RISK_READ, CASE_WRITE),
    "rejected.inactivity": _advice(
        "Rejected for inactivity.", RISK_READ, CASE_WRITE),
    "platform_paused": _PLATFORM,
    "platform_disabled": _PLATFORM,
    "other": _advice(
        "Stripe gives no reason through the API; the risk status or support does.",
        RISK_READ, CASE_WRITE),
    # seen live on internal routes (2026-12-14), not in the published enums
    "risk_block": _advice(
        "Stripe's risk team blocked it; a review or support lifts it, no form does.",
        RISK_READ, CASE_WRITE),
}


def for_disabled(value: str) -> dict:
    value = (value or "").strip()
    if value in DISABLED:
        return DISABLED[value]
    if value.startswith("rejected.platform_"):
        return _PLATFORM
    if value.startswith("rejected."):
        return _REJECTED
    if value.startswith("compliance_disabled"):
        # `compliance_disabled_for:cps_…` names the compliance decision
        return _advice("A compliance decision disabled it; the risk status shows the open "
                       "review, and support can explain the decision.", RISK_READ, CASE_WRITE)
    return _advice("Stripe disabled it (" + (value or "no reason given") + ").",
                   REQUIREMENTS, RISK_READ)


# -- verification errors: the published code families --------------------------------

ERROR_FAMILIES = (
    ("verification_document_", "The document was refused (expired, unreadable, "
     "mismatched or the wrong kind); a new one is uploaded and its file_… id "
     "goes in the requirement's document field.",
     (REQUIREMENTS, write(FILES, 'files={"file": "/abs/path"} uploads it')),),
    ("verification_requires_additional_", "Stripe wants an additional document.",
     (REQUIREMENTS, write(FILES, 'files={"file": "/abs/path"} uploads it')),),
    ("verification_failed_", "What was submitted does not match official records "
     "(name, address, id number, tax id); correct it at the source of truth.",
     (REQUIREMENTS,)),
    ("verification_missing_", "Owners, directors or executives are missing.",
     (REQUIREMENTS, read(PERSONS, "who is on the account now")),),
    ("invalid_url", "The business website fails Stripe's checks (unreachable, "
     "incomplete policies, or not matching the business).",
     (REQUIREMENTS, PREPARE),),
    ("invalid_address", "The address is not accepted (a PO box, a registered agent, "
     "or a city, state and postal code that do not agree).", (REQUIREMENTS,),),
    ("invalid_street_address", "The street address is not accepted.", (REQUIREMENTS,),),
    ("invalid_tax_id", "The tax id is malformed or not valid.", (REQUIREMENTS,),),
    ("invalid_statement_descriptor", "The statement descriptor is refused "
     "(too long, denylisted, or not matching the business).", (REQUIREMENTS, PREPARE),),
    ("invalid_dob", "The date of birth is outside what Stripe accepts.", (REQUIREMENTS,),),
    ("invalid_", "A submitted value was refused.", (REQUIREMENTS,),),
)


def for_errors(codes: list[str]) -> dict:
    """Advice for a set of requirement-error codes. Each code counts for the
    first family it matches; the two families with most codes speak, the
    larger first, and their steps are merged."""
    counts: dict[int, int] = {}
    for c in codes:
        for i, (prefix, _why, _steps) in enumerate(ERROR_FAMILIES):
            if str(c).startswith(prefix):
                counts[i] = counts.get(i, 0) + 1
                break
    if not counts:
        return _advice("Stripe could not verify something already sent; each error names "
                       "the requirement and why.", REQUIREMENTS)
    top = sorted(counts, key=lambda i: (-counts[i], i))[:2]
    whys, steps, seen = [], [], set()
    for i in top:
        _prefix, why, fam_steps = ERROR_FAMILIES[i]
        whys.append(why if len(top) == 1 else f"{why} ({counts[i]})")
        for st in fam_steps:
            if (st["verb"], st["at"]) not in seen:
                seen.add((st["verb"], st["at"]))
                steps.append(st)
    return _advice(" Also: ".join(whys), *steps)


# -- everything else, by rule ---------------------------------------------------------

ENABLED = {
    "charges_enabled": _advice(
        "Stripe turned charges off; the disabled reason and the past-due "
        "requirements say why.", look("attention", 'grep="disabled reason|past due"'),
        REQUIREMENTS, RISK_READ),
    "payouts_enabled": _advice(
        "Stripe turned payouts off: past-due requirements, a review, or no "
        "usable bank account.", REQUIREMENTS,
        read(PAYOUTS_PAUSED, "whether Stripe paused payouts, and why"),
        read(BANKS, "a payout needs a bank account")),
    "details_submitted": _advice(
        "Onboarding was never finished.", REQUIREMENTS, PREPARE),
}

FLAGS = (
    (re.compile(r"payout|disabling_payouts"), _advice(
        "Stripe is holding payouts, most often for an open risk review or a past-due "
        "requirement: the risk status and the requirements say which.",
        read(PAYOUTS_PAUSED, "why, and until when"),
        REQUIREMENTS, RISK_READ)),
    (re.compile(r"negative_balance"), _advice(
        "The balance is negative: Stripe debits the bank account or holds payouts "
        "until it is covered.", read(BALANCE, "the balance by currency"),
        read(BANKS, "the account Stripe debits"))),
    (re.compile(r"email_bounced"), _advice(
        "Mail to the address on file bounces: Stripe's notices are not arriving.",
        read(USERS, "the team and their email addresses"))),
    (re.compile(r"charges|disabling_payments"), ENABLED["charges_enabled"]),
    (re.compile(r"under_review|in_remediation|restricted|suspended|rejected|blocked|"
                r"sanctioned|quarantined|delinquent|transition_out"), _RISK_REVIEW),
)

STATUS = {
    ("dispute", "needs_response"): _advice(
        "A dispute is waiting for evidence; an unanswered dispute is lost at its "
        "due date (evidence_details.due_by).",
        read("GET /v1/disputes/{dispute}", "the reason and the deadline", fill="dispute"),
        write("POST /v1/disputes/{dispute}", "evidence[…] answers it", fill="dispute")),
    ("dispute", "under_review"): _advice(
        "The bank is weighing the evidence; nothing to send.",
        read("GET /v1/disputes/{dispute}", "", fill="dispute")),
    ("payout", "failed"): _advice(
        "The payout did not land; its failure_code and Stripe's message (shown "
        "with the finding) say why.", read("GET /v1/payouts/{payout}", "failure_code and "
                                "failure_message", fill="payout"),
        read(BANKS, "the bank accounts on file")),
    ("bank_account", "errored"): _advice(
        "A payout to this bank account failed, so Stripe marked it errored; payouts "
        "to it stop until its details are fixed or another account is added.",
        read(BANKS, "the bank accounts on file and their status")),
    ("bank_account", "verification_failed"): _advice(
        "Stripe could not verify this bank account; payouts to it stop until it is "
        "replaced or verified.", read(BANKS, "the bank accounts on file and their status")),
    ("payout", "canceled"): _advice(
        "The payout was canceled.", read("GET /v1/payouts/{payout}", "", fill="payout")),
    ("invoice", "uncollectible"): _advice(
        "Marked uncollectible: the customer did not pay.",
        read("GET /v1/invoices/{invoice}", "", fill="invoice")),
    ("review", ""): _advice(
        "A payment is held for review.", read("GET /v1/reviews/{review}", "", fill="review")),
}
SUBSCRIPTION = _advice(
    "The subscription's payments are failing or incomplete.",
    read("GET /v1/subscriptions/{subscription_exposed_id}", "the latest invoice and "
         "its payment", fill="subscription_exposed_id"))
CAPABILITY = _advice(
    "The capability is not active; its own requirements say what it needs.",
    read(CAP, "its requirements and disabled_reason", fill="capability"), REQUIREMENTS)

HTTP = {
    403: _advice("This Dashboard login's role lacks the permission the route needs "
                 "(the route's card lists it); an admin can read it, or grant the role.",
                 read(USERS, "the team and their roles")),
    404: _advice("Not routed for this account (beta, Connect-platform-only or retired), "
                 "or, on an item route, no object with that id."),
    400: _advice("Stripe refused the request as sent; its error names the parameter."),
    500: _advice("Stripe failed on its side (a read is retried 3 times first). If it "
                 "keeps failing, the route is broken for this account.", CASE_WRITE),
}


def for_signal(sig: dict, route: str = "") -> dict:
    """{why, steps} for one finding (a grouped signal from signals.scan)."""
    rule = sig.get("rule") or ""
    label = (sig.get("label") or "").split(" · ")[0]
    key = (sig.get("path") or "").rsplit(".", 1)[-1].split("[", 1)[0]
    detail = sig.get("detail") or ""
    if rule == "sandbox" and sig.get("sev") != "critical":
        return _advice("Every object in this list is test-mode. The request went to the "
                       "live account, which can hold test objects of its own; if an "
                       "account read like GET /v1/account ever reads TEST, the session "
                       "itself is a sandbox's.",
                       look("GET /v1/account", "the account itself says live or test"))
    if rule == "sandbox":
        return _advice("The answer came from the sandbox; its values are test data, "
                       "whatever the request asked for.",
                       {"verb": "session", "at": "", "why": "which account and mode the "
                        "session is for"})
    if rule == "http":
        m = re.search(r"\((\d{3})\)|answered (\d{3})", label)
        code = int(next(g for g in m.groups() if g)) if m else (
            403 if label.startswith("Permission") else 404 if label.startswith("Not routed")
            else 0)
        a = HTTP.get(code) or HTTP[500]
        if code in (400, 404) and route:
            return _advice(a["why"], look(route, 'more="params" lists what it takes'))
        return a
    if rule == "graphql":
        return _advice("The gateway refused the operation, most often for a missing "
                       "$variable.", look(route, 'more="params" lists its $variables')
                       if route else REQUIREMENTS)
    if rule == "notice":
        return _advice("The Dashboard shows these as banners; most point at a "
                       "requirement or a review.", REQUIREMENTS, RISK_READ)
    if rule == "requirements" and detail and all(
            k.strip().startswith("interv_") for k in detail.split(", ")):
        return _advice("A risk review, not a form field: Stripe wants an answer through "
                       "the task it opened, or through support.", RISK_READ, CASE_WRITE)
    if rule in ("requirements", "deadline"):
        return _advice("Stripe needs this information; a past-due item disables "
                       "charges or payouts.", REQUIREMENTS, PREPARE)
    if rule == "disabled_reason":
        return for_disabled((sig.get("codes") or [detail])[0])
    if rule == "errors":
        return for_errors(sig.get("codes") or [])
    if rule == "enabled":
        return ENABLED.get(key) or _advice("A switch the account needs is off.", REQUIREMENTS)
    if rule == "flag":
        # the key, then the label the scanner named it with (a bare `paused`
        # under GET /ajax/banking/payouts_paused is labelled "Payouts paused")
        for text in (key, label.lower().replace(" ", "_")):
            for rx, a in FLAGS:
                if rx.search(text):
                    return a
        return _advice("A flag the account holder must not miss.", RISK_READ)
    if rule == "count":
        return _advice("Something is waiting; the object holding the count lists it.")
    if rule == "task":
        return _advice("Stripe opened a task on the account (usually a review); its "
                       "details are in the risk status, and it is answered there or "
                       "through support.", RISK_READ, REQUIREMENTS, CASE_WRITE)
    if rule == "status":
        obj = detail.split(" · ")[0]      # "payout · insufficient_funds: …"
        value = label.removeprefix("Status ").strip()
        if obj == "capability":
            return CAPABILITY
        if obj == "subscription":
            return SUBSCRIPTION
        a = STATUS.get((obj, value)) or STATUS.get((obj, ""))
        if a:
            return a
        if value in ("rejected", "suspended", "restricted", "restricted_soon", "blocked",
                     "under_review", "paused"):
            return _RISK_REVIEW
        if value in ("disabled", "inactive"):
            # a setting or feature Stripe switched off says why elsewhere
            return _advice(f"Stripe has {('the ' + obj) if obj else 'it'} switched off; "
                           "the open requirements or a risk review usually say why.",
                           REQUIREMENTS, RISK_READ)
        return _advice(f"The {obj or 'object'} is {value or 'in a state worth a look'}.")
    return _advice("")


# -- rendering --------------------------------------------------------------------------

def _owner_ids(sig: dict, fill: str) -> list[str]:
    owners = [o for o in sig.get("owners") or [] if isinstance(o, str) and o]
    if fill == "capability":
        return [o for o in owners if re.fullmatch(r"[a-z0-9_]+", o)]
    return [o for o in owners if "_" in o and " " not in o and "." not in o]


def render_step(step: dict, sig: dict | None = None) -> str:
    """One step as the text an agent passes on: `look "requirements"`,
    `call "GET /v1/payouts/{payout}" args={"payout": "po_1"}`."""
    verb, at = step["verb"], step["at"]
    if verb == "session":
        return "session"
    if verb == "look":
        return f'look "{at}"' + (f" {step['why']}" if step["why"].startswith("grep=") else "")
    text = f'call "{at}"'
    fill = step.get("fill") or ""
    ids = _owner_ids(sig or {}, fill) if fill else []
    if fill and len(ids) == 1:
        text += " args=" + json.dumps({fill: ids[0]})
    elif fill and ids:
        text += " each=" + json.dumps({fill: ids[:MAX_IDS]})
        if len(ids) > MAX_IDS:
            text += f" (+{len(ids) - MAX_IDS} more ids at the finding's paths)"
    if verb == "write":
        text += " dry_run=true"
    return text


def render(advice: dict, sig: dict | None = None, steps: int = 3) -> tuple[str, str]:
    """(why, next) as two short lines; `next` is "" when there is no step."""
    shown = advice["steps"][:steps]
    nxt = " · ".join(render_step(s, sig) for s in shown)
    return advice["why"], nxt


# -- errors a call answered with ---------------------------------------------------------

# both spellings gateways use: Variable "$x" … and Variable 'x' has …
GQL_VAR = re.compile(r"""Variable ["']\$?(\w+)["']""")


def stripe_error(body) -> dict:
    """The parts of a Stripe error an agent acts on: {message, code, param,
    type, variables} — empty strings where the answer has none. Reads the
    REST shape ({"error": {…}} or {"error": "…"}) and the GraphQL one
    ({"errors": [{message, extensions}]})."""
    out = {"message": "", "code": "", "param": "", "type": "", "variables": []}
    if not isinstance(body, dict):
        return out
    err = body.get("error")
    if isinstance(err, dict):
        for k in ("message", "code", "param", "type"):
            v = err.get(k)
            if isinstance(v, str):
                out[k] = v
    elif isinstance(err, str):
        out["message"] = err
    errs = body.get("errors")
    if isinstance(errs, list) and errs:
        first: dict = errs[0] if isinstance(errs[0], dict) else {"message": str(errs[0])}
        out["message"] = out["message"] or str(first.get("message") or "")
        ext = first.get("extensions")
        if isinstance(ext, dict):
            out["code"] = out["code"] or str(ext.get("code") or "")
        seen: list[str] = []
        for e in errs:
            for v in GQL_VAR.findall(str(e.get("message") if isinstance(e, dict) else e)):
                if v not in seen:
                    seen.append(v)
        out["variables"] = seen
    return out
