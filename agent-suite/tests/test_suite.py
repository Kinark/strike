"""Deterministic tests for the agent suite: catalog, call construction, gates,
defusal. No wire, no session — the catalog is the only input.

Run:  python3 -I agent-suite/tests/test_suite.py
"""
from __future__ import annotations

import email.parser
import email.policy
import io
import json
import os
import stat
import sys
import tempfile
import threading
import time
import types
import unittest
import urllib.error
from unittest import mock
from pathlib import Path
from urllib.parse import quote

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from strike import catalog as cat_mod
from strike import transport as tr_mod
from strike import call_builder as cb_mod
from strike import semantic as sem_mod
from strike import upload as up_mod
from strike import fetcher as fetcher_mod
from strike import session as sess_mod


def _no_browser(*_a, **_k):
    raise AssertionError("a test reached for the real browser session")


# a fake that stops faking must fail here, never reach Firefox or the network
fetcher_mod.firefox_cookie_sets = fetcher_mod.safari_cookie_sets = _no_browser
fetcher_mod.preloaded = _no_browser
import _guard  # noqa: E402,F401 — the rest of the guard: Keychain, Chromium, the login page, identity.json

CFG_RO = {"account_id": "acct_TEST", "allow_writes": False,
          "stripe_version_v1": "2025-06-30.basil",
          "stripe_version_gateway": "2026-12-02-19.internal"}


class _NoWire:
    """A transport that records what would be sent and returns canned answers."""

    def __init__(self, status=200, body=None):
        self.calls: list[dict] = []
        self.status = status
        self.body = body if body is not None else {"ok": True}

    def call(self, method, path, cls, body=None, opname=None, form=True, **kw):
        self.calls.append({"method": method, "path": path, "cls": cls,
                           "body": body, "opname": opname, "form": form, **kw})
        res = {"status": self.status, "ms": 1,
               "liveness": tr_mod.liveness(self.body),
               "json": self.body}
        return res

    def _headers(self, cls, sess=None, opname=None):
        return {"Authorization": "Bearer <session key>", "Cookie": "<cookie>"}

    def _sess(self):
        return None


class TestCatalog(unittest.TestCase):
    def setUp(self):
        self.cat = cat_mod.Catalog()

    def test_counts(self):
        self.assertEqual(self.cat.meta["endpoints"], 5219)
        self.assertEqual(self.cat.meta["groups"], 446)
        self.assertEqual(self.cat.meta["byTransport"]["gateway"], 1696)

    def test_by_op_name(self):
        rid = self.cat.resolve("AccountStatusQuery")
        self.assertTrue(rid.startswith("POST /graphql"))
        self.assertIn("name=AccountStatusQuery", rid)

    def test_dup_op_prefers_live(self):
        """The 4 ops that exist on both /graphql and /graphql/multiregion: the
        op index picks the non-route-assumed (live-proven) row."""
        rid = self.cat.resolve("OrgOverviewQuery")
        rec = self.cat.full(rid)
        self.assertFalse(rec["routeAssumed"])

    def test_full_record(self):
        rec = self.cat.full("GET /v1/account")
        self.assertEqual(rec["m"], "GET")
        self.assertIn("returns", rec)
        self.assertEqual(rec["capture"], "seen 8/13")

    def test_search_filters(self):
        res = self.cat.search("charges", transport="v1", limit=50)
        self.assertGreater(res["total"], 0)
        for r in res["rows"]:
            self.assertEqual(r["t"], "v1")
        res2 = self.cat.search("charges", write=True, limit=50)
        for r in res2["rows"]:
            self.assertTrue(r["w"])

    def test_search_kind_prefix(self):
        res = self.cat.search("pay", kind="GraphQL mutation", limit=50)
        for r in res["rows"]:
            self.assertTrue(r["kind"].startswith("GraphQL mutation"))

    def test_quarantine_flags(self):
        sess_rows = [r for r in self.cat.rows if r.get("sess")]
        self.assertEqual(len(sess_rows), 12)
        ids = {r["id"] for r in sess_rows}
        self.assertIn("DELETE /ajax/sessions", ids)
        self.assertIn("POST /ajax/invalidate_session", ids)

    def test_get_bad_route(self):
        with self.assertRaises(cat_mod.NotFound):
            self.cat.resolve("GET /v1/does_not_exist")

    def test_write_flag(self):
        rec = self.cat.light("GET /v1/charges")
        self.assertFalse(rec["w"])
        rec = self.cat.light("POST /ajax/acc_deactivation_reason")
        self.assertTrue(rec["w"])


def _mini_catalog(d: str, recs: list[dict], size_note=None) -> None:
    """A two-file catalog the way the build writes it: records, then index."""
    lines, offsets, pos = b"", {}, 0
    for r in recs:
        ln = (json.dumps(r) + "\n").encode()
        offsets[r["id"]] = [pos, len(ln)]
        lines += ln
        pos += len(ln)
    meta = {"linesBytes": len(lines) if size_note is None else size_note}
    idx = {"meta": meta, "rows": [{"id": r["id"]} for r in recs],
           "offsets": offsets, "opIndex": {}, "groups": []}
    for name, data in (("catalog.jsonl", lines), ("index.json", json.dumps(idx).encode())):
        tmp = os.path.join(d, name + ".tmp")
        with open(tmp, "wb") as fh:
            fh.write(data)
        os.replace(tmp, os.path.join(d, name))


class TestCatalogSnapshot(unittest.TestCase):
    """A server keeps reading the build it booted with (2026-12-14: a rebuild
    under a running server sent every later offset mid-line)."""

    OLD = [{"id": "GET /a", "v": 1}, {"id": "GET /b", "v": 1}]
    NEW = [{"id": "GET /a", "v": 2, "pad": "x" * 40}, {"id": "GET /b", "v": 2}]

    def setUp(self):
        self.d = tempfile.mkdtemp()
        _mini_catalog(self.d, self.OLD)
        self.cat = cat_mod.Catalog(self.d)
        self.addCleanup(self.cat.close)

    def test_a_rebuild_does_not_reach_a_running_reader(self):
        _mini_catalog(self.d, self.NEW)      # every offset after /a moved
        self.assertEqual(self.cat.full("GET /b"), {"id": "GET /b", "v": 1})
        fresh = cat_mod.Catalog(self.d)
        self.addCleanup(fresh.close)
        self.assertEqual(fresh.full("GET /b")["v"], 2)

    def test_an_in_place_rewrite_is_named_not_misread(self):
        with open(os.path.join(self.d, "catalog.jsonl"), "r+b") as fh:
            fh.write(b'{"id": "GET /z", "v": 9}\n' * 3)
        with self.assertRaises(cat_mod.Stale) as cm:
            self.cat.full("GET /b")
        self.assertIn("reconnect", str(cm.exception))

    def test_a_build_caught_between_its_renames_refuses_to_load(self):
        d = tempfile.mkdtemp()
        _mini_catalog(d, self.OLD, size_note=10_000)
        with self.assertRaises(cat_mod.Stale):
            cat_mod.Catalog(d)

    def test_threads_read_records_concurrently(self):
        import threading
        cat = cat_mod.Catalog()
        self.addCleanup(cat.close)
        ids = [r["id"] for r in cat.rows[::40]]
        bad: list[str] = []

        def read():
            for rid in ids:
                if cat.full(rid)["id"] != rid:
                    bad.append(rid)
        ts = [threading.Thread(target=read) for _ in range(8)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        self.assertEqual(bad, [])


class TestDefusal(unittest.TestCase):
    def test_defused_query_keeps_signature(self):
        ex = json.dumps({"query": "mutation AcceptInviteMutation($orgId: String!) { v2AcceptInvite { success } }"})
        q = cb_mod.defused_query(ex, "AcceptInviteMutation")
        self.assertTrue(q.startswith("mutation AcceptInviteMutation($orgId: String!) {"))
        self.assertIn("__typename", q)
        self.assertNotIn("v2AcceptInvite", q.replace("mutation AcceptInviteMutation", ""))

    def test_defused_query_no_example(self):
        q = cb_mod.defused_query(None, "SomeMutation")
        self.assertEqual(q, "mutation SomeMutation { __typename }")

    def test_defusal_never_selects_fields(self):
        ex = json.dumps({"query": "query Q { a b c }"})
        # queries aren't defused; the defused_query helper only fires for
        # mutations — verify it handles a query-shaped example by still
        # stripping the selection set (defense in depth: it is only ever
        # called with mutations)
        q = cb_mod.defused_query(ex, "Q")
        self.assertIn("__typename", q)
        self.assertNotIn("{ a b c }", q)


class TestGates(unittest.TestCase):
    def setUp(self):
        self.cat = cat_mod.Catalog()
        self.t = _NoWire()
        self.builder = cb_mod.CallBuilder(self.cat, self.t, CFG_RO)

    def test_write_refused_readonly(self):
        with self.assertRaises(tr_mod.Refused) as cm:
            self.builder.build("POST /ajax/acc_deactivation_reason")
        self.assertIn("read-only", str(cm.exception))

    def test_session_surface_quarantined(self):
        with self.assertRaises(tr_mod.Refused) as cm:
            self.builder.build("GET /ajax/sessions/login_as_session_role")
        self.assertIn("session surface", str(cm.exception))

    def test_third_party_refused(self):
        with self.assertRaises(tr_mod.Refused) as cm:
            self.builder.build("POST /api/381/store/")
        self.assertIn("third-party", str(cm.exception))

    def test_missing_path_param(self):
        with self.assertRaises(tr_mod.Refused) as cm:
            self.builder.build("GET /v1/account/capabilities/{capability}")
        self.assertIn("no value", str(cm.exception))

    def test_dashboard_page_refused(self):
        with self.assertRaises(tr_mod.Refused) as cm:
            self.builder.build("GET /login")
        self.assertIn("not callable", str(cm.exception))

    def test_get_with_args(self):
        res = self.builder.build("GET /v1/charges", args={"limit": 3})
        self.assertEqual(self.t.calls[0]["path"], "/v1/charges?limit=3")

    def test_get_placeholder_encoded(self):
        res = self.builder.build("GET /v1/account/capabilities/{capability}", args={"capability": "a b"})
        self.assertEqual(self.t.calls[0]["path"], "/v1/account/capabilities/a%20b")

    def test_mutation_document_refused(self):
        cfg = dict(CFG_RO, allow_writes=True)
        b = cb_mod.CallBuilder(self.cat, self.t, cfg)
        with self.assertRaises(tr_mod.Refused) as cm:
            b.build("AcceptInviteMutation", document="mutation X { a }", dry_run=True)
        self.assertIn("never sent a document", str(cm.exception))

    def test_mutation_defused_preview(self):
        cfg = dict(CFG_RO, allow_writes=True)
        b = cb_mod.CallBuilder(self.cat, self.t, cfg)
        res = b.build("AcceptInviteMutation", dry_run=True)
        doc = res["request"]["document"]
        self.assertIn("__typename", doc)
        self.assertNotIn("v2AcceptInvite", doc)
        self.assertEqual(res["request"]["documentSource"], "defused")

    def test_write_needs_confirm_even_with_optin(self):
        cfg = dict(CFG_RO, allow_writes=True)
        b = cb_mod.CallBuilder(self.cat, self.t, cfg)
        with self.assertRaises(tr_mod.Refused) as cm:
            b.build("POST /ajax/acc_deactivation_reason")
        self.assertIn("dry_run=true", str(cm.exception))

    def test_write_dry_run_then_confirm(self):
        cfg = dict(CFG_RO, allow_writes=True)
        b = cb_mod.CallBuilder(self.cat, self.t, cfg)
        prev = b.build("POST /ajax/acc_deactivation_reason", args={"reason": "x"}, dry_run=True)
        self.assertEqual(len(self.t.calls), 0)  # nothing sent on dry run
        self.assertEqual(prev["request"]["body"], "reason=x")
        res = b.build("POST /ajax/acc_deactivation_reason", args={"reason": "x"}, confirm=True)
        self.assertEqual(len(self.t.calls), 1)
        self.assertEqual(self.t.calls[0]["method"], "POST")

    def test_gateway_v2context_injected(self):
        res = self.builder.build("AccountStatusQuery", dry_run=True)
        vars_ = res["request"]["variables"]
        self.assertEqual(vars_.get("v2Context", {}).get("id"), "acct_TEST")
        self.assertEqual(vars_.get("v2Context", {}).get("liveMode"), "FORCE_LIVE")

    def test_placeholder_substitution(self):
        res = self.builder.build("GetAccountListQuery", dry_run=True)
        vars_ = res["request"]["variables"]
        v2c = vars_.get("v2Context") or {}
        self.assertEqual(v2c.get("id"), "acct_TEST")
        self.assertNotIn("<ACCOUNT_ID>", json.dumps(vars_))


class TestSemantic(unittest.TestCase):
    """Natural-language search quality: the measured queries of 2026-12-12,
    locked as regression tests. If an edit to the index or scorer makes one of
    these fall out of its top-5, the test says which query regressed."""

    @classmethod
    def setUpClass(cls):
        cls.sem = sem_mod.Semantic()

    def _top(self, q, n=5):
        return [h["id"] for h in self.sem.search(q, limit=n)["rows"]]

    def test_get_paid_finds_payout_routes(self):
        top = self._top("how do I get paid")
        self.assertTrue(any("payout" in i.lower() for i in top), top)

    def test_webhooks_configured_finds_settings(self):
        top = self._top("where are webhooks configured")
        self.assertIn("GET /ajax/settings/webhooks/events", top, top)

    def test_chargeback_maps_to_dispute(self):
        top = self._top("chargeback evidence upload")
        self.assertTrue(any("dispute" in i for i in top), top)

    def test_delete_maps_to_expire(self):
        top = self._top("delete an api key")
        self.assertIn("POST /graphql/multiregion?name=V2ExpireApiKeySchemaMutation",
                      top, top)

    def test_kyc_maps_to_verification(self):
        top = self._top("kyc verification documents")
        self.assertTrue(any("verification" in i for i in top), top)

    def test_support_ticket_maps_to_support_case(self):
        # users say "ticket"; Stripe's routes say "case" — and the literal
        # token 'ticket' belongs to the add-funds surface
        top = self._top("open a support ticket")
        self.assertIn("POST /ajax/support/create_case", top, top)

    def test_plural_folding(self):
        # the corpus-built fold map must fold the doc side too: a plural user
        # word finds singular-token routes and vice versa
        self.assertIn("payout", self.sem.fold.get("payouts", ""))
        top = self._top("list all payouts", n=8)
        self.assertIn("GET /v1/payouts", top, top)

    def test_stopwords_dont_poison(self):
        top = self._top("list all payouts")
        self.assertTrue(any("payout" in i.lower() for i in top), top)

    def test_no_results_on_gibberish(self):
        r = self.sem.search("zzzz qwerty blorp")
        self.assertEqual(r["total"], 0)

    def test_explain_names_tokens(self):
        e = self.sem.explain("where are webhooks configured",
                             "GET /ajax/settings/webhooks/events")
        toks = [m["token"] for m in e["matched"]]
        self.assertIn("webhook", toks, e)

    def test_transport_finds_self(self):
        top = self._top("terminal reader registration")
        self.assertTrue(any("terminal" in i.lower() for i in top), top)



def _parts(body: bytes, ctype: str) -> list:
    """A multipart body parsed back by the stdlib's MIME parser."""
    msg = email.parser.BytesParser(policy=email.policy.HTTP).parsebytes(
        b"Content-Type: " + ctype.encode() + b"\r\n\r\n" + body)
    return [(p.get_param("name", header="content-disposition"),
             p.get_param("filename", header="content-disposition"),
             p.get_content_type(), p.get_payload(decode=True))
            for p in msg.iter_parts()]


class _Mgr:
    """A session manager with one fake session; refresh is a failure here."""

    def __init__(self):
        self.cfg = dict(CFG_RO)

    def current(self, wall=False):
        class S:
            cookie, uk, csrf = "c", "uk", "t"
        return S()

    def refresh(self, reason=""):
        raise AssertionError("no refresh expected")


class _RecTransport(tr_mod.Transport):
    """The real transport down to the socket: _wire records and answers."""

    def __init__(self, answers):
        super().__init__(_Mgr(), rate_rps=0)
        self.answers = list(answers)
        self.sent: list[dict] = []

    def _wire(self, method, path, cls, s, data, headers, base=tr_mod.BASE):
        self.sent.append({"url": base + path, "data": data, "headers": headers})
        a = self.answers.pop(0)
        if isinstance(a, BaseException):
            raise a
        return a


class TestUpload(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.pdf = os.path.join(self.dir.name, 'proof "of"\naddress.pdf')
        with open(self.pdf, "wb") as fh:
            fh.write(b"%PDF-1.4 body\r\n--strike-not-a-boundary\r\n\x00\xff")
        self.cat = cat_mod.Catalog()
        self.t = _NoWire()
        self.b = cb_mod.CallBuilder(self.cat, self.t, dict(CFG_RO, allow_writes=True))

    def tearDown(self):
        self.dir.cleanup()

    def test_catalog_marks_the_one_multipart_route(self):
        rows = [r for r in self.cat.rows if r.get("enc") == "multipart"]
        self.assertEqual([r["id"] for r in rows], ["POST /v1/files"])
        self.assertEqual(rows[0]["host"], "files.stripe.com")
        self.assertFalse(rows[0]["tp"])
        self.assertTrue(rows[0]["w"])

    def test_encode_round_trips_bytes_and_names(self):
        u = up_mod.load("file", self.pdf)
        body, ctype = up_mod.encode(up_mod.fields({"purpose": "account_requirement",
                                                   "file_link_data": {"create": True}}), [u])
        parts = _parts(body, ctype)
        self.assertEqual([p[0] for p in parts], ["purpose", "file_link_data[create]", "file"])
        self.assertEqual(parts[0][3], b"account_requirement")
        self.assertEqual(parts[1][3], b"true")
        self.assertEqual(parts[2][2], "application/pdf")
        self.assertEqual(parts[2][3], u.data)              # the exact bytes
        # a quote or a newline in a filename cannot break out of the header
        self.assertNotIn(b'"of"', body.split(u.data)[0])
        self.assertNotIn(b"\naddress", body.split(u.data)[0])

    def test_load_refuses_what_it_cannot_send(self):
        os.mkfifo(os.path.join(self.dir.name, "fifo"))
        empty = os.path.join(self.dir.name, "empty")
        open(empty, "wb").close()
        for bad in ("relative.pdf", self.dir.name, os.path.join(self.dir.name, "fifo"),
                    empty, os.path.join(self.dir.name, "missing")):
            with self.assertRaises(up_mod.UploadError, msg=bad):
                up_mod.load("file", bad)       # the FIFO must not hang open()

    def test_preview_shows_digest_never_bytes(self):
        res = self.b.build("POST /v1/files", args={"purpose": "account_requirement"},
                           files={"file": self.pdf}, dry_run=True)
        self.assertEqual(self.t.calls, [])
        req = res["request"]
        self.assertEqual(req["url"], "https://files.stripe.com/v1/files")
        self.assertEqual(req["files"][0]["size"], os.path.getsize(self.pdf))
        self.assertEqual(len(req["files"][0]["sha256"]), 64)
        self.assertNotIn("PDF-1.4", json.dumps(req))

    def test_confirm_sends_to_files_host_with_parts(self):
        self.b.build("POST /v1/files", args={"purpose": "dispute_evidence"},
                     files={"file": self.pdf}, confirm=True)
        (c,) = self.t.calls
        self.assertEqual((c["method"], c["path"], c["host"]),
                         ("POST", "/v1/files", "files.stripe.com"))
        self.assertEqual(list(c["files"]), ["file"])
        self.assertEqual(c["body"], {"purpose": "dispute_evidence"})

    def test_file_parts_are_checked(self):
        with self.assertRaises(tr_mod.Refused) as cm:      # the required part
            self.b.build("POST /v1/files", args={"purpose": "x"}, dry_run=True)
        self.assertIn('files={"file"', str(cm.exception))
        with self.assertRaises(tr_mod.Refused):            # files on a form route
            self.b.build("POST /v1/account", files={"file": self.pdf}, dry_run=True)
        with self.assertRaises(tr_mod.Refused):            # a part the route has not
            self.b.build("POST /v1/files", files={"file": self.pdf, "x": self.pdf},
                         dry_run=True)
        with self.assertRaises(tr_mod.Refused):            # bytes are not an argument
            self.b.build("POST /v1/files", args={"file": "abc"}, files={"file": self.pdf},
                         dry_run=True)

    def test_files_only_with_writes_opted_in(self):
        b = cb_mod.CallBuilder(self.cat, self.t, CFG_RO)
        with self.assertRaises(tr_mod.Refused):
            b.build("POST /v1/files", files={"file": self.pdf}, dry_run=True)

    def test_transport_allowlists_hosts(self):
        t = _RecTransport([])
        with self.assertRaises(tr_mod.Refused):
            t.call("GET", "/v1/files", "v1", host="files.example.com")
        self.assertEqual(t.sent, [])

    def test_transport_sends_multipart_with_v1_auth(self):
        t = _RecTransport([(200, b'{"id": "file_1", "livemode": true}')])
        files = {"file": up_mod.load("file", self.pdf)}
        with t.armed("POST", "/v1/files", {"purpose": "x"}, files):
            res = t.call("POST", "/v1/files", "v1", body={"purpose": "x"},
                         files=files, host="files.stripe.com")
        self.assertEqual(res["status"], 200)
        (s,) = t.sent
        self.assertEqual(s["url"], "https://files.stripe.com/v1/files")
        self.assertTrue(s["headers"]["Content-Type"].startswith("multipart/form-data; boundary="))
        self.assertEqual(s["headers"]["Authorization"], "Bearer uk")
        self.assertIn("x-stripe-csrf-token", s["headers"])

    def test_upload_never_resent(self):
        def err(code):
            return urllib.error.HTTPError("u", code, "x", {}, io.BytesIO(b"{}"))
        u = up_mod.load("file", self.pdf)
        t = _RecTransport([err(502), (200, b"{}")])
        with t.armed("POST", "/v1/files", None, {"file": u}):
            res = t.call("POST", "/v1/files", "v1", files={"file": u}, host="files.stripe.com")
        self.assertEqual((res["status"], len(t.sent)), (502, 1))   # one send, 502 shown
        t = _RecTransport([TimeoutError("slow"), (200, b"{}")])
        with self.assertRaises(tr_mod.TransportError) as cm, \
                t.armed("POST", "/v1/files", None, {"file": u}):
            t.call("POST", "/v1/files", "v1", files={"file": u}, host="files.stripe.com")
        self.assertEqual(len(t.sent), 1)
        self.assertIn("GET /v1/files", str(cm.exception))
        t = _RecTransport([err(502), (200, b"{}")])                  # a read still retries
        self.assertEqual(t.call("GET", "/v1/files", "v1")["status"], 200)
        self.assertEqual(len(t.sent), 2)

    @mock.patch.object(tr_mod.time, "sleep", lambda s: None)
    def test_a_write_is_sent_once(self):
        # a 5xx or a timeout does not say whether a write landed: one send,
        # and the caller is told it may have
        t = _RecTransport([_http_err(502), (200, b"{}")])
        with t.armed("POST", "/v1/account", {"a": "1"}):
            res = t.call("POST", "/v1/account", "v1", body={"a": "1"})
        self.assertEqual((res["status"], len(t.sent)), (502, 1))
        self.assertIn("may have landed", res["unsure"])
        self.assertNotIn("GET /v1/files", res["unsure"])
        t = _RecTransport([TimeoutError("slow"), (200, b"{}")])
        with self.assertRaises(tr_mod.TransportError) as cm, \
                t.armed("POST", "/v1/account", {"a": "1"}):
            t.call("POST", "/v1/account", "v1", body={"a": "1"})
        self.assertEqual(len(t.sent), 1)
        self.assertTrue(cm.exception.unsure)
        self.assertIn("may have landed", str(cm.exception))
        # a 401 was refused before it was processed: sent again, fresh session
        t = _RecTransport([_http_err(401), (200, b"{}")])

        class Fresh(_Mgr):
            def refresh(self, reason="", stale=None):
                return self.current()
        t.mgr = Fresh()
        with t.armed("POST", "/v1/account", {"a": "1"}):
            res = t.call("POST", "/v1/account", "v1", body={"a": "1"})
        self.assertEqual((res["status"], len(t.sent)), (200, 2))
        self.assertNotIn("unsure", res)
        # a read is never unsure, and still retries
        t = _RecTransport([_http_err(503), (200, b"{}")])
        res = t.call("GET", "/v1/account", "v1")
        self.assertEqual((res["status"], len(t.sent)), (200, 2))
        t = _RecTransport([TimeoutError("slow")] * 3)
        with self.assertRaises(tr_mod.TransportError) as cm:
            t.call("GET", "/v1/account", "v1")
        self.assertFalse(cm.exception.unsure)
        # a gateway query is a read, however it travels
        doc = "query Q { a }"
        t = _RecTransport([_http_err(502), (200, b'{"data": {}}')])
        res = t.call("POST", "/graphql?name=Q", "gateway", body={"query": doc}, form=False)
        self.assertEqual((res["status"], len(t.sent)), (200, 2))


def _http_err(code, headers=None):
    return urllib.error.HTTPError("u", code, "x", headers or {}, io.BytesIO(b"{}"))


class TestClockAnd429(unittest.TestCase):
    def test_a_read_waits_out_a_429_and_retries(self):
        t = _RecTransport([_http_err(429, {"Retry-After": "0"}), (200, b'{"ok": true}')])
        self.assertEqual(t.call("GET", "/v1/balance", "v1")["status"], 200)
        self.assertEqual(len(t.sent), 2)

    def test_a_write_is_never_resent_after_a_429(self):
        t = _RecTransport([_http_err(429, {"Retry-After": "0"}), (200, b"{}")])
        with t.armed("POST", "/v1/account", {"a": "1"}):
            res = t.call("POST", "/v1/account", "v1", body={"a": "1"})
        self.assertEqual((res["status"], len(t.sent)), (429, 1))

    def test_retry_after_is_read_and_capped(self):
        self.assertEqual(tr_mod.retry_after({"Retry-After": "2"}), 2.0)
        self.assertEqual(tr_mod.retry_after({"Retry-After": "86400"}), tr_mod.RETRY_AFTER_CAP_S)
        self.assertIsNone(tr_mod.retry_after({"Retry-After": "soon"}))
        self.assertIsNone(tr_mod.retry_after({}))
        when = time.strftime("%a, %d %b %Y %H:%M:%S GMT", time.gmtime(time.time() + 30))
        self.assertTrue(25 <= tr_mod.retry_after({"Retry-After": when}) <= 31)

    def test_one_clock_per_rate_for_every_transport(self):
        self.assertIs(tr_mod.pacer(3.0), tr_mod.pacer(3.0))
        a = tr_mod.Transport(_Mgr(), rate_rps=3.0)
        b = tr_mod.Transport(_Mgr(), rate_rps=3.0)
        self.assertIs(a._pacer, b._pacer)
        self.assertIsNone(tr_mod.Transport(_Mgr(), rate_rps=0)._pacer)

    def test_interactive_calls_go_ahead_of_background(self):
        clock = tr_mod.Pacer(20.0)            # 50 ms slots
        order: list[str] = []
        clock.wait()                          # the clock is now busy for one slot
        bg = threading.Thread(target=lambda: (clock.wait(background=True), order.append("bg")))
        bg.start()
        time.sleep(0.005)
        for _ in range(3):                    # three clicks arrive after the scan
            clock.wait()
            order.append("fg")
        bg.join(2)
        self.assertEqual(order, ["fg", "fg", "fg", "bg"])

    def test_a_pause_holds_every_caller(self):
        clock = tr_mod.Pacer(1000.0)
        clock.pause(0.15)
        t0 = time.monotonic()
        clock.wait()
        self.assertGreaterEqual(time.monotonic() - t0, 0.14)

    def test_route_headers_reach_the_wire_and_the_preview(self):
        t = _RecTransport([(200, b"{}")])
        b = cb_mod.CallBuilder(cat_mod.Catalog(), t, CFG_RO)
        beta = {"Stripe-Version": "2025-06-30.basil;account_status_banner_beta=v1"}
        pre = b.build("GET /v1/risk/ui/account_status_banner", dry_run=True, headers=beta)
        self.assertEqual(pre["request"]["headers"]["Stripe-Version"], beta["Stripe-Version"])
        b.build("GET /v1/risk/ui/account_status_banner", headers=beta)
        self.assertEqual(t.sent[0]["headers"]["Stripe-Version"], beta["Stripe-Version"])


class TestUserDocuments(unittest.TestCase):
    QUERY = next(r["id"] for r in cat_mod.Catalog().rows
                 if r["t"] == "gateway" and not r["w"] and r["gwop"])

    def test_a_query_route_never_forwards_a_mutation(self):
        t = _RecTransport([(200, b"{}")])
        b = cb_mod.CallBuilder(cat_mod.Catalog(), t, dict(CFG_RO, allow_writes=True))
        for doc in ("mutation M { deleteThing(id: 1) { id } }",
                    "query Q { a } mutation M { b }", "{ unbalanced"):
            with self.assertRaises(tr_mod.Refused, msg=doc):
                b.build(self.QUERY, document=doc)
        # and the transport refuses it on its own, whoever builds the body
        with self.assertRaises(tr_mod.Refused):
            t.call("POST", "/graphql", "gateway", form=False,
                   body={"query": "mutation M { deleteThing { id } }"})
        self.assertEqual(t.sent, [])
        b.build(self.QUERY, document="query Q { viewer { id } }")
        self.assertEqual(len(t.sent), 1)


class TestWrongUser(unittest.TestCase):
    """A browser logged in as someone else is a config question, not a dead
    login: say which setting, and do not hold the caller behind a wall."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.cfg = {"account_id": "acct_TEST", "expected_email": "a@example.com",
                    "session": {"browser": "firefox", "dir": self.dir.name + "/s", "name": "t"},
                    "login_wall_timeout_s": 1,
                    "source": str(Path.home() / ".config/strike/config.json")}

    def tearDown(self):
        self.dir.cleanup()

    def fetcher(self, *users):
        # the real module's names and errors, with a fake browser and Stripe
        f = types.SimpleNamespace(**vars(sess_mod._fetcher_mod))
        f.cookie_sets = lambda browser: [(f"profile{i}", [("k", "v")])
                                         for i in range(len(users))]
        answers = list(users)

        def preloaded(cookie, account=None):
            email = answers.pop(0)
            if email is f.Fail:
                raise f.Fail("403")
            return {"user": {"email": email} if email else {},
                    "session_api_key": "k", "csrf_token": "t"}
        f.preloaded = preloaded
        return f

    def test_another_user_names_the_setting_and_skips_the_wall(self):
        mgr = sess_mod.SessionManager(self.cfg)
        mgr._login_wall = lambda e: (_ for _ in ()).throw(AssertionError("walled"))
        with mock.patch.object(sess_mod, "_panel_fetcher", lambda: self.fetcher("b@example.com")):
            with self.assertRaises(sess_mod.WrongUser) as cm:
                mgr.refresh("401")
        msg = str(cm.exception)
        self.assertIn("b@example.com", msg)                 # who IS logged in
        self.assertIn("expected_email", msg)                # the setting
        self.assertIn("~/.config/strike/config.json", msg)  # where it lives
        self.assertNotIn("a@example.com", msg)              # config values are not echoed
        self.assertNotIn(str(Path.home()), msg)

    def test_a_dead_login_still_walls(self):
        mgr = sess_mod.SessionManager(self.cfg)
        walled = []

        def wall(e):
            walled.append(str(e))
            raise sess_mod.SessionError("login wall timed out")
        mgr._login_wall = wall
        with mock.patch.object(sess_mod, "_panel_fetcher", lambda: self.fetcher("")):
            with self.assertRaises(sess_mod.SessionError) as cm:
                mgr.refresh("401")
        self.assertNotIsInstance(cm.exception, sess_mod.WrongUser)
        self.assertEqual(len(walled), 1)
        self.assertIn("nobody is logged in", walled[0])

    def test_the_expected_user_in_any_profile_wins(self):
        mgr = sess_mod.SessionManager(self.cfg)
        with mock.patch.object(sess_mod, "_panel_fetcher",
                               lambda: self.fetcher("b@example.com", "A@example.com")):
            self.assertEqual(mgr.refresh("401").email, "a@example.com")


class TestSessionSingleFlight(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        cfg = {"account_id": "acct_TEST", "expected_email": "a@example.com",
               "session": {"browser": "firefox", "dir": self.dir.name + "/s", "name": "t"},
               "login_wall_timeout_s": 1}
        self.mgr = sess_mod.SessionManager(cfg)
        self.fetches = 0

        def fetch():
            self.fetches += 1
            time.sleep(0.05)                  # long enough for every waiter to queue
            s = sess_mod.Session("c", f"uk{self.fetches}", "x", "a@example.com", "u",
                                 "acct_TEST", time.time())
            self.mgr._save(s)
            return s
        self.mgr._fetch = fetch

    def tearDown(self):
        self.dir.cleanup()

    def test_many_401s_are_one_refresh(self):
        first = self.mgr.current()
        got: list[str] = []
        threads = [threading.Thread(target=lambda: got.append(
            self.mgr.refresh("401", stale=first).uk)) for _ in range(6)]
        for th in threads:
            th.start()
        for th in threads:
            th.join(5)
        self.assertEqual(self.fetches, 2)     # the first session, then one refresh
        self.assertEqual(set(got), {"uk2"})

    def test_an_explicit_refresh_always_fetches(self):
        self.mgr.current()
        self.mgr.refresh("asked")
        self.assertEqual(self.fetches, 2)

    def test_the_lock_and_the_dir_are_private(self):
        self.mgr.current()
        d = Path(self.dir.name) / "s"
        self.assertEqual(stat.S_IMODE(d.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE((d / "t.lock").stat().st_mode), 0o600)


class TestLiveness(unittest.TestCase):
    def test_live(self):
        self.assertEqual(tr_mod.liveness({"livemode": True}), "live")
        self.assertEqual(tr_mod.liveness({"data": {"w": "wksp_abc"}}), "live")

    def test_test(self):
        self.assertEqual(tr_mod.liveness({"livemode": False}), "test")
        self.assertEqual(tr_mod.liveness({"data": {"w": "wksp_test_abc"}}), "test")

    def test_unknown(self):
        self.assertEqual(tr_mod.liveness({"data": {}}), "")
        self.assertEqual(tr_mod.liveness({}), "")
        self.assertEqual(tr_mod.liveness({"object": "list", "data": []}), "")

    def test_v1_list_speaks_through_its_items(self):
        # a v1 list envelope carries no livemode; its objects do (seen live
        # 2026-12-15: GET /v1/payouts read "no liveness marker")
        live = {"object": "list", "data": [{"id": "po_1", "livemode": True}]}
        self.assertEqual(tr_mod.liveness(live), "live")
        # a live list can hold test objects (the account's test API keys sit
        # beside its live ones): only an all-test list is the sandbox's
        mixed = {"object": "list", "data": [{"livemode": True}, {"livemode": False}]}
        self.assertEqual(tr_mod.liveness(mixed), "live")
        sandbox = {"object": "list", "data": [{"livemode": False}, {"livemode": False}]}
        self.assertEqual(tr_mod.liveness(sandbox), "test")


if __name__ == "__main__":
    unittest.main(verbosity=2)
