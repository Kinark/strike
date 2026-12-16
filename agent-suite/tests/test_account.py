#!/usr/bin/env python3
"""Account-layer tests (forms, signals, details, requirements, tree, and the
per-account engine) — deterministic, no wire, no session.

    python3 -I agent-suite/tests/test_account.py

The engine tests replace the transport's wire with a recording fake, so the
write path (preview → confirm → exactly one request) is exercised end to end
without a single byte leaving the machine. Fixture ids and keys are built by
concatenation so this file itself stays clean under the scrub gate.
"""
from __future__ import annotations

import json
import os
import stat
import sys
import tempfile
import time
import unittest
import urllib.parse
from pathlib import Path

SUITE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SUITE))
sys.path.insert(0, str(SUITE / "tests"))

from strike import config as config_mod  # noqa: E402
from strike import engine as eng  # noqa: E402
from strike import fetcher as fetcher_mod  # noqa: E402
from strike import forms, requirements, signals, vault  # noqa: E402
from strike import tree as tree_mod  # noqa: E402
from strike import catalog as cat_mod  # noqa: E402
from strike import session as sess_mod  # noqa: E402
from strike import transport as tr_mod  # noqa: E402
from strike import upload as upload_mod  # noqa: E402


def _no_browser(*_a, **_k):
    raise AssertionError("a test reached for the real browser session")


# a fake that stops faking must fail here, never reach Firefox or the network
fetcher_mod.firefox_cookie_sets = fetcher_mod.safari_cookie_sets = _no_browser
fetcher_mod.preloaded = _no_browser
import _guard  # noqa: E402,F401 — the rest of the guard: Keychain, Chromium, the login page, identity.json

ACCT = "acct_" + "T" * 12
PERSON = "person_" + "P" * 10
FAKE_KEY = "uk_" + "live_" + "K" * 20
FAKE_COOKIE = "cookie-" + "C" * 20
FAKE_TOKEN = "token-" + "X" * 20

CAT = cat_mod.Catalog()
TREE = tree_mod.Tree(CAT)


# -- forms ---------------------------------------------------------------------

class TestForms(unittest.TestCase):
    def test_spec_grammar(self):
        ty, _, _ = forms.parse_spec("[str(SomeEnum)]")
        self.assertEqual(ty, {"k": "list", "item": {"k": "str", "enum": "SomeEnum"}})
        ty, _, comment = forms.parse_spec("str # what it is")
        self.assertEqual((ty, comment), ({"k": "str"}, "what it is"))
        ty, _, _ = forms.parse_spec("map{a: str, b!: int}")
        self.assertEqual([(f["name"], f["req"]) for f in ty["fields"]],
                         [("a", False), ("b", True)])

    def test_account_form_is_complete_and_flat(self):
        d = forms.describe(CAT.full("POST /v1/account"))
        names = {f["n"] for f in d["fields"]}
        self.assertEqual(len(d["fields"]), 990)          # every leaf, nothing hidden
        self.assertIn("company[address][city]", names)
        self.assertIn("business_dba", names)
        self.assertEqual(d["pathParams"], [])
        # plumbing never shows up as a form field
        self.assertFalse([n for n in names if n.lower().startswith(("x-", "stripe-"))])

    def test_required_and_list_fields(self):
        d = forms.describe(CAT.full("POST /v1/webhook_endpoints"))
        by = {f["n"]: f for f in d["fields"]}
        self.assertTrue(by["url"]["req"])
        self.assertTrue(by["enabled_events"]["req"])
        self.assertTrue(by["enabled_events"]["list"])

    def test_path_params(self):
        d = forms.describe(CAT.full("POST /v1/accounts/{account}/persons/{person}"))
        self.assertEqual(d["pathParams"], ["account", "person"])

    def test_bracket_path_and_lookup(self):
        self.assertEqual(forms.bracket_path("company[address][city]"),
                         ["company", "address", "city"])
        self.assertEqual(forms.bracket_path("expand[]"), ["expand"])
        body = {"company": {"address": {"city": "Lisbon"}}, "list": [{"a": 1}]}
        self.assertEqual(forms.lookup(body, "company[address][city]"), "Lisbon")
        self.assertEqual(forms.lookup(body, "list[0][a]"), 1)
        self.assertIs(forms.lookup(body, "company[name]"), forms.MISSING)

    def test_wire_values(self):
        self.assertEqual(forms.wire_value(True), "true")
        self.assertEqual(forms.wire_value(None), "")
        self.assertEqual(forms.wire_value(3.0), "3")
        self.assertEqual(forms.wire_value([1, False]), ["1", "false"])

    def test_normalize(self):
        fields = [{"n": "enabled_events", "ty": "str", "list": True, "top": "enabled_events", "req": True},
                  {"n": "metadata", "ty": "map", "list": False, "top": "metadata", "req": False}]
        out = forms.normalize({"enabled_events": ["a", "b"], "metadata": {"k": "v"},
                               "person": 7, "custom[x]": "y"}, fields, ["person"])
        self.assertEqual(out, {"enabled_events[]": ["a", "b"], "metadata[k]": "v",
                               "person": "7", "custom[x]": "y"})

    def test_minimal_patch_sends_only_what_changes(self):
        live = {"email": "a@example.com", "business_dba": "Old", "company": {"name": "Co"}}
        p = forms.minimal_patch({"email": "a@example.com", "business_dba": "New",
                                 "company[phone]": "+1", "person": "p1"}, ["person"], live)
        self.assertEqual(p["unchanged"], ["email"])
        self.assertEqual(p["send"], {"business_dba": "New", "company[phone]": "+1", "person": "p1"})
        by = {c["field"]: c for c in p["changes"]}
        self.assertEqual((by["business_dba"]["before"], by["business_dba"]["known"]), ("Old", True))
        self.assertFalse(by["company[phone]"]["known"])   # live read does not show it

    def test_minimal_patch_clears(self):
        live = {"business_dba": "Old", "nickname": None}
        p = forms.minimal_patch({"business_dba": "", "nickname": "", "absent": ""}, [], live)
        self.assertEqual(p["send"], {"business_dba": ""})    # a real clear is sent
        self.assertEqual(sorted(p["unchanged"]), ["absent", "nickname"])

    def test_minimal_patch_without_live_object(self):
        p = forms.minimal_patch({"a": "1"}, [], None)
        self.assertEqual(p["send"], {"a": "1"})
        self.assertFalse(p["changes"][0]["known"])


# -- signals -------------------------------------------------------------------

class TestSignals(unittest.TestCase):
    def test_account_restrictions_surface(self):
        s = signals.scan("GET /v1/account", 200, "", {
            "id": ACCT, "object": "account", "payouts_enabled": False, "charges_enabled": True,
            "requirements": {"past_due": ["company.tax_id"], "currently_due": [],
                             "disabled_reason": "other", "current_deadline": 1796756026}})
        rules = {(x["sev"], x["rule"]) for x in s}
        self.assertIn(("critical", "enabled"), rules)
        self.assertIn(("critical", "requirements"), rules)
        self.assertIn(("critical", "disabled_reason"), rules)
        self.assertIn(("high", "deadline"), rules)
        deadline = next(x for x in s if x["rule"] == "deadline")
        self.assertEqual(deadline["detail"], "by 2026-12-08 (UTC)")
        # the account is the default subject and is not repeated in every label
        self.assertFalse([x for x in s if ACCT in x["label"]])
        self.assertEqual(signals.summarize(s)["worst"], "critical")

    def test_healthy_object_is_quiet(self):
        s = signals.scan("GET /v1/account", 200, "", {
            "id": ACCT, "object": "account", "payouts_enabled": True, "charges_enabled": True,
            "details_submitted": True,
            "requirements": {"past_due": [], "currently_due": [], "eventually_due": [],
                             "disabled_reason": None, "current_deadline": None}})
        self.assertEqual(s, [])
        self.assertFalse(signals.summarize(s)["worst"])

    def test_sandbox_answer_is_critical(self):
        s = signals.scan("GET /v1/balance", 200, "test", {"object": "balance"})
        self.assertEqual([(x["sev"], x["rule"]) for x in s], [("critical", "sandbox")])

    def test_http_statuses_are_provenance_not_alarms(self):
        s = signals.scan("GET /v1/x", 403, "", {"error": {"message": "no"}})
        self.assertEqual([(x["sev"], x["rule"]) for x in s], [("info", "http")])

    def test_same_finding_on_many_objects_is_one_signal(self):
        caps = [{"id": f"cap_{i}", "object": "capability", "status": "inactive",
                 "requirements": {"disabled_reason": "rejected.other"}} for i in range(5)]
        s = signals.scan("GET /v1/accounts/{account}/capabilities", 200, "",
                         {"object": "list", "data": caps})
        reason = [x for x in s if x["rule"] == "disabled_reason"]
        self.assertEqual(len(reason), 1)
        self.assertEqual(reason[0]["n"], 5)
        self.assertTrue(reason[0]["label"].endswith("5 places"))

    def test_few_owners_are_named(self):
        caps = [{"id": name, "object": "capability", "status": "active",
                 "requirements": {"disabled_reason": "pending.onboarding"}} for name in ("eps", "giropay")]
        s = signals.scan("GET /v1/accounts/{account}/capabilities", 200, "",
                         {"object": "list", "data": caps})
        self.assertEqual(next(x for x in s if x["rule"] == "disabled_reason")["label"],
                         "Disabled: pending.onboarding · eps, giropay")

    def test_disabled_reasons_group_by_family_and_grade_by_scope(self):
        # one compliance decision per capability is ONE finding, and payment
        # methods Stripe is still onboarding do not outshout the account itself
        caps = [{"id": n, "object": "capability", "status": "inactive",
                 "requirements": {"disabled_reason": f"compliance_disabled_for:cps_{n}"}}
                for n in ("p24_payments", "sofort", "eps")]
        caps.append({"id": "giropay", "object": "capability", "status": "pending",
                     "requirements": {"disabled_reason": "pending.onboarding"}})
        s = signals.scan("GET /v1/accounts/{account}/capabilities", 200, "",
                         {"object": "list", "data": caps})
        reasons = {x["label"].split(" · ")[0]: x for x in s if x["rule"] == "disabled_reason"}
        self.assertEqual(set(reasons), {"Disabled: compliance_disabled_for",
                                        "Disabled: pending.onboarding"})
        self.assertEqual(reasons["Disabled: compliance_disabled_for"]["n"], 3)
        self.assertEqual(reasons["Disabled: compliance_disabled_for"]["sev"], "high")
        self.assertEqual(reasons["Disabled: pending.onboarding"]["sev"], "medium")
        self.assertIn("compliance decision",
                      reasons["Disabled: compliance_disabled_for"]["fix"]["why"])
        acct = signals.scan("GET /v1/account", 200, "live",
                            {"id": "acct_x", "object": "account",
                             "requirements": {"disabled_reason": "pending.onboarding"}})
        self.assertEqual(next(x for x in acct if x["rule"] == "disabled_reason")["sev"],
                         "critical")


# -- your details ----------------------------------------------------------------

class TestVault(unittest.TestCase):
    def test_field_matching(self):
        m = vault.match
        self.assertEqual(m("company[address][city]", "/v1/account"), "business.address.city")
        self.assertEqual(m("business_profile[support_email]", "/v1/account"), "support.email")
        self.assertEqual(m("business_dba", "/v1/account"), "business.dba")
        self.assertEqual(m("dob[day]", "/v1/accounts/{account}/persons/{person}"), "person.dob.day")
        self.assertEqual(m("address[line1]", "/v1/accounts/{account}/persons/{person}"),
                         "person.address.line1")
        self.assertIsNone(m("metadata[x]", "/v1/account"))

    def test_sensitive_identifiers_are_never_kept(self):
        self.assertIsNone(vault.match("company[tax_id]", "/v1/account"))
        self.assertIsNone(vault.match("id_number", "/v1/accounts/{account}/persons/{person}"))
        for key in vault.KEYS:
            for word in ("tax_id", "ssn", "id_number", "account_number", "routing"):
                self.assertNotIn(word, key)

    def test_seed_from_live_account(self):
        v = vault.seed(
            {"email": "e@example.com", "business_profile": {"name": "N", "url": "https://x.example"},
             "company": {"name": "Co", "address": {"city": "C", "line1": "L"}}},
            {"data": [{"first_name": "A", "last_name": "B",
                       "relationship": {"representative": True},
                       "dob": {"day": 1, "month": 2, "year": 1990}}]})
        self.assertEqual(v["business.legal_name"], "Co")
        self.assertEqual(v["business.address.city"], "C")
        self.assertEqual(v["person.first_name"], "A")
        self.assertEqual(v["person.dob.year"], "1990")

    def test_seed_tolerates_unread_inputs(self):
        self.assertEqual(vault.seed(None, None), {})

    def test_stored_private_and_only_known_keys(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "details.json"
            v = vault.Vault(path)
            self.assertEqual(v.load()["values"], {})
            v.save({"business.dba": "Shop", "not.a.key": "x", "business.url": "  "})
            self.assertEqual(v.load()["values"], {"business.dba": "Shop"})
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
            v.clear()
            self.assertFalse(path.exists())

    def test_suggest_fills_matching_fields(self):
        fields = [{"n": "business_dba"}, {"n": "company[address][city]"}, {"n": "metadata[x]"}]
        out = vault.suggest(fields, "/v1/account",
                            {"business.dba": "Shop", "business.address.city": "Lisbon"})
        self.assertEqual({k: v["value"] for k, v in out.items()},
                         {"business_dba": "Shop", "company[address][city]": "Lisbon"})


# -- requirements -----------------------------------------------------------------

class TestRequirements(unittest.TestCase):
    def setUp(self):
        account = {"id": ACCT, "requirements": {
            "past_due": ["company.tax_id", "interv_abc123.other_business_inquiry.support"],
            "currently_due": ["external_account"], "eventually_due": [],
            "disabled_reason": "requirements.past_due", "current_deadline": 1796756026,
            "errors": [{"requirement": "company.tax_id", "code": "invalid", "reason": "Wrong format"}]},
            "future_requirements": {"eventually_due": ["owners.email"]}}
        caps = {"data": [{"id": "card_payments", "status": "inactive", "requirements": {
            "currently_due": ["company.tax_id", f"{PERSON}.dob.day"]}}]}
        persons = {"data": [{"id": PERSON, "first_name": "A", "last_name": "B",
                             "requirements": {"currently_due": ["dob.day"]}}]}
        self.out = requirements.collect(account, caps, persons)
        self.rows = {(r["key"], r["future"]): r for r in self.out["rows"]}

    def test_one_row_per_key_worst_urgency_wins(self):
        row = self.rows[("company.tax_id", False)]
        self.assertEqual(row["urgency"], "past_due")
        self.assertEqual([s["kind"] for s in row["sources"]], ["account", "capability"])
        self.assertEqual(row["errors"], [{"code": "invalid", "reason": "Wrong format"}])
        self.assertEqual(row["deadline"], 1796756026)

    def test_targets_point_at_the_field_that_answers(self):
        t = self.rows[("company.tax_id", False)]["target"]
        self.assertEqual((t["route"], t["field"]), ("POST /v1/account", "company[tax_id]"))
        t = self.rows[(f"{PERSON}.dob.day", False)]["target"]
        self.assertEqual((t["route"], t["args"], t["field"]),
                         ("POST /v1/accounts/{account}/persons/{person}", {"person": PERSON}, "dob[day]"))
        t = self.rows[("external_account", False)]["target"]
        self.assertEqual(t["route"], "POST /v1/accounts/{account}/external_accounts")
        t = self.rows[("owners.email", True)]["target"]
        self.assertEqual((t["route"], t["field"]), ("POST /v1/accounts/{account}/persons", "email"))

    def test_person_block_keys_are_qualified_and_merged(self):
        row = self.rows[(f"{PERSON}.dob.day", False)]
        self.assertEqual(sorted(s["kind"] for s in row["sources"]), ["capability", "person"])

    def test_risk_intervention_is_not_a_form_field(self):
        t = self.rows[("interv_abc123.other_business_inquiry.support", False)]["target"]
        self.assertIsNone(t["field"])
        self.assertEqual(t["route"], "GET /v1/risk/account_status")
        self.assertEqual(t["ask"], "other_business_inquiry.support")

    def test_every_target_route_exists(self):
        for r in self.out["rows"]:
            self.assertIn(r["target"]["route"], CAT.by_id)

    def test_counts_headlines_and_unread_inputs(self):
        self.assertEqual(self.out["counts"]["past_due"], 2)
        self.assertEqual(self.out["counts"]["eventually_due"], 0)   # future ones are not "now"
        kinds = {h["kind"] for h in self.out["headlines"]}
        self.assertEqual(kinds, {"disabled", "deadline"})
        empty = requirements.collect(None, None, None)
        self.assertEqual(empty["rows"], [])
        self.assertEqual(empty["read"], {"account": False, "capabilities": False, "persons": False})


# -- the tree ----------------------------------------------------------------------

class TestTree(unittest.TestCase):
    def test_essentials_all_exist_in_the_catalog(self):
        self.assertEqual(TREE.missing, [])
        self.assertEqual(len(TREE.essentials), 12)
        for b in TREE.essentials:
            for leaf in b["leaves"]:
                self.assertTrue(tree_mod.is_read(CAT.by_id[leaf["id"]]), leaf["id"])
            for task in b["tasks"]:
                self.assertIn(tree_mod.route_kind(CAT.by_id[task["id"]]), ("write", "delete"), task["id"])

    def test_nothing_is_left_out_of_the_areas(self):
        index = TREE.area_index()
        self.assertEqual(len(index), 19)
        self.assertEqual(sum(a["count"] for a in index), CAT.meta["endpoints"])

    def test_route_kinds(self):
        kind = lambda rid: tree_mod.route_kind(CAT.by_id[rid])   # noqa: E731
        self.assertEqual(kind("GET /v1/account"), "read")
        self.assertEqual(kind("POST /v1/account"), "write")
        self.assertEqual(kind("DELETE /v1/webhook_endpoints/{webhook_endpoint}"), "delete")
        self.assertEqual(kind("POST /ajax/invalidate_session"), "session")
        self.assertEqual(kind("GET /{account}"), "page")
        self.assertEqual(kind("POST /v1/files"), "upload")     # shown, not offered
        self.assertTrue(all(tree_mod.route_kind(r) == "external" for r in CAT.rows if r["tp"]))

    def test_bulk_reads_are_reads_that_need_no_id(self):
        for rid, _ in TREE.area_plan(None):
            r = CAT.by_id[rid]
            self.assertTrue(tree_mod.is_read(r), rid)
            self.assertFalse(r["sess"] or r["tp"], rid)
            self.assertFalse(set(tree_mod.path_params(r["p"])) - tree_mod.AUTO_PARAMS, rid)

    def test_related_routes(self):
        rel = TREE.related(CAT.by_id["GET /v1/webhook_endpoints"])
        self.assertIn("POST /v1/webhook_endpoints", [r["id"] for r in rel["same"]])
        self.assertIn("DELETE /v1/webhook_endpoints/{webhook_endpoint}", [r["id"] for r in rel["items"]])


# -- the engine, on a fake wire ------------------------------------------------------

class FakeWire:
    """Stands in for Transport._wire: records every request, answers from a
    tiny in-memory account. Nothing touches the network."""

    def __init__(self):
        self.calls: list[tuple[str, str, bytes | None]] = []
        self.account = {"id": ACCT, "object": "account", "email": "a@example.com",
                        "business_dba": "Old name", "charges_enabled": True,
                        "payouts_enabled": True, "details_submitted": True}

    def __call__(self, method, path, cls, s, data, headers, base=tr_mod.BASE):
        self.calls.append((method, path, data))
        bare = path.split("?")[0]
        if cls == "gateway":
            return 200, json.dumps({"data": {"__typename": "Query"}}).encode()
        if bare == "/v1/account" and method == "GET":
            return 200, json.dumps(self.account).encode()
        if bare == "/v1/account" and method == "POST":
            self.account.update(dict(urllib.parse.parse_qsl(data.decode(), keep_blank_values=True)))
            return 200, json.dumps(self.account).encode()
        return 404, json.dumps({"error": {"message": "not routed in the fake"}}).encode()

    def sent(self, method):
        return [c for c in self.calls if c[0] == method]


class FakeMgr:
    """A session manager holding one fake session; never fetches."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.s = sess_mod.Session(FAKE_COOKIE, FAKE_KEY, FAKE_TOKEN, "a@example.com",
                                  "usr_" + "U" * 10, ACCT, time.time())

    def current(self, wall=False):
        return self.s

    def refresh(self, reason="", stale=None):
        raise AssertionError("no refresh expected")

    def status(self):
        return {"session": self.s.describe(), "browser": "firefox"}


def make_engine(allow_writes: bool):
    tmp = tempfile.mkdtemp(prefix="panel-test-")
    cfg = {"account_id": ACCT, "expected_email": "a@example.com",
           "session": {"browser": "firefox", "dir": tmp, "name": "t"},
           "stripe_version_v1": "2025-06-30.basil",
           "stripe_version_gateway": "2026-12-02-19.internal",
           "login_wall_timeout_s": 1}
    tr = tr_mod.Transport(FakeMgr(cfg), rate_rps=0, client="panel")
    wire = FakeWire()
    tr._wire = wire
    e = eng.Engine(cfg, {"id": ACCT, "label": "Test"}, CAT, TREE, allow_writes, transport=tr)
    return e, wire


def no_secrets(testcase, obj):
    blob = json.dumps(obj, default=str)
    for secret in (FAKE_KEY, FAKE_COOKIE, FAKE_TOKEN):
        testcase.assertNotIn(secret, blob)


class TestEngineReads(unittest.TestCase):
    def setUp(self):
        self.e, self.wire = make_engine(False)

    def test_read_stores_the_full_answer(self):
        entry = self.e.read("GET /v1/account")
        self.assertEqual((entry["status"], entry["isJson"]), (200, True))
        self.assertEqual(entry["body"], self.wire.account)          # nothing cherry-picked
        self.assertEqual(entry["signals"], [])
        self.assertIs(self.e.entry("GET /v1/account"), entry)
        no_secrets(self, entry)

    def test_rereads_record_what_changed(self):
        self.e.read("GET /v1/account")
        self.wire.account["payouts_enabled"] = False
        entry = self.e.read("GET /v1/account")
        self.assertTrue(any(s["rule"] == "enabled" for s in entry["signals"]))
        change = self.e.changes[-1]
        self.assertEqual([(r["path"], r["before"], r["after"]) for r in change["rows"]],
                         [("payouts_enabled", True, False)])
        self.assertEqual(self.e.attention()["counts"]["critical"], 1)

    def test_writes_cannot_be_read(self):
        with self.assertRaises(eng.Refused):
            self.e.read("POST /v1/account")
        self.assertEqual(self.wire.calls, [])

    def test_session_and_third_party_routes_are_never_called(self):
        for rid in ("POST /ajax/invalidate_session", next(r["id"] for r in CAT.rows if r["tp"])):
            with self.assertRaises(eng.Refused):
                self.e.read(rid)
        self.assertEqual(self.wire.calls, [])

    def test_gateway_reads_go_out_signed_never_bearer(self):
        seen = {}
        inner = self.e.tr._wire

        def spy(method, path, cls, s, data, headers):
            seen.update(headers)
            return inner(method, path, cls, s, data, headers)
        self.e.tr._wire = spy
        entry = self.e.read("POST /graphql/multiregion?name=AccountStatusQuery")
        self.assertEqual(entry["status"], 200)
        self.assertEqual(seen["Authorization"], "STRIPE-V2-SIG")     # the sandbox trap

    def test_graphql_variables_keep_their_types(self):
        out = eng.gql_variables({"ids": '["a"]', "n": "10", "id": "123", "s": "hi", "b": "true", "e": ""},
                                json.dumps({"variables": {"id": "999"}}))
        self.assertEqual(out, {"ids": ["a"], "n": 10, "id": "123", "s": "hi", "b": True})


class TestEngineWritesReadOnly(unittest.TestCase):
    def setUp(self):
        self.e, self.wire = make_engine(False)

    def test_preview_shows_the_diff_and_sends_no_write(self):
        pv = self.e.preview("POST /v1/account", {"business_dba": "New name", "email": "a@example.com"})
        self.assertEqual([(c["field"], c["before"], c["after"]) for c in pv["changes"]],
                         [("business_dba", "Old name", "New name")])
        self.assertEqual(pv["unchanged"], ["email"])
        self.assertEqual(pv["request"]["body"], "business_dba=New+name")
        self.assertFalse(pv["sendable"])
        self.assertIn("read-only", pv["why"])
        self.assertEqual(self.wire.sent("POST"), [])
        self.assertEqual(len(self.wire.sent("GET")), 1)              # the fresh twin read
        no_secrets(self, pv)

    def test_confirm_is_refused_read_only(self):
        pv = self.e.preview("POST /v1/account", {"business_dba": "New name"})
        with self.assertRaises(eng.Forbidden):
            self.e.confirm(pv["token"])
        self.assertEqual(self.wire.sent("POST"), [])
        self.assertEqual(self.wire.account["business_dba"], "Old name")

    def test_nothing_to_change_issues_no_token(self):
        pv = self.e.preview("POST /v1/account", {"email": "a@example.com"})
        self.assertIsNone(pv["token"])
        self.assertIn("nothing to send", pv["why"])

    def test_missing_path_parameter_is_named(self):
        with self.assertRaises(eng.Refused) as cm:
            self.e.preview("DELETE /v1/webhook_endpoints/{webhook_endpoint}", {})
        self.assertIn("webhook_endpoint", str(cm.exception))

    def test_reads_have_no_preview(self):
        with self.assertRaises(eng.Refused):
            self.e.preview("GET /v1/account", {})


class TestEngineWritesEnabled(unittest.TestCase):
    def setUp(self):
        self.e, self.wire = make_engine(True)

    def test_confirm_sends_exactly_the_previewed_request_once(self):
        pv = self.e.preview("POST /v1/account", {"business_dba": "New name", "email": "a@example.com"})
        self.assertTrue(pv["sendable"])
        self.assertEqual(self.wire.sent("POST"), [])                  # preview alone sends nothing
        res = self.e.confirm(pv["token"])
        self.assertTrue(res["ok"])
        self.assertEqual(self.wire.sent("POST"), [("POST", "/v1/account", b"business_dba=New+name")])
        self.assertEqual(self.wire.account["business_dba"], "New name")
        self.assertEqual(res["reread"]["status"], 200)                # live state read again
        self.assertEqual([w["id"] for w in self.e.writes], ["POST /v1/account"])
        no_secrets(self, res)
        with self.assertRaises(eng.Refused):                          # single use
            self.e.confirm(pv["token"])
        self.assertEqual(len(self.wire.sent("POST")), 1)

    def test_unknown_token_is_refused(self):
        with self.assertRaises(eng.Refused):
            self.e.confirm("not-a-token")
        self.assertEqual(self.wire.sent("POST"), [])

    def test_a_request_that_changed_after_preview_is_refused(self):
        pv = self.e.preview("POST /v1/account", {"business_dba": "New name"})
        self.e._pending[pv["token"]]["args"]["business_dba"] = "Something else"
        with self.assertRaises(eng.Refused):
            self.e.confirm(pv["token"])
        self.assertEqual(self.wire.sent("POST"), [])

    def test_expired_preview_is_refused(self):
        pv = self.e.preview("POST /v1/account", {"business_dba": "New name"})
        self.e._pending[pv["token"]]["at"] -= eng.PREVIEW_TTL_S + 1
        with self.assertRaises(eng.Refused):
            self.e.confirm(pv["token"])
        self.assertEqual(self.wire.sent("POST"), [])

    def test_interlock_blocks_any_write_that_was_not_confirmed(self):
        # straight at the transport
        with self.assertRaises(eng.Refused):
            self.e.tr.call("POST", "/v1/account", "v1", body={"business_dba": "x"})
        # through the suite's own builder, with its confirm flag set
        with self.assertRaises(eng.Refused):
            self.e.cb.build("POST /v1/account", args={"business_dba": "x"}, confirm=True)
        # a gateway document that is not a query — however it is spelled
        for doc in ("mutation M { deleteThing(id: 1) { id } }",
                    "# query\nmutation M { deleteThing { id } }",
                    'fragment F on T { id } mutation M { del(n: "{") { ...F } }',
                    "query Q { a } mutation M { b }", "not graphql at all {"):
            with self.assertRaises(eng.Refused, msg=doc):
                self.e.tr.call("POST", "/graphql", "gateway", form=False,
                               body={"query": doc}, opname="M")
        # an upload armed for its text fields only: the file digest is part of the key
        up = upload_mod.Upload("file", "/x/proof.pdf", "proof.pdf", "application/pdf",
                               3, "ab" * 32, b"abc")
        with self.e.tr.armed("POST", "/v1/files", {"purpose": "x"}):
            with self.assertRaises(eng.Refused):
                self.e.tr.call("POST", "/v1/files", "v1", body={"purpose": "x"},
                               files={"file": up}, host="files.stripe.com")
        # an arming is spent by the one call it was for, sent or refused
        with self.e.tr.armed("POST", "/v1/account", {"business_dba": "x"}):
            with self.assertRaises(eng.Refused):
                self.e.tr.call("POST", "/v1/account", "v1", body={"business_dba": "y"})
            with self.assertRaises(eng.Refused):
                self.e.tr.call("POST", "/v1/account", "v1", body={"business_dba": "x"})
        with self.assertRaises(eng.Refused):
            self.e.preview("POST /v1/files", {"purpose": "x"})
        self.assertEqual(self.wire.calls, [])

    def test_the_defused_shape_is_not_a_write(self):
        # it selects nothing, so nothing can resolve: it needs no arming
        res = self.e.tr.call("POST", "/graphql", "gateway", form=False,
                             body={"query": "mutation M($a: In = {b: 1}) { __typename }"})
        self.assertEqual(res["status"], 200)
        self.assertEqual(len(self.wire.calls), 1)

    def test_an_armed_upload_carries_its_digest(self):
        up = upload_mod.Upload("file", "/x/proof.pdf", "proof.pdf", "application/pdf",
                               3, "ab" * 32, b"abc")
        with self.e.tr.armed("POST", "/v1/files", {"purpose": "x"}, {"file": up}):
            res = self.e.tr.call("POST", "/v1/files", "v1", body={"purpose": "x"},
                                 files={"file": up}, host="files.stripe.com")
        self.assertEqual(res["status"], 404)      # the fake does not route it; it left
        self.assertEqual(len(self.wire.calls), 1)

    def test_gateway_mutations_are_described_never_sent(self):
        rid = "POST /graphql/multiregion?name=AcceptInviteMutation"
        pv = self.e.preview(rid, {"anything": "x"})
        self.assertFalse(pv["sendable"])
        self.assertIsNone(pv["token"])
        self.assertIn("__typename", pv["request"]["document"])
        self.assertEqual(pv["request"]["documentSource"], "defused")
        self.assertEqual(self.wire.calls, [])
        no_secrets(self, pv)

    def test_clearing_a_live_value_is_an_explicit_change(self):
        pv = self.e.preview("POST /v1/account", {"business_dba": ""})
        self.assertEqual([(c["field"], c["before"], c["after"]) for c in pv["changes"]],
                         [("business_dba", "Old name", "")])
        self.assertEqual(pv["request"]["body"], "business_dba=")


class TestConfig(unittest.TestCase):
    def write(self, d, cfg):
        path = Path(d) / "config.json"
        path.write_text(json.dumps(cfg))
        return path

    def test_defaults_and_allowlist(self):
        with tempfile.TemporaryDirectory() as d:
            other = "acct_" + "O" * 12
            cfg = config_mod.load(self.write(d, {
                "account_id": ACCT, "expected_email": "a@example.com",
                "session": {"dir": d, "name": "t", "browser": "firefox"},
                "accounts": [{"id": other, "label": "Second"}]}))
            self.assertEqual([a["id"] for a in cfg["accounts"]], [ACCT, other])
            self.assertEqual(cfg["stripe_version_v1"], "2025-06-30.basil")
            self.assertEqual(cfg["login_wall_timeout_s"], 300)
            self.assertIs(cfg["allow_writes"], False)

    def test_no_config_file_is_needed(self):
        with tempfile.TemporaryDirectory() as d:
            # a file named on purpose must exist
            with self.assertRaises(config_mod.ConfigError):
                config_mod.load(Path(d) / "config.json")
            env = {"STRIKE_CONFIG": "", "STRIKE_HOME": str(Path(d) / "home"),
                   "XDG_CONFIG_HOME": d, "CLAUDE_PLUGIN_DATA": ""}
            saved = config_mod.SUITE_CONFIG, config_mod.PANEL_CONFIG
            config_mod.SUITE_CONFIG = config_mod.PANEL_CONFIG = Path(d) / "none.json"
            try:
                with _env(env):
                    self.assertIsNone(config_mod.find())
                    cfg = config_mod.load()
            finally:
                config_mod.SUITE_CONFIG, config_mod.PANEL_CONFIG = saved
            # nothing typed by hand: the first login supplies the rest
            self.assertIsNone(cfg["source"])
            self.assertIsNone(cfg["account_id"])
            self.assertIsNone(cfg["expected_email"])
            self.assertEqual(cfg["session"]["browser"], "auto")
            self.assertEqual(cfg["origin"]["account_id"], "default")
            self.assertIs(cfg["allow_writes"], False)

    def test_which_file_wins(self):
        with tempfile.TemporaryDirectory() as d:
            base = {"expected_email": "a@example.com",
                    "session": {"browser": "firefox", "name": "t"}}
            suite, panel = Path(d) / "suite.json", Path(d) / "panel.json"
            suite.write_text(json.dumps(dict(base, account_id=ACCT + "S")))
            panel.write_text(json.dumps(dict(base, account_id=ACCT + "P")))
            home = Path(d) / "xdg" / "strike"
            saved = config_mod.SUITE_CONFIG, config_mod.PANEL_CONFIG
            config_mod.SUITE_CONFIG, config_mod.PANEL_CONFIG = suite, panel
            try:
                with _env({"STRIKE_CONFIG": "", "STRIKE_HOME": "",
                           "XDG_CONFIG_HOME": str(Path(d) / "xdg")}):
                    # no strike home yet: the suite's file, then the panel's
                    self.assertEqual(config_mod.load()["account_id"], ACCT + "S")
                    self.assertEqual(config_mod.memory_path(),
                                     config_mod.SUITE_ROOT / "local" / "memory.json")
                    suite.unlink()
                    self.assertEqual(config_mod.load()["account_id"], ACCT + "P")
                    # a strike home the user made wins, and holds the state too
                    home.mkdir(parents=True)
                    (home / "config.json").write_text(json.dumps(dict(base, account_id=ACCT + "H")))
                    self.assertEqual(config_mod.load()["account_id"], ACCT + "H")
                    self.assertEqual(config_mod.memory_path(), home / "memory.json")
                    self.assertEqual(config_mod.details_path(), home / "details.json")
                    # an explicit file beats everything, and must exist
                    with _env({"STRIKE_CONFIG": str(panel)}):
                        self.assertEqual(config_mod.load()["account_id"], ACCT + "P")
                    with _env({"STRIKE_CONFIG": str(Path(d) / "gone.json")}), \
                            self.assertRaises(config_mod.ConfigError):
                        config_mod.load()
            finally:
                config_mod.SUITE_CONFIG, config_mod.PANEL_CONFIG = saved

    def test_values_are_checked_not_echoed(self):
        base = {"account_id": ACCT, "expected_email": "a@example.com",
                "session": {"browser": "firefox"}}
        cfg = config_mod.normalize(dict(base, allow_writes="true"))
        self.assertIs(cfg["allow_writes"], False)          # only a real true opens writes
        self.assertTrue(cfg["session"]["dir"].startswith(f"/tmp/strike-{os.getuid()}/"))
        for bad in (dict(base, account_id="not-an-account"),
                    dict(base, session={"browser": "not a browser!"}),
                    dict(base, accounts=["also-not-one"])):
            with self.assertRaises(config_mod.ConfigError) as cm:
                config_mod.normalize(bad)
            self.assertNotIn("not-an-account", str(cm.exception))
            self.assertNotIn("also-not-one", str(cm.exception))


class _env:
    """Set (or, with "", unset) environment variables for a block."""

    def __init__(self, values: dict):
        self.values = values
        self.saved: dict = {}

    def __enter__(self):
        for k, v in self.values.items():
            self.saved[k] = os.environ.get(k)
            if v:
                os.environ[k] = v
            else:
                os.environ.pop(k, None)

    def __exit__(self, *exc):
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


if __name__ == "__main__":
    unittest.main(verbosity=1)
