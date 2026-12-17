"""Outside Stripe: where a business can take a complaint, by the country of its
Stripe account.

Support is one door. Stripe also has a formal complaints process with stated
deadlines, and in most places a regulator or an ombudsman a business can
write to. Which ones depends on the Stripe company that serves the account,
and that follows the account's country, not where its owner lives.

Everything here was read from the named official page on CHECKED, and each
entry keeps its `source`. A regulator's own email address is left out on
purpose (the scrub gate allows no address outside Stripe's and the example
domains in shipped code): the entry links the page that gives it. Nothing is legal advice: these are doors and what
each door's own page says happens behind it. A country with no entry gets
Stripe's formal complaint (it takes complaints from every country) and a
plain statement that its outside body was not looked up.

Pure.
"""
from __future__ import annotations

import time

CHECKED = "2026-12-16"

STRIPE_PAGE = "https://stripe.com/legal/complaints"
STRIPE_FORM = "https://stripe.com/complaints"
STRIPE_EMAIL = "complaints@stripe.com"
LICENSES = "https://stripe.com/legal/spc/licenses"
SUPPORT_CENTER = "https://support.stripe.com/questions/view-your-support-cases-from-the-dashboard"

EEA = ("AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE",
       "IT", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE", "IS",
       "LI", "NO")

REGION = {"US": "us", "GB": "uk", "CH": "uk", "GI": "uk", "BR": "br", "AU": "au",
          "NZ": "nz", "IN": "in", "CA": "ca", "MY": "my", **{c: "eea" for c in EEA}}

# Stripe's own deadlines for a formal complaint, from its complaints page
# (acknowledge, final response, the longest it allows itself)
DEFAULT_CLOCK = ("5 business days", "15 business days", "35 business days")


def _formal(ack: str, final: str, longest: str, extra: str = "") -> dict:
    return {
        "name": "Stripe's formal complaints process",
        "kind": "Stripe itself, in writing",
        "who": "Any Stripe user, in any country.",
        "first": "Nothing. It is separate from a support case; you can file it while cases "
                 "are open.",
        "how": [{"text": "Stripe's complaint form", "url": STRIPE_FORM},
                {"text": STRIPE_EMAIL, "url": "mailto:" + STRIPE_EMAIL}],
        "then": f"Stripe says it acknowledges a complaint within {ack}, and answers it in "
                f"full within {final} in most cases, and never later than {longest}. "
                "A complaint, unlike a support case, puts Stripe on a clock it published "
                "itself, and its final answer is what an ombudsman or regulator asks to see."
                + (" " + extra if extra else ""),
        "cost": "Free.",
        "source": STRIPE_PAGE,
        "clock": {"ack": ack, "final": final, "longest": longest},
    }


US_STATES = {
    "CA": {"name": "California Department of Financial Protection and Innovation",
           "how": [], "phone": "1-866-275-2677"},
    "NY": {"name": "New York State Department of Financial Services",
           "how": [{"text": "File a complaint with DFS", "url": "https://www.dfs.ny.gov/complaint"}],
           "phone": "1-877-226-5697"},
    "TX": {"name": "Texas Department of Banking",
           "how": [{"text": "How to file a complaint",
                    "url": "https://www.dob.texas.gov/money-services-businesses/how-file-complaint"}],
           "phone": "(877) 276-5554",
           "first": "Texas asks that you contact Stripe first (notices@stripe.com or "
                    "1-888-926-2289) and write to the Department if it stays unresolved."},
    "FL": {"name": "Florida Office of Financial Regulation", "how": [],
           "phone": "1-800-848-3792"},
    "IL": {"name": "Illinois Department of Financial and Professional Regulation, "
                   "Division of Financial Institutions", "how": [], "phone": "1-888-473-4858"},
    "CO": {"name": "Colorado Division of Banking", "how": [], "phone": "303-894-7575"},
}


# a two-letter state as the owner says it
US_STATE_NAMES = dict(zip(
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE "
    "NV NH NJ NM NY NC ND OH OK OR PA PR RI SC SD TN TX UT VT VA WA WV WI WY".split(),
    ["Alabama", "Alaska", "Arizona", "Arkansas", "California", "Colorado", "Connecticut",
     "Delaware", "the District of Columbia", "Florida", "Georgia", "Hawaii", "Idaho",
     "Illinois", "Indiana", "Iowa", "Kansas", "Kentucky", "Louisiana", "Maine", "Maryland",
     "Massachusetts", "Michigan", "Minnesota", "Mississippi", "Missouri", "Montana",
     "Nebraska", "Nevada", "New Hampshire", "New Jersey", "New Mexico", "New York",
     "North Carolina", "North Dakota", "Ohio", "Oklahoma", "Oregon", "Pennsylvania",
     "Puerto Rico", "Rhode Island", "South Carolina", "South Dakota", "Tennessee", "Texas",
     "Utah", "Vermont", "Virginia", "Washington", "West Virginia", "Wisconsin", "Wyoming"]))


def _us(state: str) -> dict:
    listed = US_STATES.get(state)
    spelled = US_STATE_NAMES.get(state, state)
    regulator = {
        "name": listed["name"] if listed else
        (f"The financial regulator of {spelled}" if state else "Your state's financial regulator"),
        "kind": "State regulator of money transmitters",
        "who": "Customers of a licensed money transmitter in that state. Stripe Payments "
               "Company holds a state licence to move money (NMLS ID 1280479), and its "
               "licence page names the regulator to complain to in each state.",
        "first": (listed or {}).get("first") or "Each state sets its own; most ask only "
                 "that the complaint be about the company's handling of your money."
                 + (f" Your business address is in {spelled}: look it up in Stripe's "
                    "list." if state and not listed else ""),
        "how": ((listed or {}).get("how") or [])
               + [{"text": "Stripe's list of state regulators and how to reach each",
                   "url": LICENSES}],
        "then": "The regulator licenses the company and can ask it to account for a "
                "complaint. It does not act as your lawyer."
                + (f" Phone: {listed['phone']}." if listed and listed.get("phone") else ""),
        "cost": "Free.",
        "source": LICENSES,
    }
    return {
        "entity": "Stripe Payments Company (a licensed money transmitter) and Stripe, Inc.",
        "note": "Stripe names no ombudsman for the United States: the places to go "
                "are regulators.",
        "bodies": [
            _formal(*DEFAULT_CLOCK, extra="Stripe's licence page also gives "
                    "notices@stripe.com and 1-888-926-2289 for complaints in the US."),
            regulator,
            {"name": "Consumer Financial Protection Bureau (CFPB)",
             "kind": "Federal regulator",
             "who": "Written for consumers. It takes complaints about “money transfers, "
                    "virtual currency, and money services”, which is what holding and "
                    "paying out your money is. A complaint from a business may be passed "
                    "to another agency; it says so when it does.",
             "first": "Nothing. About ten minutes online; you can attach up to 50 pages.",
             "how": [{"text": "Submit a complaint",
                      "url": "https://www.consumerfinance.gov/complaint/"}],
             "then": "It sends your complaint to the company for a written response. "
                     "“Companies generally respond in 15 days”, 60 at the latest. The "
                     "complaint is published in its public database without your name.",
             "cost": "Free.",
             "source": "https://www.consumerfinance.gov/complaint/"},
            {"name": "Your state attorney general",
             "kind": "State law officer",
             "who": "Each office's own site says which complaints it takes.",
             "first": "Depends on the state.",
             "how": [{"text": "Find your attorney general",
                      "url": "https://www.usa.gov/state-attorney-general"}],
             "then": "Depends on the state.",
             "cost": "Free.",
             "source": "https://www.usa.gov/state-attorney-general"},
        ],
    }


REGIONS: dict[str, dict] = {
    "uk": {
        "entity": "Stripe Payments UK Limited",
        "note": "",
        "bodies": [
            _formal(*DEFAULT_CLOCK),
            {"name": "Financial Ombudsman Service",
             "kind": "Independent ombudsman",
             "who": "People and small businesses. A micro-enterprise (fewer than 10 staff "
                    "and no more than €2 million turnover or balance sheet) qualifies; so "
                    "does a small business under its wider test. Its eligibility checker "
                    "tells you in a minute.",
             "first": "Complain to Stripe in writing first. For payment services the firm "
                      "has 15 days to give its final response; after that, or once you "
                      "have the final response, you can go to the ombudsman.",
             "how": [{"text": "How a small business complains",
                      "url": "https://sme.financial-ombudsman.org.uk/complain"},
                     {"text": "Eligibility checker",
                      "url": "https://sme.financial-ombudsman.org.uk/complain/can-help/our-eligibility-checker"}],
             "then": "It investigates and can decide the complaint. You have six months "
                     "from Stripe's final response to bring it.",
             "cost": "Free.",
             "source": "https://sme.financial-ombudsman.org.uk/complain/time-limits"},
        ],
    },
    "eea": {
        "entity": "Stripe Technology Europe Limited (Ireland)",
        "note": "",
        "bodies": [
            _formal(*DEFAULT_CLOCK),
            {"name": "Financial Services and Pensions Ombudsman (FSPO), Ireland",
             "kind": "Independent ombudsman",
             "who": "Individuals, and businesses (a limited company, a sole trader, a "
                    "partnership, a charity, a club, a trust) with a turnover of no more "
                    "than €3 million in the preceding financial year.",
             "first": "Complain to Stripe first: the FSPO needs a copy of Stripe's final "
                      "response letter with its complaint form.",
             "how": [{"text": "The FSPO complaint form", "url": "https://complaints.fspo.ie"},
                     {"text": "Can I complain?",
                      "url": "https://www.fspo.ie/make-a-complaint/can-i-complain"}],
             "then": "It investigates and can decide the complaint. Stripe's page gives "
                     "six years from the conduct complained of.",
             "cost": "Free.",
             "source": "https://www.fspo.ie/make-a-complaint/can-i-complain"},
        ],
    },
    "br": {
        "entity": "Stripe Brasil",
        "note": "",
        "bodies": [
            _formal("24 hours", "10 business days", "20 business days"),
            {"name": "Ouvidoria da Stripe",
             "kind": "Stripe's ombudsman in Brazil",
             "who": "Stripe users in Brazil who already contacted Stripe and were not "
                    "satisfied with the answer.",
             "first": "Have the protocol number of your support case (it is in Stripe's "
                      "automatic reply).",
             "how": [{"text": "ouvidoria@stripe.com", "url": "mailto:ouvidoria@stripe.com"},
                     {"text": "About the Ouvidoria",
                      "url": "https://support.stripe.com/questions/stripe-ombudsman-in-brazil?locale=pt-BR"}],
             "then": "Phone 0800 892 4969, Monday to Friday, 9h to 18h.",
             "cost": "Free.",
             "source": "https://support.stripe.com/questions/stripe-ombudsman-in-brazil?locale=pt-BR"},
            {"name": "Banco Central do Brasil",
             "kind": "Regulator of payment institutions",
             "who": "People and companies (a company signs in with its gov.br certificate).",
             "first": "Nothing.",
             "how": [{"text": "Reclamar contra bancos e outras instituições",
                      "url": "https://www.gov.br/pt-br/servicos/registrar-reclamacao-contra-instituicao-supervisionada-pelo-banco-central"}],
             "then": "The complaint is sent to the institution, which must answer you in "
                     "writing within 10 business days, on every point. The Banco Central "
                     "does not decide your case or order a refund; it supervises how the "
                     "institution answers. Phone 145.",
             "cost": "Free.",
             "source": "https://www.gov.br/pt-br/servicos/registrar-reclamacao-contra-instituicao-supervisionada-pelo-banco-central"},
        ],
    },
    "au": {
        "entity": "Stripe Payments Australia Pty Ltd",
        "note": "",
        "bodies": [
            _formal("1 business day", "15 business days", "30 calendar days"),
            {"name": "Australian Financial Complaints Authority (AFCA)",
             "kind": "Independent complaints authority",
             "who": "Stripe names it for users in Australia. AFCA's site says which "
                    "businesses it can take a complaint from.",
             "first": "Complain to Stripe first and be dissatisfied with the answer.",
             "how": [{"text": "Make a complaint to AFCA",
                      "url": "https://www.afca.org.au/make-a-complaint"}],
             "then": "It reviews the complaint independently of Stripe.",
             "cost": "See AFCA's site.",
             "source": STRIPE_PAGE},
        ],
    },
    "nz": {
        "entity": "Stripe (New Zealand)",
        "note": "",
        "bodies": [
            _formal("2 business days", "15 business days", "20 business days"),
            {"name": "Financial Services Complaints Limited (FSCL)",
             "kind": "Independent dispute resolution scheme",
             "who": "Stripe users in New Zealand whose complaint Stripe could not resolve.",
             "first": "Complain to Stripe first.",
             "how": [{"text": "fscl.org.nz", "url": "https://fscl.org.nz"}],
             "then": "An independent, not-for-profit scheme approved by the Minister of "
                     "Consumer Affairs. Phone 0800 347 257.",
             "cost": "Free.",
             "source": STRIPE_PAGE},
        ],
    },
    "in": {
        "entity": "Stripe India Private Ltd.",
        "note": "",
        "bodies": [
            _formal("24 hours", "15 business days", "30 calendar days"),
            {"name": "Stripe's Nodal Officer, then the RBI Ombudsman",
             "kind": "Stripe's escalation officer, then the central bank's ombudsman",
             "who": "Stripe users in India.",
             "first": "Stripe's Nodal Officer first; the Reserve Bank's ombudsman after.",
             "how": [{"text": "Stripe's escalation steps in India",
                      "url": "https://support.stripe.com/questions/stripe-complaints-in-india"},
                     {"text": "RBI complaint system", "url": "https://cms.rbi.org.in/"}],
             "then": "See the Reserve Bank's site.",
             "cost": "See the Reserve Bank's site.",
             "source": STRIPE_PAGE},
        ],
    },
    "ca": {
        "entity": "Stripe Payments Canada Ltd.",
        "note": "Stripe's complaints page names no ombudsman or regulator for Canada; it "
                "describes only its process under the payment card industry's Code of "
                "Conduct.",
        "bodies": [
            _formal("5 business days", "15 business days", "20 business days"),
            {"name": "Stripe's complaint process in Canada",
             "kind": "Stripe itself",
             "who": "Stripe users in Canada.",
             "first": "Nothing.",
             "how": [{"text": "Stripe complaints in Canada",
                      "url": "https://support.stripe.com/questions/stripe-complaints-in-canada"}],
             "then": "See the page.",
             "cost": "Free.",
             "source": STRIPE_PAGE},
        ],
    },
    "my": {
        "entity": "Stripe (Malaysia)",
        "note": "Stripe's complaints page names no outside body for Malaysia.",
        "bodies": [_formal("2 business days", "15 business days", "30 calendar days")],
    },
}

OTHER = {
    "entity": "",
    "note": "The outside body for this country was not looked up. Your country's "
            "regulator of payment companies, or its consumer protection agency, is the "
            "place to ask. Stripe's formal complaint works from every country.",
    "bodies": [_formal(*DEFAULT_CLOCK)],
}


def answer_within(country: str, state: str = "") -> str:
    """How long Stripe gives itself to answer a formal complaint, in most cases, for
    an account in this country ("15 business days")."""
    for body in doors(country, state)["bodies"]:
        if body.get("clock"):
            return body["clock"]["final"]
    return DEFAULT_CLOCK[1]


def doors(country: str, state: str = "") -> dict:
    """The doors for an account in `country` (ISO code; `state` for the US)."""
    country = (country or "").upper()
    key = REGION.get(country, "")
    region = _us((state or "").upper()) if key == "us" else REGIONS.get(key, OTHER)
    return {"country": country, "known": bool(key), "checked": CHECKED,
            "entity": region["entity"], "note": region["note"], "bodies": region["bodies"]}


# -- the complaint, drafted from the record ---------------------------------------------

ZERO_DECIMAL = {"BIF", "CLP", "DJF", "GNF", "JPY", "KMF", "KRW", "MGA", "PYG", "RWF",
                "UGX", "VND", "VUV", "XAF", "XOF", "XPF"}

def _day(ts) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(ts)) if ts else ""


def _money(rows: list[dict]) -> str:
    out = []
    for r in rows or []:
        cur = str(r.get("currency", "")).upper()
        amount = r.get("amount", 0)
        out.append(f"{amount:,} {cur}" if cur in ZERO_DECIMAL else f"{amount / 100:,.2f} {cur}")
    return " and ".join(out)


def letter(facts: dict) -> str:
    """A complaint in the owner's voice, made only of what the record shows:
    dates, counts, amounts. `facts` is the situation's `facts` block. The
    owner edits it before sending; nothing is sent from here."""
    name = facts.get("name") or "[your business name]"
    acct = facts.get("account") or "[your Stripe account id]"
    lines = [
        "Subject: Formal complaint: funds held and no decision on my account",
        "",
        f"I am writing about the Stripe account of {name} ({acct}).",
        "",
        "What has happened",
    ]
    if facts.get("payoutsOff"):
        since = _day(facts.get("blockedSince"))
        last = _day(facts.get("lastPayout"))
        lines.append("- Payouts to my bank account are stopped"
                     + (f"; Stripe dates the pause {since}" if since else "")
                     + (f". The last payout I received was on {last}" if last else "") + ".")
    if facts.get("chargesOn") and facts.get("payoutsOff"):
        lines.append("- Stripe continues to accept payments from my customers on this "
                     "account while it does not pay the money out.")
    held = _money(facts.get("held") or [])
    if held:
        lines.append(f"- As of {_day(facts.get('now'))}, Stripe holds {held} of my money.")
    if facts.get("supportOnly"):
        lines.append("- The Dashboard shows a required action on my account. It asks for no "
                     "document and no information; its only instruction is to contact "
                     "support.")
    c = facts.get("cases") or {}
    if c.get("related"):
        lines.append(f"- I have contacted Stripe support in {c['related']} case"
                     f"{'s' if c['related'] != 1 else ''} since {_day(c.get('since'))}; "
                     f"{c.get('open', 0)} {'is' if c.get('open') == 1 else 'are'} still open.")
    if c.get("holds"):
        lines.append(f"- Of Stripe's {c.get('replies', 0)} replies, {c['holds']} say only "
                     "that the matter is being reviewed. None of those asks me for anything "
                     "or gives a date.")
    if c.get("closedOnYou"):
        lines.append(f"- {c['closedOnYou']} time{'s' if c['closedOnYou'] != 1 else ''} a "
                     "case was closed without an answer and I had to reopen it.")
    if c.get("unasked"):
        lines.append(f"- {c['unasked']} open case{'s are' if c['unasked'] != 1 else ' is'} "
                     "marked as waiting on me although Stripe's last message asked me for "
                     "nothing.")
    if c.get("longestWait"):
        lines.append(f"- My oldest unanswered message is {c['longestWait']} days old.")
    if facts.get("asksOpen") == 0 and facts.get("checked"):
        lines.append("- Every item of information Stripe has requested for this account is "
                     "on file.")
    lines += [
        "",
        "What I am asking for",
        "1. The specific reason my funds are held, and the term of the agreement relied on.",
        "2. A complete list, in one message, of anything still required from me.",
        "3. The date by which the review will be decided.",
        "4. Release of my funds, or a written statement of when and on what condition "
        "they will be released.",
        "",
        "I can provide the full dated record of my contacts with Stripe support.",
        "",
        "[your name]",
        "[your role in the business]",
        "[date]",
    ]
    return "\n".join(lines)


def record(facts: dict, cases: list[dict]) -> str:
    """The dated record of the owner's contacts with support, as plain text:
    what a complaint's reader asks for. One line per event."""
    out = [f"Record of contacts with Stripe support: {facts.get('name') or ''} "
           f"({facts.get('account') or ''})".strip(),
           f"Generated {_day(facts.get('now'))} from the account's own support center data.",
           ""]
    said = {"message": "I wrote", "hold": "Stripe replied: the matter is being reviewed "
            "(no question, no date)", "ask": "Stripe replied and asked for something",
            "answer": "Stripe replied", "closed": "Stripe closed the case",
            "reopened": "The case was reopened"}
    for c in sorted(cases, key=lambda x: x.get("created", 0)):
        out.append(f"Case opened {_day(c.get('created'))}: {c.get('subject', '')} "
                   f"[{c.get('status', '')}"
                   + (f", shown as {c['says']}" if c.get("open") else "") + "]")
        if not c.get("read"):
            out.append("  (messages not read)")
        for e in c.get("ledger") or []:
            words = said.get(str(e.get("kind")), str(e.get("kind") or ""))
            if e.get("escalation"):
                words += "; mentions an escalation or another team"
            out.append(f"  {_day(e.get('at'))}  {words}")
        out.append("")
    return "\n".join(out)
