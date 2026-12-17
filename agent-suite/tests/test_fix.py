"""Fix instructions and prepared fixes — no wire.

remedies (every rule and every published disabled reason has advice, every
step names a real route), the advice on findings in look "attention", the
error advice on a failed call, call "prepare" (what it fills, from where,
what it refuses to fill, and that the call it names sends what it showed),
and a write that answered 5xx being reported as unsure.

    python3 -I agent-suite/tests/test_fix.py
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import _guard  # noqa: E402,F401 — no real browser, Keychain, Stripe or identity.json

from strike import catalog as cat_mod  # noqa: E402
from strike import config as config_mod  # noqa: E402
from strike import call_builder as cb_mod  # noqa: E402
from strike import memory as mem_mod  # noqa: E402
from strike import prepare as prep_mod  # noqa: E402
from strike import remedies  # noqa: E402
from strike import requirements as req_mod  # noqa: E402
from strike import signals  # noqa: E402
from strike import tools as tools_mod  # noqa: E402
from strike import vault as vault_mod  # noqa: E402

import test_many as tm  # noqa: E402  (its Wire fake; importing it guards the browser)

CAT = cat_mod.Catalog()
ACCT = tm.ACCT

# Stripe's published enums (2026-11-18 spec): account and capability
# requirements.disabled_reason
DISABLED_REASONS = (
    "action_required.requested_capabilities", "listed", "other", "platform_paused",
    "rejected.fraud", "rejected.incomplete_verification", "rejected.listed",
    "rejected.other", "rejected.platform_fraud", "rejected.platform_other",
    "rejected.platform_terms_of_service", "rejected.terms_of_service",
    "requirements.past_due", "requirements.pending_verification", "under_review",
    "paused.inactivity", "pending.onboarding", "pending.review", "platform_disabled",
    "rejected.inactivity", "rejected.unsupported_business", "requirements.fields_needed")


def tearDownModule():
    CAT.close()


def _all_advice():
    yield from remedies.DISABLED.values()
    yield from remedies.ENABLED.values()
    yield from (a for _rx, a in remedies.FLAGS)
    yield from remedies.STATUS.values()
    yield from remedies.HTTP.values()
    yield remedies.SUBSCRIPTION
    yield remedies.CAPABILITY
    for _p, why, steps in remedies.ERROR_FAMILIES:
        yield {"why": why, "steps": list(steps)}


class TestRemedies(unittest.TestCase):
    def test_every_route_a_step_names_exists(self):
        for rid in remedies.ROUTES:
            self.assertIn(rid, CAT.by_id, rid)
        for a in _all_advice():
            for st in a["steps"]:
                if st["verb"] in ("call", "write"):
                    self.assertTrue(st["at"] in CAT.by_id or st["at"] in remedies.PLACES,
                                    st["at"])
                    if st["at"] in CAT.by_id:       # a write step is a write, a read a read
                        self.assertEqual(bool(CAT.by_id[st["at"]]["w"]),
                                         st["verb"] == "write", st["at"])
                elif st["verb"] == "look":
                    self.assertIn(st["at"], remedies.PLACES)
                if st.get("fill"):
                    self.assertIn("{" + st["fill"] + "}", st["at"])

    def test_every_published_disabled_reason_is_explained(self):
        for v in DISABLED_REASONS:
            a = remedies.for_disabled(v)
            self.assertTrue(a["why"] and not a["why"].startswith("Stripe disabled it ("), v)

    def test_error_families(self):
        docs = remedies.for_errors(["verification_document_expired"])
        self.assertIn("document", docs["why"])
        self.assertIn(remedies.FILES, [s["at"] for s in docs["steps"]])
        mixed = remedies.for_errors(["invalid_address_registered_agent_address"] * 4
                                    + ["verification_document_type_not_supported"])
        self.assertTrue(mixed["why"].startswith("The address is not accepted"))   # most codes first
        self.assertIn("Also:", mixed["why"])
        self.assertIn(remedies.FILES, [s["at"] for s in mixed["steps"]])
        self.assertIn("could not verify", remedies.for_errors(["something_new"])["why"])

    def test_every_rule_the_scanner_has_gets_advice(self):
        body = {
            "id": ACCT, "object": "account", "livemode": True,
            "payouts_enabled": False, "charges_enabled": False, "details_submitted": False,
            "requirements": {"past_due": ["company.tax_id"], "current_deadline": 1900000000,
                             "disabled_reason": "requirements.past_due",
                             "errors": [{"code": "invalid_tax_id", "reason": "bad",
                                         "requirement": "company.tax_id"}]},
            "settings": {"payouts": {"payouts_paused": True}},
            "disputes": {"data": [{"id": "dp_1", "object": "dispute",
                                   "status": "needs_response"}]},
            "tasks": [{"title": "Answer us", "urgency": "urgent"}],
            "counters": {"unanswered_count": 2},
            "previous_attributes": {"requirements": {"past_due": ["was.here"]}},
        }
        got = signals.scan("GET /v1/account", 200, "live", body)
        rules = {s["rule"] for s in got}
        self.assertTrue({"requirements", "deadline", "disabled_reason", "errors", "enabled",
                         "flag", "status", "task", "count"} <= rules, rules)
        self.assertFalse(any("was.here" in s["detail"] for s in got))   # history is not news
        for s in got:
            self.assertTrue(s["fix"]["why"], s)
        dispute = next(s for s in got if s["rule"] == "status")
        self.assertIn('call "GET /v1/disputes/{dispute}" args={"dispute": "dp_1"}',
                      dispute["fix"]["next"])
        self.assertIn('"POST /v1/disputes/{dispute}" args={"dispute": "dp_1"} dry_run=true',
                      dispute["fix"]["next"])
        errs = next(s for s in got if s["rule"] == "errors")
        self.assertEqual(errs["codes"], ["invalid_tax_id"])
        self.assertIn("tax id", errs["fix"]["why"])
        for status, word in ((403, "permission"), (404, "Not routed"), (400, "parameter"),
                             (502, "Stripe failed")):
            (s,) = signals.scan("GET /v1/balance", status, "", {"error": {"message": "x"}})
            self.assertIn(word, s["fix"]["why"])
        (s,) = signals.scan("GET /v1/balance", 200, "test", {"object": "balance", "livemode": False})
        self.assertEqual((s["rule"], s["fix"]["next"]), ("sandbox", "session"))
        (s,) = signals.scan("GET /v1/x", 200, "test", {"data": [{"livemode": False}]})
        self.assertEqual((s["rule"], s["fix"]["next"]), ("sandbox", 'look "GET /v1/account"'))
        (s,) = signals.scan("POST /graphql?name=Q", 200, "", {"errors": [{"message": "m"}]})
        self.assertIn("$variable", s["fix"]["why"])
        (s,) = signals.scan("GET /v1/alerts", 200, "live", {"data": [{"title": "T"}]})
        self.assertEqual(s["rule"], "notice")

    def test_a_step_never_repeats_the_read_the_finding_came_from(self):
        body = {"id": "po_1", "object": "payout", "status": "failed"}
        (s,) = signals.scan("GET /v1/payouts/{payout}", 200, "live", body)
        self.assertNotIn("GET /v1/payouts/{payout}", s["fix"]["next"])
        self.assertIn("external_accounts", s["fix"]["next"])

    def test_many_owners_fan_out_and_are_capped(self):
        sig = {"owners": [f"po_{i}" for i in range(9)]}
        text = remedies.render_step(remedies.read("GET /v1/payouts/{payout}", fill="payout"), sig)
        self.assertIn('each={"payout": ["po_0", "po_1", "po_2", "po_3", "po_4"]}', text)
        self.assertIn("+4 more", text)

    def test_risk_review_requirements_point_at_the_review(self):
        (s,) = [x for x in signals.scan("GET /v1/account", 200, "live", {
            "object": "account", "requirements": {"past_due": ["interv_1.ask.support"]}})
            if x["rule"] == "requirements"]
        self.assertIn("risk review", s["fix"]["why"])
        self.assertNotIn("prepare", s["fix"]["next"])

    def test_stripe_error_reads_both_shapes(self):
        e = remedies.stripe_error({"error": {"code": "parameter_missing", "param": "a[b]",
                                             "message": "Missing required param: a[b]."}})
        self.assertEqual((e["code"], e["param"]), ("parameter_missing", "a[b]"))
        e = remedies.stripe_error({"errors": [
            {"message": 'Variable "$id" of required type "ID!" was not provided.',
             "extensions": {"code": "BAD_USER_INPUT"}},
            {"message": 'Variable "$n" got invalid value'}]})
        self.assertEqual((e["code"], e["variables"]), ("BAD_USER_INPUT", ["id", "n"]))
        self.assertEqual(remedies.stripe_error("x")["message"], "")


class TestAttentionAdvice(tm.TmpCase):
    def test_findings_say_why_and_what_next_once(self):
        t = tm.tools_on(self.tmp, tm.Wire(tm.account_route(past_due=("company.tax_id",))))
        t.look("requirements")
        t.call("GET /v1/account")            # the same findings, stored twice
        out = t.look("attention")
        self.assertIn("      why: ", out)
        self.assertIn('      next: look "requirements"', out)
        self.assertIn("fix: as for", out)    # advice given once, then pointed to
        self.no_secret(out)


# -- errors a call answers with ------------------------------------------------------------

class TestErrorAdvice(tm.TmpCase):
    def route(self, status, body):
        def r(method, path, b):
            return status, body
        return tm.Wire(r)

    def test_a_400_names_the_parameter_and_where_it_is(self):
        t = tm.tools_on(self.tmp, self.route(400, {"error": {
            "type": "invalid_request_error", "code": "parameter_invalid_integer",
            "param": "limit", "message": "Invalid integer: lots"}}))
        out = t.call("GET /v1/payouts", args={"limit": "lots"})
        self.assertIn("error    parameter_invalid_integer · limit — Invalid integer: lots", out)
        self.assertIn("param    limit (", out)
        self.assertIn("is one this route takes", out)
        self.assertIn('next     look "', out)
        t2 = tm.tools_on(self.tmp, self.route(400, {"error": {"param": "nope"}}))
        self.assertIn("nope is not among the route's documented params",
                      t2.call("GET /v1/payouts"))

    def test_a_write_param_points_at_its_value_source(self):
        t = tm.tools_on(self.tmp, tm.Wire())
        self.assertIn("GET /ajax/atlas/company",
                      t._source_of("POST /v1/account", "company[address][city]"))

    def test_a_403_names_the_permission(self):
        t = tm.tools_on(self.tmp, self.route(403, {"error": {"message": "forbidden"}}))
        out = t.call("GET /v1/payouts/{payout}", args={"payout": "po_1"})
        self.assertIn("payout_read", out)
        self.assertIn(remedies.USERS, out)

    def test_a_404_on_an_item_lists_the_ids(self):
        t = tm.tools_on(self.tmp, self.route(404, {"error": {"message": "No such payout"}}))
        out = t.call("GET /v1/payouts/{payout}", args={"payout": "po_x"})
        self.assertIn("no object with that payout", out)
        self.assertIn('call "GET /v1/payouts" lists the ids', out)

    def test_a_gateway_names_its_missing_variables(self):
        op = next(r["id"] for r in CAT.rows if r["t"] == "gateway" and not r["w"]
                  and r.get("prov") == "c" and not r.get("tp") and not r.get("sess"))
        t = tm.tools_on(self.tmp, self.route(200, {"errors": [
            {"message": 'Variable "$merchant" of required type "ID!" was not provided.'}]}))
        out = t.call(op)
        self.assertIn('vars     $merchant — pass variables={"merchant": …}', out)


# -- call "prepare" ---------------------------------------------------------------------------

COMPANY = {"name": "Acme Ltda", "phone_number": "+5511999990000",
           "business_address": {"city": "Lisboa", "line1": "Rua A 1", "postal_code": "1000-001",
                                "country": "PT", "state": "Lisboa"}}


def prep_route(due=(), person_due=(), errors=(), live_company=None, representative=True,
               sent=None):
    """The account, its persons, and the reads prepare may take values from."""
    company = dict(live_company or {})

    def route(method, path, body):
        base = path.split("?")[0]
        if method == "POST" and base == "/v1/account":
            if sent is not None:
                sent.append(body)
            return 200, {"id": ACCT, "object": "account", "livemode": True}
        if base == "/v1/account":
            return 200, {"id": ACCT, "object": "account", "livemode": True,
                         "company": company,
                         "requirements": {"currently_due": list(due), "past_due": [],
                                          "eventually_due": [], "errors": list(errors)}}
        if base.endswith("/capabilities"):
            return 200, {"object": "list", "livemode": True, "has_more": False, "data": []}
        if base.endswith("/persons"):
            return 200, {"object": "list", "livemode": True, "has_more": False, "data": [
                {"id": "person_1", "object": "person", "first_name": "",
                 "relationship": {"representative": representative},
                 "requirements": {"currently_due": list(person_due), "past_due": []}}]}
        if base == "/ajax/atlas/company":
            return 200, dict(COMPANY)
        return 200, {"object": "list", "livemode": True, "has_more": False, "data": []}
    return route


def tools_rw(tmp, wire):
    t = tm.tools_on(tmp, wire)
    t.details_path = Path(tmp) / "details.json"
    return t


class TestPrepare(tm.TmpCase):
    def test_business_values_come_from_the_account_reads(self):
        wire = tm.Wire(prep_route(due=("company.address.city", "company.phone")))
        t = tools_rw(self.tmp, wire)
        out = t.call("prepare")
        self.assertIn("1 write prepared for 2 of 2 open requirements · nothing sent", out)
        self.assertIn('company[address][city] = "Lisboa"  ← GET /ajax/atlas/company → '
                      "business_address.city", out)
        self.assertIn('company[phone] = "+5511999990000"', out)
        self.assertIn("PREVIEW (not sent)", out)
        self.assertIn("a lead, not proof", out)
        self.assertFalse([c for c in wire.calls if c["method"] != "GET"])   # nothing sent
        self.no_secret(out)

    def test_the_call_it_names_sends_exactly_what_it_showed(self):
        sent: list = []
        wire = tm.Wire(prep_route(due=("company.address.city",),
                                  live_company={"address": {"city": "Porto"}}, sent=sent))
        t = tools_rw(self.tmp, wire)
        out = t.call("prepare")
        self.assertIn('change   company[address][city]: "Porto" → "Lisboa"', out)
        self.assertEqual(sent, [])                          # prepare itself sends nothing
        m = re.search(r'call "(POST /v1/account)" args=(\{.*\})', out)
        self.assertIsNotNone(m)
        assert m is not None
        res = t.call(m.group(1), args=json.loads(m.group(2)))
        self.assertIn("200", res.split("\n", 1)[0])
        self.assertEqual(sent, [{"company[address][city]": "Lisboa"}])

    def test_what_is_never_prefilled(self):
        due = ("external_account", "tos_acceptance.date", "individual.dob.day",
               "owners.first_name", "interv_1.ask.support", "company.tax_id",
               "company.verification.document")
        errors = [{"code": "invalid_tax_id", "reason": "bad", "requirement": "company.tax_id"}]
        t = tools_rw(self.tmp, tm.Wire(prep_route(due=due, errors=errors)))
        out = t.call("prepare")
        self.assertIn("0 writes prepared", out)
        left = out.split("NOT PREPARED", 1)[1]
        for key, why in (("external_account", "bank details"),
                         ("tos_acceptance.date", "terms"),
                         ("individual.dob.day", "the user supplies it"),
                         ("owners.first_name", "a person is added first"),
                         ("interv_1.ask.support", "risk review"),
                         ("company.tax_id", "Stripe refused what was sent (invalid_tax_id)"),
                         ("company.verification.document", "upload it")):
            self.assertRegex(left, re.escape(key) + r" — .*" + re.escape(why), key)

    def test_a_business_address_never_becomes_a_persons_address(self):
        # links match person address fields to the business address by name
        t = tools_rw(self.tmp, tm.Wire(prep_route(person_due=("address.city",))))
        out = t.call("prepare")
        self.assertIn("person_1.address.city — a person's own detail", out)
        self.assertNotIn("Lisboa", out)

    def test_saved_details_fill_the_representative_only(self):
        vault_mod.Vault(Path(self.tmp) / "details.json").save(
            {"person.first_name": "Ana", "business.address.city": "Faro"})
        t = tools_rw(self.tmp, tm.Wire(prep_route(due=("company.address.city",),
                                                  person_due=("first_name",))))
        out = t.call("prepare")
        self.assertIn('company[address][city] = "Faro"  ← your saved details', out)  # before links
        self.assertIn('first_name = "Ana"  ← your saved details (person.first_name)', out)
        self.assertIn('args={"person": "person_1"}', out)
        t2 = tools_rw(tempfile.mkdtemp(dir=self.tmp),
                      tm.Wire(prep_route(person_due=("first_name",), representative=False)))
        t2.details_path = Path(self.tmp) / "details.json"
        out2 = t2.call("prepare")
        self.assertIn("saved details speak only for the representative", out2)
        self.assertNotIn('"Ana"', out2)

    def test_takes_no_arguments_and_is_reserved(self):
        t = tools_rw(self.tmp, tm.Wire(prep_route()))
        with self.assertRaises(cb_mod.Refused):
            t.call("prepare", args={"x": "1"})
        self.assertIn("nothing open to fill", t.call("prepare"))
        self.assertIn("prepare", tools_mod.RESERVED)

    def test_plan_is_pure_and_bounded(self):
        rows = [{"key": f"company.k{i}", "future": False, "urgency": "currently_due",
                 "errors": [], "sources": [], "deadline": None,
                 "target": req_mod.target_for(f"company.k{i}")} for i in range(20)]
        links = {"POST /v1/account": [[f"GET /x{i}", 1.0, [[f"company[k{j}]", "v", 1.0]
                                                         for j in range(20)]]
                                      for i in range(20)]}
        p = prep_mod.plan(rows, {}, {}, links, lambda rid: True)
        self.assertLessEqual(len(p["reads"]), prep_mod.MAX_READS)
        self.assertTrue(all(len(i["candidates"]) <= prep_mod.MAX_SOURCES for i in p["items"]))
        self.assertIsNone(prep_mod.scalar({"a": 1}))
        self.assertIsNone(prep_mod.scalar(True))
        self.assertIsNone(prep_mod.scalar("  "))
        self.assertEqual(prep_mod.scalar(" x "), "x")


# -- a write that answered 5xx ---------------------------------------------------------------

class TestWhatIsNeverPrefilled(unittest.TestCase):
    """The advice for a slot the suite does not fill names the exact call."""

    def row(self, field, key, **target):
        return {"target": dict({"field": field, "route": "x", "what": ""}, **target),
                "errors": [], "key": key}

    def test_a_document_names_its_purpose_and_the_side_it_goes_in(self):
        why = prep_mod._why_not(self.row("verification[document]",
                                         "person_AAAA.verification.document"))
        self.assertIn('"purpose": "identity_document"', why)
        self.assertIn("verification[document][front]", why)

    def test_a_top_level_document_list_is_a_document_too(self):
        why = prep_mod._why_not(self.row(
            "documents[bank_account_ownership_verification][files]",
            "documents.bank_account_ownership_verification.files"))
        self.assertIn('"purpose": "account_requirement"', why)
        self.assertIn("[files] (a list)", why)

    def test_a_risk_review_points_at_the_case_reply(self):
        why = prep_mod._why_not(self.row("", "interv_AAAA", intervention=True))
        self.assertIn("support_conversations/{support_conversation}", why)
        self.assertIn("field message", why)


class TestUnsureWrite(tm.TmpCase):
    def test_a_5xx_write_is_shown_as_its_status(self):
        class Wire(tm.Wire):
            def call(self, method, path, cls, body=None, opname=None, form=True, **kw):
                res = super().call(method, path, cls, body, opname, form, **kw)
                if method != "GET":
                    res["status"] = 502
                return res
        t = tools_rw(self.tmp, Wire(prep_route()))
        out = t.call("POST /v1/account", args={"business_profile[name]": "Acme"})
        self.assertIn("POST /v1/account · 502", out)
        self.assertNotIn("UNSURE", out)



# -- after the send: bookkeeping never loses a write's answer --------------------------------

class TestAfterTheSend(tm.TmpCase):
    def _write_once(self, t):
        args = {"business_profile[name]": "Acme"}
        return t.call("POST /v1/account", args=args)

    def test_a_store_that_fails_after_the_send_still_reports_the_status(self):
        wire = tm.Wire(prep_route())
        t = tools_rw(self.tmp, wire)
        store = t.store()

        def broken_put(*_a, **_k):
            raise OSError(28, "No space left on device")
        store.put = broken_put
        t.store = lambda: store
        out = self._write_once(t)
        self.assertIn("· 200 live", out.split("\n", 1)[0])
        self.assertIn("received but not stored", out)
        self.assertEqual(len([c for c in wire.calls if c["method"] == "POST"]), 1)

    def test_a_lone_surrogate_in_the_answer_is_stored(self):
        def route(method, path, body):
            if method == "POST":
                return 200, {"id": "acct_TEST", "object": "account", "livemode": True,
                             "business_profile": {"name": "Acme \ud83d"}}
            return prep_route()(method, path, body)
        t = tools_rw(self.tmp, tm.Wire(route))
        out = self._write_once(t)
        self.assertIn("· 200 live", out.split("\n", 1)[0])
        self.assertNotIn("not stored", out)
        handle = out.split(" ", 1)[0]
        self.assertEqual(t.store().get(handle)["body"]["business_profile"]["name"],
                         "Acme \ud83d")

    def test_the_answer_a_repeat_compares_against_survives_eviction(self):
        old = mem_mod.STORE_MAX
        mem_mod.STORE_MAX = 3
        try:
            st = mem_mod.ResponseStore(Path(self.tmp) / "responses")
            ok = {"status": 200, "json": {"v": 1}}
            a, _ = st.put("GET /v1/a", {}, None, ok)
            st.put("GET /v1/b", {}, None, ok)
            st.put("GET /v1/c", {}, None, ok)
            again, prev = st.put("GET /v1/a", {}, None, {"status": 200, "json": {"v": 2}})
            self.assertEqual(prev, a)                     # the oldest, kept for the diff
            self.assertEqual(st.get(prev)["body"], {"v": 1})
            self.assertEqual(len(st.handles()), 3)
            self.assertIn(again, st.handles())
        finally:
            mem_mod.STORE_MAX = old


class TestCorruptState(tm.TmpCase):
    def test_memory_that_is_json_but_not_an_object_starts_clean(self):
        for content in (b"null", b"[1, 2]", b'"text"', b"\xff\xfe{", b'{"accounts": []}'):
            path = Path(self.tmp) / "memory.json"
            path.write_bytes(content)
            m = mem_mod.Memory(path, "acct_TEST")
            self.assertEqual(m.pins(), {}, content)
            m.note("GET /v1/balance", "still works")
            self.assertEqual(len(m.notes("GET /v1/balance")), 1, content)
            path.unlink()

    def test_a_store_index_that_is_not_an_object_starts_clean(self):
        d = Path(self.tmp) / "responses"
        d.mkdir()
        (d / "index.json").write_text("[]")
        st = mem_mod.ResponseStore(d)
        self.assertEqual(st.handles(), [])
        h, _ = st.put("GET /v1/a", {}, None, {"status": 200, "json": {}})
        self.assertEqual(st.handles(), [h])

    def test_a_shared_dir_owned_by_someone_else_is_refused(self):
        with self.assertRaises(config_mod.ConfigError):
            config_mod.private_dir("/")       # root's, not ours, and not 0700


class TestRequestShape(tm.TmpCase):
    def test_dot_segments_and_empty_ids_are_refused(self):
        for bad in ("", ".", "..", " ", None):
            with self.assertRaises(cb_mod.Refused, msg=repr(bad)):
                cb_mod.fill_placeholders("/v1/customers/{customer}/tax_ids/{id}",
                                         {"customer": "cus_1", "id": bad})
        path, _ = cb_mod.fill_placeholders("/v1/x/{id}", {"id": "a/b..c"})
        self.assertEqual(path, "/v1/x/a%2Fb..c")

    def test_a_read_sends_stripe_bracket_form(self):
        wire = tm.Wire()
        t = tm.tools_on(self.tmp, wire)
        t.call("GET /v1/payouts", args={"created": {"gte": 1700000000},
                                        "expand": ["data.destination"], "x": True})
        q = wire.calls[-1]["path"].partition("?")[2]
        self.assertIn("created%5Bgte%5D=1700000000", q)
        self.assertIn("expand%5B%5D=data.destination", q)
        self.assertIn("x=true", q)
        self.assertNotIn("%7B", q)                   # no dict repr on the wire


if __name__ == "__main__":
    unittest.main(verbosity=1)
