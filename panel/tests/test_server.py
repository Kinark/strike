#!/usr/bin/env python3
"""The panel server's own gates and endpoints, over real HTTP on a loopback
port, with the engine's wire replaced by the suite's recording fake: nothing
leaves the machine, no browser is read.

    python3 -I panel/tests/test_server.py

The engine itself is tested in agent-suite/tests/test_account.py; this file
covers what only the server does: who may talk to it, what it reads without
being asked (nothing), and that a closed review leaves nothing confirmable.
"""
from __future__ import annotations

import http.client
import json
import sys
import tempfile
import threading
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


def second_engine(first: eng.Engine, allow_writes: bool):
    """An engine for a second configured account, on its own fake wire."""
    cfg = dict(first.cfg, account_id=ACCT2)
    t = tr_mod.Transport(ta.FakeMgr(cfg), rate_rps=0, client="panel")
    wire = ta.PanelWire()
    wire.account = dict(wire.account, id=ACCT2, business_dba="Second")
    t._wire = wire
    return eng.Engine(cfg, {"id": ACCT2, "label": "Second"}, ta.CAT, ta.TREE,
                      allow_writes, transport=t), wire


class Panel:
    """A panel server on an ephemeral port with one fake-wired engine."""

    def __init__(self, allow_writes=False, two=False):
        self.engine, self.wire = ta.panel_engine(allow_writes)
        cfg = dict(self.engine.cfg)
        cfg["accounts"] = [{"id": ta.ACCT, "label": "Test"}]
        if two:
            cfg["accounts"].append({"id": ACCT2, "label": "Second"})
        app = srv.App(cfg, allow_writes)
        app.vault = vault.Vault(Path(tempfile.mkdtemp(prefix="panel-vault-")) / "details.json")
        app._engines[0] = self.engine
        if two:
            app._engines[1], self.wire2 = second_engine(self.engine, allow_writes)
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
               headers=None):
        q = urllib.parse.urlencode({"a": 0, "name": name, "args": json.dumps(args or {"purpose": "identity_document"})})
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Host": f"127.0.0.1:{self.port}", "X-Panel": "1", "Content-Type": ctype}
        h.update(headers or {})
        c.request("POST", "/api/upload?" + q, body=data, headers=h)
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
        self.assertFalse(st["writes"])
        self.assertEqual(st["accounts"], [{"ix": 0, "id": ta.ACCT, "label": "Test"}])
        for path in ("tree", "attention", "changes", "details", "search?q=payouts"):
            self.assertEqual(self.p.api("GET", path)[0], 200, path)
        self.assertEqual(self.p.wire.calls, [], "opening pages sends nothing")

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

    def test_read_only_refuses_a_confirm(self):
        status, prev = self.p.api("POST", "preview", {
            "a": 0, "id": "POST /v1/account", "args": {"business_dba": "New name"}})
        self.assertEqual(status, 200)
        self.assertFalse(prev["writesEnabled"])
        status, err = self.p.api("POST", "confirm", {"a": 0, "token": prev.get("token") or "x"})
        self.assertEqual(status, 403)
        self.assertIn("--allow-writes", err["error"])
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
                                   ("POST", "preview", {"a": 5, "id": "POST /v1/account"})):
            status, err = self.p.api(method, path, body)
            self.assertEqual(status, 400, (path, body))
        self.assertEqual(self.p.wire.calls + self.p.wire2.calls, [])


class TestUploads(unittest.TestCase):
    """A file picked in the page: raw bytes in, a preview that names them,
    one confirm that sends exactly those bytes once."""

    PDF = b"%PDF-1.4\n" + b"x" * 64

    def test_read_only_previews_and_refuses_to_send(self):
        p = Panel()
        try:
            status, prev = p.upload(self.PDF)
            self.assertEqual(status, 200, prev)
            self.assertEqual(prev["kind"], "upload")
            self.assertFalse(prev["sendable"])
            f = prev["request"]["files"][0]
            self.assertEqual((f["filename"], f["type"], f["size"]),
                             ("scan.pdf", "application/pdf", len(self.PDF)))
            self.assertEqual(f["sha256"], __import__("hashlib").sha256(self.PDF).hexdigest())
            self.assertNotIn("x" * 64, json.dumps(prev), "the preview never carries the bytes")
            status, _ = p.api("POST", "confirm", {"a": 0, "token": prev.get("token") or "x"})
            self.assertEqual(status, 403)
            self.assertEqual(p.wire.calls, [])
        finally:
            p.close()

    def test_a_confirmed_upload_sends_the_previewed_bytes_once(self):
        p = Panel(allow_writes=True)
        try:
            status, prev = p.upload(self.PDF, name="../../etc/passport.pdf")
            self.assertEqual(status, 200, prev)
            self.assertTrue(prev["sendable"], prev.get("why"))
            self.assertEqual(prev["request"]["files"][0]["filename"], "passport.pdf")
            status, rec = p.api("POST", "confirm", {"a": 0, "token": prev["token"]})
            self.assertEqual((status, rec["status"]), (200, 200), rec)
            self.assertEqual(len(p.wire.uploads), 1)
            base, ctype, body = p.wire.uploads[0]
            self.assertIn("files.stripe.com", base)
            self.assertTrue(ctype.startswith("multipart/form-data; boundary="))
            self.assertIn(self.PDF, body)
            self.assertIn(b'name="purpose"', body)
            self.assertEqual(p.api("POST", "confirm", {"a": 0, "token": prev["token"]})[0], 422)
            self.assertEqual(len(p.wire.uploads), 1, "sent once")
        finally:
            p.close()

    def test_a_second_pick_replaces_the_first(self):
        p = Panel(allow_writes=True)
        try:
            _, first = p.upload(self.PDF, name="a.pdf")
            _, second = p.upload(self.PDF + b"y", name="b.pdf")
            self.assertEqual(p.api("POST", "confirm", {"a": 0, "token": first["token"]})[0], 422,
                             "only the newest upload preview stays confirmable")
            self.assertEqual(p.api("POST", "confirm", {"a": 0, "token": second["token"]})[0], 200)
        finally:
            p.close()

    def test_bad_uploads_are_400_and_send_nothing(self):
        p = Panel(allow_writes=True)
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


class TestWrites(unittest.TestCase):
    def setUp(self):
        self.p = Panel(allow_writes=True)

    def tearDown(self):
        self.p.close()

    def preview(self):
        status, prev = self.p.api("POST", "preview", {
            "a": 0, "id": "POST /v1/account", "args": {"business_dba": "New name"}})
        self.assertEqual(status, 200)
        self.assertTrue(prev["sendable"], prev.get("why"))
        self.assertEqual(prev["target"], {})
        return prev

    def test_a_closed_review_leaves_nothing_confirmable(self):
        prev = self.preview()
        self.assertEqual(self.p.api("POST", "discard", {"a": 0, "token": prev["token"]}),
                         (200, {"discarded": True}))
        status, err = self.p.api("POST", "confirm", {"a": 0, "token": prev["token"]})
        self.assertEqual(status, 422)
        self.assertIn("review the request again", err["error"])
        self.assertEqual(self.p.wire.sent("POST"), [])

    def test_a_confirm_sends_once_and_lands_in_the_register(self):
        prev = self.preview()
        status, rec = self.p.api("POST", "confirm", {"a": 0, "token": prev["token"]})
        self.assertEqual((status, rec["status"], rec["unsure"]), (200, 200, ""))
        self.assertEqual(len(self.p.wire.sent("POST")), 1)
        self.assertEqual(self.p.api("POST", "confirm", {"a": 0, "token": prev["token"]})[0], 422)
        _, ch = self.p.api("GET", "changes")
        self.assertEqual([(w["id"], w["status"], w["unsure"]) for w in ch["writes"]],
                         [("POST /v1/account", 200, False)])

    def test_an_unsure_write_answers_502_with_unsure(self):
        prev = self.preview()
        self.p.wire.post_fails = "timeout"
        status, err = self.p.api("POST", "confirm", {"a": 0, "token": prev["token"]})
        self.assertEqual(status, 502)
        self.assertTrue(err["unsure"])
        self.assertEqual(len(self.p.wire.sent("POST")), 1, "sent once, never resent")
        _, ch = self.p.api("GET", "changes")
        self.assertTrue(ch["writes"][-1]["unsure"])


class TestVerifiedMutations(unittest.TestCase):
    """A hand-verified gateway mutation through the panel's own endpoints: the
    form, the carbon copy, one send; anything not on the list is never sendable."""

    def setUp(self):
        import test_verified as tv
        self.tv = tv
        self.p = Panel(allow_writes=True)
        self.wire = tv.GatewayWire()
        self.p.engine.tr._wire = self.wire

    def tearDown(self):
        self.p.close()

    def test_the_form_previews_the_checked_document_and_sends_it_once(self):
        q = urllib.parse.urlencode({"a": 0, "id": self.tv.ACK_ROUTE, "args": "{}"})
        status, node = self.p.api("GET", "node?" + q)
        self.assertEqual(status, 200)
        self.assertEqual(node["form"]["verified"]["op"], self.tv.ACK)
        self.assertEqual({f["n"] for f in node["form"]["fields"]}, {"id", "action", "reason"})
        status, prev = self.p.api("POST", "preview", {
            "a": 0, "id": self.tv.ACK_ROUTE, "args": {"id": "hi_x", "action": "dont_show_again"}})
        self.assertEqual(status, 200)
        self.assertTrue(prev["sendable"], prev.get("why"))
        req = prev["request"]
        self.assertEqual(req["documentSource"], "verified")
        self.assertTrue(req["document"].lstrip().startswith("mutation " + self.tv.ACK))
        # the literal that separates live from sandbox is shown; the secrets are not
        self.assertEqual(req["headers"]["Authorization"], "STRIPE-V2-SIG")
        for h in ("Cookie", "Session-Key", "x-stripe-csrf-token"):
            self.assertEqual(req["headers"][h], "<redacted>", h)
        self.assertEqual(prev["target"], {"id": "hi_x"}, "the id the confirm wants typed")
        self.assertEqual(self.wire.mutations(), [], "a preview sends nothing")
        status, rec = self.p.api("POST", "confirm", {"a": 0, "token": prev["token"]})
        self.assertEqual((status, rec["ok"]), (200, True))
        self.assertEqual(len(self.wire.mutations()), 1)
        self.assertEqual(self.p.api("POST", "confirm", {"a": 0, "token": prev["token"]})[0], 422)

    def test_an_unlisted_mutation_is_shown_and_never_sendable(self):
        status, prev = self.p.api("POST", "preview", {"a": 0, "id": self.tv.UNLISTED, "args": {}})
        self.assertEqual(status, 200)
        self.assertFalse(prev["sendable"])
        self.assertFalse(prev.get("token"))
        self.assertIn("verified list", prev["why"])
        self.assertEqual(self.wire.mutations(), [])


if __name__ == "__main__":
    unittest.main(verbosity=1)
