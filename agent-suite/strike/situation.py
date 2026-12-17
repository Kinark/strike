"""What is going on with the account, in plain words, and what to do next.

The Dashboard shows a status, a "required action" and a list of cases. Read
together they often say something none of them says alone: the required
action can only be answered by support and support is already answering "we
are reviewing"; a case is marked as waiting on the owner and nothing was
asked; a date is shown and nobody is bound by it; payments are still taken
while payouts are stopped. This module reads the answers the engine holds and
says those things, each with the facts it rests on and a next step.

    build(now, account_id, account, balance, paused, banner, risk,
          requirements, cases, checkup, details) -> dict

Every input is something another module already computed or a response body;
any of them may be None (not read). The output is what the panel draws:

    facts     the numbers and dates (also what the complaint letter is made of)
    headline  one sentence, a tone, and a line under it
    findings  what the record shows, most important first: a stamp, a title,
              what it means, the evidence, what to do, where to go
    asks      what Stripe asks for, in plain words, with how each is answered
    plan      the next steps, in order
    drafts    messages the owner can copy: nothing is sent from here

Pure. A finding states what the record shows and what that does to the owner.
It never claims to know why Stripe does it.
"""
from __future__ import annotations

import time

from . import plain, recourse, remedies, requirements as req_mod

DAY = 86400
ZERO_DECIMAL = {"BIF", "CLP", "DJF", "GNF", "JPY", "KMF", "KRW", "MGA", "PYG", "RWF",
                "UGX", "VND", "VUV", "XAF", "XOF", "XPF"}
STALL_DAYS = 14          # restricted this long with nothing to answer: go outside

ACCOUNT_EDIT = req_mod.ACCOUNT_ROUTE
UPLOAD = "POST /v1/files"


def _str(v) -> str:
    return v if isinstance(v, str) else ""


def _dict(v) -> dict:
    return v if isinstance(v, dict) else {}


def _list(v) -> list:
    return v if isinstance(v, list) else []


def day(ts) -> str:
    """A date as the owner's calendar has it (the engine runs on their machine)."""
    return time.strftime("%Y-%m-%d", time.localtime(ts)) if ts else ""


def days_between(a, b) -> int:
    return max(0, int((b - a) // DAY)) if a and b else 0


def money(rows) -> str:
    out = []
    for r in _list(rows):
        cur = _str(_dict(r).get("currency")).upper()
        amount = _dict(r).get("amount")
        if not cur or not isinstance(amount, (int, float)):
            continue
        out.append(f"{amount:,.0f} {cur}" if cur in ZERO_DECIMAL else f"{amount / 100:,.2f} {cur}")
    return " and ".join(out)


def _n(n: int, word: str, many: str = "") -> str:
    return f"{n} {word if n == 1 else (many or word + 's')}"


# a case's subject inside a sentence: the owner's own titles run to a line or more
SUBJECT_MAX = 40


def _short(text: str, limit: int = SUBJECT_MAX) -> str:
    """`text` cut at a word to `limit` characters, with an ellipsis when cut."""
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0] if " " in text[:limit] else text[:limit - 1]
    return cut.rstrip(" ,;:.—–-") + "…"


def _sum(*lists) -> list[dict]:
    total: dict[str, int] = {}
    for rows in lists:
        for r in _list(rows):
            r = _dict(r)
            if isinstance(r.get("amount"), int) and _str(r.get("currency")):
                total[r["currency"]] = total.get(r["currency"], 0) + r["amount"]
    return [{"amount": a, "currency": c} for c, a in total.items() if a]


def _balance(body) -> tuple[list[dict], list[dict]]:
    b = _dict(body)
    return _sum(b.get("available")), _sum(b.get("pending"))


# -- Stripe's own tasks -----------------------------------------------------------------

def tasks(risk) -> list[dict]:
    """The risk status's open tasks, each with what it would take to answer
    it. `supportOnly`: the task names no requirement and no form; its only
    instruction is to contact support."""
    out = []
    for t in _list(_dict(risk).get("tasks")):
        if not isinstance(t, dict):
            continue
        cta = _dict(t.get("cta"))
        body = _str(_dict(t.get("body")).get("template"))
        path = _str(t.get("resolution_path")).lower()
        link = _str(cta.get("link"))
        wants = [r for r in _list(t.get("requirements")) if r]
        support_only = not wants and (
            path == "support" or "contact" in _str(cta.get("text")).lower()
            or "support" in body.lower() or "/contact" in link)
        caps = []
        since = 0
        for c in _list(t.get("affected_capabilities")):
            c = _dict(c)
            if _str(c.get("capability")):
                caps.append({"what": c["capability"], "status": _str(c.get("status")),
                             "says": _str(c.get("description"))})
            if isinstance(c.get("date"), int) and (not since or c["date"] < since):
                since = c["date"]
        out.append({
            "id": _str(t.get("id")), "title": _str(t.get("header")), "says": body,
            "due": t["due_date"] if isinstance(t.get("due_date"), int) else 0,
            "since": since, "button": _str(cta.get("text")),
            "status": _str(t.get("resolution_status")), "wants": len(wants),
            "supportOnly": support_only, "blocks": caps,
            "eta": t["estimated_review_completion_date"]
            if isinstance(t.get("estimated_review_completion_date"), int) else 0,
        })
    out.sort(key=lambda x: (x["due"] == 0, x["due"]))
    return out


# -- what Stripe asks, in plain words ---------------------------------------------------

def asks(reqs: dict | None, persons, known=None) -> list[dict]:
    """Each requirement as one plain row: what, who, how urgent, and the one
    way it is answered (`form`, `upload`, `support`). `known` (route, field)
    -> bool says whether the route map carries that field (`mapped`); a field
    it lacks is sent all the same."""
    people = {p["id"]: plain.person_name(p) for p in _list(_dict(persons).get("data"))
              if isinstance(p, dict) and _str(p.get("id"))}
    out = []
    for row in _list(_dict(reqs).get("rows")):
        t = row["target"]
        key = row["key"]
        who = ""
        if t["what"] == "person":
            who = people.get(_str(t["args"].get("person")), "") or "A person on the account"
        how, field = "form", t.get("field")
        if t.get("intervention"):
            how = "support"
        elif "document" in key or key.startswith("documents.") or key.endswith(".files"):
            how = "upload"
        label = "A review by Stripe" if how == "support" else plain.label(key, who)
        errors = [e for e in row["errors"] if e.get("code") or e.get("reason")]
        why = ""
        if errors:
            why = _str(errors[0].get("reason")) \
                or remedies.for_errors([_str(e.get("code")) for e in errors]).get("why", "")
        out.append({
            "key": key, "label": label, "who": who, "urgency": row["urgency"],
            "urgencyWords": plain.URGENCY.get(row["urgency"], row["urgency"]),
            "future": row["future"], "deadline": row["deadline"] or 0, "how": how,
            "refused": why, "route": t["route"], "args": t["args"], "field": field,
            "ask": _str(t.get("ask")).replace("_", " "),
            "purpose": req_mod.upload_purpose(key) if how == "upload" else "",
            "mapped": bool(not field or not known or known(t["route"], field)),
            "dash": (f"person:{t['args']['person']}" if t["what"] == "person"
                     else "status" if how == "support" else "business"),
        })
    return out


def _keep_lines(account_id: str, name: str, payouts_off: bool, since: int, held: str,
                support_only: bool, all_on_file: bool, today: str,
                marked_here: bool = False, marked: list[str] | None = None) -> list[str]:
    """The one message for the one case the owner keeps. `marked` names the other
    open cases shown as waiting on the owner with nothing asked: they are said here,
    in one line, so that nothing has to be written in them."""
    out = [f"I am writing about account {account_id}" + (f" ({name})." if name else "."), ""]
    if payouts_off:
        out.append("Payouts have been stopped" + (f" since {day(since)}" if since else "")
                   + (f", and {held} is held." if held else "."))
    if support_only:
        out.append("The required action shown on my account asks for no document and no "
                   "information; it says only to contact support.")
    if all_on_file:
        out.append(f"I checked everything on file on {today}: nothing Stripe has asked "
                   "for is missing.")
    if marked_here:
        out.append("This case is shown as waiting on me, though your last message here "
                   "asked me for nothing.")
    if marked:
        many = len(marked) > 1
        names = marked[0] if not many else ", ".join(marked[:-1]) + " and " + marked[-1]
        out.append(f"My {'cases' if many else 'case'} {names} {'are' if many else 'is'} "
                   f"{'also ' if marked_here else ''}shown as waiting on me, though nothing "
                   f"was asked in {'them' if many else 'it'}. Everything is in this case now.")
    out += ["",
            "Please answer these in one message:",
            "1. The complete list of anything still required from me.",
            "2. Which team is deciding this, and the date by which it will decide.",
            "3. The reason my funds are held and the term of the agreement relied on.",
            "",
            "This is the only case I will write in. Please do not close it without an "
            "answer to the three points above."]
    return out


# -- findings ----------------------------------------------------------------------------

def _finding(ident: str, stamp: str, tone: str, title: str, what: str,
             evidence: list[str] | None = None, do: list[str] | None = None,
             to: str = "", to_text: str = "") -> dict:
    return {"id": ident, "stamp": stamp, "tone": tone, "title": title, "what": what,
            "evidence": [e for e in evidence or [] if e], "do": [d for d in do or [] if d],
            "to": to, "toText": to_text}


def build(now: float, account_id: str, account=None, balance=None, paused=None,
          banner=None, risk=None, requirements: dict | None = None,
          cases: dict | None = None, checkup: dict | None = None, persons=None,
          known=None) -> dict:
    acct = account if isinstance(account, dict) else None
    a = acct or {}
    req = _dict(a.get("requirements"))
    charges_on = a.get("charges_enabled") is True
    held_flag = _dict(paused).get("paused") is True
    payouts_off = acct is not None and (a.get("payouts_enabled") is False or held_flag)
    disabled = _str(req.get("disabled_reason"))
    word = _str(a.get("dashboard_account_status"))
    restricted = bool(disabled) or word in ("restricted", "rejected", "disabled") or payouts_off \
        or (acct is not None and a.get("charges_enabled") is False)

    task_rows = tasks(risk)
    support_only = [t for t in task_rows if t["supportOnly"]]
    ask_rows = asks(requirements, persons, known=known)
    current = [r for r in ask_rows if not r["future"]
               and r["urgency"] in ("past_due", "currently_due")]
    doable = [r for r in current if r["how"] != "support"]
    review_asks = [r for r in current if r["how"] == "support"]

    available, pending = _balance(balance)
    held = _sum(available, pending) if payouts_off else []
    blocked_since = min((t["since"] or t["due"] for t in task_rows
                         if any(b["what"] == "payouts" for b in t["blocks"])
                         and (t["since"] or t["due"])), default=0) if payouts_off else 0
    last_payout = a.get("last_payout_at") if isinstance(a.get("last_payout_at"), int) else 0
    deadline = req.get("current_deadline") if isinstance(req.get("current_deadline"), int) else 0
    # how long no money has moved: the last payout that arrived, when that is
    # earlier than the date Stripe puts on its own pause
    dry_since = last_payout if payouts_off and last_payout \
        and (not blocked_since or last_payout < blocked_since) else blocked_since
    blocked_days = days_between(dry_since, now)

    ov = _dict(_dict(cases).get("overall"))
    cases_read = bool(_dict(cases).get("read"))
    counts = _dict(_dict(checkup).get("counts"))
    to_fix, to_check = counts.get("fix", 0), counts.get("check", 0)
    checked = bool(_dict(_dict(checkup).get("read")).get("account"))
    asked_before = len([k for k in _list(req.get("previously_due")) if isinstance(k, str)])

    bp = _dict(a.get("business_profile"))
    name = _str(bp.get("name")) or _str(_dict(a.get("company")).get("name")) \
        or _str(a.get("business_dba"))
    facts = {
        "now": int(now), "account": account_id, "name": name,
        "country": _str(a.get("country")),
        "state": _str(_dict(_dict(a.get("company")).get("address")).get("state")),
        "chargesOn": charges_on, "payoutsOff": payouts_off, "restricted": restricted,
        "word": word, "disabledReason": disabled,
        "available": available, "pending": pending, "held": held,
        "blockedSince": blocked_since, "drySince": dry_since, "blockedDays": blocked_days,
        "lastPayout": last_payout, "deadline": deadline,
        "supportOnly": bool(support_only or review_asks),
        "asksOpen": len(doable), "checked": checked, "toFix": to_fix, "toCheck": to_check,
        "askedBefore": asked_before,
        "cases": {"read": cases_read, "total": ov.get("total", 0), "open": ov.get("open", 0),
                  "related": ov.get("related", 0), "since": ov.get("since", 0),
                  "holds": ov.get("holds", 0), "replies": ov.get("replies", 0),
                  "closedOnYou": ov.get("closedOnYou", 0),
                  "unasked": len(_list(ov.get("unasked"))),
                  "unanswered": ov.get("unanswered", 0),
                  "longestWait": ov.get("longestWait", 0), "loop": bool(ov.get("loop")),
                  "escalated": len(_list(ov.get("escalated"))),
                  "escalatedDays": ov.get("escalatedDays", 0), "hands": ov.get("hands", 0),
                  "keep": _str(ov.get("keep"))},
    }
    fc = facts["cases"]
    held_words = money(held)

    found: list[dict] = []

    # 1. payments in, nothing out
    if charges_on and payouts_off:
        found.append(_finding(
            "selling-not-paid", "Money held", "bad",
            "Stripe is still taking your customers' payments and is not paying you",
            "Payouts to your bank are stopped. Payments are not: every sale you make "
            "through Stripe from now on goes into a balance you cannot withdraw."
            " Stripe can stop refunds along with payouts: if a refund you issue fails, "
            "that is why.",
            [f"Taking payments: on. Payouts: {'paused' if held_flag else 'off'}"
             + (f"; Stripe dates the pause {day(blocked_since)}." if blocked_since else "."),
             f"Last payout that reached you: {day(last_payout)}, "
             f"{_n(days_between(last_payout, now), 'day')} ago." if last_payout else "",
             f"Held right now: {held_words}." if held_words else ""],
            ["If you can take payments another way, send new sales there until payouts are "
             "back. It does not affect your case, and it stops the held amount from growing.",
             "Do not refund customers from your own pocket for sales Stripe is holding "
             "without writing down which ones: you will want that list."]))
    elif payouts_off:
        found.append(_finding(
            "payouts-off", "Money held", "bad", "Payouts to your bank are stopped",
            "Stripe is not sending you money.",
            [f"Stripe dates the pause {day(blocked_since)}." if blocked_since else "",
             f"Last payout that reached you: {day(last_payout)}." if last_payout else "",
             f"Held right now: {held_words}." if held_words else ""]))
    elif acct is not None and a.get("charges_enabled") is False:
        found.append(_finding(
            "charges-off", "Blocked", "bad", "You cannot take payments",
            remedies.for_disabled(disabled).get("why", "") if disabled
            else "Stripe has turned payments off for this account."))

    # 2. the "required action" that is not an action
    if support_only or review_asks:
        t = support_only[0] if support_only else None
        open_cases = fc["open"]
        said = f"“{t['says']}”" if t and t["says"] else "“Contact support”"
        found.append(_finding(
            "nothing-to-do", "Not yours to do", "bad",
            "The “required action” Stripe shows cannot be done by you",
            f"Stripe lists a required action on your account. It asks for no document and "
            f"no information. All it says is {said}. "
            + (f"You already did: {_n(open_cases, 'case is', 'cases are')} open. "
               if open_cases else "")
            + "It stays “due” until Stripe decides, whatever you send. It is Stripe's "
              "task with your name on it.",
            [f"Stripe's own status for it: “{t['status']}”, with nothing listed as requested."
             if t and t["status"] else "",
             f"Shown with the date {day(t['due'])}." if t and t["due"] else "",
             f"Open cases about this account: {open_cases}." if cases_read else
             "Your support cases have not been read yet."],
            ["Do not open another case for it: a new case starts at the back of a new queue.",
             "Answer it once, in the case you keep (see “Talking to Stripe”), and file a "
             "formal complaint, which has a deadline support cases do not have."],
            "outside", "Where to complain"))

    # 3. the date
    when = (support_only[0]["due"] if support_only and support_only[0]["due"] else deadline)
    if when and restricted:
        past = when <= now
        found.append(_finding(
            "their-date", "Their date", "warn",
            f"The date Stripe shows ({day(when)}) binds you, not Stripe",
            (("That date has passed. It was the day Stripe applied the restriction. "
              if support_only and support_only[0]["since"] == when
              else "That date has passed. ")
             if past else "That is the day Stripe may restrict the account further. ")
            + "It is not a date by which Stripe will answer, review or release anything: "
              "nothing on your account commits Stripe to a date at all."
            + (" Stripe gives no estimate for when its review ends."
               if any(t["supportOnly"] and not t["eta"] for t in task_rows) else ""),
            [f"{_n(days_between(when, now), 'day')} since that date." if past else
             f"{_n(days_between(now, when), 'day')} from now."],
            ["Do not wait for a date. The only dates Stripe has published for itself are "
             "the ones in its formal complaints process."],
            "outside", "Stripe's own deadlines"))

    # 4. the loop
    if fc["loop"]:
        share = f"{fc['holds']} of Stripe's {fc['replies']} replies"
        found.append(_finding(
            "support-loop", "Loop", "bad", "You are in a support loop",
            f"{share} say only that someone is reviewing it and will be in touch. They ask "
            "you for nothing, answer nothing and give no date. A reply like that keeps the "
            "case looking attended to while nothing moves, and every new case you open "
            "starts the same script from the top.",
            [f"{_n(fc['related'], 'case')} since {day(fc['since'])}; {fc['open']} still open.",
             f"You wrote {fc['unanswered']} message{'s' if fc['unanswered'] != 1 else ''} "
             f"that nobody has answered; the oldest is {_n(fc['longestWait'], 'day')} old."
             if fc["unanswered"] else "",
             f"{_n(fc['closedOnYou'], 'time')} a case was closed without an answer and you "
             "had to reopen it." if fc["closedOnYou"] else "",
             f"At least {fc['hands']} different names signed Stripe's replies."
             if fc["hands"] >= 3 else ""],
            ["Stop opening cases. Keep one, the one where a person last gave a real answer.",
             "Write there once, with everything in one message, and ask for one thing: the "
             "full list of what is still needed.",
             "Then take it outside support. A loop does not end from inside it."],
            "cases", "See the cases"))
    elif cases_read and fc["holds"] >= 2:
        found.append(_finding(
            "holding-replies", "Stalling", "warn",
            f"{fc['holds']} of Stripe's replies say only “we are reviewing”",
            "They ask you for nothing and give no date.", [], [], "cases", "See the cases"))

    # 5. waiting on you, unasked
    if fc["unasked"]:
        n = fc["unasked"]
        found.append(_finding(
            "blamed", "Marked on you", "bad",
            f"{_n(n, 'case is', 'cases are')} marked “waiting on you”, and nothing was asked",
            "Stripe's last message there asked you for nothing, yet the case's status is "
            "“action required”. On Stripe's side that reads as if the delay were "
            "yours, and a case waiting on the customer can be closed for silence.",
            ["Status, as Stripe's support center records it: action required.",
             "Stripe's last message in each: no question, no request."],
            ["Nothing to send there. The one message you write in the case you keep "
             "says so, and so does the formal complaint."],
            "cases", "Review and send"))

    # 6. escalation
    if fc["escalated"] and fc["escalatedDays"] >= 3:
        found.append(_finding(
            "escalation", "Escalated", "warn",
            f"“Escalated” {_n(fc['escalatedDays'], 'day')} ago. Nothing has changed since",
            "Stripe's replies say your case was escalated or passed to another team. "
            "Nothing you can see is different: the same restriction, the same status, no "
            "date. “Escalated” is a word in a reply; it is not a deadline, and it "
            "gives you no one to hold to it.",
            [f"{_n(fc['escalated'], 'open case')} mention an escalation or another team."],
            ["Ask, in the case you keep: which team has it, and by what date will it "
             "answer? If there is no date, that is your answer."],
            "cases", "See the cases"))

    # 7. one problem at a time
    if restricted and asked_before >= 5:
        found.append(_finding(
            "one-at-a-time", "One at a time", "warn",
            "A review names one problem at a time. Check them all now",
            "A review tells you one thing that is wrong. You fix it, go back in the queue, "
            "and wait to hear the next one. You do not have to wait to be told: "
            "everything Stripe holds about you can be compared with itself today."
            + (f" The check-up found {_n(to_fix + to_check, 'thing')} a review could stop "
               "on next." if checked and (to_fix + to_check) else
               " The check-up found nothing left to stop on." if checked else ""),
            [f"Stripe's record lists {asked_before} pieces of information it has required "
             "from this account so far.",
             f"To fix: {to_fix}. Worth checking: {to_check}." if checked else
             "The check-up has not run yet."],
            ["Go through the check-up once and settle every item, so there is no “next "
             "thing” left to name."],
            "fix", "Open the check-up"))
    elif checked and (to_fix or to_check):
        found.append(_finding(
            "to-fix", "Fix", "warn" if to_fix else "quiet",
            f"{_n(to_fix + to_check, 'thing')} in your information to settle",
            "The same facts are held in several places on your account. These do not "
            "agree, or are missing.",
            [f"To fix: {to_fix}. Worth checking: {to_check}."], [], "fix",
            "Open the check-up"))

    # 8. what can be answered now
    if doable:
        late = sum(1 for r in doable if r["urgency"] == "past_due")
        found.append(_finding(
            "asks", "Asked of you", "bad" if late else "warn",
            f"Stripe asks for {_n(len(doable), 'thing')} you can answer now",
            "These are real requests: each has a field or a document that answers it."
            + (f" {late} {'is' if late == 1 else 'are'} overdue." if late else ""),
            [r["label"] for r in doable[:6]]
            + ([f"and {len(doable) - 6} more"] if len(doable) > 6 else []),
            ["Answer all of them in one sitting."], "fix", "Answer them"))

    if acct is not None and not found:
        found.append(_finding(
            "clear", "Clear", "ok", "Nothing is holding your account",
            "Payments and payouts are on, Stripe asks for nothing, and your information "
            "agrees with itself."))

    # -- headline ---------------------------------------------------------------------
    if acct is None:
        head = {"tone": "unknown", "title": "Not checked yet",
                "sub": "Nothing has been read. Checking takes about a minute and changes "
                       "nothing on your account."}
    elif charges_on and payouts_off:
        head = {"tone": "bad", "title": "Payouts stopped",
                "sub": " ".join(x for x in (
                    "Stripe still takes your sales, and no payout has reached you for "
                    f"{_n(blocked_days, 'day')}." if blocked_days else
                    "Stripe still takes your sales and is not paying them out.",
                    f"{held_words} is held." if held_words else "",
                    # what to answer is the plan's first step, with the full count
                    "Nothing Stripe asks for can be answered with a form."
                    if facts["supportOnly"] and not doable and not to_fix else "")
                    if x)}
    elif restricted:
        head = {"tone": "bad", "title": "Account restricted",
                "sub": remedies.for_disabled(disabled).get("why", "") if disabled else ""}
    elif doable or to_fix:
        head = {"tone": "warn", "title": "Things to settle",
                "sub": f"Your account works. {_n(len(doable) + to_fix, 'thing')} to deal "
                       "with before they become a restriction."}
    else:
        head = {"tone": "ok", "title": "In good standing",
                "sub": "Payments and payouts are on, and Stripe asks for nothing."}

    # -- the plan ----------------------------------------------------------------------
    # What to do, in the order a newcomer should do it: answer what Stripe asks (the
    # only thing that can unblock the account), fix what does not match (before the
    # next review stops on it), write to Stripe once (after, so the message can say
    # nothing is missing), then complain formally when support is stuck. Taking sales
    # elsewhere is not a step in that order: it runs alongside ("meanwhile").
    # The owner reads each step as a tile: a short name, then a caption that has to
    # make sense to someone who has seen nothing else (what it is, what it is for,
    # the counts in a sentence). `body` is the step in a sentence, for agents. `at` names the
    # section of the page `to` that the tile opens on.
    plan = []
    settle = len(doable) + to_fix
    stuck = restricted and (fc["loop"] or facts["supportOnly"] or blocked_days >= STALL_DAYS)

    def step(ident: str, title: str, caption: str, body: str, to: str = "",
             at: str = "", to_text: str = "", done: bool = False,
             meanwhile: bool = False) -> dict:
        return {"id": ident, "title": title, "caption": caption,
                "body": body, "to": to, "at": at, "toText": to_text, "done": done,
                "meanwhile": meanwhile}

    if acct is not None:
        one_by_one = restricted and asked_before >= 5
        if doable:
            n = len(doable)
            late = sum(1 for r in doable if r["urgency"] == "past_due")
            plan.append(step(
                "asks", "Stripe's requests",
                f"Stripe is waiting for {_n(n, 'thing')} from you: "
                + "; ".join(_str(r.get("label")) for r in doable[:2])
                + (f"; and {n - 2} more" if n > 2 else "") + "."
                + (f" {late} {'is' if late == 1 else 'are'} past Stripe's date."
                   if late else ""),
                f"Stripe asks for {_n(n, 'thing')} you can answer now"
                + (f", {late} past its date." if late else ".")
                + (" A review names one problem at a time: answer them all at once."
                   if one_by_one else ""),
                "fix", "asks", "Answer it" if n == 1 else "Answer them"))
        if to_fix:
            plan.append(step(
                "fix", "Your information",
                f"{_n(to_fix, 'thing is', 'things are')} missing, or written differently "
                "in different places. Fix " + ("it" if to_fix == 1 else "them")
                + " before a review stops on " + ("it." if to_fix == 1 else "them."),
                f"{_n(to_fix, 'thing')} in your information {'is' if to_fix == 1 else 'are'} "
                "missing or disagree with each other. Fix them before a review stops on "
                "them." + (f" {to_check} more worth a look." if to_check else ""),
                "fix", "to-fix", "Fix it" if to_fix == 1 else "Fix them"))
        if not settle:
            plan.append(step(
                "fix", "Your information",
                ("Nothing is missing or mismatched"
                 + (f"; {to_check} worth a look" if to_check else "")) if checked else
                "Not checked yet",
                "Nothing is missing and nothing disagrees." if checked else
                "Run the check-up first.",
                "fix", "", "See it", done=checked))
        if cases_read and fc["open"]:
            n, o = fc["unasked"], fc["open"]
            # the tile names the one case and says what becomes of the others: a
            # question Stripe asked in one of them is still answered there. What
            # the message asks is on the page the tile opens, in the message itself
            listed = [c for c in _list(_dict(cases).get("cases")) if isinstance(c, dict)]
            kept = next((c for c in listed if c.get("id") == fc["keep"]), None)
            where = f"“{_short(_str(kept.get('subject')))}”" if kept else ""
            asked = [c for c in listed if c.get("open") and c.get("pendingAsk")
                     and c.get("id") != fc["keep"]]
            others = "your other open case" if o == 2 else f"your other {o - 1} open cases"
            plan.append(step(
                "cases", "Message to Stripe",
                ((f"One message, ready to send, in one case: {where}. " if where else
                  "One message, ready to send, in one case. ")
                 + (f"Stripe asked you something in "
                    f"{others if o == 2 else f'{len(asked)} of {others}'}: answer "
                    f"that there. Write nothing else in {'it' if o == 2 else 'them'}, "
                    "and open no new one." if asked else
                    f"Leave {others} as {'it is' if o == 2 else 'they are'}, and open "
                    "no new one.")
                 if o > 1 else
                 "One message, ready to send in your open case"
                 + (f", {where}" if where else "") + ". Open no new one.")
                + (" Do the earlier steps first." if settle else ""),
                " ".join(x for x in (
                    f"{fc['holds']} of Stripe's {fc['replies']} replies only say "
                    "“we are reviewing”." if fc["loop"] else "",
                    ("After the steps above, write" if settle else "Write")
                    + (f" one message, in one case of your {o} open ones, and leave the "
                       "others alone." if o > 1 else " one message in your open case."),
                    "It is drafted" + (f", and it says that {_n(n, 'case is', 'cases are')} "
                                       "marked as waiting on you though nothing was asked."
                                       if n else ".")) if x),
                "cases", "", "Review and send"))
        if stuck:
            within = recourse.answer_within(facts["country"], facts["state"])
            t = support_only[0] if support_only else None
            when = t["due"] if t and t["due"] else deadline
            plan.append(step(
                "outside", "Formal complaint",
                "Support has no deadline to answer you. A formal complaint does: Stripe "
                f"answers within {within} in most cases. The letter is ready to copy.",
                " ".join(x for x in (
                    "What Stripe lists as required is its own review: nothing you send "
                    "answers it" + (f", and its date ({day(when)}) binds you, not Stripe."
                                    if when else ".") if facts["supportOnly"] else "",
                    f"“Escalated” {_n(fc['escalatedDays'], 'day')} ago, and nothing has "
                    "changed." if fc["escalated"] and fc["escalatedDays"] >= 3 else "",
                    f"A formal complaint has a deadline a support case does not: Stripe "
                    f"answers within {within} in most cases. It is drafted, with the "
                    "regulator for your account's country.") if x),
                "outside", "", "Get the letter"))
        if charges_on and payouts_off:
            plan.append(step(
                "sales", "Meanwhile",
                "Every sale through Stripe adds to what is held. If you can, take new "
                "payments another way.",
                "Every sale through Stripe now adds to what is held. Take new payments "
                "another way while payouts are stopped, if you can.", meanwhile=True))

    # -- drafts -------------------------------------------------------------------------
    today = day(now)
    open_cases = [c for c in _list(_dict(cases).get("cases")) if isinstance(c, dict)]
    blamed = set(_list(ov.get("unasked")))
    drafts = {
        "keep": "\n".join(_keep_lines(
            account_id, name, payouts_off, blocked_since, held_words, facts["supportOnly"],
            checked and not doable, today, fc["keep"] in blamed,
            [f"“{_str(c.get('subject'))}” (opened {day(c.get('created') or 0)})"
             for c in sorted(open_cases, key=lambda c: c.get("created") or 0)
             if c.get("id") in blamed and c.get("id") != fc["keep"]])),
    }

    return {"read": {"account": acct is not None, "balance": isinstance(balance, dict),
                     "risk": isinstance(risk, dict), "cases": cases_read,
                     "checkup": checked, "banner": isinstance(banner, dict)},
            "facts": facts, "headline": head, "findings": found, "tasks": task_rows,
            "asks": ask_rows, "plan": plan, "drafts": drafts}
