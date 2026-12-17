#!/usr/bin/env python3
"""The plain layer: support cases read for what they show, the check-up, the
situation and the doors outside Stripe — deterministic, no wire, no session.

    python3 -I agent-suite/tests/test_situation.py

Everything here is invented: a made-up business, made-up people, made-up
cases. Ids are built by concatenation and every address is @example.com, so
this file sweeps clean under the scrub gate. The engine tests answer from an
in-memory fake; nothing leaves the machine.
"""
from __future__ import annotations

import json
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock
from urllib.parse import parse_qs
from pathlib import Path

SUITE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SUITE))
sys.path.insert(0, str(SUITE / "tests"))

import _guard  # noqa: E402,F401 — no test reaches a real browser or Stripe
from strike import cases, checkup, plain, recourse, situation  # noqa: E402
from strike import requirements as req_mod  # noqa: E402
from strike import catalog as cat_mod  # noqa: E402
from strike import engine as eng  # noqa: E402
from strike import session as sess_mod  # noqa: E402
from strike import transport as tr_mod  # noqa: E402
from strike import tree as tree_mod  # noqa: E402
from strike import upload as upload_mod  # noqa: E402

DAY = 86400
NOW = 1_800_000_000.0                 # a fixed "today"; every date is relative to it
ACCT = "acct_" + "T" * 12
PERSON = "person_" + "P" * 10
BANK = "ba_" + "B" * 12
CASE_A, CASE_B, CASE_C = ("sco_" + c * 10 for c in "ABC")
FAKE_KEY = "uk_" + "live_" + "K" * 20

HOLD = ("Hi there,\n\nThank you for your patience. We are currently reviewing your account "
        "and will be back in touch as soon as we have an update.\n\nBest,\nJane")
ESCALATED = ("Hi,\n\nYour case has been escalated to our specialized team, who are actively "
             "working on it. We will get back to you.\n\nBest,\nOmar")
ASK = "Hi,\n\nCould you please share a photo of your registration document?\n\nBest,\nLee"
ANSWER = ("Hi,\n\nThe representative is not the problem: that requirement is met. The "
          "restriction comes from a separate check of what the business sells.\n\nBest,\nLee")


def days_ago(n: float) -> int:
    return int(NOW - n * DAY)


def email(who: str, body: str, ago: float) -> dict:
    return {"object": "support.email", "type": "email", "attachments": [], "cc": [],
            "author_type": "agent" if who == "stripe" else "visitor",
            "name": None if who == "stripe" else "owner@example.com",
            "body": body, "timestamp": days_ago(ago)}


def conv(status: str, substatus, transcript: list, timeline: list | None = None) -> dict:
    return {"status": status, "substatus": substatus, "transcript": transcript,
            "timeline": [{"object": "support." + k, "type": k, "timestamp": days_ago(a)}
                         for k, a in (timeline or [])]}


def case_list(*rows) -> dict:
    cols = ["id", "created_by", "status", "substatus", "type", "created", "updated",
            "initial_contact_channel", "topic", "description"]
    return {"columns": [{"name": c, "type": "varchar"} for c in cols],
            "rows": [[cid, "Ana Souza", f'"{status}"', '"TICKET_IN_PROGRESS"', channel,
                      str(days_ago(opened)), str(days_ago(0)), channel, topic, desc]
                     for cid, status, channel, opened, topic, desc in rows],
            "total_rows_count": len(rows)}


# three cases about one stopped payout: the story the panel was written for
LIST = case_list((CASE_A, "OPEN", "email", 30, "payouts", "Why are my payouts stopped?"),
                 (CASE_B, "OPEN", "chat", 12, "verification", "Chat from Ana Souza"),
                 (CASE_C, "SOLVED", "email", 40, "payouts", "Payout missing"))
CONVS = {
    CASE_A: conv("open", "action_required", [
        email("you", "Why are my payouts stopped?", 30),
        email("stripe", HOLD, 29),
        email("you", "Any update?", 25),
        email("stripe", ESCALATED, 20),
        email("you", "It has been a week.", 12),
        email("you", "Still nothing.", 6),
    ], [("created", 30), ("solved", 28), ("reopened", 25)]),
    CASE_B: conv("open", "in_progress", [
        {"object": "support.chat", "type": "chat", "timestamp": days_ago(12), "history": [
            {"author_type": "visitor", "msg": "Transition to agent:", "timestamp": days_ago(12)},
            {"author_type": "visitor", "msg": "My payouts are stopped", "timestamp": days_ago(12)},
            {"author_type": "agent", "name": "Kim", "msg": "Let me look into this for you.",
             "timestamp": days_ago(12)},
            {"author_type": "agent", "name": "Kim", "msg": "Kim left the channel",
             "timestamp": days_ago(12)}]},
        email("stripe", HOLD, 11),
        email("you", "Here is what I already sent.", 10),
        email("stripe", ANSWER, 2),
    ], [("created", 12)]),
    CASE_C: conv("solved", None, [
        email("you", "My payout did not arrive.", 40),
        email("stripe", HOLD, 39),
    ], [("created", 40), ("solved", 38)]),
}


def business(**over) -> dict:
    acct = {
        "id": ACCT, "object": "account", "country": "US", "default_currency": "usd",
        "business_type": "company", "charges_enabled": True, "payouts_enabled": False,
        "dashboard_account_status": "restricted", "email": "owner@example.com",
        "email_confirmed": True, "last_payout_at": days_ago(34),
        "business_profile": {"name": "Tidewater Goods", "url": "https://tidewater.example.com",
                             "product_description": "Hand-built wooden kayaks, sold online "
                                                    "to customers in North America.",
                             "mcc": "5941", "support_email": "help@example.com",
                             "support_phone": "+15035550100"},
        "company": {"name": "Tidewater Goods LLC", "phone": "+15035550100",
                    "tax_id_provided": True, "tax_id_last_4": "4321",
                    "owners_provided": True, "directors_provided": True,
                    "executives_provided": True,
                    "address": {"line1": "1 Harbor Road", "city": "Salem", "state": "OR",
                                "postal_code": "97301", "country": "US"},
                    "verification": {"status": "verified", "document": {"front": "file_x"}}},
        "tos_acceptance": {"date": days_ago(400)},
        "requirements": {
            "current_deadline": days_ago(5), "disabled_reason": "other", "errors": [],
            "past_due": ["interv_" + "I" * 12 + ".other_business_inquiry.support"],
            "currently_due": ["interv_" + "I" * 12 + ".other_business_inquiry.support"],
            "eventually_due": [], "pending_verification": [],
            "previously_due": ["company.name", "company.phone", "company.tax_id",
                               "business_profile.url", "owners.first_name",
                               "settings.payments.statement_descriptor"]},
    }
    acct.update(over)
    return acct


def people(**over) -> dict:
    p = {"id": PERSON, "object": "person", "first_name": "Ana", "last_name": "Souza",
         "email": "ana@example.com", "phone": "+15035550101",
         "dob": {"day": 3, "month": 4, "year": 1985}, "id_number_provided": True,
         "address": {"line1": "9 Mill Lane", "city": "Salem", "state": "OR",
                     "postal_code": "97301", "country": "US"},
         "relationship": {"representative": True, "owner": True, "director": False,
                          "executive": True, "title": "Owner", "percent_ownership": 100.0},
         "verification": {"status": "verified", "document": {"front": "file_y"}},
         "requirements": {"past_due": [], "currently_due": [], "errors": []}}
    p.update(over)
    return {"object": "list", "data": [p]}


def banks(**over) -> dict:
    b = {"id": BANK, "object": "bank_account", "bank_name": "FIRST HARBOR BANK",
         "last4": "6789", "country": "US", "currency": "usd", "status": "verified",
         "account_holder_name": "Tidewater Goods LLC",
         "requirements": {"past_due": [], "currently_due": []}}
    b.update(over)
    return {"object": "list", "data": [b]}


RISK = {"status": "actionrequired", "tasks": [{
    "id": "astask_" + "R" * 10, "header": "Some of your features are blocked",
    "body": {"template": "Contact support for more information."},
    "cta": {"text": "Contact Support", "link": "https://stripe.com/contact"},
    "resolution_path": "support", "resolution_status": "Information Requested",
    "requirements": [], "due_date": days_ago(5), "estimated_review_completion_date": None,
    "affected_capabilities": [{"capability": "payouts", "status": "blocked",
                               "date": days_ago(5), "description": "Payouts are paused."}]}]}
BALANCE = {"available": [{"amount": 512340, "currency": "usd"}],
           "pending": [{"amount": 40000, "currency": "usd"}]}


def the_situation(**kw):
    acct = kw.pop("account", business())
    pers = kw.pop("persons", people())
    args = dict(account=acct, balance=BALANCE, paused={"paused": True}, risk=RISK,
                requirements=req_mod.collect(acct, None, pers),
                cases=cases.analyse(LIST, CONVS, NOW),
                checkup=checkup.run(acct, pers, banks(), None), persons=pers)
    args.update(kw)
    return situation.build(NOW, ACCT, **args)


def by_id(rows: list[dict], ident: str) -> dict:
    """The row with this id; an empty dict (falsy) when there is none."""
    return next((r for r in rows if r["id"] == ident), {})


class TestCases(unittest.TestCase):
    def test_the_list_is_read_by_column_name(self):
        rows = cases.listed(LIST)
        self.assertEqual([r["id"] for r in rows], [CASE_A, CASE_B, CASE_C])
        self.assertEqual(rows[0]["status"], "open")        # the list quotes its enums
        shuffled = {"columns": list(reversed(LIST["columns"])),
                    "rows": [list(reversed(r)) for r in LIST["rows"]]}
        self.assertEqual(cases.listed(shuffled), rows)
        self.assertEqual(cases.listed(None), [])
        self.assertEqual(cases.listed({"columns": "x", "rows": [1, None]}), [])

    def test_what_a_reply_does(self):
        self.assertEqual(cases.kinds(HOLD), ["hold"])
        self.assertEqual(cases.kinds(ESCALATED), ["hold", "escalation"])
        self.assertEqual(cases.kinds(ASK), ["ask"])
        self.assertEqual(cases.kinds(ANSWER), ["answer"])
        # a phrase family in another language
        self.assertEqual(cases.kinds("Olá, entraremos em contato assim que tivermos novidades."),
                         ["hold"])

    def test_a_reply_is_sent_the_way_stripe_stores_it(self):
        self.assertEqual(cases.reply_text("Hello,\n\nline one\n  line two\n\n\n Bye \n"),
                         "Hello, ¶ line one line two ¶ Bye")
        self.assertEqual(cases.reply_text(" \n\n  "), "")

    def test_a_sent_reply_shows_until_stripes_copy_has_it(self):
        text = cases.reply_text("Still waiting.\n\nPlease release the payouts.")
        sent = {CASE_A: [{"at": int(NOW) - 60, "text": text}]}
        a = by_id(cases.analyse(LIST, CONVS, NOW, sent)["cases"], CASE_A)
        last = a["ledger"][-1]
        self.assertEqual((last["who"], last["pending"], last["text"]), ("you", True, text))
        self.assertEqual(sum(1 for e in a["ledger"] if e["pending"]), 1)
        b = by_id(cases.analyse(LIST, CONVS, NOW, sent)["cases"], CASE_B)
        self.assertFalse(any(e["pending"] for e in b["ledger"]))       # only its own case
        # the same words sent before the reply are another message: still pending
        old = dict(CONVS, **{CASE_A: dict(CONVS[CASE_A], transcript=CONVS[CASE_A]["transcript"]
                   + [email("you", "Still waiting. Please release the payouts.", 3)])})
        a = by_id(cases.analyse(LIST, old, NOW, sent)["cases"], CASE_A)
        self.assertEqual(sum(1 for e in a["ledger"] if e["pending"]), 1)
        # Stripe's copy arrives, newline-free and cut short: the pending one goes
        got = dict(CONVS, **{CASE_A: dict(CONVS[CASE_A], transcript=CONVS[CASE_A]["transcript"]
                   + [email("you", "Still waiting. Please release the pay…", 0)])})
        a = by_id(cases.analyse(LIST, got, NOW, sent)["cases"], CASE_A)
        self.assertFalse(any(e["pending"] for e in a["ledger"]))
        self.assertEqual(a["ledger"][-1]["text"], "Still waiting. Please release the pay…")

    def test_an_unrecognised_reply_counts_as_an_answer(self):
        self.assertEqual(cases.kinds("Zxqv plonk."), ["answer"])

    def test_a_long_reply_is_never_a_holding_reply(self):
        long = "Thank you for your patience. " + "Here is what we found. " * 120
        self.assertEqual(cases.kinds(long), ["answer"])

    def test_the_quoted_earlier_message_is_not_the_reply(self):
        quoted = ("The requirement is met.\n\n--------------- Original Message ---------------\n"
                  "From: [owner@example.com]\nCould you please share an update? "
                  "We are still reviewing")
        self.assertEqual(cases.kinds(quoted), ["answer"])

    def test_a_chat_is_one_message_each_side_and_its_housekeeping_is_dropped(self):
        msgs = cases.messages(CONVS[CASE_B])
        chat = [m for m in msgs if m["via"] == "chat"]
        self.assertEqual([m["who"] for m in chat], ["you", "stripe"])
        self.assertEqual(chat[0]["text"], "My payouts are stopped")
        self.assertNotIn("left the channel", chat[1]["text"])

    def test_a_message_held_twice_is_counted_once(self):
        twice = conv("open", "in_progress", [email("you", "Hello?", 3), email("you", "Hello?", 3)])
        self.assertEqual(len(cases.messages(twice)), 1)

    def test_marked_waiting_on_you_with_nothing_asked(self):
        out = cases.analyse(LIST, CONVS, NOW)
        a = by_id(out["cases"], CASE_A)
        self.assertEqual(a["says"], "waiting on you")
        self.assertIn("waiting_on_you_unasked", a["flags"])
        self.assertIn("unanswered", a["flags"])
        self.assertEqual((a["unanswered"], a["waitingDays"]), (2, 12))
        self.assertIn("escalated", a["flags"])
        self.assertEqual(a["closedOnYou"], 1)
        self.assertIn("holding", a["flags"])

    def test_waiting_on_you_is_fair_when_stripe_asked(self):
        asked = dict(CONVS)
        asked[CASE_A] = conv("open", "action_required",
                             [email("you", "Hello", 5), email("stripe", ASK, 4)])
        a = by_id(cases.analyse(LIST, asked, NOW)["cases"], CASE_A)
        self.assertTrue(a["pendingAsk"])
        self.assertNotIn("waiting_on_you_unasked", a["flags"])

    def test_the_set_shows_a_loop_and_names_the_case_to_keep(self):
        o = cases.analyse(LIST, CONVS, NOW)["overall"]
        self.assertEqual((o["open"], o["total"]), (2, 3))
        # the case closed before the oldest open one began is another matter
        self.assertEqual((o["related"], o["holds"], o["replies"]), (2, 3, 5))
        self.assertTrue(o["loop"])
        self.assertEqual(o["unasked"], [CASE_A])
        self.assertEqual(o["keep"], CASE_B)      # the one where a real answer came last
        self.assertEqual(o["longestWait"], 12)

    def test_one_quiet_case_is_not_a_loop(self):
        one = case_list((CASE_A, "OPEN", "email", 2, "payouts", "A question"))
        out = cases.analyse(one, {CASE_A: conv("open", "in_progress", [
            email("you", "A question", 2), email("stripe", ANSWER, 1)])}, NOW)
        self.assertFalse(out["overall"]["loop"])
        self.assertEqual(out["cases"][0]["flags"], [])

    def test_a_case_not_read_is_listed_and_raises_nothing(self):
        out = cases.analyse(LIST, {}, NOW)
        self.assertEqual(out["missing"], 3)
        self.assertTrue(all(not c["read"] and c["flags"] == [] for c in out["cases"]))
        self.assertFalse(cases.analyse(None, {}, NOW)["read"])

    def test_open_cases_are_read_first_and_the_reads_are_capped(self):
        many = case_list(*[("sco_" + f"{i:010d}", "CLOSED" if i % 2 else "OPEN", "email", i + 1,
                            "other", "x") for i in range(cases.MAX_CASES + 20)])
        want = cases.wanted(many)
        opened = [r["id"] for r in cases.listed(many) if r["status"] == "open"]
        self.assertEqual(len(want), cases.MAX_CASES)
        self.assertEqual(sorted(want[:len(opened)]), sorted(opened))   # every open one, first


class TestCheckup(unittest.TestCase):
    def run_it(self, acct=None, pers=None, bank=None, company=None):
        return checkup.run(business() if acct is None else acct,
                           people() if pers is None else pers,
                           banks() if bank is None else bank, company)

    def test_a_consistent_business_has_nothing_to_fix(self):
        out = self.run_it()
        self.assertEqual((out["counts"]["fix"], out["counts"]["check"]), (0, 0))
        self.assertGreaterEqual(out["counts"]["ok"], 5)

    def test_one_name_spelled_two_ways(self):
        out = self.run_it(bank=banks(account_holder_name="Tidewater Trading Co"))
        it = by_id(out["items"], "legal-name")
        self.assertEqual(it["state"], "fix")
        self.assertTrue(it["same"])
        self.assertEqual(len(it["values"]), 2)
        routes = {e["route"] for e in it["edits"]}
        self.assertEqual(routes, {checkup.ACCOUNT_EDIT, checkup.BANK_EDIT})
        self.assertEqual(it["edits"][1]["args"], {"id": BANK})

    def test_capitals_and_punctuation_are_not_a_mismatch(self):
        out = self.run_it(bank=banks(account_holder_name="TIDEWATER GOODS, LLC"))
        self.assertEqual(by_id(out["items"], "legal-name")["state"], "ok")

    def test_a_second_country_and_a_foreign_phone_are_worth_a_look(self):
        acct = business()
        acct["company"]["physical_address"] = {"line1": "Rua A 1", "city": "Lisboa",
                                               "postal_code": "1000", "country": "PT"}
        acct["company"]["phone"] = "+351210000000"
        out = self.run_it(acct=acct)
        self.assertEqual(by_id(out["items"], "second-country")["state"], "check")
        self.assertEqual(by_id(out["items"], "phone")["state"], "check")
        self.assertEqual(out["counts"]["fix"], 0)

    def test_the_registration_is_compared_with_the_account(self):
        out = self.run_it(company={"name": "Tidewater Goods LLC", "tax_id_number": "12-3459999",
                                   "phone_number": "+15035550100"})
        self.assertEqual(by_id(out["items"], "tax-id")["state"], "fix")

    def test_a_person_with_gaps_and_an_unverified_identity(self):
        pers = people(dob={"day": None, "month": None, "year": None},
                      verification={"status": "unverified", "details": "The document is blurry."})
        pers["data"][0]["address"]["city"] = ""
        out = self.run_it(pers=pers)
        gaps = by_id(out["items"], "person-0-gaps")
        self.assertEqual(gaps["state"], "fix")
        self.assertIn("date of birth", gaps["why"])
        self.assertIn("home address, city", gaps["why"])
        self.assertEqual(gaps["edits"][0]["args"], {"person": PERSON})
        ident = by_id(out["items"], "person-0-identity")
        self.assertEqual((ident["state"], ident["why"]), ("fix", "The document is blurry."))

    def test_nobody_represents_the_business(self):
        pers = people()
        pers["data"][0]["relationship"]["representative"] = False
        self.assertEqual(by_id(self.run_it(pers=pers)["items"], "representative")["state"], "fix")

    def test_a_representative_abroad_is_worth_a_look(self):
        pers = people()
        pers["data"][0]["address"]["country"] = "PT"
        self.assertEqual(by_id(self.run_it(pers=pers)["items"], "representative-country")["state"],
                         "check")

    def test_the_bank(self):
        self.assertEqual(by_id(self.run_it(bank={"object": "list", "data": []})["items"],
                               "bank")["state"], "fix")
        self.assertEqual(by_id(self.run_it(bank=banks(status="errored"))["items"],
                               "bank-0-status")["state"], "fix")
        self.assertEqual(by_id(self.run_it(bank=banks(currency="eur"))["items"],
                               "bank-currency")["state"], "check")

    def test_what_was_asked_before_is_checked_again(self):
        acct = business()
        acct["company"]["phone"] = ""
        it = by_id(self.run_it(acct=acct)["items"], "asked-before")
        self.assertEqual(it["state"], "fix")
        self.assertIn("Business phone", it["why"])
        self.assertNotIn("statement", it["why"].lower())   # a setting it cannot read is not judged
        self.assertEqual(by_id(self.run_it()["items"], "asked-before")["state"], "ok")

    def test_a_missing_field_is_said_once(self):
        acct = business()
        acct["business_profile"]["url"] = ""
        ids = [it["id"] for it in self.run_it(acct=acct)["items"]]
        self.assertIn("website", ids)
        self.assertNotIn("asked-before", ids)   # the website item already names it
        # Stripe asking for it now: the ask speaks for it, the check-up stays quiet
        asked = checkup.run(acct, people(), banks(), None, asked=["business_profile.url"])
        self.assertNotIn("website", [it["id"] for it in asked["items"]])
        self.assertNotIn("asked-before", [it["id"] for it in asked["items"]])
        # a second empty field is still listed, and the first one counted
        acct["company"]["phone"] = ""
        it = by_id(checkup.run(acct, people(), banks(), None, asked=["business_profile.url"])["items"],
                   "asked-before")
        self.assertTrue(it["title"].startswith("2 of the 6"), it["title"])
        self.assertIn("Business phone", it["why"])
        self.assertNotIn("website", it["why"].lower().replace("1 more", ""))
        self.assertIn("1 more is listed above", it["why"])

    def test_nothing_read_is_nothing_said(self):
        out = checkup.run(None)
        self.assertEqual(out["items"], [])
        self.assertFalse(out["read"]["account"])

    def test_plain_labels(self):
        self.assertEqual(plain.label("company.address.city"), "Registered business address: city")
        self.assertEqual(plain.label("company[tax_id]"), "Business tax ID number")
        self.assertEqual(plain.label(PERSON + ".dob.day", "Ana Souza"), "Ana Souza: date of birth")
        self.assertEqual(plain.label("owners.first_name"), "Owners: first name")
        self.assertEqual(plain.label("never_heard.of_this"), "Never heard: of this")


class TestSituation(unittest.TestCase):
    def test_sales_taken_and_nothing_paid(self):
        s = the_situation()
        self.assertEqual(s["headline"]["tone"], "bad")
        self.assertEqual(s["headline"]["title"], "Payouts stopped")
        self.assertIn("Stripe still takes your sales", s["headline"]["sub"])
        f = by_id(s["findings"], "selling-not-paid")
        self.assertIn("5,523.40 USD", " ".join(f["evidence"]))   # available + pending
        self.assertEqual(s["facts"]["blockedDays"], 34)           # since the last payout
        self.assertEqual(s["findings"][0]["id"], "selling-not-paid")

    def test_the_required_action_that_nobody_can_do(self):
        s = the_situation()
        f = by_id(s["findings"], "nothing-to-do")
        self.assertIn("Contact support for more information.", f["what"])
        self.assertIn("2 cases are open", f["what"])
        self.assertTrue(s["facts"]["supportOnly"])
        self.assertEqual(s["facts"]["asksOpen"], 0)
        self.assertEqual([a["how"] for a in s["asks"]], ["support"])
        self.assertTrue(by_id(s["findings"], "their-date"))

    def test_the_loop_the_blame_and_the_escalation(self):
        s = the_situation()
        self.assertIn("3 of Stripe's 5 replies", by_id(s["findings"], "support-loop")["what"])
        self.assertTrue(by_id(s["findings"], "blamed"))
        self.assertTrue(by_id(s["findings"], "escalation"))
        # the order a newcomer acts in: information, one message, the complaint;
        # taking sales elsewhere runs alongside, last
        self.assertEqual([p["id"] for p in s["plan"]], ["fix", "cases", "outside", "sales"])
        self.assertTrue(by_id(s["plan"], "fix")["done"])
        self.assertTrue(by_id(s["plan"], "sales")["meanwhile"])

    def test_each_step_says_why_with_its_numbers(self):
        # the owner reads the plan, not the findings: each step carries their facts
        s = the_situation()
        cases_step = by_id(s["plan"], "cases")["body"]
        self.assertIn("3 of Stripe's 5 replies", cases_step)
        self.assertIn("marked as waiting on you", cases_step)
        self.assertIn("leave the others alone", cases_step)
        self.assertNotIn("short reply", cases_step)
        self.assertNotIn(" .", cases_step)
        out = by_id(s["plan"], "outside")["body"]
        self.assertIn("binds you, not Stripe", out)
        self.assertIn("“Escalated”", out)
        self.assertIn("adds to what is held", by_id(s["plan"], "sales")["body"])

    def test_each_step_explains_itself_alone(self):
        # a tile is read cold: a short name, then what it is, what for, and the counts
        s = the_situation()
        tiles = {p["id"]: p for p in s["plan"]}
        self.assertEqual(tiles["fix"]["caption"], "Nothing is missing or mismatched")  # done
        said = tiles["cases"]["caption"]
        seen = cases.analyse(LIST, CONVS, NOW)
        kept = by_id(seen["cases"], seen["overall"]["keep"])["subject"]
        # the title says what it is; the caption is the case and what becomes of the others
        self.assertEqual(said, f"One message, ready to send, in one case: “{kept}”. "
                               "Leave your other open case as it is, and open no new one.")
        self.assertLessEqual(len(said.split()), 30)
        self.assertEqual(tiles["cases"]["toText"], "Review and send")   # the page sends it
        self.assertNotIn("earlier steps", said)                   # nothing left to settle
        out = tiles["outside"]["caption"]
        self.assertIn("Support has no deadline", out)
        self.assertIn("within 15 business days", out)
        self.assertIn("5,523.40 USD is held", s["headline"]["sub"])
        for p in s["plan"]:
            self.assertNotIn("figure", p)
            self.assertLessEqual(len(p["title"]), 20, p["title"])  # a name, not a sentence

    def test_the_message_step_says_what_becomes_of_the_other_cases(self):
        seen = cases.analyse(LIST, CONVS, NOW)
        keep = seen["overall"]["keep"]
        other = next(c for c in seen["cases"] if c["open"] and c["id"] != keep)
        # a question Stripe asked in another case is still answered there
        other["pendingAsk"] = True
        said = by_id(the_situation(cases=seen)["plan"], "cases")["caption"]
        self.assertIn("Stripe asked you something in your other open case: answer that "
                      "there. Write nothing else in it, and open no new one.", said)
        self.assertNotIn("Leave your other", said)
        # several others are counted, and the one case is still named
        seen["overall"]["open"] = 4
        said = by_id(the_situation(cases=seen)["plan"], "cases")["caption"]
        self.assertIn("Stripe asked you something in 1 of your other 3 open cases: answer "
                      "that there. Write nothing else in them, and open no new one.", said)
        other["pendingAsk"] = False
        # a question in the case that is kept is not a question in another one
        by_id(seen["cases"], keep)["pendingAsk"] = True
        said = by_id(the_situation(cases=seen)["plan"], "cases")["caption"]
        self.assertIn("Leave your other 3 open cases as they are, and open no new one.", said)
        self.assertIn("One message, ready to send, in one case: “", said)
        # one open case has no others to speak of
        seen["overall"]["open"] = 1
        said = by_id(the_situation(cases=seen)["plan"], "cases")["caption"]
        self.assertIn("One message, ready to send in your open case, “", said)
        self.assertTrue(said.endswith("”. Open no new one."), said)
        self.assertNotIn("other", said)
        # the owner's own title can run to a line: it is cut at a word inside the sentence
        by_id(seen["cases"], keep)["subject"] = ("Re: Verification case — unrequest the six "
                                                 "Financial Accounts capabilities")
        said = by_id(the_situation(cases=seen)["plan"], "cases")["caption"]
        self.assertIn("“Re: Verification case — unrequest the…”.", said)
        self.assertEqual(situation._short("Payouts"), "Payouts")
        self.assertEqual(situation._short("x" * 50), "x" * 39 + "…")
        self.assertEqual(situation._short("a" * 39 + " b"), "a" * 39 + "…")
        self.assertEqual(situation._short("a" * 38 + " b"), "a" * 38 + " b")   # 40: fits
        # a cut never ends on the punctuation it stopped at
        self.assertEqual(situation._short("Verification case for the six accounts: unrequest them"),
                         "Verification case for the six accounts…")

    def test_a_real_requirement_is_answerable(self):
        acct = business()
        acct["requirements"]["currently_due"] = ["company.tax_id", "company.verification.document"]
        acct["requirements"]["past_due"] = []
        known = lambda route, field: field != "company[tax_id]"   # noqa: E731
        s = the_situation(account=acct, requirements=req_mod.collect(acct, None, people()),
                          known=known)
        how = {a["key"]: a["how"] for a in s["asks"]}
        # a field the map lacks is answered like any other, and says so
        self.assertEqual(how, {"company.tax_id": "form",
                               "company.verification.document": "upload"})
        self.assertEqual({a["key"]: a["mapped"] for a in s["asks"]},
                         {"company.tax_id": False, "company.verification.document": True})
        self.assertEqual({a["key"]: a["purpose"] for a in s["asks"]},
                         {"company.tax_id": "", "company.verification.document":
                          "additional_verification"})
        self.assertEqual(s["facts"]["asksOpen"], 2)
        asks = by_id(s["plan"], "asks")
        self.assertEqual(asks["at"], "asks")
        self.assertTrue(asks["caption"].startswith("Stripe is waiting for 2 things from you: "))
        for a in s["asks"]:
            self.assertIn(a["label"], asks["caption"])
        self.assertEqual(s["plan"][0]["id"], "asks")             # answered before anything
        cases_step = by_id(s["plan"], "cases")
        self.assertIn("Do the earlier steps first", cases_step["caption"])
        self.assertTrue(by_id(s["findings"], "asks"))

    def test_a_healthy_account_is_told_so(self):
        acct = business(payouts_enabled=True, dashboard_account_status="enabled")
        acct["requirements"] = {"past_due": [], "currently_due": [], "disabled_reason": None}
        s = situation.build(NOW, ACCT, account=acct, balance=BALANCE, paused={"paused": False},
                            risk={"tasks": []}, requirements=req_mod.collect(acct, None, people()),
                            cases=cases.analyse(case_list(), {}, NOW),
                            checkup=checkup.run(acct, people(), banks(), None), persons=people())
        self.assertEqual(s["headline"]["tone"], "ok")
        self.assertEqual([f["id"] for f in s["findings"]], ["clear"])
        self.assertEqual(s["facts"]["held"], [])
        self.assertNotIn("outside", [p["id"] for p in s["plan"]])

    def test_nothing_read_says_so(self):
        s = situation.build(NOW, ACCT)
        self.assertEqual(s["headline"]["tone"], "unknown")
        self.assertEqual((s["findings"], s["plan"]), ([], []))

    def test_the_plain_pages_never_speak_in_routes(self):
        s = the_situation()
        said = json.dumps([s["headline"], s["findings"], s["plan"],
                           [a["label"] for a in s["asks"]]])
        for wire in ("GET /", "POST /", "/v1/", "/ajax/", "graphql", "interv_", "past_due",
                     "action_required", ACCT):
            self.assertNotIn(wire, said)

    def test_the_drafts_carry_the_facts(self):
        s = the_situation()
        self.assertIn(ACCT, s["drafts"]["keep"])
        self.assertIn("5,523.40 USD", s["drafts"]["keep"])
        # one message, in one case: the other cases' wrong status is a line in it
        self.assertEqual(list(s["drafts"]), ["keep"])
        self.assertIn("is shown as waiting on me, though", s["drafts"]["keep"])
        self.assertIn("the only case I will write in", s["drafts"]["keep"])


class TestRecourse(unittest.TestCase):
    def test_the_doors_follow_the_account_s_country(self):
        us = recourse.doors("US", "CA")
        self.assertIn("California", us["bodies"][1]["name"])
        self.assertIn("Delaware", recourse.doors("us", "de")["bodies"][1]["name"])
        self.assertIn("Financial Ombudsman", recourse.doors("GB")["bodies"][1]["name"])
        self.assertIn("FSPO", recourse.doors("FR")["bodies"][1]["name"])
        self.assertEqual(recourse.doors("DE")["entity"], recourse.doors("IE")["entity"])
        self.assertIn("Banco Central", recourse.doors("BR")["bodies"][2]["name"])

    def test_an_unknown_country_still_has_the_first_door(self):
        d = recourse.doors("ZZ")
        self.assertFalse(d["known"])
        self.assertEqual(len(d["bodies"]), 1)
        self.assertIn("not looked up", d["note"])
        self.assertEqual(recourse.doors("")["bodies"][0]["name"], d["bodies"][0]["name"])

    def test_every_door_is_sourced_and_links_out_safely(self):
        for country in list(recourse.REGION) + ["ZZ"]:
            d = recourse.doors(country, "TX")
            self.assertEqual(d["bodies"][0]["name"], "Stripe's formal complaints process")
            for b in d["bodies"]:
                self.assertTrue(b["source"].startswith("https://"), b["name"])
                for key in ("name", "kind", "who", "first", "then", "cost"):
                    self.assertTrue(b[key], (country, b["name"], key))
                for link in b["how"]:
                    self.assertTrue(link["url"].startswith(("https://", "mailto:")), link)

    def test_the_letter_states_only_what_the_record_shows(self):
        s = the_situation()
        text = recourse.letter(s["facts"])
        for want in ("Tidewater Goods", ACCT, "5,523.40 USD", "3 say only", "2 cases since",
                     "1 open case is marked as waiting on me"):
            self.assertIn(want, text)
        quiet = dict(s["facts"], cases=dict(s["facts"]["cases"], closedOnYou=0, unasked=0,
                                            holds=0, longestWait=0), payoutsOff=False, held=[])
        calm = recourse.letter(quiet)
        for absent in ("closed without an answer", "waiting on me", "say only", "holds",
                       "Payouts to my bank account are stopped"):
            self.assertNotIn(absent, calm)

    def test_the_record_is_one_dated_line_per_event(self):
        s = the_situation()
        text = recourse.record(s["facts"], cases.analyse(LIST, CONVS, NOW)["cases"])
        self.assertEqual(text.count("Case opened"), 3)
        self.assertIn("Stripe closed the case", text)
        self.assertIn("no question, no date", text)
        self.assertNotIn("Still nothing", text)      # dates and kinds, never the messages


# -- the engine: the situation from held answers ------------------------------------------

# the smallest file the upload checks accept as an image
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


class StoryWire:
    """Answers the situation's reads from the invented account above."""

    def __init__(self):
        self.calls: list[tuple[str, str]] = []
        self.writes: dict[str, tuple[int, dict]] = {}      # path -> (status, body) for a POST
        self.sent: list[tuple[str, str, bytes, dict]] = [] # (base, path, body, headers) of each
        self.answers = {
            "/v1/account": business(), "/v1/balance": BALANCE,
            "/ajax/banking/payouts_paused": {"paused": True},
            "/v1/risk/ui/account_status_banner": {"banner": None},
            "/v1/risk/account_status": RISK,
            f"/v1/accounts/{ACCT}/persons": people(),
            f"/v1/accounts/{ACCT}/capabilities": {"object": "list", "data": []},
            f"/v1/accounts/{ACCT}/external_accounts": banks(),
            "/ajax/atlas/company": {"name": "Tidewater Goods LLC"},
            "/v1/reporting/execute_data_story": LIST,
        }
        for cid, body in CONVS.items():
            self.answers[f"/ajax/support/copilot/support_conversations/{cid}"] = body

    def __call__(self, method, path, cls, s, data, headers, base=tr_mod.BASE):
        bare = path.split("?")[0]
        self.calls.append((method, bare))
        if method == "GET" and bare in self.answers:
            return 200, json.dumps(self.answers[bare]).encode()
        if method != "GET" and bare in self.writes:
            self.sent.append((base, bare, data or b"", dict(headers)))
            status, body = self.writes[bare]
            return status, json.dumps(body).encode()
        return 404, json.dumps({"error": {"message": "not routed in the fake"}}).encode()


class FakeMgr:
    def __init__(self, cfg):
        self.cfg = cfg
        self.s = sess_mod.Session("cookie-" + "C" * 20, FAKE_KEY, "token-" + "X" * 20,
                                  "owner@example.com", "usr_" + "U" * 10, ACCT, time.time())

    def current(self, wall=False):
        return self.s

    def refresh(self, reason="", stale=None):
        raise AssertionError("no refresh expected")

    def status(self):
        return {"session": self.s.describe(), "browser": "firefox"}


CAT = cat_mod.Catalog()
TREE = tree_mod.Tree(CAT)


def make_engine():
    cfg = {"account_id": ACCT, "expected_email": "owner@example.com",
           "session": {"browser": "firefox", "dir": tempfile.mkdtemp(prefix="sit-test-"),
                       "name": "t"},
           "stripe_version_v1": "2025-06-30.basil",
           "stripe_version_gateway": "2026-12-02-19.internal", "login_wall_timeout_s": 1}
    tr = tr_mod.Transport(FakeMgr(cfg), rate_rps=0, client="panel")
    wire = StoryWire()
    tr._wire = wire
    return eng.Engine(cfg, {"id": ACCT, "label": "Test"}, CAT, TREE, False, transport=tr), wire


def run_check(e) -> None:
    e.start_scan("checkup", e.situation_plan(), True, follow=e.case_plan)
    deadline = time.time() + 20
    while e.scan_state["running"] and time.time() < deadline:
        time.sleep(0.01)


class TestEngineSituation(unittest.TestCase):
    def test_every_read_of_the_plan_is_a_route_in_the_map(self):
        for rid, _args in eng.SITUATION_READS:
            self.assertIn(rid, CAT.by_id)
            self.assertTrue(tree_mod.is_read(CAT.by_id[rid]), rid)
        self.assertTrue(tree_mod.is_read(CAT.by_id[cases.CASE_ROUTE]))
        for rid in (checkup.ACCOUNT_EDIT, checkup.PERSON_EDIT, checkup.BANK_EDIT):
            self.assertTrue(CAT.by_id[rid]["w"], rid)

    def test_asking_reads_nothing(self):
        e, wire = make_engine()
        s = e.situation(NOW)
        self.assertEqual(wire.calls, [])
        self.assertEqual(s["headline"]["tone"], "unknown")
        self.assertFalse(s["cases"]["read"])

    def test_one_check_reads_the_account_then_each_case(self):
        e, wire = make_engine()
        run_check(e)
        self.assertEqual(e.scan_state["total"], len(eng.SITUATION_READS) + 3)
        self.assertEqual(e.scan_state["errors"], 0)
        paths = [p for _m, p in wire.calls]
        self.assertTrue(all(m == "GET" for m, _p in wire.calls))
        first_case = min(i for i, p in enumerate(paths) if "support_conversations" in p)
        self.assertGreater(first_case, paths.index("/v1/reporting/execute_data_story"))
        sent = len(wire.calls)
        s = e.situation(NOW)
        self.assertEqual(len(wire.calls), sent)             # built from what is held
        self.assertTrue(by_id(s["findings"], "support-loop"))
        self.assertEqual(s["cases"]["missing"], 0)
        self.assertEqual(s["doors"]["country"], "US")
        self.assertIn("Tidewater Goods", s["letter"])
        self.assertIs(e.situation(NOW), s)                  # the same answer until a read lands
        self.assertTrue(s["writes"])

    def test_a_field_the_map_lacks_is_offered_and_marked(self):
        e, wire = make_engine()
        wire.answers[f"/v1/accounts/{ACCT}/persons"] = people(
            dob={"day": None, "month": None, "year": None})
        wire.answers[f"/v1/accounts/{ACCT}/persons"]["data"][0]["address"]["city"] = ""
        run_check(e)
        gaps = by_id(e.situation(NOW)["checkup"]["items"], "person-0-gaps")
        fields = {f["n"]: f for f in gaps["edits"][0]["fields"]}
        # every gap has its field: the date of birth (not in the map for this route:
        # marked, sent all the same) and the whole address (mapped)
        self.assertEqual(list(fields), ["dob[day]", "dob[month]", "dob[year]"]
                         + [f"address[{k}]" for k in checkup.ADDRESS_KEYS])
        self.assertEqual({n for n, f in fields.items() if not f["known"]},
                         {"dob[day]", "dob[month]", "dob[year]"})
        self.assertEqual(gaps["edits"][0]["route"], checkup.PERSON_EDIT)
        self.assertEqual(gaps["edits"][0]["args"], {"person": PERSON})
        self.assertEqual(fields["address[line1]"]["value"], "9 Mill Lane")
        self.assertEqual(gaps["dashUrl"], "https://dashboard.stripe.com/" + ACCT
                         + "/settings/update/summary/persons/" + PERSON)
        self.assertEqual(e.dash_link("bank"), "https://dashboard.stripe.com/settings/payouts")
        self.assertEqual(e.dash_link(""), "")

    def test_a_reply_is_sent_in_the_case_and_shown_until_stripe_has_it(self):
        e, wire = make_engine()
        run_check(e)
        path = f"/ajax/support/copilot/support_conversations/{CASE_A}"
        wire.writes[path] = (200, {"id": CASE_A})
        with self.assertRaises(tr_mod.Refused):
            e.reply(CASE_A, "  \n ")
        self.assertEqual(wire.sent, [])
        r = e.reply(CASE_A, "Still waiting.\n\nPlease release the payouts.")
        self.assertTrue(r["sent"] and r["ok"])
        self.assertEqual(len(wire.sent), 1)                              # once
        base, sent_path, body, headers = wire.sent[0]
        self.assertEqual((base, sent_path), (tr_mod.BASE, path))
        self.assertEqual(parse_qs(body.decode()),
                         {"message": ["Still waiting. ¶ Please release the payouts."]})
        a = by_id(e.situation(NOW)["cases"]["cases"], CASE_A)
        self.assertEqual([x["text"] for x in a["ledger"] if x["pending"]],
                         ["Still waiting. ¶ Please release the payouts."])
        # a refused reply is not remembered
        wire.writes[path] = (400, {"error": {"message": "no"}})
        self.assertFalse(e.reply(CASE_A, "Second")["ok"])
        a = by_id(e.situation(NOW)["cases"]["cases"], CASE_A)
        self.assertEqual(sum(1 for x in a["ledger"] if x["pending"]), 1)

    def test_the_same_send_asks_before_it_goes_twice(self):
        e, wire = make_engine()
        path = f"/ajax/support/copilot/support_conversations/{CASE_A}"
        wire.writes[path] = (200, {"id": CASE_A})
        self.assertTrue(e.reply(CASE_A, "Hello there.", again=False)["sent"])
        r = e.reply(CASE_A, "Hello there.", again=False)
        self.assertFalse(r["sent"])
        self.assertEqual(len(wire.sent), 1)                 # the second one stayed here
        self.assertEqual((r["repeat"]["state"], r["repeat"]["what"]), ("sent", "message"))
        self.assertIn("Stripe took it", r["repeat"]["says"])
        self.assertIn("a second time", r["repeat"]["says"])
        # the same words laid out differently are the same message to Stripe
        self.assertFalse(e.reply(CASE_A, "Hello\nthere.", again=False)["sent"])
        # other words, or another case, are not a repeat
        self.assertTrue(e.reply(CASE_A, "Something else.", again=False)["sent"])
        self.assertIsNone(e.repeat(cases.REPLY_ROUTE,
                                   {cases.CASE_PARAM: CASE_B, "message": "Hello there."}))
        # asked for again, it goes, and the receipt still names the first
        r = e.reply(CASE_A, "Hello there.")
        self.assertTrue(r["sent"])
        self.assertEqual(r["repeat"]["state"], "sent")
        self.assertEqual(len(wire.sent), 3)
        # it is forgotten after a while
        args = {cases.CASE_PARAM: CASE_A, "message": "Hello there."}
        self.assertIsNotNone(e.repeat(cases.REPLY_ROUTE, args))
        self.assertIsNotNone(e.repeat(cases.REPLY_ROUTE, dict(args, message="Hello\nthere.")))
        self.assertIsNone(e.repeat(cases.REPLY_ROUTE, args,
                                   now=time.time() + eng.REPEAT_WINDOW_S + 1))

    def test_what_stripe_refused_is_not_a_repeat(self):
        e, wire = make_engine()
        path = f"/ajax/support/copilot/support_conversations/{CASE_A}"
        wire.writes[path] = (400, {"error": {"message": "no"}})
        self.assertTrue(e.reply(CASE_A, "Hello.", again=False)["sent"])
        self.assertTrue(e.reply(CASE_A, "Hello.", again=False)["sent"])
        self.assertEqual(len(wire.sent), 2)

    def test_the_same_file_asks_before_it_goes_twice(self):
        e, wire = make_engine()
        wire.writes["/v1/files"] = (200, {"id": "file_" + "F" * 12, "object": "file"})
        wire.writes[f"/v1/accounts/{ACCT}/persons/{PERSON}"] = (200, {"id": PERSON})
        route = "POST /v1/accounts/{account}/persons/{person}"
        key = PERSON + ".verification.document"
        up = upload_mod.from_bytes("file", "id.png", PNG)
        self.assertTrue(e.attach(route, {"person": PERSON}, "verification[document]", key, up,
                                 again=False)["ok"])
        r = e.attach(route, {"person": PERSON}, "verification[document]", key,
                     upload_mod.from_bytes("file", "renamed.png", PNG), again=False)
        self.assertEqual((r["sent"], r["step"], r["repeat"]["what"]), (False, "upload", "file"))
        self.assertEqual(len(wire.sent), 2)                 # one upload, one attach, no more
        other = upload_mod.from_bytes("file", "id.png", PNG + b"x")
        self.assertTrue(e.attach(route, {"person": PERSON}, "verification[document]", key,
                                 other, again=False)["ok"])

    def test_a_send_nobody_answered_may_have_arrived(self):
        e, wire = make_engine()
        path = f"/ajax/support/copilot/support_conversations/{CASE_A}"
        tries = []

        def silent(method, p, *a, **k):
            if method != "GET" and p.split("?")[0] == path:
                tries.append(p)
                raise TimeoutError("timed out")
            return wire(method, p, *a, **k)
        e.tr._wire = silent
        w = tr_mod.Watch()
        with mock.patch.object(tr_mod, "_pause"), tr_mod.watched(w):
            with self.assertRaises(tr_mod.TransportError):
                e.reply(CASE_A, "Hello.", again=False)
        self.assertEqual(len(tries), tr_mod.MAX_ATTEMPTS)
        self.assertEqual((w.attempt, w.of, w.why, w.left, w.stage),
                         (tr_mod.MAX_ATTEMPTS, tr_mod.MAX_ATTEMPTS, "no answer", True, 1))
        r = e.reply(CASE_A, "Hello.", again=False)
        self.assertFalse(r["sent"])
        self.assertEqual(r["repeat"]["state"], "unknown")
        self.assertIn("may or may not have arrived", r["repeat"]["says"])
        self.assertEqual(len(tries), tr_mod.MAX_ATTEMPTS)   # asking sent nothing

    def test_stopping_ends_the_attempts(self):
        e, wire = make_engine()
        path = f"/ajax/support/copilot/support_conversations/{CASE_A}"
        tries = []
        w = tr_mod.Watch()

        def silent(method, p, *a, **k):
            if method != "GET" and p.split("?")[0] == path:
                tries.append(p)
                w.stop()                    # the owner stops waiting while it is out
                raise TimeoutError("timed out")
            return wire(method, p, *a, **k)
        e.tr._wire = silent
        t0 = time.monotonic()
        with tr_mod.watched(w):
            with self.assertRaises(tr_mod.Stopped):
                e.reply(CASE_A, "Hello.", again=False)
        self.assertEqual(len(tries), 1)                     # no second attempt
        self.assertLess(time.monotonic() - t0, 1.0)         # and no wait for one
        self.assertEqual(e.repeat(cases.REPLY_ROUTE, {cases.CASE_PARAM: CASE_A,
                                                      "message": "Hello."})["state"], "unknown")
        self.assertIsNone(tr_mod.watching())                # the watch ends with its block

    def test_a_stop_ends_the_wait_between_attempts(self):
        e, wire = make_engine()
        path = f"/ajax/support/copilot/support_conversations/{CASE_A}"
        tries = []
        w = tr_mod.Watch()

        def silent(method, p, *a, **k):
            if method != "GET" and p.split("?")[0] == path:
                tries.append(p)
                raise TimeoutError("timed out")
            return wire(method, p, *a, **k)
        e.tr._wire = silent
        threading.Timer(0.15, w.stop).start()       # the wait before attempt 2 is 1.5 s
        t0 = time.monotonic()
        with tr_mod.watched(w):
            with self.assertRaises(tr_mod.Stopped):
                e.reply(CASE_A, "Hello.", again=False)
        took = time.monotonic() - t0
        self.assertEqual(len(tries), 1)
        self.assertTrue(0.1 < took < 1.0, took)

    def test_stopped_before_it_left_sends_nothing(self):
        e, wire = make_engine()
        path = f"/ajax/support/copilot/support_conversations/{CASE_A}"
        wire.writes[path] = (200, {"id": CASE_A})
        w = tr_mod.Watch()
        w.stop()
        with tr_mod.watched(w):
            with self.assertRaises(tr_mod.Stopped):
                e.reply(CASE_A, "Hello.", again=False)
        self.assertEqual(wire.sent, [])
        self.assertFalse(w.left)
        self.assertIsNone(e.repeat(cases.REPLY_ROUTE, {cases.CASE_PARAM: CASE_A,
                                                       "message": "Hello."}))

    def test_what_a_repeat_is_told(self):
        self.assertEqual(plain.ago(2), "a moment ago")
        self.assertEqual(plain.ago(40), "40 seconds ago")
        self.assertEqual(plain.ago(200), "3 minutes ago")
        self.assertIn("already on its way", plain.repeat_says("sending", "file", 12))
        self.assertIn("second copy", plain.repeat_says("sent", "file", 12))
        self.assertIn("exactly this", plain.repeat_says("sent", "anything", 12))
        for state in ("sent", "unknown", "sending"):
            for what in ("message", "file", "change"):
                said = plain.repeat_says(state, what, 40)
                self.assertNotRegex(said, r"POST|/v1|/ajax|\b\d{3}\b|sco_|file_")

    def test_a_document_is_uploaded_and_attached_in_one_step(self):
        e, wire = make_engine()
        file_id = "file_" + "F" * 12
        wire.writes["/v1/files"] = (200, {"id": file_id, "object": "file"})
        wire.writes["/v1/account"] = (200, {"id": ACCT})
        wire.writes[f"/v1/accounts/{ACCT}/persons/{PERSON}"] = (200, {"id": PERSON})
        up = upload_mod.from_bytes("file", "id.png", PNG)
        r = e.attach("POST /v1/accounts/{account}/persons/{person}", {"person": PERSON},
                     "verification[document]", PERSON + ".verification.document", up)
        self.assertEqual((r["step"], r["ok"], r["file"], r["purpose"]),
                         ("attach", True, file_id, "identity_document"))
        (b1, p1, d1, _h1), (b2, p2, d2, _h2) = wire.sent
        self.assertEqual((b1, p1), ("https://files.stripe.com", "/v1/files"))
        self.assertIn(b'name="purpose"\r\n\r\nidentity_document', d1)
        self.assertEqual((b2, p2), (tr_mod.BASE, f"/v1/accounts/{ACCT}/persons/{PERSON}"))
        self.assertEqual(parse_qs(d2.decode()), {"verification[document][front]": [file_id]})
        # a list of files takes it as a list; the company's document has its own purpose
        wire.sent.clear()
        e.attach("POST /v1/account", {}, "documents[bank_account_ownership_verification][files]",
                 "documents.bank_account_ownership_verification.files",
                 upload_mod.from_bytes("file", "bank.png", PNG))
        self.assertIn(b"account_requirement", wire.sent[0][2])
        self.assertEqual(parse_qs(wire.sent[1][2].decode()),
                         {"documents[bank_account_ownership_verification][files][]": [file_id]})
        # an upload that does not land stops there: nothing is written after it
        wire.sent.clear()
        wire.writes["/v1/files"] = (400, {"error": {"message": "too large"}})
        r = e.attach("POST /v1/account", {}, "company[verification][document]",
                     "company.verification.document",
                     upload_mod.from_bytes("file", "reg.png", PNG))
        self.assertEqual((r["step"], r["ok"], len(wire.sent)), ("upload", False, 1))
        self.assertIn(b"additional_verification", wire.sent[0][2])

    def test_an_unverified_identity_names_where_its_document_goes(self):
        pers = people(verification={"status": "unverified", "document": {}})
        acct = business()
        acct["company"]["verification"] = {"status": "unverified", "document": {}}
        items = checkup.run(acct, pers, banks(), None)["items"]
        self.assertEqual(by_id(items, "person-0-identity")["doc"],
                         {"route": checkup.PERSON_EDIT, "args": {"person": PERSON},
                          "field": "verification[document]",
                          "key": PERSON + ".verification.document"})
        self.assertEqual(by_id(items, "business-verification")["doc"]["field"],
                         "company[verification][document]")
        self.assertIsNone(by_id(items, "tax-id")["doc"])        # nothing a document settles

    def test_where_a_document_goes(self):
        f = req_mod.file_field
        self.assertEqual(f("verification[document]"), ("verification[document][front]", False))
        self.assertEqual(f("verification[document][back]"),
                         ("verification[document][back]", False))
        self.assertEqual(f("documents[x][files]"), ("documents[x][files]", True))
        p = req_mod.upload_purpose
        self.assertEqual(p("person_abc.verification.additional_document"), "identity_document")
        self.assertEqual(p("company.verification.document"), "additional_verification")
        self.assertEqual(p("documents.company_license.files"), "account_requirement")
        self.assertEqual(p("company.tax_id"), "")

    def test_no_secret_reaches_the_situation(self):
        e, _wire = make_engine()
        run_check(e)
        blob = json.dumps(e.situation(NOW), default=str)
        for secret in (FAKE_KEY, "cookie-" + "C" * 20, "token-" + "X" * 20):
            self.assertNotIn(secret, blob)


if __name__ == "__main__":
    unittest.main(verbosity=1)
