"""The verified mutations: the allowlist, proven against the catalog, and the
one path that sends a listed mutation (preview → token → confirm, the
interlock armed for its exact document). Everything not listed stays
defused (agents) or described (panel). No wire: a recording fake stands in
for Stripe behind a REAL transport, so the real interlock is exercised.

    python3 -I agent-suite/tests/test_verified.py
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import _guard  # noqa: E402,F401 — first: no test reaches a browser or Stripe
import test_account as ta  # noqa: E402
from strike import call_builder as cb_mod  # noqa: E402
from strike import engine as eng  # noqa: E402
from strike import tools as tools_mod  # noqa: E402
from strike import transport as tr_mod  # noqa: E402
from strike import verified  # noqa: E402

ACK = "AcknowledgeHealthInsightMutation"
ACK_ROUTE = "POST /graphql/multiregion?name=" + ACK
CLEAR = "ClearHealthInsightSuppressionMutation"
UNLISTED = "POST /graphql/multiregion?name=UpdateHealthInsightMutation"
INSIGHT = "mhnsinsight_" + "Q" * 16
ROOT_RE = re.compile(r"^\s*(\w+)\s*\(", re.S)


class GatewayWire(ta.FakeWire):
    """The panel's fake account plus a gateway that answers a listed
    mutation the way Stripe would, and records each document it was sent."""

    def __init__(self):
        super().__init__()
        self.docs: list[dict] = []
        self.state = "open"

    def __call__(self, method, path, cls, s, data, headers, base=tr_mod.BASE):
        if cls != "gateway":
            return super().__call__(method, path, cls, s, data, headers, base)
        self.calls.append((method, path, data))
        body = json.loads(data or b"{}")
        self.docs.append(body)
        op = body.get("operationName")
        node = {"id": body.get("variables", {}).get("id"), "status": self.state,
                "title": "A health insight"}
        if op == ACK:
            self.state = "suppressed"
            node["status"] = self.state
            return 200, json.dumps({"data": {"v2AcknowledgeHealthInsight": node}}).encode()
        if op == "RetrieveHealthInsightQuery":
            return 200, json.dumps({"data": {"v2RetrieveHealthInsight": node}}).encode()
        return 200, json.dumps({"data": {"__typename": "Mutation"}}).encode()

    def mutations(self):
        return [d for d in self.docs if d.get("query", "").lstrip().startswith("mutation")
                and "__typename }" not in d["query"]]


def engine_on(allow_writes: bool):
    e, _ = ta.make_engine(allow_writes)
    wire = GatewayWire()
    e.tr._wire = wire
    return e, wire


class TestTheList(unittest.TestCase):
    """Each entry is checked against the catalog: a decision written down,
    not a pattern that could widen."""

    def test_every_entry_is_a_gateway_mutation_in_the_catalog(self):
        self.assertTrue(verified.MUTATIONS)
        for m in verified.MUTATIONS:
            rec = ta.CAT.light(m.route)
            self.assertEqual(rec["t"], "gateway", m.op)
            self.assertTrue(rec["w"], f"{m.op} is a mutation in the catalog")
            self.assertEqual(rec["gwop"], m.op)

    def test_each_document_is_one_mutation_calling_its_root_field(self):
        for m in verified.MUTATIONS:
            ops = tr_mod.gql_operations(m.document)
            self.assertIsNotNone(ops, m.op)
            self.assertEqual([kw for kw, _ in ops], ["mutation"], f"{m.op}: one mutation, no fragments")
            self.assertTrue(m.document.startswith(f"mutation {m.op}("))
            root = ROOT_RE.match(ops[0][1])
            assert root is not None, m.op
            self.assertEqual(root.group(1), m.root)
            # the captured operation calls the same root field
            ex = json.loads(ta.CAT.full(m.route)["example"])
            self.assertIn(f"{m.root}(", ex["query"])
            self.assertTrue(tr_mod.gql_writes(m.document), "the interlock sees it as a write")

    def test_declared_variables_are_exactly_the_listed_ones(self):
        for m in verified.MUTATIONS:
            self.assertEqual(sorted(verified.declared(m.document)),
                             sorted([v.name for v in m.variables] + list(verified.INJECTED)),
                             m.op)
            for v in m.variables:
                self.assertIn(f"${v.name}: {v.gql}", m.document, f"{m.op} declares {v.name}")

    def test_undo_and_after_reads_exist(self):
        for m in verified.MUTATIONS:
            if m.undo:
                self.assertIn(m.undo, verified.BY_OP, f"{m.op}'s undo is listed too")
            route, var = m.after
            if route:
                rec = ta.CAT.light(route)
                self.assertFalse(rec["w"], f"{m.op}: the after-read is a read")
                self.assertTrue(m.var(var), f"{m.op}: the after-read takes {var}")
            for r in m.reads:
                self.assertFalse(ta.CAT.light(r)["w"])
            self.assertTrue(m.verified, f"{m.op} says when and how it was checked")

    def test_check_keeps_only_listed_valid_values(self):
        m = verified.BY_OP[ACK]
        self.assertEqual(verified.check(m, {"id": INSIGHT, "action": "dont_show_again",
                                            "reason": ""}),
                         {"id": INSIGHT, "action": "dont_show_again"})
        bad = [({"action": "dont_show_again"}, "id is required"),
               ({"id": INSIGHT, "action": "delete_everything"}, "must be one of"),
               ({"id": INSIGHT, "action": "dont_show_again", "v2Context": "{}"}, "does not take"),
               ({"id": INSIGHT, "action": "dont_show_again", "extra": "x"}, "does not take"),
               ({"id": ["a"], "action": "dont_show_again"}, "must be text")]
        for given, words in bad:
            with self.assertRaises(verified.Invalid) as cm:
                verified.check(m, given)
            self.assertIn(words, str(cm.exception), given)


class TestBuilder(unittest.TestCase):
    def setUp(self):
        self.e, self.wire = engine_on(True)

    def test_unverified_build_stays_defused(self):
        out = self.e.cb_preview.build(ACK_ROUTE, variables={"id": INSIGHT}, dry_run=True)
        self.assertEqual(out["request"]["documentSource"], "defused")
        self.assertFalse(tr_mod.gql_writes(out["body"]["query"]))

    def test_verified_build_sends_the_listed_document_only(self):
        out = self.e.cb_preview.build(ACK_ROUTE, variables={"id": INSIGHT,
                                                            "action": "dont_show_again"},
                                      dry_run=True, verified=True)
        self.assertEqual(out["request"]["documentSource"], "verified")
        self.assertEqual(out["body"]["query"], verified.BY_OP[ACK].document)
        self.assertEqual(set(out["body"]["variables"]), {"id", "action", "v2Context"})
        self.assertEqual(out["body"]["variables"]["v2Context"]["id"], ta.ACCT)

    def test_refusals(self):
        with self.assertRaises(cb_mod.Refused):     # not on the list
            self.e.cb_preview.build(UNLISTED, variables={}, dry_run=True, verified=True)
        with self.assertRaises(cb_mod.Refused):     # a document never rides along
            self.e.cb_preview.build(ACK_ROUTE, variables={"id": INSIGHT, "action": "dont_show_again"},
                                    document="mutation X { y }", dry_run=True, verified=True)
        with self.assertRaises(cb_mod.Refused):     # bad values never reach the wire
            self.e.cb_preview.build(ACK_ROUTE, variables={"id": INSIGHT, "action": "nope"},
                                    dry_run=True, verified=True)

    def test_the_interlock_stops_an_unarmed_send(self):
        with self.assertRaises(tr_mod.Refused) as cm:
            self.e.cb.build(ACK_ROUTE, variables={"id": INSIGHT, "action": "dont_show_again"},
                            confirm=True, verified=True)
        self.assertIn("interlock", str(cm.exception))
        self.assertEqual(self.wire.mutations(), [])


class TestEngine(unittest.TestCase):
    def test_form_is_the_listed_variables(self):
        e, _ = engine_on(False)
        f = e.form(ACK_ROUTE)
        self.assertEqual([x["n"] for x in f["fields"]], ["id", "action", "reason"])
        self.assertEqual(f["fields"][1]["values"], ["silence_for_90_days", "dont_show_again"])
        self.assertEqual(f["verified"]["undo"], CLEAR)
        self.assertIsNone(e.form(UNLISTED)["verified"])

    def test_read_only_previews_and_refuses_the_confirm(self):
        e, wire = engine_on(False)
        p = e.preview(ACK_ROUTE, {"id": INSIGHT, "action": "silence_for_90_days"})
        self.assertFalse(p["sendable"])
        self.assertIn("read-only", p["why"])
        self.assertEqual(p["request"]["documentSource"], "verified")
        self.assertEqual(p["twin"]["id"], verified.BY_OP[ACK].after[0], "the insight is read first")
        with self.assertRaises(eng.Forbidden):
            e.confirm(p["token"])
        self.assertEqual(wire.mutations(), [])

    def test_confirm_sends_exactly_the_preview_once(self):
        e, wire = engine_on(True)
        p = e.preview(ACK_ROUTE, {"id": INSIGHT, "action": "silence_for_90_days",
                                  "reason": "not_relevant"})
        self.assertTrue(p["sendable"])
        self.assertEqual([c["field"] for c in p["changes"]], ["id", "action", "reason"])
        r = e.confirm(p["token"])
        self.assertTrue(r["ok"])
        sent = wire.mutations()
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0]["query"], verified.BY_OP[ACK].document)
        self.assertEqual(sent[0]["variables"]["action"], "silence_for_90_days")
        self.assertEqual(r["reread"]["status"], 200, "the insight is read again after")
        self.assertEqual(e.writes[-1]["id"], ACK_ROUTE)
        with self.assertRaises(eng.Refused):        # single use
            e.confirm(p["token"])
        self.assertEqual(len(wire.mutations()), 1)
        ta.no_secrets(self, r)

    def test_a_gateway_refusal_is_not_ok(self):
        e, wire = engine_on(True)
        orig = wire.__call__

        def refuse(method, path, cls, s, data, headers, base=tr_mod.BASE):
            if cls == "gateway" and b"v2AcknowledgeHealthInsight" in (data or b""):
                wire.calls.append((method, path, data))
                return 200, json.dumps({"data": {"v2AcknowledgeHealthInsight": None},
                                        "errors": [{"message": "not found"}]}).encode()
            return orig(method, path, cls, s, data, headers, base)
        e.tr._wire = refuse
        p = e.preview(ACK_ROUTE, {"id": INSIGHT, "action": "dont_show_again"})
        r = e.confirm(p["token"])
        self.assertFalse(r["ok"])
        self.assertTrue(e.writes[-1]["refused"])

    def test_an_unlisted_mutation_is_described_never_sendable(self):
        e, wire = engine_on(True)
        p = e.preview(UNLISTED, {"id": INSIGHT})
        self.assertFalse(p["sendable"])
        self.assertIsNone(p["token"])
        self.assertIn("verified list", p["why"])
        self.assertEqual(wire.mutations(), [])

    def test_a_tampered_pending_preview_is_refused(self):
        e, wire = engine_on(True)
        p = e.preview(ACK_ROUTE, {"id": INSIGHT, "action": "dont_show_again"})
        e._pending[p["token"]]["args"]["action"] = "silence_for_90_days"
        with self.assertRaises(eng.Refused):
            e.confirm(p["token"])
        self.assertEqual(wire.mutations(), [])


class TestAgents(unittest.TestCase):
    """The suite's `call`: a listed mutation goes through the engine's write
    path; anything else is defused exactly as before."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="verified-")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def tools(self, allow_writes: bool):
        _, _ = ta.make_engine(allow_writes)           # the same fake session manager
        cfg = {"account_id": ta.ACCT, "allow_writes": allow_writes,
               "session": {"dir": self.tmp},
               "stripe_version_v1": "2025-06-30.basil",
               "stripe_version_gateway": "2026-12-02-19.internal"}
        tr = tr_mod.Transport(ta.FakeMgr(cfg), rate_rps=0, client="agent-suite")
        wire = GatewayWire()
        tr._wire = wire
        t = tools_mod.Tools(cfg=cfg, transport=tr,
                            memory_path=os.path.join(self.tmp, "memory.json"),
                            store_dir=os.path.join(self.tmp, "responses"))
        self.addCleanup(t.close)
        return t, wire

    def test_dry_run_then_confirm_sends_once(self):
        t, wire = self.tools(True)
        v = {"id": INSIGHT, "action": "dont_show_again"}
        out = t.call(ACK, variables=v, dry_run=True)
        self.assertIn("verified mutation", out)
        self.assertIn(CLEAR, out)
        self.assertEqual(wire.mutations(), [])
        out = t.call(ACK, variables=v, confirm=True)
        self.assertIn("200", out)
        self.assertEqual(len(wire.mutations()), 1)
        with self.assertRaises(cb_mod.Refused):     # the preview was spent
            t.call(ACK, variables=v, confirm=True)
        self.assertEqual(len(wire.mutations()), 1)

    def test_confirm_without_preview_or_with_other_values_is_refused(self):
        t, wire = self.tools(True)
        with self.assertRaises(cb_mod.Refused):
            t.call(ACK, variables={"id": INSIGHT, "action": "dont_show_again"}, confirm=True)
        t.call(ACK, variables={"id": INSIGHT, "action": "dont_show_again"}, dry_run=True)
        with self.assertRaises(cb_mod.Refused):
            t.call(ACK, variables={"id": INSIGHT, "action": "silence_for_90_days"}, confirm=True)
        self.assertEqual(wire.mutations(), [])

    def test_read_only_and_documents_are_refused(self):
        t, wire = self.tools(False)
        with self.assertRaises(cb_mod.Refused):
            t.call(ACK, variables={"id": INSIGHT, "action": "dont_show_again"}, dry_run=True)
        t2, wire2 = self.tools(True)
        with self.assertRaises(cb_mod.Refused):
            t2.call(ACK, variables={"id": INSIGHT, "action": "dont_show_again"},
                    document="mutation X { y }", dry_run=True)
        self.assertEqual(wire.mutations() + wire2.mutations(), [])

    def test_an_unlisted_mutation_is_still_defused(self):
        t, wire = self.tools(True)
        t.call(UNLISTED.split("name=")[1], variables={"id": INSIGHT}, dry_run=True)
        t.call(UNLISTED.split("name=")[1], variables={"id": INSIGHT}, confirm=True)
        self.assertEqual(wire.mutations(), [], "only __typename was selected")
        self.assertTrue(wire.docs and all("__typename }" in d["query"] for d in wire.docs
                                          if d["operationName"] == "UpdateHealthInsightMutation"))

    def test_the_card_names_it_verified(self):
        t, _ = self.tools(False)
        card = t.look(ACK)
        self.assertIn("verified", card)
        self.assertIn("dry_run=true", card)
        self.assertIn("defused", t.look("UpdateHealthInsightMutation"))


if __name__ == "__main__":
    unittest.main(verbosity=1)
