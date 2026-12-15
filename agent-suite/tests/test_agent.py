"""The suite from the agent's chair (2026-12-15): what an agent met using the
five verbs on a live account, pinned so it stays fixed. No wire: the fake
transport and the store from test_many.

Run: python3 -I agent-suite/tests/test_agent.py
"""
from __future__ import annotations

import shutil
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import _guard  # noqa: E402,F401 — no real browser, Keychain, Stripe or identity.json

from strike import call_builder as cb_mod  # noqa: E402
from strike import catalog as cat_mod  # noqa: E402
from strike import health  # noqa: E402
from strike import nav as nav_mod  # noqa: E402
from strike import shape  # noqa: E402
from strike import signals  # noqa: E402
from strike import tools as tools_mod  # noqa: E402

import test_many as tm  # noqa: E402  (its Wire fake; importing it guards the browser)

CAT = tm.CAT


def tearDownModule():
    tm.tearDownModule()


def _payouts(failed=()):
    """GET /v1/payouts and one payout, some failed with Stripe's own reason."""
    items = [{"id": f"po_{i}", "object": "payout", "amount": 100 + i, "livemode": True,
              "status": "failed" if f"po_{i}" in failed else "paid",
              "failure_code": "insufficient_funds" if f"po_{i}" in failed else None,
              "failure_message": ("Your account has insufficient funds to cover the "
                                  "transfer." if f"po_{i}" in failed else None)}
             for i in range(4)]

    def route(method, path, body):
        base = path.split("?")[0]
        if base == "/v1/payouts":
            return 200, {"object": "list", "url": "/v1/payouts", "has_more": False,
                         "data": items}
        if base.startswith("/v1/payouts/"):
            pid = base.rsplit("/", 1)[1]
            hit = next((x for x in items if x["id"] == pid), None)
            return (200, hit) if hit else (404, {"error": {"message": "No such payout"}})
        return 200, {"ok": True}
    return route


# -- handles are never reused -------------------------------------------------------

class TestHandles(tm.TmpCase):
    def test_a_wiped_store_does_not_reuse_handles_the_journal_cites(self):
        # the store lives in /tmp and dies with it; the journal is kept. A new
        # store restarting at r1 made `find` cite r1 for an answer it never held
        t = tm.tools_on(self.tmp, tm.Wire(_payouts()))
        first = t.call("GET /v1/payouts").split(" ", 1)[0]
        t.close()
        shutil.rmtree(Path(self.tmp) / "responses")
        t2 = tm.tools_on(self.tmp, tm.Wire(_payouts()))
        second = t2.call("GET /v1/balance").split(" ", 1)[0]
        self.assertEqual(first, "r1")
        self.assertEqual(second, "r2")
        recent = t2.look("recent")
        stored, _, dead = recent.partition("no longer stored")
        self.assertIn("r2 GET /v1/balance", stored)
        self.assertIn("GET /v1/payouts", dead)
        self.assertNotRegex(recent, r"\br1\b")
        self.assertNotIn("r1 ", t2.look(""))     # the map cites only what opens
        # find no longer cites a handle whose body is gone
        line = next(x for x in t2.find("payouts").splitlines() if "GET /v1/payouts " in x)
        self.assertIn("you: 200", line)
        self.assertNotIn("(r1)", line)


# -- a route in the spelling an agent has -------------------------------------------

class TestRouteSpelling(tm.TmpCase):
    def test_spellings_resolve(self):
        self.assertEqual(CAT.match("/v1/balance"), ("GET /v1/balance", {}))
        self.assertEqual(CAT.match("get /v1/balance")[0], "GET /v1/balance")
        self.assertEqual(CAT.match("GET https://dashboard.stripe.com/v1/balance?x=1")[0],
                         "GET /v1/balance")
        self.assertEqual(CAT.match("GET /v1/payouts/po_123"),
                         ("GET /v1/payouts/{payout}", {"payout": "po_123"}))
        op = next(o for o in CAT.op_index if o.endswith("Query"))
        self.assertEqual(CAT.resolve(op.lower()), CAT.resolve(op))

    def test_a_typo_names_what_is_close(self):
        with self.assertRaises(cat_mod.NotFound) as cm:
            CAT.match("GET /v1/balances")
        self.assertIn("GET /v1/balance", str(cm.exception))
        self.assertNotIn("search tool", str(cm.exception))    # the verb is find

    def test_a_concrete_path_calls_its_template(self):
        wire = tm.Wire(_payouts())
        t = tm.tools_on(self.tmp, wire)
        out = t.call("GET /v1/payouts/po_2")
        self.assertEqual(wire.paths()[-1].split("?")[0], "/v1/payouts/po_2")
        self.assertIn("as GET /v1/payouts/{payout}", out)
        with self.assertRaises(cb_mod.Refused):
            t.call("GET /v1/payouts/po_2", args={"payout": "po_3"})

    def test_look_near_miss_reads_camel_case(self):
        t = tm.tools_on(self.tmp, tm.Wire())
        with self.assertRaises(cat_mod.NotFound) as cm:
            t.look("PayoutScheduleSettingsQuery")
        self.assertIn("closest routes:", str(cm.exception))
        self.assertIn("payout", str(cm.exception).split("closest routes:")[1].lower())


# -- answers an agent can read ------------------------------------------------------

class TestAnswers(tm.TmpCase):
    def test_an_unmarked_answer_says_it_was_sent_live(self):
        t = tm.tools_on(self.tmp, tm.Wire(lambda m, p, b: (200, {"paused": True})))
        head = t.call("GET /ajax/banking/payouts_paused").split("\n", 1)[0]
        self.assertIn("sent live, answer unmarked", head)
        self.assertNotIn("no liveness marker", head)

    def test_wide_objects_show_every_top_level_key_first(self):
        # a payout's status sat behind its bank account's sixteen keys
        obj: dict[str, object] = {f"k{i:02d}": i for i in range(26)}
        obj["destination"] = {f"bank_{i}": "x" * 30 for i in range(16)}
        obj["status"] = "failed"
        obj["failure_code"] = "insufficient_funds"
        text = shape.outline(obj, budget=900)
        for key in ("status", "failure_code", "destination", "k25"):
            self.assertIn(key, text)
        self.assertLessEqual(len(text), 900)

    def test_grep_folds_repeats(self):
        body = {"data": [{"id": f"x_{i}", "status": "active"} for i in range(30)]}
        lines, total, groups = shape.grep_groups(body, "status")
        self.assertEqual(total, 30)
        self.assertEqual(groups, 1)
        self.assertIn("× 30", lines[0])

    def test_form_bodies_are_shown_decoded(self):
        lines = tools_mod._body_lines(
            "settings%5Bpayments%5D%5Bstatement_descriptor%5D=ACME+SHOP&url=a%26b", 6000)
        self.assertIn("2 fields", lines[0])
        self.assertIn('settings[payments][statement_descriptor] = "ACME SHOP"', lines[1])
        self.assertIn('url = "a&b"', lines[2])
        many = "&".join(f"f{i}={'v' * 50}" for i in range(400))
        cut = tools_mod._body_lines(many, 2000)
        self.assertIn("more fields not shown", cut[-1])
        self.assertEqual(tools_mod._body_lines('{"a": 1}', 100), ['  body     {"a": 1}'])

    def test_kind_labels_say_each_word_once(self):
        self.assertEqual(nav_mod.kind_label("write", True), "WRITE")
        self.assertEqual(nav_mod.kind_label("update", True), "update WRITE")
        self.assertEqual(nav_mod.kind_label("read", False, card=True), "read")
        self.assertEqual(nav_mod.kind_label("get", False, card=True), "get · read")

    def test_deadlines_say_how_far_away(self):
        day = 1796956800        # 2026-12-11 00:00 UTC
        self.assertEqual(health._due(day + 3600, now=day + 4 * 86400 + 60),
                         "by 2026-12-11 (UTC, 4 days ago)")
        self.assertEqual(health._due(day, now=day - 86400), "by 2026-12-11 (UTC, in 1 day)")
        self.assertEqual(health._due("soon"), "soon")


# -- findings an agent can act on ---------------------------------------------------

class TestFindings(tm.TmpCase):
    def test_a_failed_payout_carries_stripes_reason(self):
        s = signals.scan("GET /v1/payouts", 200, "live",
                         {"object": "list", "data": [
                             {"id": "po_1", "object": "payout", "status": "failed",
                              "failure_code": "insufficient_funds",
                              "failure_message": "Your account has insufficient funds."}]})
        f = next(x for x in s if x["rule"] == "status")
        self.assertIn("insufficient_funds", f["detail"])
        self.assertIn("insufficient funds", f["detail"])
        self.assertNotIn("closed or wrong account", f["fix"]["why"])

    def test_a_bare_flag_is_named_after_its_subject(self):
        s = signals.scan("GET /ajax/banking/payouts_paused", 200, "", {"paused": True})
        f = next(x for x in s if x["rule"] == "flag")
        self.assertEqual(f["label"], "Payouts paused")
        self.assertNotIn("must not miss", f["fix"]["why"])

    def test_the_same_finding_in_two_answers_is_listed_once(self):
        t = tm.tools_on(self.tmp, tm.Wire(_payouts(failed=("po_1",))))
        t.call("GET /v1/payouts")
        t.call("GET /v1/payouts", args={"limit": 4})
        out = t.look("attention")
        self.assertEqual(out.count("Status failed"), 1, out)
        self.assertIn("also:", out)
        self.assertIn("folded in", out.split("\n", 1)[0])

    def test_the_answer_naming_the_most_objects_leads_whatever_the_order(self):
        # live: 10, 13 and 16 failed payouts from three reads were three findings,
        # because the newest (and shortest) list came first
        def row(route, n):
            return {"sev": "high", "rule": "status", "label": f"Status failed · {n} places",
                    "detail": "payout · insufficient_funds", "route": route, "at": route,
                    "owners": [f"po_{i}" for i in range(n)]}
        other = {"sev": "high", "rule": "flag", "label": "Payouts paused", "detail": "",
                 "route": "GET /ajax/banking/payouts_paused", "at": "r9", "owners": []}
        rows, n = health.folded([row("r77", 10), other, row("r64", 13), row("r62", 16)])
        self.assertEqual(n, 2)
        self.assertEqual([r["at"] for r in rows], ["r62", "r9"])   # the lead takes r77's place
        self.assertEqual([a for _, a in rows[0]["also"]], ["r64", "r77"])
        apart = dict(row("r5", 3), owners=["po_x", "po_y", "po_z"])
        rows, n = health.folded([row("r77", 10), apart])
        self.assertEqual((len(rows), n), (2, 0))                    # other objects stay apart

    def test_finding_dates_say_how_far_away(self):
        day = 1796956800        # 2026-12-11 00:00 UTC
        self.assertEqual(health.dated("Deadline set — by 2026-12-11 (UTC)", now=day + 4 * 86400),
                         "Deadline set — by 2026-12-11 (UTC, 4 days ago)")
        self.assertEqual(health.dated("by 2026-13-45 (UTC) stays"), "by 2026-13-45 (UTC) stays")
        self.assertEqual(health.cut("x" * 10, 4), "xxxx… (+6 chars not shown)")

    def test_an_errored_bank_account_and_a_disabled_setting_say_what_next(self):
        s = signals.scan("GET /v1/payouts", 200, "live", {"object": "list", "data": [
            {"id": "po_1", "object": "payout", "status": "paid",
             "bank_account": {"id": "ba_1", "object": "bank_account", "status": "errored"}}]})
        f = next(x for x in s if x["rule"] == "status" and "errored" in x["label"])
        self.assertIn("external_accounts", f["fix"]["next"])
        s = signals.scan("GET /v1/balance_settings", 200, "", {"payouts": {"status": "disabled"}})
        f = next(x for x in s if x["rule"] == "status")
        self.assertIn('look "requirements"', f["fix"]["next"])

    def test_the_accounts_own_reason_names_the_account(self):
        s = signals.scan("GET /v1/account", 200, "live",
                         {"id": "acct_1", "object": "account",
                          "requirements": {"disabled_reason": "other"}})
        f = next(x for x in s if x["rule"] == "disabled_reason")
        self.assertEqual(f["label"], "Account disabled: other")

    def test_a_batch_lists_each_finding_once(self):
        # start/money reads the latest payouts and the failed ones: the same
        # failed payouts were listed twice, under two counts
        t = tm.tools_on(self.tmp, tm.Wire(_payouts(failed=("po_1", "po_2"))))
        out = t.call("start/money")
        found = out.split("FINDINGS", 1)[1]
        self.assertEqual(found.count("Status failed"), 1, out)
        self.assertIn("also:", found)
        self.assertIn("insufficient_funds", found)

    def test_gateway_errors_list_every_missing_variable(self):
        wire = tm.Wire()
        t = tm.tools_on(self.tmp, wire)
        info = t.nav.info
        rid = next(r for r, i in sorted(info.items())
                   if CAT.by_id[r]["t"] == "gateway" and not CAT.by_id[r]["w"]
                   and len([n for n in i[2] if n.startswith("$")]) >= 3)
        want = [n.lstrip("$") for n in info[rid][2] if n.startswith("$")]
        body = {"errors": [{"message": f"Variable '{want[0]}' has an invalid value: "
                            "Expected a value of a NonNull type"}]}
        wire.route = lambda _m, _p, _b: (200, body)
        out = t.call(rid)
        for name in want:
            self.assertIn(name, out)
        self.assertIn("the vars line", out)



# -- a list answer reads as rows ----------------------------------------------------

def _list(n, **extra):
    rows = [{"id": f"po_{i:03d}", "object": "payout", "status": "failed" if i % 3 else "paid",
             "amount": 1000 + i, "currency": "usd", "livemode": True, "created": 1797000000 + i,
             "bank_account": {f"f{j}": "x" * 20 for j in range(12)}, **extra}
            for i in range(n)]
    return {"object": "list", "url": "/v1/payouts", "has_more": True, "data": rows}


class TestTables(tm.TmpCase):
    def test_a_list_answer_shows_rows_not_one_exemplar(self):
        # one row used to spend the budget on its nested bank account
        text = shape.outline(_list(30), 1400, "r7")
        self.assertIn("data[*] — 30 rows", text)
        shared = next(ln for ln in text.splitlines() if "every row:" in ln)
        for kv in ("currency usd", "livemode true"):
            self.assertIn(kv, shared)
        for i in range(5):
            self.assertIn(f"po_{i:03d}", text)
        self.assertIn("2026-12-11 14:40Z", text)        # created as a date, UTC
        self.assertRegex(text, r'… \+\d+ rows — look "r7\.data\[\d+:\]"')
        self.assertIn("bank_account", text.splitlines()[-1])   # named, not expanded
        self.assertLessEqual(len(text), 1400)

    def test_the_rest_of_a_slice_keeps_its_numbers_and_address(self):
        rows = _list(40)["data"][20:]
        text = shape.outline(rows, 1000, "r7.data[20:]", 20)
        self.assertIn("\n  20  po_020", text)
        m = __import__("re").search(r'look "r7\.data\[(\d+):\]"', text)
        self.assertIsNotNone(m)
        assert m is not None
        shown = text.count("  po_0")
        self.assertEqual(int(m.group(1)), 20 + shown)

    def test_a_bounded_slice_keeps_its_end(self):
        text = shape.outline(_list(40)["data"][3:30], 900, "r7.data[3:30]", 3)
        self.assertRegex(text, r'look "r7\.data\[\d+:30\]"')

    def test_graphql_edges_are_read_through_their_node(self):
        body = {"data": {"things": {"edges": [{"node": {"id": f"t_{i}", "name": f"n{i}",
                                                        "state": "on" if i % 2 else "off",
                                                        "blob": "y" * 200}}
                                              for i in range(12)]}}}
        text = shape.outline(body, 1200, "r3")
        self.assertIn("data.things.edges[*].node — 12 rows", text)
        self.assertIn("t_0", text)

    def test_a_field_only_some_rows_carry_is_a_column_and_null_is_absent(self):
        rows = [{"id": "ba_1", "object": "bank_account", "status": None, "name": None,
                 "pad": "z" * 400},
                {"id": "card_1", "object": "card", "status": "new", "name": None,
                 "pad": "z" * 400}]
        text = shape.outline({"external_accounts": rows}, 700)
        self.assertIn("2 × bank_account/card", text)
        header = next(ln for ln in text.splitlines() if " id " in ln or ln.strip().startswith("id"))
        self.assertIn("status", header)
        self.assertNotIn("name", header)

    def test_minor_columns_give_way_to_rows(self):
        # live: two foreign-id columns left room for 4 of 10 payouts
        rows = [{"id": f"po_{i:024d}", "amount": -i, "created": 1_790_000_000 + i,
                 "balance_transaction": f"txn_{i:024d}", "failure_txn": f"txn_{i:023d}x",
                 "description": f"note {i} " + "w" * 30} for i in range(10)]
        text = shape.outline({"object": "list", "data": rows}, 1100)
        shown = [ln for ln in text.splitlines() if ln.strip().startswith(tuple("0123456789"))]
        self.assertGreaterEqual(len(shown), 8)
        header = next(ln for ln in text.splitlines() if ln.strip().startswith("id"))
        for kept in ("amount", "created"):
            self.assertIn(kept, header)
        self.assertNotIn("failure_txn", header)
        self.assertIn("failure_txn", text)        # named among the fields not shown
        few = shape.outline({"object": "list", "data": rows[:3]}, 1100)
        self.assertIn("balance_transaction",           # few rows: room for minor columns
                      next(ln for ln in few.splitlines() if ln.strip().startswith("id")))

    def test_a_list_that_is_a_detail_stays_an_outline(self):
        body = {"big": {f"k{i}": "v" * 80 for i in range(40)},
                "small": [{"id": "a", "x": 1}, {"id": "b", "x": 2}]}
        self.assertNotIn("rows", shape.outline(body, 900).split("\n", 1)[0])

    def test_look_and_call_name_their_own_handle(self):
        t = tm.tools_on(self.tmp, tm.Wire(lambda m, p, b: (200, _list(90))))
        out = t.call("GET /v1/payouts")
        h = out.split(" ", 1)[0]
        self.assertIn(f'look "{h}.data[', out)
        sl = t.look(f"{h}.data[10:]")
        self.assertIn("\n  10  po_010", sl)
        self.assertIn(f'look "{h}.data[', sl)


# -- what the keys branch showed ----------------------------------------------------

from strike import transport as tr_mod  # noqa: E402


# Fake keys are assembled at run time: a literal of a key's shape in a test file
# fails the scrub gate, which sweeps the tests too.
BODY = "51Abcdefghij" + "0123456789KLMNOP" + "qrstuvwxyz"
SK, PK, WH = "sk_" + "test_" + BODY + "04bw", "pk_" + "test_" + BODY + "Dgd0", "whsec_" + "abcdefgh1jklmnop"


class TestKeysBranch(tm.TmpCase):
    KEYS = {"object": "list", "data": [
        {"id": "key_t1", "livemode": False, "type": "secret",
         "secret": SK,
         "secret_redacted": "sk_test_...04bw"},
        {"id": "key_t2", "livemode": False, "type": "publishable",
         "secret": PK},
        {"id": "key_l1", "livemode": True, "type": "secret", "secret_redacted": "sk_live_...1Ih4"}]}

    def test_a_live_list_holding_test_objects_is_live(self):
        # one test key made start/keys report three CRITICAL sandbox answers
        self.assertEqual(tr_mod.liveness(self.KEYS), "live")
        self.assertEqual(tr_mod.liveness({"data": [{"livemode": False}, {"livemode": False}]}),
                         "test")
        self.assertEqual(tr_mod.liveness({"data": [{"livemode": None}]}), "")

    def test_secrets_are_shown_redacted_and_kept_whole(self):
        t = tm.tools_on(self.tmp, tm.Wire(lambda m, p, b: (200, self.KEYS)))
        out = t.call("GET /ajax/developers/apikeys", budget=4000)
        h = out.split(" ", 1)[0]
        for text in (out, t.look(h, grep="secret"), t.look(f"{h}.data[0]")):
            self.assertNotIn("0123456789KLMNOP", text.replace(PK[:36], ""))
            self.assertIn("shown redacted", text)
        self.assertIn("sk_test_...04bw", t.look(f"{h}.data[0].secret"))
        self.assertIn(PK[:20], t.look(f"{h}.data[1]"))   # publishable: public
        stored = t.store().get(h)["body"]["data"][0]["secret"]
        self.assertTrue(stored.endswith("04bw") and len(stored) > 40)
        self.assertNotIn("redacted", t.look(f"{h}.data[2].id"))

    def test_names_that_merely_contain_secret_are_left_alone(self):
        for text in ("webhook_secret_rotation", "client_secret_expires_at",
                     "sk_test_mode_enabled", "uk_live_…"):
            self.assertEqual(shape.redact(text), (text, 0))
        red, n = shape.redact('"pi_3AbcDEF1234567_secret_ZZZZyyyy9xxx1234" ' + WH)
        self.assertEqual(n, 2)
        self.assertIn("pi_3AbcDEF1234567_secret_...1234", red)

    def test_a_missing_path_id_says_where_ids_come_from(self):
        t = tm.tools_on(self.tmp, tm.Wire(_payouts()))
        with self.assertRaises(cb_mod.Refused) as e:
            t.call("GET /v1/payouts/{payout}")
        msg = str(e.exception)
        self.assertIn('args={"payout": "<id>"}', msg)
        self.assertIn('call "GET /v1/payouts" lists them', msg)
        self.assertIn('each={"payout": "rN.data[*].id"}', msg)

    def test_a_failed_read_in_a_fan_out_says_stripes_words(self):
        t = tm.tools_on(self.tmp, tm.Wire(_payouts()))
        out = t.call("GET /v1/payouts/{payout}", each={"payout": ["po_1", "po_9"]})
        self.assertIn("po_9: 404 No such payout", out)

if __name__ == "__main__":
    unittest.main(verbosity=1)
