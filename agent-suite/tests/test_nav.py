"""Deterministic tests for the navigation layer: shape, memory, nav, tools,
and the MCP tool surface. No wire, no session — a recording fake transport,
temp dirs for memory and the response store.

Run:  python3 -I agent-suite/tests/test_nav.py
"""
from __future__ import annotations

import contextlib
import importlib.util
import json
import os
import re
import stat
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from strike import call_builder as cb_mod
from strike import catalog as cat_mod
from strike import memory as mem_mod
from strike import nav as nav_mod
from strike import semantic as sem_mod
from strike import shape
from strike import tools as tools_mod
from strike import transport as tr_mod
import nav_queries as nq

# the MCP front end is a script, not a package: loaded by path, so an installed
# `mcp` SDK can never be imported in its place
_spec = importlib.util.spec_from_file_location("strike_mcp_server",
                                               HERE.parent / "mcp" / "server.py")
assert _spec is not None and _spec.loader is not None, "agent-suite/mcp/server.py missing"
server_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(server_mod)

from strike import fetcher as _fetcher_mod  # noqa: E402


def _no_browser(*_a, **_k):
    raise AssertionError("a test reached for the real browser session")


# a fake that stops faking must fail here, never reach Firefox or the network
_fetcher_mod.firefox_cookie_sets = _fetcher_mod.safari_cookie_sets = _no_browser
_fetcher_mod.preloaded = _no_browser
import _guard  # noqa: E402,F401 — the rest of the guard: Keychain, Chromium, the login page, identity.json

SECRET = "sk-THIS-MUST-NEVER-APPEAR"
CAT = cat_mod.Catalog()
SEM = sem_mod.Semantic()
NAV = nav_mod.Nav(CAT, SEM)


class _Wire:
    """Records what would be sent; answers with a canned body."""

    def __init__(self, status=200, body=None):
        self.calls: list[dict] = []
        self.status = status
        self.body = body if body is not None else {
            "object": "list", "livemode": True, "has_more": False,
            "data": [{"id": f"po_{i}", "amount": i * 100, "status": "paid"}
                     for i in range(30)]}

    def call(self, method, path, cls, body=None, opname=None, form=True, **kw):
        self.calls.append({"method": method, "path": path, "cls": cls, "body": body, **kw})
        body_out = self.answer(method, path, body) if hasattr(self, "answer") else self.body
        return {"status": self.status, "ms": 3,
                "liveness": tr_mod.liveness(body_out), "json": body_out}

    @contextlib.contextmanager
    def armed(self, method, path, body, files=None):
        self.armings = getattr(self, "armings", []) + [(method, path, body)]
        yield

    def writes(self):
        return [c for c in self.calls if c["method"] != "GET"]

    def _headers(self, cls, sess=None, opname=None):
        return {"Authorization": f"Bearer {SECRET}", "Cookie": SECRET,
                "x-stripe-csrf-token": SECRET, "Stripe-Version": "2025-06-30.basil"}

    def _sess(self):
        return None


_OPEN: list[tools_mod.Tools] = []


def tearDownModule():
    for t in _OPEN:
        t.close()
    CAT.close()


def _tools(tmp: str, allow_writes=False, wire=None) -> tuple[tools_mod.Tools, _Wire]:
    wire = wire or _Wire()
    cfg = {"account_id": "acct_TEST", "allow_writes": allow_writes,
           "session": {"dir": tmp}, "stripe_version_v1": "2025-06-30.basil",
           "stripe_version_gateway": "2026-12-02-19.internal"}
    t = tools_mod.Tools(cfg=cfg, transport=wire,
                        memory_path=os.path.join(tmp, "memory.json"),
                        store_dir=os.path.join(tmp, "responses"))
    _OPEN.append(t)
    return t, wire


class TestShape(unittest.TestCase):
    V = {"a": {"b": [{"id": 1, "s": "x"}, {"id": 2}], "odd key": 5}, "n": None}

    def test_pick_grammar(self):
        self.assertEqual(shape.pick(self.V, "a.b[0].id"), 1)
        self.assertEqual(shape.pick(self.V, "a.b[-1].id"), 2)
        self.assertEqual(shape.pick(self.V, "a.b[*].id"), [1, 2])
        self.assertEqual(shape.pick(self.V, "a.b[0:1][*].s"), ["x"])
        self.assertEqual(shape.pick(self.V, 'a["odd key"]'), 5)
        self.assertIs(shape.pick(self.V, ""), self.V)

    def test_projection_skips_items_without_the_key(self):
        self.assertEqual(shape.pick(self.V, "a.b[*].s"), ["x"])

    def test_pick_errors_say_what_is_there(self):
        with self.assertRaises(shape.PathError) as e:
            shape.pick(self.V, "a.nope")
        self.assertIn("b", str(e.exception))
        for bad in ("a.b[9]", "n.x", "a.b[", "..a"):
            with self.assertRaises(shape.PathError):
                shape.pick(self.V, bad)

    def test_outline_respects_budget_and_says_when_cut(self):
        big = {"data": [{"k%d" % j: "v" * 50 for j in range(40)} for _ in range(100)]}
        for budget in (200, 600, 1400):
            self.assertLessEqual(len(shape.outline(big, budget)), budget + 60)
        self.assertIn("100 ×", shape.outline(big, 1400))
        huge = {f"key{i}": i for i in range(500)}
        self.assertIn("+", shape.outline(huge, 300))

    def test_outline_mixed_list_is_not_misread(self):
        self.assertEqual(shape.outline([1, 2, {"e": 1}]), "[3 items]")

    def test_render_whole_when_small(self):
        text, whole = shape.render({"a": 1})
        self.assertTrue(whole)
        self.assertEqual(json.loads(text), {"a": 1})

    def test_grep_matches_keys_and_values(self):
        hits, total = shape.grep(self.V, "odd")
        self.assertEqual((hits, total), ([('a["odd key"]', "5")], 1))
        hits, total = shape.grep({"x": [{"status": "failed"}, {"status": "paid"}]}, "FAILED")
        self.assertEqual(hits, [("x[0].status", '"failed"')])
        with self.assertRaises(shape.PathError):
            shape.grep(self.V, "(")

    def test_diff_reports_subtrees_once(self):
        old = {"x": 1, "l": [{"id": 1}, {"id": 2, "deep": {"a": [1, 2, 3]}}]}
        new = {"x": 2, "l": [{"id": 1}], "fresh": {"a": 1}}
        d = shape.diff(old, new)
        self.assertEqual((d["changed"], d["added"], d["removed"]), (1, 1, 1))
        self.assertTrue(any(ln.startswith("- l[1]") for ln in d["lines"]))
        self.assertTrue(shape.diff(old, json.loads(json.dumps(old)))["same"])
        self.assertFalse(shape.diff(1, True)["same"])     # 1 == True in Python


class TestMemory(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.path = Path(self.tmp) / "memory.json"

    def test_journal_notes_pins_roundtrip(self):
        m = mem_mod.Memory(self.path, "acct_A")
        m.record_call("GET /v1/x", 200, "live", "r1", {"limit": 3})
        m.record_call("GET /v1/x", 404, "", "r2")
        j = m.route("GET /v1/x")
        self.assertEqual((j["n"], j["ok"], j["last"][1], j["args"]), (2, 1, 404, {"limit": 3}))
        m.note("payments", "  spaced   out  ")
        self.assertEqual(m.notes("payments")[0][1], "spaced out")
        m.pin("my-pin", "GET /v1/x", args={"a": 1}, pick="data[0]")
        self.assertEqual(m.pins_at("GET /v1/x"), ["my-pin"])
        again = mem_mod.Memory(self.path, "acct_A")       # a second process
        self.assertEqual(again.pins()["my-pin"]["pick"], "data[0]")
        self.assertEqual(m.forget("my-pin"), "pin 'my-pin'")
        with self.assertRaises(mem_mod.MemoryError_):
            m.forget("my-pin")

    def test_accounts_do_not_see_each_other(self):
        mem_mod.Memory(self.path, "acct_A").note("payments", "a's note")
        self.assertEqual(mem_mod.Memory(self.path, "acct_B").notes("payments"), [])

    def test_bad_pin_name_refused(self):
        m = mem_mod.Memory(self.path)
        for bad in ("", "Has Space", "UPPER", "-lead", "x" * 41, "GET /v1/x"):
            with self.assertRaises(mem_mod.MemoryError_):
                m.pin(bad, "payments")

    def test_file_is_private_and_atomic(self):
        m = mem_mod.Memory(self.path)
        m.note("payments", "x")
        self.assertEqual(stat.S_IMODE(os.stat(self.path).st_mode), 0o600)
        self.assertEqual([p for p in os.listdir(self.tmp) if p.endswith(".tmp")], [])

    def test_corrupt_file_is_set_aside_not_fatal(self):
        self.path.write_text("{ not json")
        m = mem_mod.Memory(self.path)
        m.note("payments", "after the wreck")
        self.assertEqual(len(m.notes("payments")), 1)
        self.assertTrue(Path(str(self.path) + ".corrupt").exists())

    def test_concurrent_writers_lose_nothing(self):
        def work(k):
            m = mem_mod.Memory(self.path, "acct_A")
            for i in range(20):
                m.record_call("GET /v1/x", 200, "live", f"r{k}{i}")
        ts = [threading.Thread(target=work, args=(k,)) for k in range(4)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(mem_mod.Memory(self.path, "acct_A").route("GET /v1/x")["n"], 80)

    def test_recent_and_notes_are_bounded(self):
        m = mem_mod.Memory(self.path)
        for i in range(mem_mod.RECENT_MAX + 5):
            m.record_call(f"GET /v1/{i}", 200, "", f"r{i}")
        self.assertEqual(len(m.recent(999)), mem_mod.RECENT_MAX)
        for i in range(mem_mod.NOTES_PER_ADDRESS + 3):
            m.note("payments", f"n{i}")
        self.assertEqual(len(m.notes("payments")), mem_mod.NOTES_PER_ADDRESS)


class TestStore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.s = mem_mod.ResponseStore(Path(self.tmp) / "responses")

    def test_handles_and_previous(self):
        res = {"status": 200, "liveness": "live", "ms": 1, "json": {"a": 1}}
        h1, p1 = self.s.put("GET /v1/x", {"a": 1}, None, res)
        h2, p2 = self.s.put("GET /v1/x", {"a": 1}, None, res)
        h3, p3 = self.s.put("GET /v1/x", {"a": 2}, None, res)
        self.assertEqual((h1, p1, h2, p2, h3, p3), ("r1", None, "r2", "r1", "r3", None))
        self.assertEqual(self.s.get("r2")["body"], {"a": 1})
        self.assertEqual(stat.S_IMODE(os.stat(self.s.dir).st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(os.stat(self.s.dir / "r1.json").st_mode), 0o600)

    def test_bad_handles(self):
        for bad in ("r999", "../etc/passwd", "r1/../x", ""):
            with self.assertRaises(mem_mod.MemoryError_):
                self.s.get(bad)

    def test_eviction_keeps_the_newest(self):
        old = mem_mod.STORE_MAX
        mem_mod.STORE_MAX = 5
        try:
            for i in range(8):
                self.s.put("GET /v1/x", {"i": i}, None, {"status": 200, "json": {"i": i}})
        finally:
            mem_mod.STORE_MAX = old
        self.assertEqual(self.s.handles(), ["r4", "r5", "r6", "r7", "r8"])
        self.assertFalse((self.s.dir / "r1.json").exists())
        with self.assertRaises(mem_mod.MemoryError_):
            self.s.get("r1")

    def test_preview_is_single_use_and_expires(self):
        self.assertFalse(self.s.preview_take("abc"))
        self.s.preview_put("abc")
        self.assertTrue(self.s.preview_take("abc"))
        self.assertFalse(self.s.preview_take("abc"))
        self.s.preview_put("old")
        idx = json.loads(self.s.index_path.read_text())
        idx["previews"]["old"] = int(time.time()) - mem_mod.PREVIEW_TTL_S - 1
        self.s.index_path.write_text(json.dumps(idx))
        self.assertFalse(self.s.preview_take("old"))


class TestNavIndex(unittest.TestCase):
    def test_index_covers_the_catalog(self):
        self.assertEqual(set(NAV.info), set(CAT.by_id))
        self.assertEqual(NAV.meta["routes"], CAT.meta["endpoints"])

    def test_landmarks_and_aliases_point_at_real_routes(self):
        for rid in NAV.lm:
            self.assertIn(rid, CAT.by_id)
        leaves = [l for b in NAV.landmarks for l in b["leaves"]]
        self.assertGreaterEqual(len(leaves), 90)
        for _title, rid, _args in leaves:
            self.assertFalse(CAT.by_id[rid]["w"], rid)     # a landmark read is a read

    def test_classification(self):
        v = lambda rid: NAV.info[rid][0]
        self.assertEqual(v("GET /v1/payouts"), "list")
        self.assertEqual(v("GET /v1/payouts/{payout}"), "get")
        self.assertEqual(v("POST /v1/payouts"), "create")
        self.assertEqual(v("POST /v1/payouts/{payout}"), "update")
        self.assertEqual(v("DELETE /v1/subscriptions/{subscription_exposed_id}"), "delete")
        self.assertEqual(v("GET /v1/balance"), "read")
        self.assertEqual(v("POST /graphql/multiregion?name=AccountStatusQuery"), "query")
        self.assertEqual(NAV.info["GET /v1/payouts/{payout}"][1], "/v1/payouts")

    def test_producer_and_needs(self):
        row = CAT.by_id["GET /v1/payouts/{payout}"]
        self.assertEqual(NAV.producer(row, "payout"), "GET /v1/payouts")
        self.assertEqual(NAV.needs(row)[0], ["payout"])
        caps = CAT.by_id["GET /v1/accounts/{account}/capabilities"]
        self.assertEqual(NAV.needs(caps), ([], []))        # the account fills itself
        self.assertEqual(NAV.needs_text(caps), "no args")

    def test_transport_headers_are_not_needs(self):
        for rid, row in NAV.info.items():
            for n in row[2]:
                self.assertFalse(n[:1].isupper() or ("-" in n and "[" not in n), (rid, n))

    def test_placeholder_404_is_not_unrouted(self):
        row = CAT.by_id["GET /v1/customers/{customer}"]
        label, weight = NAV.trust(row)
        self.assertIn("placeholder", label)
        self.assertGreater(weight, nav_mod.TRUST["probed 404"])


class TestPlaces(unittest.TestCase):
    """Every place renders, and none of them floods a context window."""

    def test_root_is_small_and_complete(self):
        text = NAV.root()
        self.assertLess(len(text), 1500)
        for a in CAT.meta["areas"]:
            self.assertIn(f"{a['id']} {a['c']}", text)
        for b in NAV.landmarks:
            self.assertIn(b["id"], text)

    def test_every_area_and_resource_renders(self):
        seen = 0
        for a in CAT.meta["areas"]:
            self.assertLess(len(NAV.look(a["id"])), 2600, a["id"])
            for res, _label, n in a["res"]:
                text = NAV.look(f"{a['id']}/{res}")
                self.assertIn(f"{n} routes", text.splitlines()[0])
                self.assertLess(len(text), 7000, (a["id"], res))
                seen += min(n, 40)
        self.assertGreater(seen, 3000)

    def test_paging_reaches_every_row(self):
        rows = NAV.by_res[("internals", "other")]
        got = 0
        for off in range(0, len(rows), 40):
            text = NAV.resource("internals", "other", 40, off)
            got += sum(1 for ln in text.splitlines() if ln.startswith("  "))
        self.assertEqual(got, len(rows))

    def test_every_route_card_renders_within_budget(self):
        worst = 0
        for r in CAT.rows:
            text = NAV.card(r["id"])
            worst = max(worst, len(text))
            self.assertTrue(text.startswith(NAV.handle(r)), r["id"])
        self.assertLessEqual(worst, 1900 + 80)

    def test_card_says_how_to_call_and_where_ids_come_from(self):
        text = NAV.card("GET /v1/payouts/{payout}")
        self.assertIn("{payout} ← GET /v1/payouts", text)
        self.assertIn('call "GET /v1/payouts/{payout}"', text)
        text = NAV.card("GET /v1/accounts/{account}/capabilities")
        self.assertIn("filled from your configured account", text)
        text = NAV.card("GET /v1/payouts")
        self.assertIn("family", text)
        self.assertIn("★ Recent payouts", text)

    def test_links_say_where_a_writes_values_live(self):
        # the 2026-12-14 miss: an agent read local PDFs for the company's
        # address while GET /ajax/atlas/company held it all along
        text = NAV.card("POST /v1/account")
        self.assertIn("values", text)
        self.assertIn("GET /ajax/atlas/company: company[…]", text)
        self.assertIn("company[address][…]←business_address.…", text)
        self.assertIn("ids      file ← GET /v1/files · new: POST /v1/files", text)
        sec = NAV.card("POST /v1/account", more="links", grep="address")
        self.assertIn("company[address][line1] ← business_address.line1", sec)
        self.assertIn("documents[proof_of_address][files][0]",
                      NAV.card("POST /v1/account", more="links", grep="proof_of_address"))
        persons = NAV.card("POST /v1/accounts/{account}/persons", more="links",
                           grep="verification")
        self.assertIn("verification[document][front]", persons)
        self.assertIn("file ids", persons)

    def test_links_run_both_ways(self):
        text = NAV.card("GET /ajax/atlas/company")
        self.assertIn("fills    fields of", text)
        self.assertIn("POST /v1/account (", text)
        self.assertIn("company[tax_id] ← tax_id_number",
                      NAV.card("GET /ajax/atlas/company", more="links", grep="tax_id"))
        text = NAV.card("GET /v1/files")
        self.assertIn("ids for  its items' ids go into", text)
        self.assertIn("POST /v1/file_links: file",
                      NAV.card("GET /v1/files", more="links", grep="file_links"))
        self.assertIn("none matching", NAV.card("GET /v1/files", more="links", grep="zzqx"))

    def test_links_name_only_catalog_routes(self):
        named = set(NAV.values) | set(NAV.ids) | set(NAV.fills) | set(NAV.id_for)
        named |= {s[0] for v in NAV.values.values() for s in v}
        self.assertTrue(named and all(r in CAT.by_id for r in named))
        for o in NAV.objects.values():
            self.assertTrue(all(r in CAT.by_id for r in o["list"] + o["create"]))
        # a link is a read the suite can run: no write, no quarantined route
        for v in NAV.values.values():
            for src, _s, _p in v:
                row = CAT.by_id[src]
                self.assertTrue(NAV.callable(row) and not row["w"], src)

    def test_upload_card_says_how_to_pass_the_file(self):
        text = NAV.card("POST /v1/files")
        self.assertIn('files={"file": "/absolute/path"}', text)
        self.assertIn('args={"purpose": …}', text)
        self.assertIn("files.stripe.com", text)
        self.assertNotIn("never:", text)

    def test_gateway_card(self):
        text = NAV.card("AccountStatusQuery")
        self.assertIn("document captured", text)
        self.assertIn('"compartment_ids": …', text)
        self.assertNotIn("v2Context\": …", text)            # injected, not asked for
        mut = next(r for r in CAT.rows if r["t"] == "gateway" and r["w"] and r["gwop"])
        self.assertIn("defused", NAV.card(mut["id"]))

    def test_uncallable_routes_say_so(self):
        sess = next(r for r in CAT.rows if r["sess"])
        self.assertIn("never: session surface", NAV.card(sess["id"]))
        tp = next(r for r in CAT.rows if r["tp"])
        self.assertIn("never: third-party", NAV.card(tp["id"]))

    def test_sections(self):
        self.assertIn("req", NAV.card("POST /v1/refunds", more="params") + "req")
        text = NAV.card("POST /v1/account", more="params", grep="statement_descriptor")
        self.assertIn("statement_descriptor", text)
        self.assertLess(len(text), 3200)
        self.assertIn("manage §2", NAV.card("GET /v1/account", more="schema"))
        self.assertIn("Dashboard operations", NAV.card("GET /v1/account", more="usedby"))
        self.assertEqual(json.loads(NAV.card("GET /v1/balance", more="raw"))["id"],
                         "GET /v1/balance")
        with self.assertRaises(cat_mod.NotFound):
            NAV.card("GET /v1/account", more="nonsense")

    def test_prefix_and_start(self):
        text = NAV.look("/v1/payouts")
        self.assertIn("GET /v1/payouts ·", text)
        self.assertIn("Paused payouts: GET /ajax/alert/paused_payouts", NAV.look("start/status"))
        with self.assertRaises(cat_mod.NotFound):
            NAV.look("/v9/nope")

    def test_unknown_place_names_what_is_close(self):
        with self.assertRaises(cat_mod.NotFound) as e:
            NAV.look("payuots")
        self.assertIn("map", str(e.exception))
        with self.assertRaises(cat_mod.NotFound) as e:
            NAV.look("balances/payuot")
        self.assertIn("balances", str(e.exception))


class TestFind(unittest.TestCase):
    def ranks(self, qs):
        return [nq.rank_of([r["id"] for _s, r, _l in NAV.rank(q)[0][:10]], want)
                for q, want in qs]

    def test_query_sets_name_real_routes(self):
        for qs in (nq.DEV, nq.HOLDOUT, nq.CHECK, nq.FINAL):
            for _q, want in qs:
                for w in want:
                    self.assertIn(w, CAT.by_id)

    def test_quality_floor_tuned_set(self):
        s = nq.score(self.ranks(nq.DEV))
        self.assertGreaterEqual(s["top1"], 0.95, s)
        self.assertGreaterEqual(s["top3"], 0.97, s)

    def test_quality_floor_unseen_sets(self):
        h = nq.score(self.ranks(nq.HOLDOUT))
        c = nq.score(self.ranks(nq.CHECK))
        self.assertGreaterEqual(h["top3"], 0.76, h)
        self.assertGreaterEqual(c["top1"], 0.88, c)

    def test_history_sources_are_findable(self):
        # 2026-12-14: an agent asked the user what had changed instead of
        # reading the account's own records
        log, ev = "GET /ajax/account/activities", "GET /v1/events"
        sec = "POST /graphql/multiregion?name=SearchSecurityEventsQuery"
        # with no journal, "audit log" (#2) and "account activity log" (#3) sit
        # behind IAM ops named with those exact words; retuning the weights for
        # two queries was not worth a blind re-score — the guide names the route
        for q, want, worst in (("what changed on the account", log, 1), ("audit log", log, 2),
                               ("account activity log", log, 3),
                               ("who changed the email", log, 1), ("event history", ev, 1),
                               ("security history", sec, 1), ("login history", sec, 1)):
            r = self.ranks([(q, [want])])[0]
            self.assertTrue(r and r <= worst, (q, r))

    def test_the_guide_names_real_routes(self):
        named = re.findall(r"\b(GET|POST|DELETE) (/[^\s,()\"]+)", tools_mod.GUIDE)
        ops = re.findall(r"\b([A-Z][A-Za-z]+Query)\b", tools_mod.GUIDE)
        self.assertTrue(named and ops)
        for m, p in named:
            self.assertIn(f"{m} {p}", CAT.by_id)
        for op in ops:
            self.assertIn(op, CAT.op_index)

    def test_far_better_than_plain_text_ranking(self):
        base = nq.score([nq.rank_of([h["id"] for h in SEM.search(q, limit=10)["rows"]], want)
                         for q, want in nq.DEV + nq.HOLDOUT + nq.CHECK])
        new = nq.score(self.ranks(nq.DEV + nq.HOLDOUT + nq.CHECK))
        self.assertGreater(new["top1"], base["top1"] + 0.4, (base, new))

    def test_exact_id_and_op_name_come_first(self):
        self.assertEqual(NAV.rank("GET /v1/balance")[0][0][1]["id"], "GET /v1/balance")
        top = NAV.rank("AccountStatusQuery")[0][0][1]
        self.assertEqual(top["gwop"], "AccountStatusQuery")

    def test_path_fragment_is_a_path_lookup(self):
        ranked, _ = NAV.rank("/v1/payouts/{payout}")
        self.assertEqual(ranked[0][1]["id"], "GET /v1/payouts/{payout}")
        self.assertTrue(all("/v1/payouts/{payout}" in r["p"] for _s, r, _l in ranked))

    def test_reads_first_unless_a_write_is_asked_for(self):
        self.assertFalse(NAV.rank("webhook endpoints")[0][0][1]["w"])
        self.assertTrue(NAV.rank("create a webhook endpoint")[0][0][1]["w"])
        self.assertEqual(NAV.rank("delete webhook")[0][0][1]["m"], "DELETE")

    def test_adjective_verbs_are_not_write_intent(self):
        self.assertEqual(nav_mod.Intent("open invoices").write, "")
        self.assertEqual(nav_mod.Intent("open a support case").write, "write")
        self.assertEqual(nav_mod.Intent("how do I cancel a subscription").write, "delete")
        self.assertTrue(nav_mod.Intent("get a customer").specific)
        self.assertFalse(nav_mod.Intent("customers").specific)

    def test_filters(self):
        ranked, _ = NAV.rank("payout", within="balances", only="read,rest")
        self.assertTrue(ranked)
        for _s, r, _l in ranked:
            self.assertEqual(r["ar"], "balances")
            self.assertFalse(r["w"])
            self.assertIn(r["t"], ("v1", "ajax", "appm"))
        self.assertTrue(all(r["p"].startswith("/v1/payouts")
                            for _s, r, _l in NAV.rank("", within="/v1/payouts")[0]))
        for bad in ({"within": "nowhere"}, {"only": "sideways"}, {"within": "balances/nope"}):
            with self.assertRaises(cat_mod.NotFound):
                NAV.rank("payout", **bad)

    def test_empty_query_ranks_a_scope_by_trust(self):
        ranked, _ = NAV.rank("", within="balances")
        self.assertEqual(len(ranked), len(NAV.by_area["balances"]))
        self.assertIn(ranked[0][1]["prov"], ("c", "p"))

    def test_output_is_small_and_actionable(self):
        text = NAV.find("why are my payouts paused")
        self.assertLess(len(text), 1700)
        self.assertIn(" 1 GET /ajax/", text)
        self.assertIn("no args", text)
        self.assertIn("★ Paused payouts", text)

    def test_nothing_found_says_what_to_try(self):
        self.assertIn("nothing", NAV.find("zzqqxx vvkkjj"))

    def test_gateway_ops_show_by_name(self):
        text = NAV.find("AccountStatusQuery", limit=1)
        self.assertIn(" 1 AccountStatusQuery · query", text)

    def test_journal_moves_ranking(self):
        tmp = tempfile.mkdtemp()
        m = mem_mod.Memory(Path(tmp) / "m.json", "acct_A")
        n = nav_mod.Nav(CAT, SEM, memory=m)
        before = [r["id"] for _s, r, _l in n.rank("payouts paused")[0][:3]]
        m.record_call(before[0], 404, "", "r1")
        m.record_call(before[2], 200, "live", "r2")
        after = [r["id"] for _s, r, _l in n.rank("payouts paused")[0][:8]]
        # what answered here rises above what did not; the 404 leaves the top
        self.assertLess(after.index(before[2]), after.index(before[0]))
        self.assertNotIn(before[0], after[:2])
        self.assertIn("you: 200 live", n.find("payouts paused", limit=3))


class TestTools(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def test_call_stores_and_outlines(self):
        t, w = _tools(self.tmp)
        out = t.call("GET /v1/payouts", {"limit": 3})
        self.assertTrue(out.startswith("r1 · GET /v1/payouts · 200 live"))
        self.assertIn("30 ×", out)
        self.assertLess(len(out), 1900)
        self.assertEqual(w.calls[0]["path"], "/v1/payouts?limit=3")
        self.assertEqual(t.look("r1.data[2].id").splitlines()[1], '"po_2"')
        self.assertIn('r1.data[29].id: "po_29"', t.look("r1", grep="po_29"))
        self.assertEqual(json.loads(t.look("r1.data[*].amount", budget=4000).splitlines()[1])[3], 300)

    def test_pick_on_call(self):
        t, _ = _tools(self.tmp)
        out = t.call("GET /v1/payouts", pick="data[0].status")
        self.assertIn('"paid"', out)
        self.assertIn("pick failed", t.call("GET /v1/payouts", pick="data[0].nope"))

    def test_same_request_reports_what_changed(self):
        t, w = _tools(self.tmp)
        t.call("GET /v1/payouts")
        self.assertIn("identical", t.call("GET /v1/payouts"))
        w.body = json.loads(json.dumps(w.body))
        w.body["data"][4]["status"] = "failed"
        out = t.call("GET /v1/payouts")
        self.assertIn('~ data[4].status: "paid" → "failed"', out)
        self.assertNotIn("Δ", t.call("GET /v1/payouts", {"limit": 1}))   # a different request

    def test_account_path_param_fills_itself(self):
        t, w = _tools(self.tmp)
        t.call("GET /v1/accounts/{account}/capabilities")
        self.assertEqual(w.calls[0]["path"], "/v1/accounts/acct_TEST/capabilities")

    def test_sandbox_answer_is_shouted(self):
        t, _ = _tools(self.tmp, wire=_Wire(body={"livemode": False, "id": "x"}))
        self.assertIn("TEST — sandbox", t.call("GET /v1/account"))

    def test_error_status_points_at_params(self):
        t, _ = _tools(self.tmp, wire=_Wire(status=400, body={"error": {"message": "no"}}))
        out = t.call("GET /v1/payouts")
        self.assertIn("400", out.splitlines()[0])
        self.assertIn('more="params"', out)

    def test_read_only_refuses_writes(self):
        t, w = _tools(self.tmp)
        for kw in ({}, {"dry_run": True}, {"confirm": True}):
            with self.assertRaises(cb_mod.Refused):
                t.call("POST /v1/payouts", {"amount": 1}, **kw)
        self.assertEqual(w.calls, [])

    def test_confirm_needs_the_preview_that_was_shown(self):
        t, w = _tools(self.tmp, allow_writes=True)
        with self.assertRaises(cb_mod.Refused):                  # never previewed
            t.call("POST /v1/payouts", {"amount": 1}, confirm=True)
        pre = t.call("POST /v1/payouts", {"amount": 1}, dry_run=True)
        self.assertIn("PREVIEW (not sent)", pre)
        self.assertIn('amount = "1"', pre)   # a form body decoded, one field a line
        with self.assertRaises(cb_mod.Refused):                  # different arguments
            t.call("POST /v1/payouts", {"amount": 2}, confirm=True)
        self.assertEqual(w.writes(), [])                         # a preview only reads
        t.call("POST /v1/payouts", {"amount": 1}, confirm=True)
        self.assertEqual([c["method"] for c in w.writes()], ["POST"])
        self.assertEqual(w.armings, [("POST", "/v1/payouts", {"amount": "1"})])
        with self.assertRaises(cb_mod.Refused):                  # a preview is single-use
            t.call("POST /v1/payouts", {"amount": 1}, confirm=True)
        self.assertEqual(len(w.writes()), 1)

    def test_an_agent_write_sends_only_what_differs(self):
        live = {"id": "acct_TEST", "object": "account", "livemode": True,
                "business_profile": {"url": "https://old.example", "name": "Same"}}
        w = _Wire(body=live)
        t, _ = _tools(self.tmp, allow_writes=True, wire=w)
        args = {"business_profile": {"url": "https://new.example", "name": "Same"}}
        pre = t.call("POST /v1/account", args, dry_run=True)
        self.assertIn('change   business_profile[url]: "https://old.example" → '
                      '"https://new.example"', pre)
        self.assertIn("already live, not sent: business_profile[name]", pre)
        self.assertIn("compared with GET /v1/account read just now (200)", pre)
        t.call("POST /v1/account", args, confirm=True)
        (sent,) = w.writes()
        self.assertEqual(sent["body"], {"business_profile[url]": "https://new.example"})

    def test_a_live_change_after_the_preview_is_refused(self):
        live = {"id": "acct_TEST", "object": "account", "livemode": True,
                "business_profile": {"url": "https://old.example", "name": "A"}}
        w = _Wire(body=live)
        t, _ = _tools(self.tmp, allow_writes=True, wire=w)
        args = {"business_profile[url]": "https://new.example", "business_profile[name]": "B"}
        t.call("POST /v1/account", args, dry_run=True)
        live["business_profile"]["name"] = "B"                   # someone else set it
        with self.assertRaises(cb_mod.Refused) as cm:
            t.call("POST /v1/account", args, confirm=True)
        self.assertIn("no longer the one the preview showed", str(cm.exception))
        self.assertEqual(w.writes(), [])
        self.assertEqual(t.engine._pending, {})                  # nothing left confirmable

    def test_nothing_to_send_is_said_not_stored(self):
        live = {"id": "acct_TEST", "object": "account", "livemode": True,
                "business_profile": {"url": "https://same.example"}}
        t, w = _tools(self.tmp, allow_writes=True, wire=_Wire(body=live))
        pre = t.call("POST /v1/account", {"business_profile[url]": "https://same.example"},
                     dry_run=True)
        self.assertIn("nothing to send", pre)
        with self.assertRaises(cb_mod.Refused):
            t.call("POST /v1/account", {"business_profile[url]": "https://same.example"},
                   confirm=True)
        self.assertEqual(w.writes(), [])

    def test_reads_carry_the_routes_own_headers(self):
        t, w = _tools(self.tmp)
        t.call("GET /v1/risk/ui/account_status_banner")
        self.assertEqual(w.calls[0]["headers"]["Stripe-Version"],
                         "2025-06-30.basil;account_status_banner_beta=v1")
        self.assertTrue(t.engine.entries)                        # the engine saw the read

    def test_upload_confirm_must_match_the_previewed_bytes(self):
        t, w = _tools(self.tmp, allow_writes=True)
        f = os.path.join(self.tmp, "proof.pdf")
        with open(f, "wb") as fh:
            fh.write(b"%PDF-1.4 the previewed bytes")
        args = {"purpose": "account_requirement"}
        pre = t.call("POST /v1/files", args, files={"file": f}, dry_run=True)
        self.assertIn("POST https://files.stripe.com/v1/files", pre)
        self.assertIn("sha256", pre)
        self.assertNotIn("previewed bytes", pre)
        with open(f, "ab") as fh:
            fh.write(b" and an edit")
        with self.assertRaises(cb_mod.Refused) as cm:            # not what was shown
            t.call("POST /v1/files", args, files={"file": f}, confirm=True)
        self.assertIn("bytes changed", str(cm.exception))
        self.assertEqual(w.calls, [])
        t.call("POST /v1/files", args, files={"file": f}, dry_run=True)
        out = t.call("POST /v1/files", args, files={"file": f}, confirm=True)
        self.assertTrue(out.startswith("r1 · POST /v1/files · 200"))
        (c,) = w.calls                                           # no twin read for an upload
        self.assertEqual((c["host"], list(c["files"])), ("files.stripe.com", ["file"]))
        for d, _dirs, names in os.walk(self.tmp):               # the bytes are never kept
            for n in names:
                if n != "proof.pdf":
                    with open(os.path.join(d, n), "rb") as fh:
                        self.assertNotIn(b"previewed bytes", fh.read(), n)

    def test_quarantine_and_third_party_still_refused(self):
        t, w = _tools(self.tmp, allow_writes=True)
        for rid in (next(r["id"] for r in CAT.rows if r["sess"]),
                    next(r["id"] for r in CAT.rows if r["tp"])):
            with self.assertRaises(tr_mod.Refused):
                t.call(rid, dry_run=True)
        self.assertEqual(w.calls, [])

    def test_mutation_is_defused_and_says_so(self):
        t, w = _tools(self.tmp, allow_writes=True)
        mut = next(r for r in CAT.rows if r["t"] == "gateway" and r["w"] and r["gwop"])
        pre = t.call(mut["gwop"], dry_run=True)
        self.assertIn("document: defused", pre)
        out = t.call(mut["gwop"], confirm=True)
        self.assertIn("nothing executed", out)
        self.assertTrue(w.calls[0]["body"]["query"].rstrip().endswith("{ __typename }"))
        with self.assertRaises(tr_mod.Refused):
            t.call(mut["gwop"], document="mutation X { boom }", dry_run=True)

    def test_keep_notes_and_pins(self):
        t, w = _tools(self.tmp)
        self.assertIn("noted on GET /v1/payouts", t.keep("GET /v1/payouts", note="epoch seconds"))
        t.keep("GET /v1/payouts", name="failed", args={"status": "failed"}, pick="data[*].id")
        self.assertIn("note     epoch seconds", t.look("GET /v1/payouts"))
        self.assertIn("pin failed", t.find("payouts", limit=3))
        out = t.call("failed")
        self.assertEqual(w.calls[0]["path"], "/v1/payouts?status=failed")
        self.assertIn("r1.data[*].id:", out)
        self.assertIn("failed → GET /v1/payouts", t.look("kept"))
        self.assertIn("pins: failed", t.look(""))
        self.assertIn("forgot pin", t.keep(name="failed", forget=True))
        self.assertNotIn("pins: failed", t.look(""))

    def test_keep_canonicalises_and_validates(self):
        t, _ = _tools(self.tmp)
        t.keep("AccountStatusQuery", note="needs compartment ids")
        self.assertIn("needs compartment ids", t.look("AccountStatusQuery"))
        t.keep("balances/payout", note="on an area too")
        for bad in ({"at": "nowhere/land", "note": "x"}, {"at": "", "note": "x"},
                    {"at": "r1", "note": "x"}, {"at": "payments"},
                    {"at": "payments", "name": "p", "args": {"a": 1}}):
            with self.assertRaises(tools_mod.Tools.ERRORS):
                t.keep(**bad)

    def test_recent_and_root_reflect_calls(self):
        t, _ = _tools(self.tmp)
        self.assertIn("no calls yet", t.look("recent"))
        t.call("GET /v1/balance")
        self.assertIn("r1 GET /v1/balance · 200 live", t.look("recent"))
        self.assertIn("RECENT — r1 GET /v1/balance 200 live", t.look(""))
        self.assertIn("writes: off", t.look(""))

    def test_no_secret_in_any_output(self):
        t, _ = _tools(self.tmp, allow_writes=True)
        outs = [t.look(""), t.find("payouts"), t.look("GET /v1/payouts"),
                t.call("GET /v1/payouts", dry_run=True), t.call("GET /v1/payouts"),
                t.call("POST /v1/payouts", {"amount": 1}, dry_run=True),
                t.call("AccountStatusQuery", dry_run=True), t.look("r1"),
                t.look("kept"), t.look("recent")]
        for o in outs:
            self.assertNotIn(SECRET, o)
        for root, _dirs, files in os.walk(self.tmp):
            for f in files:
                self.assertNotIn(SECRET, Path(root, f).read_text(), f)

    def test_session_is_readable_text(self):
        class Mgr:
            def status(self):
                return {"config": "ok", "account_id": "acct_TEST", "browser": "firefox",
                        "allow_writes": False,
                        "session": {"email": "you@example.com", "user_id": "usr_x",
                                    "account_id": "acct_TEST",
                                    "fetched_at": "2026-12-12T10:00:00Z", "age_s": 7200.0}}

            def refresh(self, reason=""):
                self.refreshed = reason

        t, _ = _tools(self.tmp)
        t.mgr = Mgr()
        out = t.session()
        self.assertIn("session — you@example.com (usr_x) · fetched 2026-12-12T10:00:00Z · 2h ago", out)
        self.assertIn("writes    off (read-only)", out)
        self.assertNotIn("{", out)
        self.assertTrue(t.session("refresh").startswith("refreshed"))
        with self.assertRaises(tools_mod.Tools.ERRORS):
            t.session("explode")

    def test_unknown_response_and_no_config(self):
        t, _ = _tools(self.tmp)
        with self.assertRaises(mem_mod.MemoryError_):
            t.look("r42")
        bare = tools_mod.Tools(cfg=None, memory_path=os.path.join(self.tmp, "m2.json"))
        _OPEN.append(bare)
        bare.cfg, bare._cfg_error = None, "no config: copy the example"
        self.assertIn("payouts", bare.find("payouts"))             # exploring works
        with self.assertRaises(tools_mod.Tools.ERRORS):
            bare.call("GET /v1/account")


class TestServerSurface(unittest.TestCase):
    def setUp(self):
        self.srv = server_mod.Server()
        self.addCleanup(self._close)

    def _close(self):
        if self.srv._tools:
            self.srv._tools.close()

    def test_five_tools_and_a_small_schema(self):
        specs = server_mod._tool_specs()
        self.assertEqual([s["name"] for s in specs], ["find", "look", "call", "keep", "session"])
        self.assertLess(len(json.dumps(specs)), 6000)
        for s in specs:
            self.assertEqual(s["inputSchema"]["type"], "object")

    def test_initialize_carries_the_guide(self):
        res = self.srv.handle_initialize({})
        self.assertIn("find", res["instructions"])
        self.assertLess(len(res["instructions"]), 1600)

    def test_dispatch_text_and_errors(self):
        srv = self.srv
        ok = srv.handle_tools_call({"name": "look", "arguments": {"at": "balances"}})
        self.assertNotIn("isError", ok)
        self.assertIn("balances —", ok["content"][0]["text"])
        for call in ({"name": "nope", "arguments": {}},
                     {"name": "look", "arguments": {"at": "no/where"}},
                     {"name": "find", "arguments": {"q": "x", "only": "sideways"}}):
            self.assertTrue(srv.handle_tools_call(call).get("isError"), call)


if __name__ == "__main__":
    unittest.main(verbosity=1)
