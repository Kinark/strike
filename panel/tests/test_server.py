#!/usr/bin/env python3
"""The panel server's own gates and endpoints, over real HTTP on a loopback
port, with the engine's wire replaced by the suite's recording fake: nothing
leaves the machine, no browser is read.

    python3 -I panel/tests/test_server.py

The engine itself is tested in agent-suite/tests/test_account.py; this file
covers what only the server does: who may talk to it, what it reads without
being asked (nothing), and that a write is sent once when asked.
"""
from __future__ import annotations

import http.client
import json
import sys
import tempfile
import threading
import time
import unittest
import urllib.parse
from http.server import ThreadingHTTPServer
from pathlib import Path

PANEL = Path(__file__).resolve().parent.parent
SUITE_TESTS = PANEL.parent / "agent-suite" / "tests"
sys.path.insert(0, str(SUITE_TESTS))
sys.path.insert(0, str(PANEL))

import _guard  # noqa: E402,F401 — first: no test may reach a browser or Stripe
import test_account as ta  # noqa: E402
import server as srv  # noqa: E402
from strike import engine as eng, transport as tr_mod, upload, vault  # noqa: E402

ACCT2 = "acct_" + "S" * 12


def second_engine(first: eng.Engine):
    """An engine for a second configured account, on its own fake wire."""
    cfg = dict(first.cfg, account_id=ACCT2)
    t = tr_mod.Transport(ta.FakeMgr(cfg), rate_rps=0, client="panel")
    wire = ta.PanelWire()
    wire.account = dict(wire.account, id=ACCT2, business_dba="Second")
    t._wire = wire
    return eng.Engine(cfg, {"id": ACCT2, "label": "Second"}, ta.CAT, ta.TREE,
                      transport=t), wire


class Panel:
    """A panel server on an ephemeral port with one fake-wired engine."""

    def __init__(self, two=False):
        self.engine, self.wire = ta.panel_engine()
        cfg = dict(self.engine.cfg)
        cfg["accounts"] = [{"id": ta.ACCT, "label": "Test"}]
        if two:
            cfg["accounts"].append({"id": ACCT2, "label": "Second"})
        app = srv.App(cfg)
        app.vault = vault.Vault(Path(tempfile.mkdtemp(prefix="panel-vault-")) / "details.json")
        app._engines[0] = self.engine
        if two:
            app._engines[1], self.wire2 = second_engine(self.engine)
        handler: type[srv.Handler] = type("H", (srv.Handler,), {"app": app})
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        self.thread.start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    def raw(self, method, path, body=None, headers=None, host=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Host": host or f"127.0.0.1:{self.port}"}
        h.update(headers or {})
        data = body if isinstance(body, bytes) or body is None else json.dumps(body).encode()
        if data is not None:
            h["Content-Type"] = "application/json"
        c.request(method, path, body=data, headers=h)
        r = c.getresponse()
        out = r.status, dict(r.getheaders()), r.read()
        c.close()
        return out

    def api(self, method, path, body=None):
        status, _, raw = self.raw(method, "/api/" + path, body, {"X-Panel": "1"})
        return status, json.loads(raw)

    def upload(self, data, name="scan.pdf", args=None, ctype="application/octet-stream",
               headers=None, attach=None):
        q = {"a": 0, "name": name, "args": json.dumps(args or {"purpose": "identity_document"})}
        if attach is not None:      # {id, field, key}: upload, then write the id where it was asked
            q.update(attach, args=json.dumps(args or {}))
        q = urllib.parse.urlencode(q)
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Host": f"127.0.0.1:{self.port}", "X-Panel": "1", "Content-Type": ctype}
        h.update(headers or {})
        c.request("POST", "/api/attach?" + q if attach is not None else "/api/upload?" + q,
                  body=data, headers=h)
        r = c.getresponse()
        out = r.status, json.loads(r.read())
        c.close()
        return out


class TestGates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Panel()

    @classmethod
    def tearDownClass(cls):
        cls.p.close()

    def test_the_page_is_served_with_a_strict_policy(self):
        status, headers, body = self.p.raw("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b'<script type="module" src="static/js/main.js">', body)
        csp = headers["Content-Security-Policy"]
        self.assertIn("default-src 'self'", csp)
        self.assertIn("frame-ancestors 'none'", csp)
        self.assertNotIn("unsafe", csp)
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(headers["Cache-Control"], "no-store")

    def test_another_host_name_is_refused(self):
        # DNS rebinding: a hostile name pointed at 127.0.0.1 reaches the port
        # with its own Host header
        for path in ("/", "/api/state"):
            status, _, _ = self.p.raw("GET", path, headers={"X-Panel": "1"},
                                      host=f"attacker.example:{self.p.port}")
            self.assertEqual(status, 403, path)
        status, _, _ = self.p.raw("GET", "/", host=f"localhost:{self.p.port}")
        self.assertEqual(status, 200)

    def test_cross_site_requests_are_refused(self):
        for site in ("cross-site", "same-site"):
            status, _, _ = self.p.raw("GET", "/", headers={"Sec-Fetch-Site": site})
            self.assertEqual(status, 403, site)
            status, _, _ = self.p.raw("POST", "/api/scan/stop", {"a": 0},
                                      {"Sec-Fetch-Site": site, "X-Panel": "1"})
            self.assertEqual(status, 403, site)
        status, _, _ = self.p.raw("GET", "/", headers={"Sec-Fetch-Site": "same-origin"})
        self.assertEqual(status, 200)

    def test_the_api_wants_its_header(self):
        status, _, _ = self.p.raw("GET", "/api/state")
        self.assertEqual(status, 403)
        status, _, _ = self.p.raw("POST", "/api/scan/stop", {"a": 0})
        self.assertEqual(status, 403)

    def test_static_files_stay_inside_static(self):
        for path in ("/static/../server.py", "/static/%2e%2e/server.py",
                     "/static/../../agent-suite/local/config.json", "/server.py"):
            status, _, body = self.p.raw("GET", path)
            self.assertEqual(status, 404, path)
            self.assertNotIn(b"import", body)

    def test_bad_bodies_are_400(self):
        status, _, _ = self.p.raw("POST", "/api/read", b"[1, 2]", {"X-Panel": "1"})
        self.assertEqual(status, 400)
        status, _, _ = self.p.raw("POST", "/api/read", b"{not json", {"X-Panel": "1"})
        self.assertEqual(status, 400)
        big = b'{"x": "' + b"a" * (srv.MAX_BODY + 1) + b'"}'
        status, _, _ = self.p.raw("POST", "/api/details", big, {"X-Panel": "1"})
        self.assertEqual(status, 400)
        status, _ = self.p.api("GET", "state?a=1")
        self.assertEqual(status, 400, "only configured accounts")
        status, _ = self.p.api("GET", "nothing-here")
        self.assertEqual(status, 404)


class TestEndpoints(unittest.TestCase):
    def setUp(self):
        self.p = Panel()

    def tearDown(self):
        self.p.close()

    def test_state_carries_standing_and_reads_nothing(self):
        status, st = self.p.api("GET", "state")
        self.assertEqual(status, 200)
        self.assertEqual(st["standing"]["tone"], "unknown")
        self.assertTrue(st["writes"])
        self.assertEqual(st["accounts"], [{"ix": 0, "id": ta.ACCT, "label": "Test"}])
        for path in ("tree", "attention", "changes", "details", "search?q=payouts", "situation"):
            self.assertEqual(self.p.api("GET", path)[0], 200, path)
        self.assertEqual(self.p.wire.calls, [], "opening pages sends nothing")

    def test_the_situation_reads_nothing_and_the_check_reads_it_all(self):
        status, sit = self.p.api("GET", "situation")
        self.assertEqual(status, 200)
        self.assertEqual(sit["headline"]["tone"], "unknown")
        self.assertTrue(sit["writes"])
        self.assertEqual(self.p.wire.calls, [], "the plain pages read nothing on opening")
        _, st = self.p.api("GET", "state")
        self.assertEqual(st["brief"]["tone"], "unknown")
        status, scan = self.p.api("POST", "scan", {"a": 0, "scope": "checkup", "fresh": True})
        self.assertEqual(status, 200)
        self.assertEqual(scan["total"], len(eng.SITUATION_READS))
        deadline = time.time() + 20
        while self.p.api("GET", "scan")[1]["running"] and time.time() < deadline:
            time.sleep(0.02)
        self.assertTrue(all(c[0] == "GET" for c in self.p.wire.calls), "a check only reads")
        self.assertEqual(len(self.p.wire.calls), len(eng.SITUATION_READS))
        sent = len(self.p.wire.calls)
        _, sit = self.p.api("GET", "situation")
        self.assertTrue(sit["read"]["account"])
        self.assertEqual(sit["facts"]["account"], ta.ACCT)
        self.assertIn(sit["headline"]["tone"], ("ok", "warn", "bad"))
        self.assertTrue(sit["doors"]["bodies"])
        _, st = self.p.api("GET", "state")
        self.assertEqual(st["brief"]["tone"], sit["headline"]["tone"])
        self.assertEqual(len(self.p.wire.calls), sent, "asking again reads nothing")
        for secret in (ta.FAKE_KEY, ta.FAKE_COOKIE, ta.FAKE_TOKEN):
            self.assertNotIn(secret, json.dumps(sit))

    def test_opening_a_write_reads_nothing(self):
        # the form's live values come from what was already read; the read
        # itself is a button (an outside link must not send anything)
        status, node = self.p.api("GET", "node?id=POST+/v1/account")
        self.assertEqual(status, 200)
        self.assertIsNone(node["twin"])
        self.assertEqual(node["prefill"], {})
        self.assertEqual(self.p.wire.calls, [])
        self.p.api("POST", "read", {"a": 0, "id": "GET /v1/account"})
        _, node = self.p.api("GET", "node?id=POST+/v1/account")
        self.assertEqual(node["twin"]["id"], "GET /v1/account")
        self.assertEqual(node["prefill"]["business_dba"], "Old name")
        self.assertEqual(len(self.p.wire.calls), 1, "the click's read, and only it")

    def test_requirements_read_only_when_asked(self):
        status, req = self.p.api("GET", "requirements")
        self.assertEqual(status, 200)
        self.assertEqual(req["read"], {"account": False, "capabilities": False, "persons": False})
        self.assertEqual(self.p.wire.calls, [])
        self.p.api("GET", "requirements?read=missing")
        self.assertEqual(len(self.p.wire.calls), 3, "the three sources, once")
        self.p.api("GET", "requirements?read=missing")
        self.assertEqual(len(self.p.wire.calls), 3, "nothing missing any more")
        status, req = self.p.api("GET", "requirements?read=fresh")
        self.assertEqual(len(self.p.wire.calls), 6)
        self.assertTrue(req["read"]["account"])

    def test_search_limit(self):
        status, res = self.p.api("GET", "search?q=payout&limit=5")
        self.assertEqual(status, 200)
        self.assertLessEqual(len(res["rows"]), 5)
        self.assertGreater(res["total"], 5)
        self.assertEqual(self.p.api("GET", "search?q=payout&limit=lots")[0], 400)

    def test_search_ranks_like_the_agents_find(self):
        # the text index put /ajax/support_case_merchants first here
        for q, first in (("open a support case", "POST /ajax/support/create_case"),
                         ("who can log in", "GET /ajax/users"),
                         ("payouts", "GET /v1/payouts")):
            _, res = self.p.api("GET", "search?q=" + q.replace(" ", "+"))
            self.assertEqual(res["rows"][0]["id"], first, q)

    def test_a_read_returns_its_node_and_no_secret(self):
        status, _, raw = self.p.raw(
            "POST", "/api/read", {"a": 0, "id": "GET /v1/account"}, {"X-Panel": "1"})
        self.assertEqual(status, 200)
        node = json.loads(raw)
        self.assertEqual(node["entry"]["status"], 200)
        self.assertEqual(node["entry"]["body"]["id"], ta.ACCT)
        for secret in (ta.FAKE_KEY, ta.FAKE_COOKIE, ta.FAKE_TOKEN):
            self.assertNotIn(secret.encode(), raw)
        self.assertEqual(len(self.p.wire.calls), 1)

    def test_a_preview_sends_nothing(self):
        status, prev = self.p.api("POST", "preview", {
            "a": 0, "id": "POST /v1/account", "args": {"business_dba": "New name"}})
        self.assertEqual(status, 200)
        self.assertTrue(prev["sendable"], prev.get("why"))
        self.assertEqual(self.p.wire.sent("POST"), [])

class TestAccounts(unittest.TestCase):
    """Only configured accounts; each its own engine, reads and answers."""

    def setUp(self):
        self.p = Panel(two=True)

    def tearDown(self):
        self.p.close()

    def test_each_account_is_its_own_file(self):
        _, st = self.p.api("GET", "state?a=1")
        self.assertEqual(st["account"], 1)
        self.assertEqual([a["id"] for a in st["accounts"]], [ta.ACCT, ACCT2])
        _, node = self.p.api("POST", "read", {"a": 1, "id": "GET /v1/account"})
        self.assertEqual(node["entry"]["body"]["id"], ACCT2)
        self.assertEqual((len(self.p.wire.calls), len(self.p.wire2.calls)), (0, 1),
                         "the second account's read went to its own engine only")
        _, node0 = self.p.api("GET", "node?a=0&id=GET+/v1/account")
        self.assertIsNone(node0["entry"], "account 0 holds no answer of account 1")
        _, st0 = self.p.api("GET", "state?a=0")
        self.assertEqual(st0["nodes"], 0)

    def test_an_account_not_configured_is_refused_everywhere(self):
        for method, path, body in (("GET", "state?a=2", None), ("GET", "state?a=-1", None),
                                   ("POST", "read", {"a": 2, "id": "GET /v1/account"}),
                                   ("POST", "read", {"a": "1", "id": "GET /v1/account"}),
                                   ("POST", "preview", {"a": 5, "id": "POST /v1/account"}),
                                   ("POST", "write", {"a": 5, "id": "POST /v1/account"})):
            status, err = self.p.api(method, path, body)
            self.assertEqual(status, 400, (path, body))
        self.assertEqual(self.p.wire.calls + self.p.wire2.calls, [])


class TestUploads(unittest.TestCase):
    """A file picked in the page: raw bytes in, sent to the files host once."""

    PDF = b"%PDF-1.4\n" + b"x" * 64

    def test_an_upload_sends_the_bytes_once(self):
        p = Panel()
        try:
            status, rec = p.upload(self.PDF, name="../../etc/passport.pdf")
            self.assertEqual(status, 200, rec)
            self.assertTrue(rec["sent"], rec.get("why"))
            self.assertEqual(rec["status"], 200)
            f = rec["request"]["files"][0]
            self.assertEqual((f["filename"], f["type"], f["size"]),
                             ("passport.pdf", "application/pdf", len(self.PDF)))
            self.assertNotIn("x" * 64, json.dumps(rec), "the answer never carries the bytes")
            self.assertEqual(len(p.wire.uploads), 1, "sent once")
            base, ctype, body = p.wire.uploads[0]
            self.assertIn("files.stripe.com", base)
            self.assertTrue(ctype.startswith("multipart/form-data; boundary="))
            self.assertIn(self.PDF, body)
            self.assertIn(b'name="purpose"', body)
        finally:
            p.close()

    def test_bad_uploads_are_400_and_send_nothing(self):
        p = Panel()
        try:
            for data, kw in ((b"", {}), (self.PDF, {"ctype": "application/json"}),
                             (self.PDF, {"args": {"purpose": "identity_document", "file": "x"}}),
                             (self.PDF, {"headers": {"Content-Length": str(upload.MAX_BYTES + 1)}})):
                try:
                    status, err = p.upload(data, **kw)
                except (ConnectionError, http.client.HTTPException):
                    continue           # the server may hang up on a lying length
                self.assertIn(status, (400, 422), (kw, err))
            status, _, _ = p.raw("POST", "/api/upload?a=0&name=a.pdf", self.PDF,
                                 {"Content-Type": "application/octet-stream"})
            self.assertEqual(status, 403, "the X-Panel gate holds for uploads too")
            self.assertEqual(p.wire.calls, [])
        finally:
            p.close()


    def test_a_document_is_uploaded_then_written_where_it_was_asked(self):
        p = Panel()
        try:
            status, rec = p.upload(self.PDF, name="registration.pdf", attach={
                "id": "POST /v1/account", "field": "company[verification][document]",
                "key": "company.verification.document"})
            self.assertEqual(status, 200, rec)
            self.assertEqual((rec["step"], rec["sent"], rec["status"]), ("attach", True, 200))
            self.assertEqual(rec["file"], "file_" + "F" * 14)
            self.assertEqual(len(p.wire.uploads), 1)
            self.assertIn(b"additional_verification", p.wire.uploads[0][2])
            posts = [c for c in p.wire.sent("POST") if c[1] == "/v1/account"]
            self.assertEqual(len(posts), 1, "written once")
            self.assertEqual(urllib.parse.parse_qs(posts[0][2].decode()),
                             {"company[verification][document][front]": [rec["file"]]})
            # without the field that asked there is nothing to attach to: nothing is sent
            before = len(p.wire.calls)
            status, err = p.upload(self.PDF, attach={"id": "POST /v1/account"})
            self.assertEqual(status, 400, err)
            self.assertEqual(len(p.wire.calls), before)
        finally:
            p.close()


class TestReplies(unittest.TestCase):
    """A reply typed in a case page goes to the Dashboard's own reply route."""

    CASE = "sco_" + "A" * 10

    def test_a_reply_is_sent_once_the_way_stripe_stores_it(self):
        p = Panel()
        try:
            status, rec = p.api("POST", "reply", {"a": 0, "case": self.CASE,
                                                  "text": "Hello.\n\nStill waiting.\n"})
            self.assertEqual(status, 200, rec)
            self.assertTrue(rec["sent"])
            self.assertEqual(rec["status"], 404)       # the fake has no such case: shown as is
            posts = p.wire.sent("POST")
            self.assertEqual(len(posts), 1)
            self.assertEqual(posts[0][1],
                             "/ajax/support/copilot/support_conversations/" + self.CASE)
            self.assertEqual(urllib.parse.parse_qs(posts[0][2].decode()),
                             {"message": ["Hello. ¶ Still waiting."]})
        finally:
            p.close()

    def test_an_empty_reply_or_no_case_sends_nothing(self):
        p = Panel()
        try:
            for body in ({"a": 0, "case": self.CASE, "text": " \n "},
                         {"a": 0, "case": "", "text": "Hello"}):
                status, err = p.api("POST", "reply", body)
                self.assertEqual(status, 422, (body, err))
            self.assertEqual(p.wire.calls, [])
        finally:
            p.close()


class TestWrites(unittest.TestCase):
    def setUp(self):
        self.p = Panel()

    def tearDown(self):
        self.p.close()

    def write(self, args=None, **more):
        return self.p.api("POST", "write", dict({
            "a": 0, "id": "POST /v1/account", "args": args or {"business_dba": "New name"}},
            **more))

    def test_a_write_lands_in_the_register(self):
        status, rec = self.write()
        self.assertEqual((status, rec["sent"], rec["status"]), (200, True, 200))
        self.assertEqual(len(self.p.wire.sent("POST")), 1)
        _, ch = self.p.api("GET", "changes")
        self.assertEqual([(w["id"], w["status"]) for w in ch["writes"]],
                         [("POST /v1/account", 200)])

    def test_the_same_values_ask_before_going_twice(self):
        self.write()
        status, rec = self.write()
        self.assertEqual((status, rec["sent"], rec["repeat"]["state"]), (200, False, "sent"))
        self.assertIn("Stripe took it", rec["repeat"]["says"])
        self.assertEqual(len(self.p.wire.sent("POST")), 1)
        # "again" has to be the JSON true, not something truthy
        self.assertFalse(self.write(again="yes")[1]["sent"])
        status, rec = self.write(again=True)
        self.assertEqual((status, rec["sent"]), (200, True))
        self.assertEqual(len(self.p.wire.sent("POST")), 2)
        self.assertTrue(self.write({"business_dba": "Another"})[1]["sent"])     # other values go

    def test_a_send_is_watched_and_stopped_by_its_name(self):
        self.p.wire.post_fails = "timeout"      # each attempt fails at once, then waits to retry
        got = {}
        t = threading.Thread(target=lambda: got.update(r=self.write(op="send-1")))
        t0 = time.monotonic()
        t.start()
        seen = {"done": True}
        while seen.get("done") or not seen.get("left"):
            _, seen = self.p.api("GET", "sending?op=send-1")
            self.assertLess(time.monotonic() - t0, 5)
            time.sleep(0.01)
        self.assertEqual((seen["attempt"], seen["of"], seen["stage"]), (1, 3, 1))
        status, stop = self.p.api("POST", "cancel", {"op": "send-1"})
        self.assertEqual((status, stop), (200, {"done": False, "left": True}))
        t.join(5)
        self.assertLess(time.monotonic() - t0, 1.2)             # it did not wait to try again
        status, err = got["r"]
        self.assertEqual((status, err.get("stopped")), (409, True))
        self.assertEqual(len(self.p.wire.sent("POST")), 1)      # one attempt, no second
        self.assertEqual(self.p.api("GET", "sending?op=send-1")[1], {"done": True})
        self.assertEqual(self.p.api("POST", "cancel", {"op": "send-1"})[1],
                         {"done": True, "left": True})
        # what it left behind may have arrived: the next press asks
        self.p.wire.post_fails = ""
        _, rec = self.write()
        self.assertEqual((rec["sent"], rec["repeat"]["state"]), (False, "unknown"))

    def test_a_stop_that_comes_first_sends_nothing(self):
        self.assertEqual(self.p.api("POST", "cancel", {"op": "send-2"})[1],
                         {"done": False, "left": False})
        status, err = self.write(op="send-2")
        self.assertEqual((status, err.get("stopped")), (409, True))
        self.assertEqual(self.p.wire.sent("POST"), [])
        self.assertEqual(self.write(op="send-3")[1]["sent"], True)      # only that one

    def test_a_write_that_never_answers_is_a_502(self):
        self.p.wire.post_fails = "timeout"
        status, err = self.write()
        self.assertEqual(status, 502)
        self.assertNotIn("unsure", err)
        _, ch = self.p.api("GET", "changes")
        self.assertEqual(ch["writes"][-1]["status"], 0)
        # nobody knows whether it arrived: the same thing pressed again asks first
        _, rec = self.write()
        self.assertEqual((rec["sent"], rec["repeat"]["state"]), (False, "unknown"))


class TestVerifiedMutations(unittest.TestCase):
    """A hand-verified gateway mutation through the panel's own endpoints: the
    form, its checked document, one send. Any other mutation goes as captured."""

    def setUp(self):
        import test_verified as tv
        self.tv = tv
        self.p = Panel()
        self.wire = tv.GatewayWire()
        self.p.engine.tr._wire = self.wire

    def tearDown(self):
        self.p.close()

    def test_the_form_sends_the_checked_document_once(self):
        q = urllib.parse.urlencode({"a": 0, "id": self.tv.ACK_ROUTE, "args": "{}"})
        status, node = self.p.api("GET", "node?" + q)
        self.assertEqual(status, 200)
        self.assertEqual(node["form"]["verified"]["op"], self.tv.ACK)
        self.assertEqual({f["n"] for f in node["form"]["fields"]}, {"id", "action", "reason"})
        args = {"id": "hi_x", "action": "dont_show_again"}
        status, prev = self.p.api("POST", "preview", {"a": 0, "id": self.tv.ACK_ROUTE, "args": args})
        self.assertEqual(status, 200)
        req = prev["request"]
        self.assertEqual(req["documentSource"], "verified")
        self.assertTrue(req["document"].lstrip().startswith("mutation " + self.tv.ACK))
        # the literal that separates live from sandbox is shown; the secrets are not
        self.assertEqual(req["headers"]["Authorization"], "STRIPE-V2-SIG")
        for h in ("Cookie", "Session-Key", "x-stripe-csrf-token"):
            self.assertEqual(req["headers"][h], "<redacted>", h)
        self.assertEqual(self.wire.mutations(), [], "a preview sends nothing")
        status, rec = self.p.api("POST", "write", {"a": 0, "id": self.tv.ACK_ROUTE, "args": args})
        self.assertEqual((status, rec["ok"]), (200, True))
        self.assertEqual(len(self.wire.mutations()), 1)

    def test_an_unlisted_mutation_is_sent_as_captured(self):
        status, prev = self.p.api("POST", "preview", {"a": 0, "id": self.tv.UNLISTED, "args": {}})
        self.assertEqual(status, 200)
        self.assertTrue(prev["sendable"], prev.get("why"))
        self.assertEqual(prev["request"]["documentSource"], "captured")
        self.assertEqual(self.wire.mutations(), [])

if __name__ == "__main__":
    unittest.main(verbosity=1)
