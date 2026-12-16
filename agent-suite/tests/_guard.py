"""Imported by every test module: a test that stops faking fails here, loudly.
It never reaches a real browser, the Keychain, Stripe, the login page, or the
user's own identity.json, and no STRIKE_* setting of the shell leaks in.

The real functions stay reachable as REAL[name] for tests that feed them
synthetic stores."""
from __future__ import annotations

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))

from strike import config as config_mod    # noqa: E402
from strike import fetcher as fetcher_mod  # noqa: E402
from strike import session as sess_mod     # noqa: E402

for var in ("STRIKE_CONFIG", "STRIKE_HOME", "STRIKE_ACCOUNT_ID", "STRIKE_EXPECTED_EMAIL",
            "STRIKE_BROWSER", "CLAUDE_PLUGIN_DATA"):
    os.environ.pop(var, None)


def no_browser(*_a, **_k):
    raise AssertionError("a test reached for the real browser session")


def no_identity(*_a, **_k):
    raise AssertionError("a test reached for the user's own identity.json")


FETCHER = ("firefox_cookie_sets", "safari_cookie_sets", "chromium_cookie_sets",
           "chrome_cookie_sets", "keychain_password", "preloaded", "accounts",
           "default_browser", "default_bundle", "installed", "last_dashboard_use")
REAL = {name: getattr(fetcher_mod, name) for name in FETCHER}
REAL["learn"] = config_mod.learn
REAL["identity"] = config_mod.identity
REAL["_open_login"] = sess_mod.SessionManager._open_login

if not getattr(fetcher_mod, "_GUARDED", False):
    for name in FETCHER:
        setattr(fetcher_mod, name, no_browser)
    config_mod.learn = no_identity
    config_mod.identity = lambda name: {}       # nothing learned unless a test says so
    sess_mod.SessionManager._open_login = no_browser
    fetcher_mod.APP_DIRS = ()       # no real /Applications unless a test sets its own
    fetcher_mod._GUARDED = True
