"""Support cases, read for what they show about the wait.

The Dashboard lists a case as one line with a status. The record behind it
says more: who wrote last, how many of Stripe's replies only say that someone
is looking, whether a case was closed with a question still open, whether it
is marked as waiting on the owner although nothing was asked. This module
reads that record and counts.

Pure: it takes the bodies of two reads the engine already holds —

    LIST_ROUTE   the case list (a reporting "data story": columns + rows)
    CASE_ROUTE   one conversation (transcript, timeline, status, substatus)

— and returns counts, dated events and flags. It decides nothing about
anyone's motive: a flag says what the record shows ("marked as waiting on
you; Stripe's last message asked for nothing"), and the front end puts it in
words. Message text is classified by phrase families (English, Portuguese,
Spanish); an unrecognised reply counts as a real answer, so the counts err
towards Stripe.
"""
from __future__ import annotations

import re

LIST_ROUTE = "GET /v1/reporting/execute_data_story"
CASE_ROUTE = "GET /ajax/support/copilot/support_conversations/{support_conversation}"
CASE_PARAM = "support_conversation"
# the Dashboard's own reply (UpdateSupportConversationMutation): `message` is
# appended to the case. Stripe stores it with its line breaks collapsed, and
# the new entry is in neither the answer nor an immediate re-read.
REPLY_ROUTE = "POST /ajax/support/copilot/support_conversations/{support_conversation}"
PARAGRAPH = " ¶ "
SENT_SLACK_S = 300          # clocks differ: Stripe may date a reply just before we sent it

DAY = 86400
MAX_CASES = 30            # conversations read per check: every open one first
EXCERPT = 280
HOLD_MAX_CHARS = 1500     # a longer reply says something, whatever phrases it uses
RELATED_WINDOW = 120 * DAY

# where a reply's own words end and the quoted earlier message begins
_QUOTE = re.compile(
    r"-{5,}\s*Original Message|\nOn [^\n]{5,90} wrote:|\nFrom: [^\n]+\n(?:Sent|Date): "
    r"|\nChat started: |\nEm [^\n]{5,90} escreveu:|\nEl [^\n]{5,90} escribió:|\n>", re.I)

# "someone is looking into it, we will be in touch": a reply that moves nothing
_HOLD = re.compile(
    r"\b(?:we|i|my team(?: and i)?|our team)(?:'re|’re| are| am| is)? (?:currently |still |actively )?"
    r"(?:reviewing|looking into|investigating|working on|in the midst of)"
    r"|\b(?:be|get) back (?:in touch|to you)|\bin touch (?:as soon as|once|when|soon|shortly)"
    r"|\bas soon as (?:we|i) (?:have|receive|get) (?:an? |any |more |further )?"
    r"(?:update|news|information|response|to share)"
    r"|\b(?:thank you|thanks) for (?:your|the) (?:continued )?patience|\bappreciate your patience"
    r"|\bpatience (?:as|while) we"
    r"|\b(?:will|'ll|’ll) (?:update|notify|contact|let) you(?: know)? (?:once|as soon as|when)"
    r"|\b(?:is|are) (?:currently )?being reviewed|\bunder review|\brest assured"
    r"|\bentraremos em contac?to|\bassim que tivermos|\bagradecemos a sua paci[êe]ncia"
    r"|\best[áa] (?:a ser|sendo) analisad|\bnos pondremos en contacto|\ben cuanto tengamos"
    r"|\bgracias por su paciencia|\best[áa] siendo revisad", re.I)

# "it was escalated / is with another team"
_ESCALATION = re.compile(
    r"\bescalat|\bspeciali[sz]ed team|\binternal team|\banother (?:member of our )?team"
    r"|\bconnecting you with|\bpassed (?:all of )?(?:this|it|the information|your)"
    r"|\bescalad|\bequipa especializada|\bequipe especializada|\bequipo especializado", re.I)

# a reply that asks the owner for something
_ASK = re.compile(
    r"\b(?:could|can|would|will) you (?:please |kindly )?(?:share|provide|send|confirm|upload|"
    r"clarify|tell|let|reply|verify|submit|attach|complete|update)"
    r"|\bplease (?:share|provide|send|confirm|upload|clarify|reply with|submit|attach|verify|"
    r"complete|update|follow|log ?in|sign in|fill)"
    r"|\bwe(?:'ll|’ll| will| would)? (?:need|require)\b|\byou(?:'ll|’ll| will)? need to\b"
    r"|\bfollow these steps|\bsiga estes passos|\bsiga os passos|\bsiga estos pasos"
    r"|\bpor favor[, ]+(?:envie|forne[çc]a|confirme|partilhe|compartilhe|env[ií]e|proporcione)"
    r"|\bprecisamos (?:de|que)\b|\bnecesitamos\b", re.I)

_CHAT_SUMMARY = re.compile(r"\b(?:thank you|thanks) for chatting with|\btranscript of our conversation", re.I)
_SIGN_OFF = re.compile(
    r"(?i:best(?: regards)?|kind regards|warm regards|regards|sincerely|thanks|thank you|cheers|"
    r"atenciosamente|cumprimentos|saludos|abra[çc]os)[,!.]?\s*\n?\s*([A-Z][A-Za-zÀ-ÿ'’-]{1,24})\s*$")
_CHAT_FROM = re.compile(r"^Chat from\b", re.I)
# a chat's own housekeeping lines, written under an agent's name
_CHAT_SYSTEM = re.compile(r"\b(?:left|joined) the (?:channel|chat|conversation)\b|^Transition to agent:?$", re.I)


def _str(v) -> str:
    return v if isinstance(v, str) else ""


def _int(v) -> int:
    if isinstance(v, bool):
        return 0
    if isinstance(v, (int, float)):
        return int(v)
    if isinstance(v, str) and v.strip().isdigit():
        return int(v.strip())
    return 0


def _word(v) -> str:
    """The list quotes its enums (`"OPEN"`); the conversation does not."""
    return _str(v).strip().strip('"').lower()


def listed(body) -> list[dict]:
    """The case list as rows keyed by column name. The answer is a table
    (`columns`, `rows`): nothing is assumed about the column order."""
    if not isinstance(body, dict):
        return []
    cols = [_str(c.get("name")) if isinstance(c, dict) else "" for c in body.get("columns") or []]
    out = []
    for row in body.get("rows") or []:
        if not isinstance(row, list):
            continue
        r = dict(zip(cols, row))
        if not _str(r.get("id")):
            continue
        out.append({
            "id": r["id"], "status": _word(r.get("status")),
            "substatus": _word(r.get("substatus")), "channel": _word(r.get("type")),
            "created": _int(r.get("created")), "updated": _int(r.get("updated")),
            "topic": _word(r.get("topic")), "description": _str(r.get("description")),
            "by": _str(r.get("created_by")),
        })
    return out


def wanted(body) -> list[str]:
    """The conversations a check reads: every open case, then the newest of
    the rest, MAX_CASES at most."""
    rows = listed(body)
    rows.sort(key=lambda r: (r["status"] != "open", -r["updated"]))
    return [r["id"] for r in rows[:MAX_CASES]]


def own_words(text: str) -> str:
    """A reply without the earlier message it quotes."""
    m = _QUOTE.search(text)
    return (text[:m.start()] if m else text).strip()


def kinds(text: str) -> list[str]:
    """What one of Stripe's replies does: `ask` (wants something from the
    owner), `hold` (says only that someone is looking), `escalation` (names
    another team), `answer` (anything else). A reply can be an ask or a hold
    and also name an escalation."""
    own = own_words(text)
    out = []
    if _ASK.search(own):
        out.append("ask")
    elif _HOLD.search(own) and len(own) <= HOLD_MAX_CHARS:
        out.append("hold")
    elif _CHAT_SUMMARY.search(own) and len(own) <= HOLD_MAX_CHARS:
        out.append("hold")
    else:
        out.append("answer")
    if _ESCALATION.search(own):
        out.append("escalation")
    return out


def _signed(text: str) -> str:
    m = _SIGN_OFF.search(own_words(text)[-240:])
    return m.group(1) if m else ""


def _excerpt(text: str) -> str:
    s = " ".join(own_words(text).split())
    return s if len(s) <= EXCERPT else s[:EXCERPT - 1].rstrip() + "…"


def messages(conv) -> list[dict]:
    """A conversation's messages in time order: `who` is 'you' or 'stripe'.
    A live chat is one message from each side (its first question, its last
    reply): sixty chat lines would bury the weeks of silence around them. A
    message the record holds twice is counted once."""
    out: list[dict] = []
    if not isinstance(conv, dict):
        return out
    for m in conv.get("transcript") or []:
        if not isinstance(m, dict):
            continue
        hist = m.get("history")
        if isinstance(hist, list):
            said_by = {"visitor": [], "agent": []}
            for x in hist:
                if isinstance(x, dict) and x.get("author_type") in said_by \
                        and _str(x.get("msg")).strip() \
                        and not _CHAT_SYSTEM.search(_str(x.get("msg")).strip()):
                    said_by[x["author_type"]].append(x)
            mine, theirs = said_by["visitor"], said_by["agent"]
            if mine:
                out.append({"at": _int(mine[0].get("timestamp")), "who": "you", "via": "chat",
                            "kinds": [], "name": "", "text": _excerpt(_str(mine[0]["msg"]))})
            if theirs:
                said = "\n".join(_str(x["msg"]) for x in theirs)
                out.append({"at": _int(theirs[-1].get("timestamp")), "who": "stripe",
                            "via": "chat", "kinds": kinds(said),
                            "name": _str(theirs[-1].get("name")),
                            "text": _excerpt(_str(theirs[-1]["msg"]))})
            continue
        body = _str(m.get("body"))
        who = "stripe" if m.get("author_type") == "agent" else "you"
        if not body or m.get("author_type") not in ("agent", "visitor"):
            continue
        out.append({"at": _int(m.get("timestamp")), "who": who, "via": "email",
                    "kinds": kinds(body) if who == "stripe" else [],
                    "name": _signed(body) if who == "stripe" else "",
                    "text": _excerpt(body)})
    out.sort(key=lambda x: x["at"])
    seen: list[dict] = []
    for msg in out:
        dup = next((s for s in seen[-4:] if s["who"] == msg["who"] and s["text"] == msg["text"]
                    and abs(s["at"] - msg["at"]) <= 600), None)
        if not dup:
            seen.append(msg)
    return seen


def _events(conv) -> list[dict]:
    """The case's own status changes: opened, closed, reopened, acknowledged."""
    out = []
    for t in (conv.get("timeline") or []) if isinstance(conv, dict) else []:
        if isinstance(t, dict) and _str(t.get("type")):
            out.append({"at": _int(t.get("timestamp")), "kind": _str(t["type"])})
    out.sort(key=lambda x: x["at"])
    return out


def subject(row: dict) -> str:
    """A case's subject in words: its own line when it has one, else its
    topic (the list's `description` of a chat is only who started it)."""
    desc = row.get("description") or ""
    if desc and not _CHAT_FROM.search(desc):
        return desc if len(desc) <= 120 else desc[:119] + "…"
    topic = (row.get("topic") or "").replace("_", " ").strip()
    return (topic[:1].upper() + topic[1:]) if topic else "A case with Stripe"


def analyse_case(row: dict, conv, now: float, sent: list | None = None) -> dict:
    """One case: the facts of its record and the flags they raise. `sent` are
    replies sent from here ({at, text}): one that Stripe's copy does not show
    yet counts as a message of yours, marked `pending`."""
    read = isinstance(conv, dict) and isinstance(conv.get("transcript"), list)
    msgs = messages(conv) if read else []
    if read and sent:
        msgs = sorted(msgs + _pending(msgs, sent), key=lambda m: m["at"])
    events = _events(conv) if read else []
    status = (_word(conv.get("status")) if read else "") or row["status"]
    sub = (_word(conv.get("substatus")) if read else "") or row["substatus"]
    is_open = status == "open"
    waiting_on_you = "action_required" in sub or "waiting_on_customer" in sub \
        or "pending_customer" in sub
    says = ("waiting on you" if waiting_on_you else "in progress") if is_open else status

    theirs = [m for m in msgs if m["who"] == "stripe"]
    yours = [m for m in msgs if m["who"] == "you"]
    last = msgs[-1] if msgs else None
    last_theirs = theirs[-1] if theirs else None
    since_theirs = [m for m in yours if not last_theirs or m["at"] > last_theirs["at"]]
    holds = [m for m in theirs if "hold" in m["kinds"]]
    asks = [m for m in theirs if "ask" in m["kinds"]]
    answers = [m for m in theirs if "answer" in m["kinds"]]
    escalations = [m for m in theirs if "escalation" in m["kinds"]]
    names = []
    for m in theirs:
        if m["name"] and m["name"] not in names:
            names.append(m["name"])

    # closed with the owner's reply reopening it: closed without an answer
    closed_on_you = 0
    for i, e in enumerate(events):
        if e["kind"] == "solved" and i + 1 < len(events) and events[i + 1]["kind"] == "reopened":
            closed_on_you += 1
    pending_ask = bool(last_theirs and "ask" in last_theirs["kinds"] and not since_theirs)
    waiting_since = since_theirs[0]["at"] if since_theirs else 0
    waiting_days = int((now - waiting_since) // DAY) if waiting_since and is_open else 0
    created = row["created"] or (msgs[0]["at"] if msgs else 0)
    end = now if is_open else (row["updated"] or (last["at"] if last else created))

    flags = []
    if is_open and read:
        if waiting_on_you and not pending_ask:
            flags.append("waiting_on_you_unasked")
        if since_theirs and waiting_days >= 2:
            flags.append("unanswered")
        if escalations and (now - escalations[0]["at"]) >= 3 * DAY:
            flags.append("escalated")
    if read:
        if len(holds) >= 2:
            flags.append("holding")
        if closed_on_you:
            flags.append("closed_on_you")
        if len(names) >= 3:
            flags.append("many_hands")
        if not is_open and last and last["who"] == "you":
            flags.append("closed_unanswered")

    ledger = [{"at": m["at"], "who": m["who"],
               "kind": ("hold" if "hold" in m["kinds"] else "ask" if "ask" in m["kinds"]
                        else "answer") if m["who"] == "stripe" else "message",
               "escalation": "escalation" in m["kinds"], "via": m["via"],
               "name": m["name"], "text": m["text"],
               "pending": bool(m.get("pending"))} for m in msgs]
    for e in events:
        if e["kind"] in ("solved", "reopened"):
            ledger.append({"at": e["at"], "who": "stripe" if e["kind"] == "solved" else "you",
                           "kind": "closed" if e["kind"] == "solved" else "reopened",
                           "escalation": False, "via": "", "name": "", "text": "",
                           "pending": False})
    ledger.sort(key=lambda x: (x["at"], x["kind"] != "message"))

    return {
        "id": row["id"], "subject": subject(row), "topic": row["topic"],
        "channel": row["channel"], "by": row["by"], "read": read,
        "status": status, "open": is_open, "says": says,
        "created": created, "updated": row["updated"], "end": int(end),
        "days": max(0, int((end - created) // DAY)) if created else 0,
        "you": len(yours), "stripe": len(theirs),
        "holds": len(holds), "asks": len(asks), "answers": len(answers),
        "escalations": len(escalations),
        "escalatedAt": escalations[0]["at"] if escalations else 0,
        "closedOnYou": closed_on_you, "hands": names,
        "lastFrom": last["who"] if last else "", "lastAt": last["at"] if last else 0,
        "lastAnswerAt": answers[-1]["at"] if answers else 0,
        "unanswered": len(since_theirs), "waitingSince": waiting_since,
        "waitingDays": waiting_days, "pendingAsk": pending_ask,
        "flags": flags, "ledger": ledger,
    }


def analyse(list_body, conversations: dict | None, now: float,
            sent: dict | None = None) -> dict:
    """Every case and what the set shows. `conversations` maps a case id to
    its body (missing for a case not read). `read` is False when the list
    itself was not there to ask."""
    rows = listed(list_body)
    convs = conversations or {}
    cases = [analyse_case(r, convs.get(r["id"]), now, (sent or {}).get(r["id"]))
             for r in rows]
    cases.sort(key=lambda c: (not c["open"], -(c["lastAt"] or c["updated"] or c["created"])))
    opened = [c for c in cases if c["open"]]

    # "this problem": the cases since the oldest open one began (a case opened
    # in the months before it counts when nothing is open any more)
    anchor = min((c["created"] for c in opened if c["created"]), default=0)
    if not anchor and cases:
        newest = max(c["created"] for c in cases)
        anchor = newest - RELATED_WINDOW
    related = [c for c in cases if c["created"] >= anchor] if anchor else list(cases)
    known = [c for c in related if c["read"]]

    topics: dict[str, int] = {}
    for c in related:
        topics[c["topic"]] = topics.get(c["topic"], 0) + 1
    holds = sum(c["holds"] for c in known)
    replies = sum(c["stripe"] for c in known)
    closed_on_you = sum(c["closedOnYou"] for c in known)
    hands: list[str] = []
    for c in known:
        for n in c["hands"]:
            if n not in hands:
                hands.append(n)
    loop = bool((len(opened) >= 2 or len(related) >= 3) and (holds >= 3 or closed_on_you >= 2))

    # the one case worth writing in: the open one where a real answer came
    # last (someone there is answering), then the one with the longest record
    keep = max(opened, key=lambda c: (c["lastAnswerAt"], c["answers"], c["you"] + c["stripe"]),
               default=None)
    escalated = [c for c in opened if "escalated" in c["flags"]]
    return {
        "read": isinstance(list_body, dict),
        "missing": sum(1 for c in cases if not c["read"]),
        "cases": cases,
        "overall": {
            "total": len(cases), "open": len(opened), "related": len(related),
            "since": anchor if related else 0,
            "topics": sorted(topics.items(), key=lambda kv: -kv[1]),
            "holds": holds, "replies": replies,
            "yourMessages": sum(c["you"] for c in known),
            "closedOnYou": closed_on_you,
            "unasked": [c["id"] for c in opened if "waiting_on_you_unasked" in c["flags"]],
            "unanswered": sum(c["unanswered"] for c in opened),
            "longestWait": max((c["waitingDays"] for c in opened), default=0),
            "escalated": [c["id"] for c in escalated],
            "escalatedDays": max((int((now - c["escalatedAt"]) // DAY) for c in escalated),
                                 default=0),
            "hands": len(hands), "loop": loop,
            "keep": keep["id"] if keep else "",
        },
    }


# -- replies sent from here ---------------------------------------------------------

def reply_text(text: str) -> str:
    """What is sent: Stripe collapses line breaks, so paragraphs are joined by
    a pilcrow and lines inside one by a space. Empty is refused by the caller."""
    paras = [" ".join(p.split()) for p in re.split(r"\n\s*\n", text or "")]
    return PARAGRAPH.join(p for p in paras if p)


def _flat(text: str) -> str:
    return " ".join((text or "").replace(PARAGRAPH.strip(), " ").split()).lower()


def _pending(msgs: list[dict], sent: list[dict]) -> list[dict]:
    """The replies sent from here that the transcript does not show yet. One
    is dropped once a message of yours starts with the same words (Stripe's
    copy is excerpted and newline-free)."""
    mine = [(m["at"], _flat(m["text"]).rstrip("…")) for m in msgs if m["who"] == "you"]
    out = []
    for r in sent:
        head = _flat(r["text"])[:60]
        # only a message dated from the send on: the same words sent before are another one
        if any(at >= r["at"] - SENT_SLACK_S and m and (m.startswith(head) or head.startswith(m[:60]))
               for at, m in mine):
            continue
        out.append({"at": r["at"], "who": "you", "kinds": [], "via": "panel", "name": "",
                    "text": r["text"], "pending": True})
    return out
