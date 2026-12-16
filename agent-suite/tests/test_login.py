"""A new user's first contact: no config file, a browser to read, a login to
wait for, an account to find. No wire, no real browser, Keychain or login
page: every store here is synthetic and every answer is faked.

    python3 -I agent-suite/tests/test_login.py
"""
from __future__ import annotations

import dataclasses
import hashlib
import io
import json
import os
import plistlib
import sqlite3
import stat
import struct
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import _guard  # noqa: E402,F401 — no real browser, Keychain, Stripe or identity.json

from strike import config as config_mod      # noqa: E402
from strike import fetcher as pf             # noqa: E402
from strike import session as sess_mod       # noqa: E402

sys.path.insert(0, str(HERE.parent / "mcp"))
import server as server_mod                  # noqa: E402

ACCT = "acct_" + "T" * 16
OTHER = "acct_" + "O" * 16


class _env:
    """Set (or, with "", unset) environment variables for a block."""

    def __init__(self, values: dict):
        self.values, self.saved = values, {}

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


class TmpCase(unittest.TestCase):
    def setUp(self):
        self._d = tempfile.TemporaryDirectory()
        self.tmp = Path(self._d.name)
        self.addCleanup(self._d.cleanup)


# -- config: no file needed; plugin settings; what the first login taught ------

class TestConfigLayers(TmpCase):
    def setUp(self):
        super().setUp()
        saved = config_mod.SUITE_CONFIG, config_mod.PANEL_CONFIG
        config_mod.SUITE_CONFIG = config_mod.PANEL_CONFIG = self.tmp / "none.json"
        self.addCleanup(lambda: (setattr(config_mod, "SUITE_CONFIG", saved[0]),
                                 setattr(config_mod, "PANEL_CONFIG", saved[1])))
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.env = _env({"STRIKE_CONFIG": "", "STRIKE_HOME": str(self.home),
                         "CLAUDE_PLUGIN_DATA": "", "STRIKE_ACCOUNT_ID": "",
                         "STRIKE_EXPECTED_EMAIL": "", "STRIKE_BROWSER": ""})
        self.env.__enter__()
        self.addCleanup(self.env.__exit__)
        # identity.json is real here, inside the test's own strike home
        mock.patch.object(config_mod, "identity", _guard.REAL["identity"]).start()
        mock.patch.object(config_mod, "learn", _guard.REAL["learn"]).start()
        self.addCleanup(mock.patch.stopall)

    def test_plugin_settings_override_the_file_and_say_so(self):
        (self.home / "config.json").write_text(json.dumps(
            {"account_id": ACCT, "expected_email": "a@example.com",
             "session": {"browser": "firefox"}}))
        with _env({"STRIKE_ACCOUNT_ID": OTHER, "STRIKE_BROWSER": "Brave"}):
            cfg = config_mod.load()
        self.assertEqual(cfg["account_id"], OTHER)
        self.assertEqual(cfg["session"]["browser"], "brave")
        self.assertEqual(cfg["origin"], {"account_id": "env STRIKE_ACCOUNT_ID",
                                         "expected_email": "file",
                                         "browser": "env STRIKE_BROWSER"})
        self.assertEqual([a["id"] for a in cfg["accounts"]], [OTHER])

    def test_an_unset_plugin_setting_is_no_setting(self):
        # Claude Code passes "" for an empty setting; an older one may pass
        # the placeholder itself
        with _env({"STRIKE_ACCOUNT_ID": "${user_config.account_id}",
                   "STRIKE_EXPECTED_EMAIL": ""}):
            cfg = config_mod.load()
        self.assertIsNone(cfg["account_id"])
        self.assertEqual(cfg["origin"]["account_id"], "default")

    def test_a_bad_setting_is_refused_without_echoing_it(self):
        for var, bad in (("STRIKE_ACCOUNT_ID", "cus_notanaccount"),
                         ("STRIKE_BROWSER", "net$cape!"),
                         ("STRIKE_EXPECTED_EMAIL", "not-an-email")):
            with _env({var: bad}), self.assertRaises(config_mod.ConfigError) as cm:
                config_mod.load()
            if var != "STRIKE_BROWSER":
                self.assertNotIn(bad, str(cm.exception))

    def test_the_first_login_is_remembered_and_the_file_still_wins(self):
        p = config_mod.learn("me", expected_email="A@Example.com", account_id=ACCT)
        self.assertEqual(p, self.home / "identity.json")
        self.assertEqual(stat.S_IMODE(p.stat().st_mode), 0o600)
        cfg = config_mod.load()
        self.assertEqual((cfg["expected_email"], cfg["account_id"]), ("a@example.com", ACCT))
        self.assertEqual(cfg["origin"]["account_id"], "learned")
        (self.home / "config.json").write_text(json.dumps({"account_id": OTHER}))
        cfg = config_mod.load()
        self.assertEqual(cfg["account_id"], OTHER)               # the file wins
        self.assertEqual(cfg["expected_email"], "a@example.com")  # learned fills the gap
        config_mod.learn("me", expected_email=None, account_id=None)
        self.assertEqual(config_mod.identity("me"), {})

    def test_state_follows_the_plugin_data_dir(self):
        data = self.tmp / "plugin-data"
        data.mkdir()
        legacy = self.tmp / "suite"
        with _env({"STRIKE_HOME": "", "XDG_CONFIG_HOME": str(self.tmp / "xdg"),
                   "CLAUDE_PLUGIN_DATA": str(data)}), \
                mock.patch.object(config_mod, "SUITE_ROOT", legacy):
            self.assertEqual(config_mod.state_dir(), data)
            (data / "config.json").write_text(json.dumps({"account_id": ACCT}))
            self.assertEqual(config_mod.load()["source"], str(data / "config.json"))
            # an older install keeps its memory where it was
            (legacy / "local").mkdir(parents=True)
            (legacy / "local" / "memory.json").write_text("{}")
            self.assertEqual(config_mod.state_dir(), legacy / "local")


# -- the browsers ---------------------------------------------------------------

@unittest.skipUnless(pf.MAC, "Chromium stores are decrypted with CommonCrypto")
class TestChromium(TmpCase):
    PASSWORD = b"synthetic-keychain-password"

    def setUp(self):
        super().setUp()
        pf._KEYS.clear()
        self.addCleanup(pf._KEYS.clear)
        self.key = hashlib.pbkdf2_hmac("sha1", self.PASSWORD, b"saltysalt", 1003, 16)
        self.asked: list = []

    def password(self, service, account):
        self.asked.append((service, account))
        return self.PASSWORD

    def store(self, profile: str, rows: list, version: int = 24) -> None:
        d = self.tmp / profile
        d.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(d / "Cookies")
        con.execute("create table meta (key text, value text)")
        con.execute("insert into meta values ('version', ?)", (str(version),))
        con.execute("create table cookies (host_key text, path text, name text, "
                    "value text, encrypted_value blob, expires_utc integer, "
                    "last_access_utc integer, top_frame_site_key text)")
        con.executemany("insert into cookies values (?,?,?,?,?,?,?,?)", rows)
        con.commit()
        con.close()

    def enc(self, host: str, value: str, version: int = 24) -> bytes:
        plain = value.encode()
        if version >= 24:
            plain = hashlib.sha256(host.encode()).digest() + plain
        ct = pf._aes128_cbc(0, self.key, plain)
        assert ct is not None
        return b"v10" + ct

    @staticmethod
    def chrome_time(unix: float) -> int:
        return int((unix + 11644473600) * 1e6)

    def test_decrypts_and_skips_what_a_browser_would_not_send(self):
        later, now = self.chrome_time(time.time() + 3600), self.chrome_time(time.time())
        gone = self.chrome_time(time.time() - 3600)
        h = ".stripe.com"
        self.store("Default", [
            (h, "/", "__Host-session", "", self.enc(h, "s3cret"), later, now, ""),
            (h, "/", "plain", "visible", b"", 0, now, ""),
            (h, "/", "expired", "", self.enc(h, "old"), gone, now, ""),
            (h, "/", "partitioned", "", self.enc(h, "p"), later, now, "https://other.example"),
            (".notstripe.com", "/", "x", "y", b"", 0, now, ""),
        ])
        self.store("Profile 1", [(h, "/", "only", "", self.enc(h, "v23", 23), later, 1, "")],
                   version=23)
        sets = _guard.REAL["chromium_cookie_sets"]("brave", root=self.tmp,
                                                   password_fn=self.password)
        self.assertEqual(sets[0][0], "Default")          # most recently used first
        self.assertEqual(dict(sets[0][1]), {"__Host-session": "s3cret", "plain": "visible"})
        self.assertEqual(dict(sets[1][1]), {"only": "v23"})
        self.assertEqual(self.asked, [("Brave Safe Storage", "Brave")])  # asked once

    def test_a_wrong_key_is_unreadable_and_asked_again(self):
        h = ".stripe.com"
        self.store("Default", [(h, "/", "s", "", self.enc(h, "x"),
                                self.chrome_time(time.time() + 60), 1, "")])
        wrong = lambda s, a: (self.asked.append(s), b"not-it")[1]   # noqa: E731
        for _ in range(2):
            with self.assertRaises(pf.Unreadable):
                _guard.REAL["chromium_cookie_sets"]("chrome", root=self.tmp, password_fn=wrong)
        self.assertEqual(len(self.asked), 2)

    def test_opera_keeps_its_cookies_at_the_top_of_its_folder(self):
        h = ".stripe.com"
        self.store("", [(h, "/", "s", "", self.enc(h, "op"),
                         self.chrome_time(time.time() + 60), 1, "")])
        sets = _guard.REAL["chromium_cookie_sets"]("opera", root=self.tmp,
                                                   password_fn=self.password)
        self.assertEqual(sets, [("Default", [("s", "op")])])
        self.assertEqual(self.asked, [("Opera Safe Storage", "Opera")])

    def test_never_run_says_so(self):
        with self.assertRaises(pf.Unreadable) as cm:
            _guard.REAL["chromium_cookie_sets"]("edge", root=self.tmp / "nope",
                                                password_fn=self.password)
        self.assertIn("never run", str(cm.exception))
        self.assertEqual(self.asked, [])                 # no Keychain question for nothing


def make_app(apps: Path, file: str, bid: str, name: str, schemes=("http", "https"),
             gecko: str | None = None) -> Path:
    """A synthetic .app: its Info.plist, and for a Gecko one its application.ini."""
    app = apps / file
    (app / "Contents/Resources").mkdir(parents=True)
    (app / "Contents/Info.plist").write_bytes(plistlib.dumps({
        "CFBundleIdentifier": bid, "CFBundleName": name,
        "CFBundleURLTypes": [{"CFBundleURLSchemes": list(schemes)}]}))
    if gecko is not None:
        (app / "Contents/Resources/application.ini").write_text(gecko, encoding="utf-8")
    return app


class MacHome(TmpCase):
    """A synthetic macOS user: home folder and Applications in the test's tmp."""

    def setUp(self):
        super().setUp()
        self.apps = self.tmp / "Applications"
        self.apps.mkdir()
        for p in (mock.patch.object(pf, "MAC", True), mock.patch.object(pf, "LINUX", False),
                  mock.patch.object(Path, "home", lambda: self.tmp),
                  mock.patch.object(pf, "APP_DIRS", (str(self.apps),)),
                  mock.patch.object(pf, "default_bundle", _guard.REAL["default_bundle"]),
                  mock.patch.object(pf, "installed", _guard.REAL["installed"])):
            p.start()
        self.addCleanup(mock.patch.stopall)

    def set_default(self, handlers):
        prefs = self.tmp / "Library/Preferences/com.apple.LaunchServices"
        prefs.mkdir(parents=True, exist_ok=True)
        if handlers is not None:
            (prefs / "com.apple.launchservices.secure.plist").write_bytes(
                plistlib.dumps({"LSHandlers": handlers}))
        return _guard.REAL["default_browser"]()


class TestDefaultBrowser(MacHome):
    def test_reads_the_https_handler(self):
        got = self.set_default([{"LSHandlerURLScheme": "mailto", "LSHandlerRoleAll": "x"},
                                {"LSHandlerURLScheme": "https",
                                 "LSHandlerRoleAll": "com.Brave.Browser"}])
        self.assertEqual(got, ("brave", "Brave"))

    def test_nothing_set_is_safari(self):
        self.assertEqual(self.set_default(None), ("safari", "Safari"))

    def test_an_unknown_browser_is_named_by_its_app_never_its_bundle_id(self):
        https = [{"LSHandlerURLScheme": "https", "LSHandlerRoleAll": "org.example.web"}]
        self.assertEqual(self.set_default(https), (None, "an app strike does not know"))
        make_app(self.apps, "Example.app", "org.example.web", "Example Web")
        self.assertEqual(self.set_default(https), (None, "Example Web"))

    def test_a_browser_built_on_firefox_is_its_own_key(self):
        make_app(self.apps, "Zen.app", "app.zen-browser.zen", "Zen", gecko="[App]\nName=zen\n")
        make_app(self.apps, "Firefox Nightly.app", "org.mozilla.nightly", "Firefox Nightly",
                 gecko="[App]\nName=Firefox\n")
        self.assertEqual(self.set_default([{"LSHandlerURLScheme": "https",
                                            "LSHandlerRoleAll": "app.zen-browser.zen"}])[0], "zen")
        self.assertEqual(self.set_default([{"LSHandlerURLScheme": "https",
                                            "LSHandlerRoleAll": "org.mozilla.nightly"}]),
                         ("firefox", "Firefox"))


class TestSafari(TmpCase):
    @unittest.skipUnless(pf.MAC, "Safari is macOS only")
    def test_no_full_disk_access_names_the_app_and_the_way_out(self):
        with mock.patch.object(Path, "read_bytes", side_effect=PermissionError(1, "denied")), \
                _env({"__CFBundleIdentifier": "com.anthropic.claudefordesktop"}):
            with self.assertRaises(pf.Unreadable) as cm:
                _guard.REAL["safari_cookie_sets"]()
        msg = str(cm.exception)
        self.assertIn("Full Disk Access", msg)
        self.assertIn("Claude", msg)
        # the other way out names browsers installed here: the session adds it
        self.assertNotIn("firefox", msg.lower())



# -- the login wait ---------------------------------------------------------------

class UI:
    """A front end: records what the human was told, answers what it is asked."""

    def __init__(self, answers=(), cancel_after: float | None = None):
        self.notes: list[str] = []
        self.asked: list[str] = []
        self.answers = list(answers)
        self.closed = 0
        self.t0 = time.monotonic()
        self.cancel_after = cancel_after

    def notify(self, text):
        self.notes.append(text)

    def ask(self, text):
        self.asked.append(text)
        if not self.answers:
            return None
        ui, answer = self, self.answers.pop(0)

        class P:
            def answer(self):
                return answer

            def close(self):
                ui.closed += 1
        return P()

    def cancelled(self):
        return self.cancel_after is not None and time.monotonic() - self.t0 > self.cancel_after


class Browser:
    """A fake browser + Stripe: who is logged in, which accounts they have."""

    def __init__(self, *logins, accounts=()):
        self.logins = list(logins)      # one per fetch; the last one repeats
        self.accounts = list(accounts)
        self.fetches = 0
        self.raise_on_sets: Exception | None = None

    def module(self):
        f = types.SimpleNamespace(**vars(pf))

        def cookie_sets(browser):
            if self.raise_on_sets:
                raise self.raise_on_sets
            who = self.logins[min(self.fetches, len(self.logins) - 1)]
            self.fetches += 1
            return [] if who is None else [("Default", [("k", who)])]

        def preloaded(cookie, account=None):
            who = cookie.split("=", 1)[1]
            if who == "!unreachable":
                raise pf.Unreachable("Stripe answered HTTP 503")
            return {"user": {"email": who, "id": "usr_x"} if who else {},
                    "session_api_key": "uk_test_x", "csrf_token": "c"}
        f.cookie_sets = cookie_sets
        f.preloaded = preloaded
        f.accounts = lambda cookie: list(self.accounts)
        f.installed = lambda: [dataclasses.replace(pf._firefox_browser(), has_app=True)]
        return f


class TestLoginWait(TmpCase):
    def setUp(self):
        super().setUp()
        self.learned: list = []
        mock.patch.object(config_mod, "learn",
                          lambda name, **v: self.learned.append(v) or self.tmp / "id.json").start()
        mock.patch.object(sess_mod, "WALL_POLL_S", 0.05).start()
        self.addCleanup(mock.patch.stopall)

    def mgr(self, browser: Browser, email: str | None = "a@example.com",
            origin: str = "file", timeout: int = 2) -> sess_mod.SessionManager:
        raw = {"account_id": ACCT, "session": {"browser": "firefox", "name": "t",
                                               "dir": str(self.tmp / "s")},
               "login_wall_timeout_s": timeout}
        if email:
            raw["expected_email"] = email
        cfg = config_mod.normalize(raw)
        cfg["source"] = None
        cfg["origin"] = {"account_id": "file", "expected_email": origin if email else "default",
                         "browser": "file"}
        m = sess_mod.SessionManager(cfg)
        self.opened: list = []
        m._open_login = lambda b: self.opened.append(1) or True
        mock.patch.object(sess_mod, "_panel_fetcher", browser.module).start()
        return m

    def test_the_first_call_opens_the_login_page_and_carries_on(self):
        b = Browser(None, "a@example.com")
        m = self.mgr(b)
        ui = m.ui = UI(answers=["accept"])
        s = m.current(wall=True)
        self.assertEqual(s.email, "a@example.com")
        self.assertEqual(self.opened, [1])
        self.assertIn("Stripe login needed", ui.notes[0])
        self.assertIn("Accept", ui.asked[0])
        self.assertTrue(any("logged in as a@example.com" in n for n in ui.notes))
        self.assertEqual(ui.closed, 1)

    def test_without_the_wall_nothing_opens(self):
        m = self.mgr(Browser(None))
        with self.assertRaises(sess_mod.LoginNeeded):
            m.current()
        self.assertEqual(self.opened, [])

    def test_decline_stops_and_nothing_is_called(self):
        m = self.mgr(Browser(None))
        m.ui = UI(answers=["decline"])
        with self.assertRaises(sess_mod.SessionError) as cm:
            m.current(wall=True)
        self.assertIn("declined", str(cm.exception))

    def test_a_dismissed_question_keeps_checking_the_browser(self):
        # Claude Code -p answers every question "cancel" at once
        b = Browser(None, None, "a@example.com")
        m = self.mgr(b)
        ui = m.ui = UI(answers=["cancel"])
        self.assertEqual(m.current(wall=True).email, "a@example.com")
        self.assertGreaterEqual(b.fetches, 3)
        self.assertEqual(ui.closed, 1)

    def test_a_cancelled_call_stops_waiting_and_is_not_remembered(self):
        b = Browser(None)
        m = self.mgr(b)
        m.ui = UI(cancel_after=0.1)
        with self.assertRaises(sess_mod.Cancelled):
            m.current(wall=True)
        self.assertIsNone(m._wall_failed)
        b.logins = ["a@example.com"]
        m.ui = UI()
        self.assertEqual(m.refresh("next call").email, "a@example.com")

    def test_the_wait_ends_and_says_where_to_log_in(self):
        m = self.mgr(Browser(None), timeout=1)
        ui = m.ui = UI()
        t0 = time.monotonic()
        with self.assertRaises(sess_mod.SessionError) as cm:
            m.current(wall=True)
        self.assertLess(time.monotonic() - t0, 3)
        self.assertIn("no login within 1 s", str(cm.exception))
        self.assertIn("dashboard.stripe.com/login", str(cm.exception))
        self.assertEqual(len(ui.notes), 1)

    def test_no_wait_when_a_login_would_not_help(self):
        cases = [
            (Browser("b@example.com"), sess_mod.WrongUser),
            (Browser("!unreachable"), sess_mod.SessionError),
        ]
        unreadable = Browser("a@example.com")
        unreadable.raise_on_sets = pf.Unreadable("give the app Full Disk Access")
        cases.append((unreadable, sess_mod.BrowserUnreadable))
        for b, kind in cases:
            m = self.mgr(b)
            with self.assertRaises(kind) as cm:
                m.current(wall=True)
            self.assertNotIsInstance(cm.exception, sess_mod.LoginNeeded)
            self.assertEqual(self.opened, [], kind)

    def test_the_first_login_is_trusted_then_held_to(self):
        b = Browser("First@Example.com", "other@example.com")
        m = self.mgr(b, email=None)
        self.assertEqual(m.fetch(save=False).email, "first@example.com")
        self.assertEqual(self.learned, [{"expected_email": "first@example.com"}])
        self.assertEqual(m.cfg["origin"]["expected_email"], "learned")
        with self.assertRaises(sess_mod.WrongUser) as cm:
            m.fetch(save=False)
        msg = str(cm.exception)
        self.assertIn("other@example.com", msg)
        self.assertIn("forget", msg)

    def test_a_plugin_setting_names_itself(self):
        m = self.mgr(Browser("b@example.com"), origin="env STRIKE_EXPECTED_EMAIL")
        with self.assertRaises(sess_mod.WrongUser) as cm:
            m.fetch(save=False)
        self.assertIn("STRIKE_EXPECTED_EMAIL", str(cm.exception))


class TestFindTheAccount(TmpCase):
    def setUp(self):
        super().setUp()
        self.learned: list = []
        mock.patch.object(config_mod, "learn",
                          lambda name, **v: self.learned.append(v) or self.tmp / "id.json").start()
        self.addCleanup(mock.patch.stopall)

    def mgr(self, accounts) -> sess_mod.SessionManager:
        cfg = config_mod.normalize({"expected_email": "a@example.com",
                                    "session": {"browser": "firefox",
                                                "dir": str(self.tmp / "s")}})
        cfg["source"], cfg["origin"] = None, {"account_id": "default"}
        b = Browser("a@example.com", accounts=accounts)
        mock.patch.object(sess_mod, "_panel_fetcher", b.module).start()
        return sess_mod.SessionManager(cfg)

    def test_one_live_account_is_used_and_remembered(self):
        m = self.mgr([{"id": ACCT, "sandbox": False}, {"id": OTHER, "sandbox": True}])
        self.assertEqual(sess_mod.discover_account(m), ACCT)
        self.assertEqual(m.cfg["account_id"], ACCT)
        self.assertEqual([a["id"] for a in m.cfg["accounts"]], [ACCT])
        self.assertEqual(m.cfg["origin"]["account_id"], "learned")
        self.assertEqual(self.learned, [{"account_id": ACCT}])

    def test_several_are_the_users_call_and_never_named(self):
        for found in ([{"id": ACCT, "sandbox": False}, {"id": OTHER, "sandbox": False}], []):
            m = self.mgr(found)
            with self.assertRaises(config_mod.ConfigError) as cm:
                sess_mod.discover_account(m)
            msg = str(cm.exception)
            self.assertNotIn(ACCT, msg)
            self.assertNotIn(OTHER, msg)
            self.assertIn("STRIKE_ACCOUNT_ID", msg)
            self.assertIsNone(m.cfg["account_id"])
        self.assertEqual(self.learned, [])


class TestForget(TmpCase):
    def test_forget_drops_the_session_and_the_learned_login(self):
        mock.patch.object(config_mod, "identity",
                          lambda name: {"expected_email": "a@example.com"}).start()
        forgot: list = []
        mock.patch.object(config_mod, "learn",
                          lambda name, **v: forgot.append(v) or self.tmp / "id.json").start()
        self.addCleanup(mock.patch.stopall)
        cfg = config_mod.normalize({"account_id": ACCT, "expected_email": "a@example.com",
                                    "session": {"browser": "firefox", "name": "t",
                                                "dir": str(self.tmp / "s")}})
        cfg["origin"] = {"account_id": "file", "expected_email": "learned"}
        m = sess_mod.SessionManager(cfg)
        m._save(sess_mod.Session("k=v", "uk_test_x", "c", "a@example.com", "usr_x", ACCT,
                                 time.time()))
        self.assertTrue(list((self.tmp / "s").glob("t_*")))
        gone = m.forget()
        self.assertEqual(gone, ["the learned expected email", "the saved session"])
        self.assertFalse(list((self.tmp / "s").glob("t_*")))
        self.assertEqual(forgot, [{"account_id": None, "expected_email": None}])
        self.assertIsNone(m.cfg["expected_email"])
        self.assertEqual(m.cfg["account_id"], ACCT)          # a configured one stays


# -- the MCP server: asking the human, and the catalog staying usable --------------

class TestServerAsks(TmpCase):
    def setUp(self):
        super().setUp()
        real = server_mod.config_mod.default_session_dir
        server_mod.config_mod.default_session_dir = lambda: str(self.tmp / "session")
        self.addCleanup(setattr, server_mod.config_mod, "default_session_dir", real)

    def server(self, cls):
        srv = cls()
        self.addCleanup(srv.close_log)
        return srv

    def init(self, caps=None, version="2025-06-18"):
        return {"jsonrpc": "2.0", "id": 0, "method": "initialize",
                "params": {"protocolVersion": version, "capabilities": caps or {}}}

    def test_asks_only_clients_that_can_show_a_form(self):
        srv = self.server(server_mod.Server)
        sent: list = []
        srv.send = sent.append
        for caps, version, can in (({"elicitation": {}}, "2025-06-18", True),
                                   ({"elicitation": {"form": {}, "url": {}}}, "2025-06-18", True),
                                   ({"elicitation": {"url": {}}}, "2025-06-18", False),
                                   ({}, "2025-06-18", False),
                                   ({"elicitation": {}}, "2025-03-26", False)):
            srv.handle_initialize(self.init(caps, version)["params"])
            self.assertIs(srv.can_ask(), can, (caps, version))
        self.assertIn("logging", srv.handle_initialize({})["capabilities"])

    def test_a_question_round_trip_and_the_answer_is_never_answered(self):
        """A wire call waits on a question; meanwhile a local call and a ping
        are answered; the client's answer reaches the call; the server never
        replies to that answer."""
        asked = threading.Event()
        holder: dict = {}

        class Srv(server_mod.Server):
            def dispatch(self, name, a, progress=None):
                if name == "call":
                    ui = self._tools.ui
                    ui.notify("Stripe login needed")
                    p = ui.ask("log in, then Accept")
                    holder["prompt"] = p
                    asked.set()
                    for _ in range(200):
                        if p.answer():
                            return f"answer {p.answer()}"
                        time.sleep(0.01)
                    return "no answer"
                return f"local {name}"

            def tools(self):
                if self._tools is None:
                    self._tools = types.SimpleNamespace(ui=None)
                    self._tools.use_ui = lambda ui: setattr(self._tools, "ui", ui)
                return self._tools

        srv = self.server(Srv)
        sent: list = []
        lock = threading.Lock()

        def send(m):
            with lock:
                sent.append(m)
        srv.send = send

        def lines():
            yield json.dumps(self.init({"elicitation": {}})).encode() + b"\n"
            yield json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                              "params": {"name": "call", "arguments": {"route": "x"},
                                         "_meta": {"progressToken": "p1"}}}).encode() + b"\n"
            asked.wait(5)
            yield json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                              "params": {"name": "find", "arguments": {}}}).encode() + b"\n"
            yield json.dumps({"jsonrpc": "2.0", "id": 3, "method": "ping"}).encode() + b"\n"
            # wait for the local answer before releasing the wire call
            for _ in range(200):
                with lock:
                    if any(isinstance(m, dict) and m.get("id") == 2 for m in sent):
                        break
                time.sleep(0.01)
            q = next(m for m in sent if m.get("method") == "elicitation/create")
            yield json.dumps({"jsonrpc": "2.0", "id": q["id"],
                              "result": {"action": "accept"}}).encode() + b"\n"
        srv.serve(lines())
        by_id = {m.get("id"): m for m in sent if isinstance(m, dict) and "method" not in m}
        order = [m.get("id") for m in sent if isinstance(m, dict) and "method" not in m]
        self.assertEqual(by_id[1]["result"]["content"][0]["text"], "answer accept")
        self.assertEqual(by_id[2]["result"]["content"][0]["text"], "local find")
        self.assertLess(order.index(2), order.index(1))     # find did not wait on the login
        self.assertEqual(by_id[3]["result"], {})
        q = next(m for m in sent if m.get("method") == "elicitation/create")
        self.assertNotIn(q["id"], by_id)                    # the answer got no reply
        self.assertEqual(q["params"]["requestedSchema"], {"type": "object", "properties": {}})
        notes = [m for m in sent if m.get("method") == "notifications/progress"]
        self.assertEqual(notes[0]["params"]["progressToken"], "p1")
        self.assertEqual(notes[0]["params"]["message"], "Stripe login needed")
        logs = [m for m in sent if m.get("method") == "notifications/message"]
        self.assertEqual(logs[0]["params"]["data"], "Stripe login needed")

    def test_progress_always_rises(self):
        srv = self.server(server_mod.Server)
        sent: list = []
        srv.send = sent.append
        ui = server_mod._CallUI(srv, 1, "t", interactive=False)
        ui.notify("waiting")
        ui.progress(1, 3, "a")
        ui.notify("still waiting")
        ui.progress(2, 3, "b")
        values = [m["params"]["progress"] for m in sent
                  if m.get("method") == "notifications/progress"]
        self.assertEqual(values, sorted(set(values)))
        self.assertEqual(values[1], 1)
        self.assertEqual(ui.ask("x"), None)                  # not interactive: never asks

    def test_a_withdrawn_question_is_cancelled_once(self):
        srv = self.server(server_mod.Server)
        sent: list = []
        srv.send = sent.append
        srv.handle_initialize({"protocolVersion": "2025-06-18",
                               "capabilities": {"elicitation": {}}})
        p = srv.ask("log in")
        assert p is not None
        p.close()
        p.close()
        cancels = [m for m in sent if m.get("method") == "notifications/cancelled"]
        self.assertEqual(len(cancels), 1)
        self.assertEqual(cancels[0]["params"]["requestId"], p.rid)
        # an answer that arrives later is dropped quietly
        self.assertIsNone(srv.handle({"jsonrpc": "2.0", "id": p.rid,
                                      "result": {"action": "accept"}}))

    def test_logging_level_filters(self):
        srv = self.server(server_mod.Server)
        sent: list = []
        srv.send = sent.append
        out = srv.handle({"jsonrpc": "2.0", "id": 1, "method": "logging/setLevel",
                          "params": {"level": "warning"}})
        self.assertEqual(out["result"], {})
        srv.say("a notice")
        srv.say("a warning", "warning")
        self.assertEqual([m["params"]["data"] for m in sent], ["a warning"])
        bad = srv.handle({"jsonrpc": "2.0", "id": 2, "method": "logging/setLevel",
                          "params": {"level": "loud"}})
        self.assertEqual(bad["error"]["code"], -32602)

    def test_lanes(self):
        self.assertEqual(server_mod._lane("call", {}), "wire")
        self.assertEqual(server_mod._lane("session", {}), "wire")
        self.assertEqual(server_mod._lane("look", {"at": " requirements "}), "wire")
        for name, a in (("find", {}), ("look", {"at": "attention"}), ("keep", {})):
            self.assertEqual(server_mod._lane(name, a), "local")


# -- which browser: the family, the Dashboard probe, auto ---------------------------

def gecko_store(profile: Path, rows: list) -> None:
    """A Firefox cookies.sqlite: rows are (host, path, name, value, expiry, lastAccessed µs)."""
    profile.mkdir(parents=True)
    con = sqlite3.connect(profile / "cookies.sqlite")
    con.execute("create table moz_cookies (host text, path text, name text, value text, "
                "expiry integer, originAttributes text, lastAccessed integer)")
    con.executemany("insert into moz_cookies values (?,?,?,?,?,'',?)", rows)
    con.commit()
    con.close()


def binarycookies(cookies: list) -> bytes:
    """A one-page Cookies.binarycookies from (domain, path, name, value,
    expiry, created) with times in unix seconds."""
    recs = []
    for dom, path, name, value, expiry, created in cookies:
        strs, offs = b"", []
        for s in (dom, name, path, value):
            offs.append(56 + len(strs))
            strs += s.encode() + b"\0"
        recs.append(struct.pack("<4I", 56 + len(strs), 0, 0, 0) + struct.pack("<4I", *offs)
                    + struct.pack("<2I", 0, 0)
                    + struct.pack("<2d", expiry - 978307200, created - 978307200) + strs)
    head = 8 + 4 * len(recs) + 4
    offsets = [head + sum(len(r) for r in recs[:i]) for i in range(len(recs))]
    page = (struct.pack("<2I", 0x100, len(recs)) + struct.pack(f"<{len(recs)}I", *offsets)
            + b"\0" * 4 + b"".join(recs))
    return b"cook" + struct.pack(">2I", 1, len(page)) + page


class TestFamily(MacHome):
    def test_browsers_built_on_firefox_are_found_from_their_own_app(self):
        make_app(self.apps, "Zen.app", "app.zen-browser.zen", "Zen",
                 gecko="[App]\nVendor=Mozilla\nName=zen\n")
        make_app(self.apps, "Firefox Developer Edition.app",
                 "org.mozilla.firefoxdeveloperedition", "Firefox Developer Edition",
                 gecko="[App]\nName=Firefox\n")
        make_app(self.apps, "Thunderbird.app", "org.mozilla.thunderbird", "Thunderbird",
                 schemes=("mailto",), gecko="[App]\nName=Thunderbird\n")
        make_app(self.apps, "Odd.app", "org.example.odd", "Odd",
                 gecko="[App]\nProfile=../escape\n")
        keys = [b.key for b in pf.installed()]
        self.assertEqual(keys, ["firefox", "zen", "safari"])   # Dev Edition is Firefox's store
        zen = pf.find("ZEN")
        self.assertIsNotNone(zen)
        assert zen is not None
        self.assertEqual(zen.roots, (self.tmp / "Library/Application Support/zen",))
        self.assertIsNone(pf.find("netscape"))
        self.assertEqual(getattr(pf.find("Google Chrome"), "key", None), "chrome")
        self.assertEqual(getattr(pf.find("brave browser"), "key", None), "brave")
        self.assertEqual(getattr(pf.find("Opera GX"), "key", None), "opera-gx")

    def test_a_chromium_browser_counts_when_its_app_or_folder_is_there(self):
        make_app(self.apps, "Opera.app", "com.operasoftware.Opera", "Opera")
        (self.tmp / "Library/Application Support/Vivaldi").mkdir(parents=True)
        found = pf.installed()
        self.assertEqual([b.key for b in found], ["vivaldi", "opera", "safari"])
        # Vivaldi's folder outlived its app: read, but never offered as a way out
        self.assertEqual([b.has_app for b in found], [False, True, True])

    def test_the_login_page_opens_in_the_default_build_of_a_shared_store(self):
        make_app(self.apps, "Firefox.app", "org.mozilla.firefox", "Firefox",
                 gecko="[App]\nName=Firefox\n")
        dev = make_app(self.apps, "Firefox Developer Edition.app",
                       "org.mozilla.firefoxdeveloperedition", "Firefox Developer Edition",
                       gecko="[App]\nName=Firefox\n")
        self.set_default([{"LSHandlerURLScheme": "https",
                           "LSHandlerRoleAll": "org.mozilla.firefoxdeveloperedition"}])
        ran: list = []
        m = sess_mod.SessionManager(config_mod.normalize({"session": {"dir": str(self.tmp / "s")}}))
        with mock.patch.object(sess_mod.subprocess, "run",
                               lambda cmd, **k: ran.append(cmd) or subprocess.CompletedProcess(cmd, 0)):
            self.assertTrue(_guard.REAL["_open_login"](m, pf.find("firefox")))
            self.assertTrue(_guard.REAL["_open_login"](m, pf.find("chrome")))   # not installed
        self.assertEqual(ran[0], ["open", "-a", str(dev), sess_mod.LOGIN_URL])
        self.assertEqual(ran[1], ["open", "-b", "com.google.chrome", sess_mod.LOGIN_URL])

    def test_linux_reads_firefox_where_firefox_147_keeps_new_profiles(self):
        with mock.patch.object(pf, "MAC", False), mock.patch.object(pf, "LINUX", True), \
                _env({"XDG_CONFIG_HOME": str(self.tmp / "xdg")}):
            roots = pf._firefox_roots()
        self.assertEqual(roots[0], self.tmp / "xdg/mozilla/firefox")
        self.assertIn(self.tmp / ".mozilla/firefox", roots)


class TestDashboardProbe(MacHome):
    """Whether a store holds a Dashboard login, from cookie names and dates
    alone: nothing decrypted, the Keychain never asked (the guard would fail)."""

    def setUp(self):
        super().setUp()
        mock.patch.object(pf, "last_dashboard_use", _guard.REAL["last_dashboard_use"]).start()
        self.now = time.time()

    def test_firefox_family(self):
        root = self.tmp / "Library/Application Support/Firefox"
        ff = pf.find("firefox")
        assert ff is not None
        gecko_store(root / "Profiles/a.default", [
            (".stripe.com", "/", "_ga", "x", int(self.now + 999), int(self.now * 1e6))])
        self.assertIsNone(pf.last_dashboard_use(ff))      # the website's, not the Dashboard's
        gecko_store(root / "Profiles/b.work", [
            (pf.HOST, "/", "__Host-session", "x", int((self.now + 999) * 1000),   # ms
             int((self.now - 60) * 1e6)),
            (pf.HOST, "/", "old", "x", int(self.now - 999), int(self.now * 1e6))])
        self.assertAlmostEqual(pf.last_dashboard_use(ff) or 0, self.now - 60, delta=1)

    def test_chromium_family(self):
        prof = self.tmp / "Library/Application Support/Vivaldi/Default"
        prof.mkdir(parents=True)

        def ct(unix):
            return int((unix + 11644473600) * 1e6)
        con = sqlite3.connect(prof / "Cookies")
        con.execute("create table cookies (host_key text, path text, name text, value text, "
                    "encrypted_value blob, expires_utc integer, last_access_utc integer, "
                    "top_frame_site_key text)")
        con.executemany("insert into cookies values (?,?,?,?,?,?,?,?)", [
            (pf.HOST, "/", "__Host-session", "", b"v10x", ct(self.now - 1), ct(self.now - 5), ""),
            (pf.HOST, "/", "p", "", b"v10x", ct(self.now + 99), ct(self.now),
             "https://elsewhere.example")])
        con.commit()
        con.close()
        viv = pf.find("vivaldi")
        assert viv is not None
        self.assertIsNone(pf.last_dashboard_use(viv))     # expired, and partitioned
        con = sqlite3.connect(prof / "Cookies")
        con.execute("insert into cookies values (?,?,?,?,?,?,?,?)",
                    (pf.HOST, "/", "__Host-auth_token", "", b"v10y", 0, ct(self.now - 30), ""))
        con.commit()
        con.close()
        self.assertAlmostEqual(pf.last_dashboard_use(viv) or 0, self.now - 30, delta=1)

    def test_safari(self):
        d = self.tmp / pf.SAFARI_COOKIES
        d.mkdir(parents=True)
        (d / "Cookies.binarycookies").write_bytes(binarycookies([
            (pf.HOST, "/", "__Host-session", "s1", self.now + 999, self.now - 100),
            (".stripe.com", "/", "_ga", "g", self.now + 999, self.now - 10),
            (pf.HOST, "/", "gone", "x", self.now - 1, self.now - 5)]))
        safari = pf.find("safari")
        assert safari is not None
        self.assertAlmostEqual(pf.last_dashboard_use(safari) or 0, self.now - 100, delta=1)
        self.assertEqual(_guard.REAL["safari_cookie_sets"](),
                         [("Safari", [("__Host-session", "s1"), ("_ga", "g")])])
        with mock.patch.object(Path, "read_bytes", side_effect=PermissionError(1, "denied")):
            with self.assertRaises(pf.Unreadable):
                pf.last_dashboard_use(safari)


class Shelf:
    """Browsers for auto: per key (last Dashboard use, who is logged in), where
    either may be an exception to raise; and the default browser."""

    def __init__(self, default=("safari", "Safari"), **browsers):
        self.default = default
        self.browsers = browsers
        self.no_app: set[str] = set()       # keys whose data folder outlived the app
        self.read: list[str] = []

    def module(self):
        f = types.SimpleNamespace(**vars(pf))
        f.installed = lambda: [dataclasses.replace(b, has_app=k not in self.no_app) for k, b in
                               ((k, pf.find(k.replace("_", "-"))) for k in self.browsers)
                               if b is not None]
        f.default_browser = lambda: self.default
        # names resolve against the known browsers only: no real scan
        f.find = lambda s: next((b for b in pf.curated() if pf._canon(s) in pf._names(b)), None)

        def entry(b):
            return self.browsers[b.key.replace("-", "_")]

        def last(b):
            v = entry(b)[0]
            if isinstance(v, Exception):
                raise v
            return v

        def cookie_sets(b):
            self.read.append(b.key)
            v = entry(b)[1]
            if isinstance(v, Exception):
                raise v
            return [] if v is None else [("Default", [("k", v)])]

        def preloaded(cookie, account=None):
            who = cookie.split("=", 1)[1]
            return {"user": {"email": who, "id": "usr_x"} if who else {},
                    "session_api_key": "uk_test_x", "csrf_token": "c"}
        f.last_dashboard_use = last
        f.cookie_sets = cookie_sets
        f.preloaded = preloaded
        return f


NEVER = AssertionError("this browser must not be read")


class TestAuto(TmpCase):
    def setUp(self):
        super().setUp()
        for p in (mock.patch.object(pf, "MAC", True), mock.patch.object(pf, "LINUX", False),
                  mock.patch.object(config_mod, "learn", lambda name, **v: self.tmp / "id.json"),
                  mock.patch.object(sess_mod, "WALL_POLL_S", 0.05)):
            p.start()
        self.addCleanup(mock.patch.stopall)

    def mgr(self, shelf: Shelf, email: str | None = "a@example.com",
            browser: str = "auto") -> sess_mod.SessionManager:
        raw: dict = {"account_id": ACCT, "login_wall_timeout_s": 1,
                     "session": {"browser": browser, "name": "t", "dir": str(self.tmp / "s")}}
        if email:
            raw["expected_email"] = email
        cfg = config_mod.normalize(raw)
        cfg["source"] = None
        m = sess_mod.SessionManager(cfg)
        self.opened: list = []
        m._open_login = lambda b: self.opened.append(b.key) or True
        mock.patch.object(sess_mod, "_panel_fetcher", shelf.module).start()
        return m

    def test_only_browsers_holding_a_dashboard_cookie_are_read_newest_first(self):
        shelf = Shelf(firefox=(100.0, "a@example.com"), vivaldi=(200.0, ""),
                      chrome=(None, NEVER), safari=(None, NEVER))
        s = self.mgr(shelf).fetch(save=False)
        self.assertEqual((s.email, s.browser), ("a@example.com", "firefox"))
        self.assertEqual(shelf.read, ["vivaldi", "firefox"])   # Chrome's Keychain never asked

    def test_the_default_browser_then_the_last_sessions_browser_go_first(self):
        shelf = Shelf(default=("firefox", "Firefox"), firefox=(100.0, "a@example.com"),
                      vivaldi=(200.0, "a@example.com"), opera=(300.0, "a@example.com"))
        m = self.mgr(shelf)
        self.assertEqual(m.fetch(save=False).browser, "firefox")
        shelf.default = ("safari", "Safari")
        m._last = "vivaldi"
        self.assertEqual(m.fetch(save=False).browser, "vivaldi")
        self.assertEqual(shelf.read, ["firefox", "vivaldi"])

    def test_the_expected_user_wins_across_browsers(self):
        shelf = Shelf(vivaldi=(200.0, "b@example.com"), firefox=(100.0, "a@example.com"))
        self.assertEqual(self.mgr(shelf).fetch(save=False).browser, "firefox")
        shelf = Shelf(vivaldi=(200.0, "b@example.com"), firefox=(100.0, "c@example.com"))
        with self.assertRaises(sess_mod.WrongUser) as cm:
            self.mgr(shelf).fetch(save=False)
        self.assertIn("Vivaldi and Firefox are logged in", str(cm.exception))

    def test_nobody_logged_in_opens_the_default_when_strike_reads_it(self):
        shelf = Shelf(default=("chrome", "Google Chrome"), chrome=(None, NEVER),
                      firefox=(None, NEVER))
        with self.assertRaises(sess_mod.LoginNeeded) as cm:
            self.mgr(shelf).fetch(save=False)
        self.assertEqual((cm.exception.target.key, cm.exception.note), ("chrome", ""))
        self.assertIn("Google Chrome and Firefox", str(cm.exception))
        shelf.default = (None, "Orion")
        with self.assertRaises(sess_mod.LoginNeeded) as cm:
            self.mgr(shelf).fetch(save=False)
        self.assertEqual(cm.exception.target.key, "firefox")    # nothing to ask comes first

    def test_an_unknown_default_opens_one_strike_reads_and_says_why(self):
        shelf = Shelf(default=(None, "Orion"), arc=(None, NEVER), chrome=(None, NEVER),
                      firefox=(None, NEVER))
        shelf.no_app = {"firefox"}              # a leftover folder is not where it opens
        m = self.mgr(shelf)
        ui = m.ui = UI()
        with self.assertRaises(sess_mod.SessionError):
            m.current(wall=True)
        self.assertEqual(self.opened, ["arc"])
        self.assertIn("the login page is open in Arc", ui.notes[0])
        self.assertIn("your default browser, Orion, is not one strike reads", ui.notes[0])
        self.assertNotIn("com.", " ".join(ui.notes))

    def test_safari_closed_to_strike_matters_only_as_the_default(self):
        closed = pf.Unreadable("macOS keeps Safari's cookies behind Full Disk Access")
        shelf = Shelf(firefox=(None, NEVER), safari=(closed, NEVER))
        with self.assertRaises(sess_mod.BrowserUnreadable) as cm:
            self.mgr(shelf).fetch(save=False)
        msg = str(cm.exception)
        self.assertIn("Full Disk Access", msg)
        self.assertIn("Or log in to the Stripe Dashboard in Firefox", msg)
        shelf.default = ("firefox", "Firefox")
        with self.assertRaises(sess_mod.LoginNeeded) as cm2:
            self.mgr(shelf).fetch(save=False)
        self.assertEqual(cm2.exception.target.key, "firefox")

    def test_a_refused_keychain_is_reported_with_the_way_out(self):
        refused = pf.Unreadable("macOS did not release 'Vivaldi Safe Storage' from the Keychain")
        shelf = Shelf(vivaldi=(200.0, refused), firefox=(100.0, ""))
        with self.assertRaises(sess_mod.BrowserUnreadable) as cm:
            self.mgr(shelf).fetch(save=False)
        self.assertIn("did not release", str(cm.exception))
        self.assertIn("Firefox", str(cm.exception))
        shelf = Shelf(vivaldi=(200.0, refused), firefox=(100.0, "a@example.com"))
        self.assertEqual(self.mgr(shelf).fetch(save=False).browser, "firefox")

    def test_a_name_strike_does_not_read_lists_what_it_does(self):
        shelf = Shelf(firefox=(None, NEVER), vivaldi=(None, NEVER), edge=(None, NEVER))
        shelf.no_app = {"edge"}                 # only its data folder is left
        with self.assertRaises(sess_mod.BrowserUnreadable) as cm:
            self.mgr(shelf, browser="netscape").fetch(save=False)
        msg = str(cm.exception)
        self.assertIn("'netscape'", msg)
        self.assertIn("Firefox and Vivaldi", msg)
        self.assertIn("set browser to firefox or vivaldi", msg)
        self.assertNotIn("Edge", msg)

    def test_status_says_where_the_session_came_from(self):
        shelf = Shelf(vivaldi=(200.0, "a@example.com"))
        m = self.mgr(shelf)
        self.assertIn("found at the first call", m.status()["browser"])
        m.fetch()
        self.assertEqual(m.status()["browser"], "auto — the session came from Vivaldi")
        again = self.mgr(shelf)          # a new process: the saved session says so
        self.assertEqual(again.status()["browser"], "auto — the session came from Vivaldi")
        self.assertEqual(again.current().browser, "vivaldi")


if __name__ == "__main__":
    unittest.main()
