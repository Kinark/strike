"""An account's standing in a few facts: what the panel leads with.

Pure: takes the bodies of reads the engine already holds and returns a small
summary. Nothing here calls Stripe or guesses — a fact is present only when
an answer carried it, and `read` says which answers were there to ask.

    standing.of(account, balance, paused, banner, risk) -> dict

Each input is a response body (dict) or None when that route has not been
read (or did not answer 200 live). The words come from Stripe's own fields:
`dashboard_account_status` is the Dashboard's status word, the banner is the
Dashboard's own banner text, the tasks are the risk status's open tasks.
"""
from __future__ import annotations

ACCOUNT = "GET /v1/account"
BALANCE = "GET /v1/balance"
PAUSED = "GET /ajax/banking/payouts_paused"
BANNER = "GET /v1/risk/ui/account_status_banner"
RISK = "GET /v1/risk/account_status"
SOURCES = (ACCOUNT, BALANCE, PAUSED, BANNER, RISK)

# The Dashboard's status words, graded. An unknown word is shown as it came
# and graded by the facts around it.
TONE = {"enabled": "ok", "complete": "ok", "active": "ok",
        "restricted_soon": "warn", "pending": "warn", "in_review": "warn",
        "restricted": "bad", "rejected": "bad", "disabled": "bad"}


def _str(v) -> str:
    return v if isinstance(v, str) else ""


def _dict(v) -> dict:
    return v if isinstance(v, dict) else {}


def _money(rows) -> list[dict]:
    """Stripe's balance rows → one amount per currency (minor units), in the
    order Stripe listed them."""
    out: dict[str, int] = {}
    for r in rows if isinstance(rows, list) else []:
        if isinstance(r, dict) and isinstance(r.get("amount"), int) \
                and isinstance(r.get("currency"), str):
            out[r["currency"]] = out.get(r["currency"], 0) + r["amount"]
    return [{"amount": a, "currency": c} for c, a in out.items()]


def _tasks(risk) -> list[dict]:
    rows = []
    for t in _dict(risk).get("tasks") or []:
        if not isinstance(t, dict):
            continue
        cta = _dict(t.get("cta"))
        body = _dict(t.get("body"))
        rows.append({
            "id": _str(t.get("id")),
            "due": t["due_date"] if isinstance(t.get("due_date"), int) else None,
            "action": _str(cta.get("text")),
            "template": _str(body.get("template")),
            "style": _str(t.get("banner_style")),
        })
    rows.sort(key=lambda r: (r["due"] is None, r["due"] or 0))
    return rows


def _banner(b) -> dict | None:
    ban = _dict(b).get("banner")
    if not isinstance(ban, dict):
        return None
    text = {k: _str(ban.get(k)) for k in ("title", "description", "type")}
    text["action"] = _str(_dict(ban.get("button")).get("text"))
    return text if text["title"] or text["description"] else None


def of(account, balance=None, paused=None, banner=None, risk=None) -> dict:
    acct = account if isinstance(account, dict) else None
    req = (acct or {}).get("requirements")
    req = req if isinstance(req, dict) else {}
    word = _str((acct or {}).get("dashboard_account_status"))
    disabled = _str(req.get("disabled_reason"))
    past_due = len(req.get("past_due") or [])
    due_now = len(req.get("currently_due") or [])
    deadline = req.get("current_deadline") if isinstance(req.get("current_deadline"), int) else None

    charges = (acct or {}).get("charges_enabled")
    payouts = (acct or {}).get("payouts_enabled")
    held = bool((paused or {}).get("paused")) if isinstance(paused, dict) else None

    if acct is None:
        tone = "unknown"
    elif word in TONE:
        tone = TONE[word]
    elif disabled or past_due or charges is False or payouts is False:
        tone = "bad"
    elif due_now or held:
        tone = "warn"
    else:
        tone = "ok"
    if not word and acct is not None:
        word = "restricted" if tone == "bad" else ("action needed" if tone == "warn" else "enabled")

    a = _dict(acct)
    bp = _dict(a.get("business_profile"))
    dash = _dict(_dict(a.get("settings")).get("dashboard"))
    name = _str(bp.get("name")) or _str(dash.get("display_name")) or _str(a.get("business_dba"))

    facts = []
    if isinstance(charges, bool):
        facts.append({"key": "charges", "label": "Charges", "on": charges, "note": ""})
    if isinstance(payouts, bool) or held is not None:
        on = bool(payouts) and not held
        note = "paused" if held else ("" if on else "off")
        facts.append({"key": "payouts", "label": "Payouts", "on": on, "note": note})

    return {
        "read": {"account": acct is not None, "balance": isinstance(balance, dict),
                 "paused": isinstance(paused, dict), "banner": isinstance(banner, dict),
                 "risk": isinstance(risk, dict)},
        "word": word,
        "tone": tone,
        "name": name,
        "country": _str((acct or {}).get("country")),
        "currency": _str((acct or {}).get("default_currency")),
        "facts": facts,
        "disabledReason": disabled,
        "pastDue": past_due,
        "dueNow": due_now,
        "deadline": deadline,
        "available": _money((balance or {}).get("available")) if isinstance(balance, dict) else [],
        "pending": _money((balance or {}).get("pending")) if isinstance(balance, dict) else [],
        "banner": _banner(banner),
        "tasks": _tasks(risk),
    }
