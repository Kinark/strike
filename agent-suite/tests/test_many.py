"""Many reads and what they add up to — no wire.

pages= (one list, every page), each= (one read per id), "start" (the curated
reads at once), look "attention" and "requirements" (computed from stored
answers), keep save= (an answer to a file), the MCP surface those ride on,
and the session's one-wall-per-minute rule a batch depends on.

    python3 -I agent-suite/tests/test_many.py
"""
from __future__ import annotations

import contextlib
import csv
import importlib.util
import io
import json
import os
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

from strike import batch as batch_mod  # noqa: E402
from strike import catalog as cat_mod  # noqa: E402
from strike import call_builder as cb_mod  # noqa: E402
from strike import export as export_mod  # noqa: E402
from strike import fetcher as _fetcher_mod  # noqa: E402
from strike import memory as mem_mod  # noqa: E402
from strike import pages as pages_mod  # noqa: E402
from strike import session as sess_mod  # noqa: E402
from strike import tools as tools_mod  # noqa: E402
from strike import transport as tr_mod  # noqa: E402

_spec = importlib.util.spec_from_file_location("strike_mcp_server_many",
                                               HERE.parent / "mcp" / "server.py")
assert _spec is not None and _spec.loader is not None
server_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(server_mod)


def _no_browser(*_a, **_k):
    raise AssertionError("a test reached for the real browser session")


_fetcher_mod.firefox_cookie_sets = _fetcher_mod.safari_cookie_sets = _no_browser
_fetcher_mod.preloaded = _no_browser
import _guard  # noqa: E402,F401 — the rest of the guard: Keychain, Chromium, the login page, identity.json

SECRET = "sk-THIS-MUST-NEVER-APPEAR"
ACCT = "acct_TEST"
CAT = cat_mod.Catalog()


class Wire:
    """A fake transport: `route(method, path, body)` answers, every call is
    recorded, and a REST list pages by starting_after like Stripe's does."""

    def __init__(self, route=None):
        self.calls: list[dict] = []
        self.lock = threading.Lock()
        self.route = route or (lambda m, p, b: (200, {"object": "list", "livemode": True,
                                                       "has_more": False, "data": []}))

    def call(self, method, path, cls, body=None, opname=None, form=True, **kw):
        with self.lock:
            self.calls.append({"method": method, "path": path, "body": body, **kw})
        status, out = self.route(method, path, body)
        return {"status": status, "ms": 2, "liveness": tr_mod.liveness(out), "json": out}

    @contextlib.contextmanager
    def armed(self, method, path, body, files=None):
        yield

    def _headers(self, cls, sess=None, opname=None):
        return {"Authorization": f"Bearer {SECRET}", "x-stripe-csrf-token": SECRET}

    def _sess(self):
        return None

    def paths(self) -> list[str]:
        return [c["path"] for c in self.calls]


def payouts_route(n=250):
    """GET /v1/payouts pages 100 at a time; /v1/payouts/{id} answers one."""
    items = [{"id": f"po_{i:03d}", "amount": i, "status": "paid", "livemode": True}
             for i in range(n)]

    def route(method, path, body):
        base, _, q = path.partition("?")
        params = dict(kv.split("=", 1) for kv in q.split("&") if kv)
        if base == "/v1/payouts":
            start = 0
            if "starting_after" in params:
                start = [x["id"] for x in items].index(params["starting_after"]) + 1
            lim = int(params.get("limit", 10))
            page = items[start:start + lim]
            return 200, {"object": "list", "livemode": True, "url": "/v1/payouts",
                         "has_more": start + lim < len(items), "data": page}
        if base.startswith("/v1/payouts/"):
            pid = base.rsplit("/", 1)[1]
            hit = next((x for x in items if x["id"] == pid), None)
            if hit is None:
                return 404, {"error": {"message": f"No such payout: '{pid}'"}}
            return 200, dict(hit)
        return 200, {"object": "list", "livemode": True, "has_more": False, "data": []}
    return route


_OPEN: list = []


def tools_on(tmp: str, wire: Wire) -> tools_mod.Tools:
    cfg = {"account_id": ACCT, "allow_writes": False, "session": {"dir": tmp},
           "stripe_version_v1": "2025-06-30.basil",
           "stripe_version_gateway": "2026-12-02-19.internal"}
    t = tools_mod.Tools(cfg=cfg, transport=wire,
                        memory_path=os.path.join(tmp, "memory.json"),
                        store_dir=os.path.join(tmp, "responses"))
    _OPEN.append(t)
    return t


def tearDownModule():
    for t in _OPEN:
        t.close()
    CAT.close()


def unquote(text: str) -> str:
    """An address as the output quotes it: 'r1["GET /v1/x"]' or "r1.a"."""
    text = text.strip()
    if text[:1] == "'" and text[-1:] == "'":
        return text[1:-1]
    return json.loads(text)


class TmpCase(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = self._td.name

    def tearDown(self):
        self._td.cleanup()

    def no_secret(self, *texts):
        for t in texts:
            self.assertNotIn(SECRET, t)


# -- pages: the walk itself --------------------------------------------------------

def _fetcher(pages_by_cursor: dict, status_at: dict | None = None):
    """A fetch over canned pages keyed by the cursor value (None = first)."""
    seen = []

    def fetch(args, variables):
        cur = (args or {}).get("starting_after") or (args or {}).get("page") \
            or (variables or {}).get("page")
        seen.append((dict(args or {}), dict(variables or {})))
        st = (status_at or {}).get(cur, 200)
        return {"status": st, "ms": 1, "liveness": "live", "json": pages_by_cursor[cur]}
    return fetch, seen


class TestPagesWalk(unittest.TestCase):
    def page(self, ids, more, **extra):
        return {"object": "list", "has_more": more, "data": [{"id": i} for i in ids], **extra}

    def test_cursor_walk_merges_every_page(self):
        fetch, seen = _fetcher({None: self.page(["a", "b"], True),
                                "b": self.page(["c", "d"], True),
                                "d": self.page(["e"], False)})
        res = pages_mod.walk(fetch, {}, None, gateway=False, takes_limit=True, pages=10)
        self.assertEqual([x["id"] for x in res["json"]["data"]], list("abcde"))
        self.assertFalse(res["json"]["has_more"])
        self.assertEqual(res["paging"], {"pages": 3, "items": 5, "complete": True,
                                         "why": "", "next": None})
        self.assertEqual([a.get("starting_after") for a, _v in seen], [None, "b", "d"])
        self.assertTrue(all(a["limit"] == pages_mod.PAGE_LIMIT for a, _v in seen))

    def test_caller_limit_is_kept(self):
        fetch, seen = _fetcher({None: self.page(["a"], False)})
        pages_mod.walk(fetch, {"limit": "5"}, None, gateway=False, takes_limit=True, pages=3)
        self.assertEqual(seen[0][0]["limit"], "5")

    def test_stops_at_the_page_count_and_says_how_to_continue(self):
        fetch, _ = _fetcher({None: self.page(["a", "b"], True), "b": self.page(["c"], True)})
        res = pages_mod.walk(fetch, {}, None, gateway=False, pages=2)
        self.assertFalse(res["paging"]["complete"])
        self.assertEqual(res["paging"]["next"], {"starting_after": "c"})
        self.assertIn("pages=2", res["paging"]["why"])

    def test_a_cursor_that_does_not_move_ends_the_walk(self):
        same = self.page(["a", "b"], True)
        fetch, seen = _fetcher({None: same, "b": same})
        res = pages_mod.walk(fetch, {}, None, gateway=False, pages=50)
        self.assertFalse(res["paging"]["complete"])
        self.assertIn("did not move", res["paging"]["why"])
        self.assertEqual(len(seen), 2)

    def test_search_token_paging(self):
        fetch, seen = _fetcher({None: self.page(["a"], True, next_page="T1"),
                                "T1": self.page(["b"], False, next_page=None)})
        res = pages_mod.walk(fetch, {}, None, gateway=False, pages=5)
        self.assertEqual(seen[1][0], {"page": "T1"})
        self.assertEqual(res["paging"]["items"], 2)
        self.assertTrue(res["paging"]["complete"])

    def test_gateway_paging_sets_the_page_variable(self):
        def gw(ids, tok):
            return {"data": {"v2SearchList": {"next_page": tok, "data": [{"id": i} for i in ids]}}}
        fetch, seen = _fetcher({None: gw(["a"], "P2"), "P2": gw(["b", "c"], None)})
        res = pages_mod.walk(fetch, {}, {"limit": 2}, gateway=True, takes_page_var=True, pages=5)
        self.assertEqual(seen[1][1], {"limit": 2, "page": "P2"})
        self.assertEqual([x["id"] for x in res["json"]["data"]["v2SearchList"]["data"]],
                         ["a", "b", "c"])
        self.assertTrue(res["paging"]["complete"])

    def test_gateway_without_a_page_variable_says_so(self):
        fetch, seen = _fetcher({None: {"data": {"f": {"next_page": "P2", "data": [{"id": 1}]}}}})
        res = pages_mod.walk(fetch, {}, None, gateway=True, takes_page_var=False, pages=5)
        self.assertFalse(res["paging"]["complete"])
        self.assertIn("$page", res["paging"]["why"])
        self.assertEqual(len(seen), 1)

    def test_a_400_on_the_injected_limit_retries_without_it(self):
        calls = []

        def fetch(args, variables):
            calls.append(dict(args))
            if "limit" in args:
                return {"status": 400, "json": {"error": {"message": "limit too big"}}}
            return {"status": 200, "json": {"has_more": False, "data": [{"id": "a"}]}}
        res = pages_mod.walk(fetch, {}, None, gateway=False, takes_limit=True, pages=3)
        self.assertEqual(calls, [{"limit": 100}, {}])
        self.assertEqual(res["paging"]["items"], 1)

    def test_a_failed_page_keeps_what_came_before(self):
        fetch, _ = _fetcher({None: self.page(["a", "b"], True),
                             "b": {"error": {"message": "boom"}}}, status_at={"b": 502})
        res = pages_mod.walk(fetch, {}, None, gateway=False, pages=5)
        self.assertEqual(len(res["json"]["data"]), 2)
        self.assertFalse(res["paging"]["complete"])
        self.assertIn("502", res["paging"]["why"])
        self.assertEqual(res["status"], 200)

    def test_first_page_not_a_list(self):
        fetch, _ = _fetcher({None: {"id": "acct_1"}})
        res = pages_mod.walk(fetch, {}, None, gateway=False, pages=5)
        self.assertIn("not a list", res["paging"]["why"])

    def test_an_empty_page_claiming_more_stops(self):
        fetch, seen = _fetcher({None: self.page(["a"], True), "a": self.page([], True)})
        res = pages_mod.walk(fetch, {}, None, gateway=False, pages=50)
        self.assertFalse(res["paging"]["complete"])
        self.assertEqual(len(seen), 2)

    def test_one_sandbox_page_marks_the_whole_answer(self):
        calls = iter([("live", self.page(["a"], True)), ("test", self.page(["b"], False))])

        def fetch(args, variables):
            live, body = next(calls)
            return {"status": 200, "liveness": live, "json": body}
        res = pages_mod.walk(fetch, {}, None, gateway=False, pages=5)
        self.assertEqual(res["liveness"], "test")


# -- batch.run ---------------------------------------------------------------------------

class TestBatchRun(unittest.TestCase):
    def test_order_kept_and_progress_on_the_calling_thread(self):
        threads = []

        def fetch(job):
            time.sleep(0.02 * (5 - job))
            return {"status": 200, "liveness": "live", "n": job}
        res, _wall = batch_mod.run(list(range(6)), fetch,
                                   progress=lambda d, t, j: threads.append(
                                       (d, t, threading.current_thread())))
        self.assertEqual([r["n"] for r in res], list(range(6)))
        self.assertEqual([d for d, _t, _th in threads], list(range(1, 7)))
        self.assertTrue(all(th is threading.current_thread() for _d, _t, th in threads))

    def test_a_dead_session_stops_the_rest(self):
        sent = []

        def fetch(job):
            sent.append(job)
            if job == 0:
                raise sess_mod.SessionError("login wall timed out")
            return {"status": 200}
        res, _ = batch_mod.run(list(range(5)), fetch, workers=1,
                               errors=(sess_mod.SessionError,),
                               stop_on=(sess_mod.SessionError,))
        self.assertEqual(sent, [0])
        self.assertIn("login wall", res[0]["error"])
        self.assertTrue(all("not sent" in r["error"] for r in res[1:]))

    def test_one_failure_does_not_stop_others(self):
        def fetch(job):
            if job == 1:
                raise tr_mod.TransportError("boom", 0, False)
            return {"status": 200}
        res, _ = batch_mod.run([0, 1, 2], fetch, errors=(tr_mod.TransportError,))
        self.assertEqual([r["status"] for r in res], [200, 0, 200])
        self.assertEqual(batch_mod.statuses(res), "2 × 200, 1 error")

    def test_liveness_of_many(self):
        self.assertEqual(batch_mod.liveness([{"status": 200, "liveness": "live"}] * 2), "live")
        self.assertEqual(batch_mod.liveness([{"status": 200, "liveness": "live"},
                                             {"status": 200, "liveness": "test"}]), "test")
        self.assertEqual(batch_mod.liveness([{"status": 200, "liveness": "live"},
                                             {"status": 200, "liveness": ""}]), "live")
        self.assertEqual(batch_mod.liveness([{"status": 200, "liveness": ""}] * 2), "")
        self.assertEqual(batch_mod.liveness([{"status": 500, "liveness": "test"},
                                             {"status": 200, "liveness": ""}]), "")


# -- call pages= ------------------------------------------------------------------------

class TestCallPages(TmpCase):
    def test_pages_store_one_merged_answer(self):
        wire = Wire(payouts_route(250))
        t = tools_on(self.tmp, wire)
        out = t.call("GET /v1/payouts", pages=5)
        self.assertIn("pages 3 · 250 items · complete", out)
        handle = out.split(" ", 1)[0]
        self.assertEqual(len(t.store().get(handle)["body"]["data"]), 250)
        self.assertEqual(sum("starting_after=po_099" in p for p in wire.paths()), 1)
        self.assertTrue(all("limit=100" in p for p in wire.paths()))
        self.no_secret(out)

    def test_pages_incomplete_says_how_to_continue(self):
        t = tools_on(self.tmp, Wire(payouts_route(250)))
        out = t.call("GET /v1/payouts", pages=2)
        self.assertIn("pages 2 · 200 items · NOT complete", out)
        self.assertIn('continue with args={"starting_after":"po_199"}', out)

    def test_pages_refused_where_it_makes_no_sense(self):
        t = tools_on(self.tmp, Wire())
        for kw in ({"pages": 0}, {"pages": 101}, {"pages": "x"}):
            with self.assertRaises(cb_mod.Refused):
                t.call("GET /v1/payouts", **kw)
        with self.assertRaises(cb_mod.Refused):
            t.call("POST /v1/account", pages=2)
        with self.assertRaises(cb_mod.Refused):
            t.call("GET /v1/payouts", pages=2, each={"x": ["1"]})
        with self.assertRaises(cb_mod.Refused):
            t.call("GET /v1/payouts", pages=2, dry_run=True)

    def test_pages_1_is_a_plain_call(self):
        wire = Wire(payouts_route(30))
        t = tools_on(self.tmp, wire)
        out = t.call("GET /v1/payouts", pages=1)
        self.assertNotIn("pages ", out.split("\n")[0])
        self.assertEqual(len(wire.calls), 1)


# -- call each= -------------------------------------------------------------------------

class TestCallEach(TmpCase):
    def test_each_over_a_stored_path(self):
        wire = Wire(payouts_route(12))
        t = tools_on(self.tmp, wire)
        first = t.call("GET /v1/payouts", args={"limit": "12"})
        h = first.split(" ", 1)[0]
        out = t.call("GET /v1/payouts/{payout}", each={"payout": f"{h}.data[*].id"})
        self.assertIn("× 12 · 12 × 200 · live", out)
        h2 = out.split(" ", 1)[0]
        body = t.store().get(h2)["body"]
        self.assertEqual(sorted(body), [f"po_{i:03d}" for i in range(12)])
        amounts = t.look(f"{h2}[*].amount")
        self.assertIn("11", amounts)
        one = t.look(f'{h2}["po_003"].amount')
        self.assertIn("3", one)
        self.assertEqual(sum(p.startswith("/v1/payouts/po_") for p in wire.paths()), 12)
        self.assertTrue(all(c.get("background") for c in wire.calls[1:]))
        self.no_secret(out, amounts)

    def test_each_reports_failures_and_dedupes(self):
        wire = Wire(payouts_route(3))
        t = tools_on(self.tmp, wire)
        out = t.call("GET /v1/payouts/{payout}",
                     each={"payout": ["po_000", "po_404", "po_000", "po_001"]})
        self.assertIn("× 3 · 2 × 200, 1 × 404", out)
        self.assertIn("po_404: 404", out)

    def test_each_repeat_says_what_changed(self):
        state = {"amount": 1}

        def route(m, p, b):
            return 200, {"id": p.rsplit("/", 1)[1], "amount": state["amount"], "livemode": True}
        t = tools_on(self.tmp, Wire(route))
        t.call("GET /v1/payouts/{payout}", each={"payout": ["po_a", "po_b"]})
        state["amount"] = 2
        out = t.call("GET /v1/payouts/{payout}", each={"payout": ["po_a", "po_b"]})
        self.assertIn("2 of 2 changed", out)

    def test_each_refusals(self):
        t = tools_on(self.tmp, Wire())
        with self.assertRaises(cb_mod.Refused):
            t.call("GET /v1/payouts/{payout}", each={"payout": [f"po_{i}" for i in range(101)]})
        with self.assertRaises(cb_mod.Refused):
            t.call("GET /v1/payouts/{payout}", each={"payout": ["a"], "x": ["1", "2"]})
        with self.assertRaises(cb_mod.Refused):
            t.call("GET /v1/payouts/{payout}", each={"payout": [{"id": "po_1"}]})
        with self.assertRaises(cb_mod.Refused):
            t.call("GET /v1/payouts/{payout}", each={"payout": []})
        with self.assertRaises(cb_mod.Refused):
            t.call("POST /v1/payouts/{payout}", each={"payout": ["po_1"]})
        with self.assertRaises(cb_mod.Refused):
            t.call("GET /v1/payouts/{payout}", each=["po_1"])


# -- call "start" -----------------------------------------------------------------------

def account_route(past_due=("company.tax_id",), payouts=False, live=True):
    def route(method, path, body):
        base = path.split("?")[0]
        if base == "/v1/account":
            return 200, {"id": ACCT, "object": "account", "livemode": live,
                         "payouts_enabled": payouts, "charges_enabled": True,
                         "requirements": {"past_due": list(past_due), "currently_due":
                                          list(past_due), "eventually_due": [],
                                          "disabled_reason": "requirements.past_due"
                                          if past_due else None, "errors": []}}
        if base.endswith("/capabilities"):
            return 200, {"object": "list", "livemode": live, "has_more": False, "data": [
                {"id": "card_payments", "status": "inactive",
                 "requirements": {"currently_due": ["company.tax_id"], "past_due": []}}]}
        if base.endswith("/persons"):
            return 200, {"object": "list", "livemode": live, "has_more": False, "data": [
                {"id": "person_1", "first_name": "Ana", "last_name": "B",
                 "requirements": {"currently_due": ["verification.document"],
                                  "past_due": []}}]}
        return 200, {"object": "list", "livemode": live, "has_more": False, "data": []}
    return route


class TestStart(TmpCase):
    def test_a_branch_runs_into_one_answer_keyed_by_route(self):
        wire = Wire(account_route())
        t = tools_on(self.tmp, wire)
        out = t.call("start/account")
        head = out.split("\n", 1)[0]
        self.assertRegex(head, r"^r\d+ · start/account · 7 reads · 7 × 200 · live")
        h = head.split(" ", 1)[0]
        body = t.store().get(h)["body"]
        self.assertIn("GET /v1/account", body)
        self.assertIn("FINDINGS", out)
        # every drill address the output gives opens
        addrs = [unquote(ln.strip()[5:]) for ln in out.split("\n")
                 if ln.strip().startswith("look ") and "<" not in ln]
        self.assertTrue(addrs)
        for a in addrs:
            t.look(a)
        self.assertTrue(all(c.get("background") for c in wire.calls))
        self.no_secret(out)

    def test_a_second_run_reports_what_changed(self):
        state = {"payouts": False}

        def route(m, p, b):
            return account_route(payouts=state["payouts"])(m, p, b)
        t = tools_on(self.tmp, Wire(route))
        first = t.call("start/account").split(" ", 1)[0]
        state["payouts"] = True
        out = t.call("start/account")
        self.assertIn(f"Δ against {first}", out)
        self.assertRegex(out, r"GET /v1/account\s+200 live\s+Δ 1 changed")
        self.assertIn("5 more answered 2xx with nothing flagged and nothing changed", out)

    def test_start_refusals(self):
        t = tools_on(self.tmp, Wire())
        with self.assertRaises(cat_mod.NotFound) as cm:
            t.call("start/nope")
        self.assertIn("account", str(cm.exception))
        with self.assertRaises(cb_mod.Refused):
            t.call("start/account", args={"x": "1"})

    def test_one_recent_line_per_batch(self):
        t = tools_on(self.tmp, Wire(account_route()))
        t.call("start/account")
        rec = t.memory.recent(10)
        self.assertEqual(len(rec), 1)
        self.assertEqual(rec[0][1], "start/account")
        self.assertEqual(t.memory.route("GET /v1/account")["n"], 1)

    def test_a_pin_cannot_shadow_start(self):
        t = tools_on(self.tmp, Wire())
        with self.assertRaises(mem_mod.MemoryError_):
            t.keep("GET /v1/balance", name="start")


# -- look "attention" ---------------------------------------------------------------------

class TestAttention(TmpCase):
    def test_nothing_read_yet(self):
        t = tools_on(self.tmp, Wire())
        self.assertIn('call "start"', t.look("attention"))

    def test_findings_come_from_stored_answers_and_open(self):
        t = tools_on(self.tmp, Wire(account_route()))
        t.call("GET /v1/account")
        out = t.look("attention")
        self.assertIn("HIGH", out)
        addrs = [unquote(ln.split("look ", 1)[1].split(" · ")[0]) for ln in out.split("\n")
                 if " · look " in ln]
        self.assertTrue(addrs)
        for a in addrs:
            t.look(a)
        self.assertIn("curated reads stored: 1 of 96", out)

    def test_the_newest_answer_wins(self):
        state = {"due": ("company.tax_id",)}

        def route(m, p, b):
            return account_route(past_due=state["due"], payouts=not state["due"])(m, p, b)
        t = tools_on(self.tmp, Wire(route))
        t.call("GET /v1/account")
        self.assertIn("past", t.look("attention", grep="past"))
        state["due"] = ()
        t.call("GET /v1/account")
        self.assertIn("nothing flagged", t.look("attention", grep="past.due"))

    def test_sandbox_answers_are_critical(self):
        t = tools_on(self.tmp, Wire(account_route(live=False)))
        t.call("GET /v1/account")
        self.assertIn("CRITICAL", t.look("attention"))

    def test_batch_answers_count(self):
        t = tools_on(self.tmp, Wire(account_route()))
        t.call("start/account")
        out = t.look("attention")
        self.assertIn("curated reads stored: 7 of 96", out)
        self.assertIn('["GET /v1/account"]', out)


# -- look "requirements" -----------------------------------------------------------------

class TestRequirements(TmpCase):
    def test_one_list_with_the_field_for_each(self):
        wire = Wire(account_route(past_due=("company.tax_id", "interv_abc.request.email")))
        t = tools_on(self.tmp, wire)
        out = t.look("requirements")
        self.assertIn("PAST DUE (2)", out)
        self.assertIn("POST /v1/account field company[tax_id]", out)
        self.assertIn("risk review", out)
        self.assertIn('args={"person":"person_1"} field verification[document]', out)
        self.assertIn("disabled", out)
        self.assertEqual(len(wire.calls), 3)
        self.no_secret(out)

    def test_a_fresh_stored_copy_is_reused(self):
        wire = Wire(account_route())
        t = tools_on(self.tmp, wire)
        t.look("requirements")
        n = len(wire.calls)
        out = t.look("requirements")
        self.assertEqual(len(wire.calls), n)
        self.assertNotIn("read just now", out)

    def test_sandbox_answers_are_not_used(self):
        t = tools_on(self.tmp, Wire(account_route(live=False)))
        out = t.look("requirements")
        self.assertIn("SANDBOX", out)
        self.assertNotIn("PAST DUE", out)


# -- keep save= ---------------------------------------------------------------------------

class TestSave(TmpCase):
    def stored(self, t):
        return t.call("GET /v1/payouts", args={"limit": "5"}).split(" ", 1)[0]

    def test_formats_mode_and_no_clobber(self):
        t = tools_on(self.tmp, Wire(payouts_route(5)))
        h = self.stored(t)
        for ext in ("json", "jsonl", "csv"):
            path = os.path.join(self.tmp, f"out.{ext}")
            msg = t.keep(f"{h}.data" if ext != "json" else h, save=path)
            self.assertIn(path, msg)
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
        self.assertEqual(json.load(open(os.path.join(self.tmp, "out.json")))["data"][0]["id"],
                         "po_000")
        lines = open(os.path.join(self.tmp, "out.jsonl")).read().splitlines()
        self.assertEqual(len(lines), 5)
        rows = list(csv.DictReader(open(os.path.join(self.tmp, "out.csv"))))
        self.assertEqual(rows[4]["id"], "po_004")
        with self.assertRaises(export_mod.ExportError):
            t.keep(h, save=os.path.join(self.tmp, "out.json"))
        t.keep(h, save=os.path.join(self.tmp, "out.json"), overwrite=True)
        self.assertEqual([p for p in os.listdir(self.tmp) if p.endswith(".tmp")], [])

    def test_bad_targets(self):
        t = tools_on(self.tmp, Wire(payouts_route(5)))
        h = self.stored(t)
        for bad in ("relative.json", os.path.join(self.tmp, "no", "dir.json"), self.tmp, ""):
            with self.assertRaises(export_mod.ExportError):
                t.keep(h, save=bad)
        with self.assertRaises(export_mod.ExportError):
            t.keep("GET /v1/payouts", save=os.path.join(self.tmp, "x.json"))
        with self.assertRaises(export_mod.ExportError):
            t.keep(f"{h}.data[0].id", save=os.path.join(self.tmp, "x.csv"))

    def test_csv_guards_formulas_and_flattens(self):
        data, note = export_mod.render(
            [{"name": "=HYPERLINK(1)", "n": -5, "a": {"b": [1, 2]}, "e": {}},
             {"name": "+1", "z": True}], "csv")
        rows = list(csv.reader(io.StringIO(data.decode())))
        self.assertEqual(rows[0], ["name", "n", "a.b[0]", "a.b[1]", "e", "z"])
        self.assertEqual(rows[1][:2], ["'=HYPERLINK(1)", "-5"])
        self.assertEqual(rows[2][0], "'+1")
        self.assertEqual(rows[2][5], "true")
        self.assertIn("2 cells prefixed", note)

    def test_a_batch_exports_one_line_per_answer(self):
        t = tools_on(self.tmp, Wire(account_route()))
        h = t.call("start/account").split(" ", 1)[0]
        path = os.path.join(self.tmp, "start.jsonl")
        t.keep(h, save=path)
        lines = [json.loads(x) for x in open(path).read().splitlines()]
        self.assertEqual(len(lines), 7)
        self.assertEqual(set(lines[0]), {"key", "body"})


# -- the response store's byte cap ----------------------------------------------------------

class TestStoreBytes(TmpCase):
    def test_oldest_go_first_and_the_newest_always_stays(self):
        old = mem_mod.STORE_BYTES_MAX
        mem_mod.STORE_BYTES_MAX = 30_000
        try:
            st = mem_mod.ResponseStore(os.path.join(self.tmp, "r"))
            hs = [st.put("GET /v1/x", {"i": i}, None,
                         {"status": 200, "json": {"pad": "x" * 9_000}})[0] for i in range(5)]
            kept = st.handles()
            self.assertEqual(kept, hs[-3:])
            files = [f for f in os.listdir(os.path.join(self.tmp, "r"))
                     if f.startswith("r") and f.endswith(".json")]
            self.assertEqual(sorted(files), sorted(f"{h}.json" for h in hs[-3:]))
            big = st.put("GET /v1/x", {"i": 9}, None,
                         {"status": 200, "json": {"pad": "x" * 50_000}})[0]
            self.assertEqual(st.handles(), [big])
            self.assertEqual(st.get(big)["status"], 200)
            with self.assertRaises(mem_mod.MemoryError_):
                st.get(hs[-1])
        finally:
            mem_mod.STORE_BYTES_MAX = old


# -- the MCP surface ------------------------------------------------------------------------

class TestServerSurface(TmpCase):
    def test_annotations(self):
        specs = {t["name"]: t for t in server_mod._tool_specs()}
        self.assertTrue(specs["find"]["annotations"]["readOnlyHint"])
        self.assertTrue(specs["look"]["annotations"]["readOnlyHint"])
        self.assertTrue(specs["call"]["annotations"]["destructiveHint"])
        # keep can overwrite a file and forget notes: MCP's default (true) stands
        self.assertTrue(specs["keep"]["annotations"].get("destructiveHint", True))
        self.assertIn("pages", specs["call"]["inputSchema"]["properties"])
        self.assertIn("each", specs["call"]["inputSchema"]["properties"])
        self.assertIn("save", specs["keep"]["inputSchema"]["properties"])

    def test_progress_notifications_for_a_batch(self):
        srv = server_mod.Server()
        srv._tools = tools_on(self.tmp, Wire(account_route()))
        sent = []
        srv.send = sent.append
        res = srv.handle_tools_call({"name": "call", "arguments": {"route": "start/account"},
                                     "_meta": {"progressToken": "tok"}})
        self.assertFalse(res.get("isError"), res)
        notes = [m for m in sent if m.get("method") == "notifications/progress"]
        self.assertEqual(len(notes), 7)
        self.assertEqual(notes[-1]["params"]["progress"], 7)
        self.assertEqual(notes[-1]["params"]["total"], 7)
        self.assertTrue(all(n["params"]["progressToken"] == "tok" for n in notes))

    def test_no_token_no_notifications(self):
        srv = server_mod.Server()
        srv._tools = tools_on(self.tmp, Wire(account_route()))
        sent = []
        srv.send = sent.append
        srv.handle_tools_call({"name": "call", "arguments": {"route": "start/keys"}})
        self.assertEqual(sent, [])

    def test_export_errors_are_tool_errors(self):
        srv = server_mod.Server()
        srv._tools = tools_on(self.tmp, Wire())
        res = srv.handle_tools_call({"name": "keep", "arguments": {"at": "r1", "save": "x.json"}})
        self.assertTrue(res["isError"])



class TestServerProtocol(TmpCase):
    """The stdio loop: what one bad line, a batch, a cancel or an old client
    does to it. Lines go in as bytes, answers are collected from send()."""

    def setUp(self):
        super().setUp()
        # the server logs beside the default session dir: keep that in the
        # test's own directory, never the user's real one
        real = server_mod.config_mod.default_session_dir
        server_mod.config_mod.default_session_dir = lambda: os.path.join(self.tmp, "session")
        self.addCleanup(setattr, server_mod.config_mod, "default_session_dir", real)

    def test_log_stays_in_the_test_dir(self):
        srv = server_mod.Server()
        srv.log("probe line")
        self.assertTrue(os.path.exists(os.path.join(self.tmp, server_mod.LOG_NAME)))

    def run_lines(self, lines, srv=None):
        srv = srv or server_mod.Server()
        sent: list = []
        srv.send = sent.append
        raw = [ln if isinstance(ln, bytes) else json.dumps(ln).encode() for ln in lines]
        srv.serve(io.BytesIO(b"\n".join(raw) + b"\n"))
        return sent

    def by_id(self, sent):
        return {m.get("id"): m for m in sent if isinstance(m, dict)}

    def test_version_is_negotiated(self):
        srv = server_mod.Server()
        self.assertEqual(srv.handle_initialize({"protocolVersion": "2025-03-26"})
                         ["protocolVersion"], "2025-03-26")
        self.assertEqual(srv.handle_initialize({"protocolVersion": "2099-01-01"})
                         ["protocolVersion"], server_mod.PROTOCOLS[0])
        self.assertEqual(srv.handle_initialize({"protocolVersion": "2024-11-05"})
                         ["protocolVersion"], "2024-11-05")
        # 2024-11-05 has no tool annotations
        self.assertFalse(any("annotations" in t for t in srv.handle_tools_list({})["tools"]))
        self.assertNotIn("roots", srv.handle_initialize({"capabilities": {"roots": {}}})
                         ["capabilities"])

    def test_one_bad_line_never_ends_the_server(self):
        sent = self.run_lines([
            b"7", b"\xff\xfe not utf-8", b"{nope",
            {"jsonrpc": "2.0", "id": 1},                               # no method
            {"jsonrpc": "2.0", "id": 2, "method": "prompts/get", "params": {"name": "x"}},
            {"jsonrpc": "2.0", "id": 3, "method": "ping", "params": []},
            {"jsonrpc": "2.0", "id": 4, "method": "resources/list"},  # not declared
            {"jsonrpc": "2.0", "id": 9, "method": "ping"},
        ])
        codes = [m["error"]["code"] for m in sent if isinstance(m, dict) and "error" in m]
        self.assertEqual(codes, [-32600, -32700, -32700, -32600, -32602, -32602, -32601])
        self.assertEqual(self.by_id(sent)[9]["result"], {})

    def test_a_batch_is_answered_as_one_array(self):
        sent = self.run_lines([[{"jsonrpc": "2.0", "id": 1, "method": "ping"},
                                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                                {"jsonrpc": "2.0", "id": 2, "method": "nope"}]])
        self.assertEqual(len(sent), 1)
        self.assertEqual([m["id"] for m in sent[0]], [1, 2])
        self.assertEqual(sent[0][1]["error"]["code"], -32601)

    def test_bad_arguments_are_tool_errors(self):
        srv = server_mod.Server()
        srv._tools = tools_on(self.tmp, Wire())
        for args in ("oops", {"q": "x", "limit": "x"}):
            res = srv.handle_tools_call({"name": "find", "arguments": args})
            self.assertTrue(res.get("isError"), args)

    def test_ping_answers_while_a_call_runs_and_a_cancelled_call_stays_quiet(self):
        release = threading.Event()

        class Slow(server_mod.Server):
            def dispatch(self, name, a, progress=None):
                release.wait(10)
                return "done"
        srv = Slow()
        sent: list = []

        def send(m):
            sent.append(m)
            if isinstance(m, dict) and m.get("id") == 6:
                release.set()           # the ping got through while 5 was running
        srv.send = send
        lines = [{"jsonrpc": "2.0", "id": 5, "method": "tools/call",
                  "params": {"name": "look", "arguments": {}}},
                 {"jsonrpc": "2.0", "method": "notifications/cancelled",
                  "params": {"requestId": 5}},
                 {"jsonrpc": "2.0", "id": 6, "method": "ping"},
                 {"jsonrpc": "2.0", "id": 7, "method": "tools/call",
                  "params": {"name": "look", "arguments": {}}}]
        srv.serve(io.BytesIO(b"\n".join(json.dumps(x).encode() for x in lines) + b"\n"))
        got = self.by_id(sent)
        self.assertTrue(release.is_set())
        self.assertNotIn(5, got)                       # cancelled: no answer
        self.assertEqual(got[7]["result"]["content"][0]["text"], "done")


# -- the session: one login wall per minute, not one per worker -----------------------------

class WallManager(sess_mod.SessionManager):
    """A session manager whose browser is logged out until told otherwise and
    whose login wall times out at once — counting both."""

    def __init__(self, tmp: str):
        super().__init__({"session": {"dir": tmp, "name": "me", "browser": "firefox"},
                          "account_id": ACCT, "login_wall_timeout_s": 1})
        self.walls = 0
        self.fetches = 0
        self.logged_in = False

    def _fetch(self, save=True):
        self.fetches += 1
        if self.logged_in:
            return "fresh-session"
        raise sess_mod.LoginNeeded("browser not logged in")

    def _login_wall(self, cause):
        self.walls += 1
        raise sess_mod.SessionError("login wall timed out after 1s")

    def _load_disk(self):
        return None


class TestWallMemo(TmpCase):
    def mgr(self) -> WallManager:
        return WallManager(self.tmp)

    def test_concurrent_refreshes_wall_once(self):
        m = self.mgr()
        errors = []

        def go():
            try:
                m.refresh("test")
            except sess_mod.SessionError as e:
                errors.append(str(e))
        threads = [threading.Thread(target=go) for _ in range(3)]
        for th in threads:
            th.start()
        for th in threads:
            th.join()
        self.assertEqual(m.walls, 1)
        self.assertEqual(len(errors), 3)
        self.assertTrue(all("login wall" in e for e in errors))

    def test_a_login_after_the_wall_is_picked_up(self):
        m = self.mgr()
        with self.assertRaises(sess_mod.SessionError):
            m.refresh("test")
        m.logged_in = True
        self.assertEqual(m.refresh("test"), "fresh-session")
        self.assertEqual(m.walls, 1)

    def test_the_memo_expires(self):
        m = self.mgr()
        with self.assertRaises(sess_mod.SessionError):
            m.refresh("test")
        m._wall_failed = (time.monotonic() - sess_mod.WALL_MEMO_S - 1, "old")
        with self.assertRaises(sess_mod.SessionError):
            m.refresh("test")
        self.assertEqual(m.walls, 2)


if __name__ == "__main__":
    unittest.main()
