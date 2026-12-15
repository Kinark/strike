#!/usr/bin/env python3
"""Read the user's own Stripe Dashboard login from their browser and trade it
for a session; the engine's one session fetcher.

Nothing about any person is baked in: the config (config.py) names the
browser — or "auto", the system's default — and, optionally, the expected
email and account. The cookie readers below read dashboard.stripe.com cookies
from a copy of the browser's store; `preloaded` trades them for a
session_api_key (uk_live_...) + csrf token at GET /ajax/preloaded; `accounts`
lists the login's accounts; `save_local` keeps the session 0600 under the
session dir. Sessions live only there, never in the repo, never printed.

Browsers: Firefox (macOS, Linux), Safari (macOS; needs Full Disk Access for
the app running strike), and on macOS the Chromium family — Chrome, Chromium,
Brave, Edge, Arc, Vivaldi — whose cookies are encrypted with a key macOS keeps
in the Keychain: the first read asks the user to allow it ("Always Allow"
stops the question). The key lives in this process only.

Run standalone: python3 -I strike/fetcher.py [--check]
Exit: 0 saved (or verified with --check), 1 failure, 2 usage.
Never prints a secret.
"""
from __future__ import annotations

import argparse
import configparser
import contextlib
import ctypes
import glob
import hashlib
import json
import os
import plistlib
import shutil
import sqlite3
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE = "https://dashboard.stripe.com"
HOST = "dashboard.stripe.com"
MAC = sys.platform == "darwin"
LINUX = sys.platform.startswith("linux")


class Fail(Exception):
    """The browser's login could not be turned into a session."""


class Unreadable(Fail):
    """The browser's cookie store cannot be read at all (no permission, the
    Keychain refused, an unsupported browser or platform). Logging in again
    would not help, so no login page is opened for it."""


class Unreachable(Fail):
    """Stripe did not answer (network, timeout, 5xx). Not a login problem."""


# browser key → (display name, app name for `open -a`)
NAMES = {
    "firefox": ("Firefox", "Firefox"),
    "safari": ("Safari", "Safari"),
    "chrome": ("Google Chrome", "Google Chrome"),
    "chromium": ("Chromium", "Chromium"),
    "brave": ("Brave", "Brave Browser"),
    "edge": ("Microsoft Edge", "Microsoft Edge"),
    "arc": ("Arc", "Arc"),
    "vivaldi": ("Vivaldi", "Vivaldi"),
}

# Chromium family on macOS: profile root under ~/Library/Application Support,
# and the Keychain item (service, account) holding the cookie key
CHROMIUM = {
    "chrome": ("Google/Chrome", "Chrome Safe Storage", "Chrome"),
    "chromium": ("Chromium", "Chromium Safe Storage", "Chromium"),
    "brave": ("BraveSoftware/Brave-Browser", "Brave Safe Storage", "Brave"),
    "edge": ("Microsoft Edge", "Microsoft Edge Safe Storage", "Microsoft Edge"),
    "arc": ("Arc/User Data", "Arc Safe Storage", "Arc"),
    "vivaldi": ("Vivaldi", "Vivaldi Safe Storage", "Vivaldi"),
}

# the default browser's bundle id → browser key
BUNDLES = {
    "org.mozilla.firefox": "firefox",
    "org.mozilla.firefoxdeveloperedition": "firefox",
    "org.mozilla.nightly": "firefox",
    "com.apple.safari": "safari",
    "com.google.chrome": "chrome",
    "org.chromium.chromium": "chromium",
    "com.brave.browser": "brave",
    "com.microsoft.edgemac": "edge",
    "company.thebrowser.browser": "arc",
    "com.vivaldi.vivaldi": "vivaldi",
}

# apps that commonly run strike, for "give <app> Full Disk Access"
HOST_APPS = {
    "com.apple.terminal": "Terminal",
    "com.googlecode.iterm2": "iTerm",
    "com.mitchellh.ghostty": "Ghostty",
    "dev.warp.warp-stable": "Warp",
    "net.kovidgoyal.kitty": "kitty",
    "com.github.wez.wezterm": "WezTerm",
    "com.microsoft.vscode": "Visual Studio Code",
    "com.anthropic.claudefordesktop": "Claude",
}


def browser_name(browser: str) -> str:
    return NAMES.get(browser, (browser.capitalize(), ""))[0]


def host_app() -> str:
    """The app macOS holds responsible for this process (it is the one that
    needs a permission like Full Disk Access): from __CFBundleIdentifier."""
    bid = os.environ.get("__CFBundleIdentifier", "")
    if not bid:
        return "the app that runs strike (your terminal, editor or Claude)"
    return HOST_APPS.get(bid.lower(), bid)


def applies(domain: str, path: str) -> bool:
    """Would a cookie for this domain/path be sent to https://dashboard.stripe.com/?"""
    d = domain.lower()
    host_ok = d == HOST or (d.startswith(".") and ("." + HOST).endswith(d))
    return host_ok and path in ("", "/")


def default_browser() -> tuple[str | None, str]:
    """The system's default browser as (browser key or None, what it is).
    macOS: LaunchServices' https handler (Safari when none is set). Linux:
    Firefox, the one browser read there."""
    if LINUX:
        return "firefox", "firefox"
    if not MAC:
        return None, sys.platform
    p = (Path.home() / "Library/Preferences/com.apple.LaunchServices"
         / "com.apple.launchservices.secure.plist")
    try:
        doc = plistlib.loads(p.read_bytes())
    except FileNotFoundError:
        return "safari", "com.apple.safari"
    except (OSError, ValueError, plistlib.InvalidFileException):
        return None, "unreadable LaunchServices preferences"
    found = {}
    for h in doc.get("LSHandlers", []) if isinstance(doc, dict) else []:
        if isinstance(h, dict) and h.get("LSHandlerURLScheme") in ("https", "http"):
            found[h["LSHandlerURLScheme"]] = str(h.get("LSHandlerRoleAll") or "").lower()
    bid = found.get("https") or found.get("http") or "com.apple.safari"
    return BUNDLES.get(bid), bid


def cookie_sets(browser: str) -> list[tuple[str, list[tuple[str, str]]]]:
    """Every cookie set (profile, container) of `browser` that carries
    dashboard.stripe.com cookies, most likely first."""
    if browser == "firefox":
        return firefox_cookie_sets()
    if browser == "safari":
        return safari_cookie_sets()
    if browser in CHROMIUM:
        return chromium_cookie_sets(browser)
    raise Unreadable(f"strike cannot read {browser!r}; set browser to one of "
                     f"{', '.join(NAMES)}")


# ---------- Firefox ----------

def _firefox_roots() -> list[Path]:
    h = Path.home()
    if MAC:
        return [h / "Library/Application Support/Firefox"]
    if LINUX:
        return [h / ".mozilla/firefox", h / "snap/firefox/common/.mozilla/firefox",
                h / ".var/app/org.mozilla.firefox/.mozilla/firefox"]
    return []


def firefox_cookie_sets() -> list[tuple[str, list[tuple[str, str]]]]:
    roots = [r for r in _firefox_roots() if r.is_dir()]
    if not roots:
        if not (MAC or LINUX):
            raise Unreadable(f"strike reads browser logins on macOS and Linux, not {sys.platform}")
        raise Unreadable("Firefox has never run for this user (no profile folder): "
                         "set browser to the one you use for the Stripe Dashboard")
    profiles: set[Path] = set()
    for root in roots:
        ini = configparser.ConfigParser(interpolation=None)
        try:
            ini.read(root / "profiles.ini", encoding="utf-8")
        except (configparser.Error, UnicodeDecodeError):
            pass
        for s in ini.values():
            if "Path" in s:
                p = Path(s["Path"])
                profiles.add(p if p.is_absolute() else root / p)
        profiles |= {Path(p).parent for p in glob.glob(str(root / "*/cookies.sqlite"))}
        profiles |= {Path(p).parent for p in glob.glob(str(root / "Profiles/*/cookies.sqlite"))}
    now = time.time()
    out = []
    with tempfile.TemporaryDirectory() as tmp:  # 0700; the copy holds live cookies
        for prof in sorted(profiles):
            db = prof / "cookies.sqlite"
            if not db.exists():
                continue
            with _copy_of(db, tmp) as con:
                rows = con.execute(
                    "select host, path, name, value, expiry, originAttributes, lastAccessed "
                    "from moz_cookies where host like '%stripe.com'").fetchall()
            groups: dict[str, dict] = {}
            for host, path, name, value, expiry, oattr, last in rows:
                exp = expiry / 1000 if expiry > 1e11 else expiry  # newer Firefox stores ms
                if exp and exp < now or not applies(host, path):
                    continue
                g = groups.setdefault(oattr or "", {"last": 0, "c": {}})
                g["c"][name] = value
                g["last"] = max(g["last"], last or 0)
            # unpartitioned cookies first, then containers, newest first
            for oattr, g in sorted(groups.items(), key=lambda kv: (kv[0] != "", -kv[1]["last"])):
                label = prof.name + (f" [{oattr}]" if oattr else "")
                out.append((label, list(g["c"].items())))
    return out


@contextlib.contextmanager
def _copy_of(db: Path, tmp: str):
    """A read connection to a copy of a browser's SQLite store (the browser
    keeps the live one locked, with recent writes in its WAL or journal)."""
    for f in glob.glob(f"{tmp}/c.sqlite*"):
        os.remove(f)
    try:
        for suffix in ("", "-wal", "-journal"):
            if Path(f"{db}{suffix}").exists():
                shutil.copyfile(f"{db}{suffix}", f"{tmp}/c.sqlite{suffix}")
    except PermissionError as e:
        raise Unreadable(f"cannot read {db.parent.name}'s cookies ({e.strerror}): "
                         f"macOS may want Full Disk Access for {host_app()}") from e
    con = sqlite3.connect(f"{tmp}/c.sqlite")
    try:
        yield con
    except sqlite3.DatabaseError as e:
        raise Fail(f"{db.parent.name}'s cookie store could not be read ({e})") from e
    finally:
        con.close()
        for f in glob.glob(f"{tmp}/c.sqlite*"):
            os.remove(f)


# ---------- Safari ----------

def safari_cookie_sets() -> list[tuple[str, list[tuple[str, str]]]]:
    if not MAC:
        raise Unreadable("Safari is read on macOS only")
    path = Path.home() / "Library/Containers/com.apple.Safari/Data/Library/Cookies/Cookies.binarycookies"
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        return []
    except PermissionError as e:
        app = host_app()
        raise Unreadable(
            f"macOS keeps Safari's cookies behind Full Disk Access, and {app} does not "
            f"have it. Give {app} Full Disk Access (System Settings → Privacy & Security "
            "→ Full Disk Access), quit and reopen it, then call again — or set browser "
            "to firefox") from e
    if data[:4] != b"cook":
        raise Fail(f"{path.name} is not a binarycookies file")
    try:
        found = _parse_binarycookies(data)
    except (struct.error, ValueError, IndexError) as e:
        raise Fail(f"Safari's cookie file could not be parsed ({e})") from e
    return [("Safari", list(found.items()))] if found else []


def _parse_binarycookies(data: bytes) -> dict[str, str]:
    (npages,) = struct.unpack(">I", data[4:8])
    sizes = struct.unpack(f">{npages}I", data[8:8 + 4 * npages])
    pos, now, found = 8 + 4 * npages, time.time(), {}
    for size in sizes:
        page = data[pos:pos + size]
        pos += size
        (n,) = struct.unpack("<I", page[4:8])
        for off in struct.unpack(f"<{n}I", page[8:8 + 4 * n]):
            (csize,) = struct.unpack("<I", page[off:off + 4])
            c = page[off:off + csize]
            dom_o, name_o, path_o, val_o = struct.unpack("<4I", c[16:32])
            (expiry,) = struct.unpack("<d", c[40:48])

            def s(o: int) -> str:
                return c[o:c.index(b"\0", o)].decode("utf-8", "replace")

            if expiry + 978307200 < now or not applies(s(dom_o), s(path_o)):  # Mac epoch is 2001
                continue
            found[s(name_o)] = s(val_o)
    return found


# ---------- Chromium family (macOS) ----------

_KEYS: dict[str, bytes] = {}
_KEYS_LOCK = threading.Lock()
_CHROMIUM_EPOCH = 11644473600       # seconds from 1601-01-01 to 1970-01-01


def keychain_password(service: str, account: str) -> bytes:
    """The browser's cookie password from the login Keychain. macOS asks the
    user the first time; never logged, never stored."""
    def run(args: list[str]) -> subprocess.CompletedProcess:
        return subprocess.run(["/usr/bin/security", "find-generic-password", "-w", *args],
                              capture_output=True, timeout=120, check=False)
    try:
        r = run(["-s", service, "-a", account])
        if r.returncode == 44:      # errSecItemNotFound: some builds use another account
            r = run(["-s", service])
    except subprocess.TimeoutExpired as e:
        raise Unreadable(f"the Keychain question for {service!r} was not answered "
                         "within 2 minutes; call again and choose Allow") from e
    except OSError as e:
        raise Unreadable(f"the Keychain could not be asked ({e})") from e
    if r.returncode == 44:
        raise Unreadable(f"no {service!r} item in your Keychain: the browser has not "
                         "stored a cookie key on this Mac yet (open it once)")
    if r.returncode != 0 or not r.stdout.strip():
        raise Unreadable(f"macOS did not release {service!r} from the Keychain "
                         f"(security exited {r.returncode}): call again and choose "
                         "Allow — Always Allow stops the question — or use Firefox")
    return r.stdout.rstrip(b"\r\n")


def chromium_key(browser: str, password_fn=None) -> bytes:
    """The AES key Chromium derives from the Keychain password (PBKDF2-SHA1,
    salt 'saltysalt', 1003 rounds, 16 bytes). Asked once per process."""
    with _KEYS_LOCK:
        key = _KEYS.get(browser)
        if key is None:
            _, service, account = CHROMIUM[browser]
            pw = (password_fn or keychain_password)(service, account)
            key = hashlib.pbkdf2_hmac("sha1", pw, b"saltysalt", 1003, 16)
            _KEYS[browser] = key
        return key


def _aes128_cbc(op: int, key: bytes, data: bytes) -> bytes | None:
    """AES-128-CBC with PKCS#7 padding and Chromium's IV (16 spaces), through
    CommonCrypto. op 0 encrypts, 1 decrypts; None when it fails (wrong key)."""
    lib = _commoncrypto()
    out = ctypes.create_string_buffer(len(data) + 16)
    moved = ctypes.c_size_t(0)
    status = lib.CCCrypt(op, 0, 1, key, len(key), b" " * 16, data, len(data),
                         out, len(out), ctypes.byref(moved))
    return out.raw[:moved.value] if status == 0 else None


_CC = None


def _commoncrypto():
    global _CC
    if _CC is None:
        lib = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
        f = lib.CCCrypt
        f.restype = ctypes.c_int32
        f.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32,
                      ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p,
                      ctypes.c_char_p, ctypes.c_size_t,
                      ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
        _CC = lib
    return _CC


def chromium_decrypt(key: bytes, host: str, enc: bytes, db_version: int) -> str | None:
    """One cookie value: 'v10' + AES-CBC; from store version 24 the plaintext
    starts with SHA-256(host). None when it does not decrypt."""
    if enc[:3] != b"v10":
        return None
    plain = _aes128_cbc(1, key, enc[3:])
    if plain is None:
        return None
    if db_version >= 24 and plain[:32] == hashlib.sha256(host.encode()).digest():
        plain = plain[32:]
    try:
        return plain.decode("utf-8")
    except UnicodeDecodeError:
        return None


def chromium_cookie_sets(browser: str, root: Path | None = None,
                         password_fn=None) -> list[tuple[str, list[tuple[str, str]]]]:
    if not MAC:
        raise Unreadable(f"{browser_name(browser)} is read on macOS only; on this "
                         "system strike reads Firefox")
    rel = CHROMIUM[browser][0]
    root = root or Path.home() / "Library/Application Support" / rel
    if not root.is_dir():
        raise Unreadable(f"{browser_name(browser)} has never run for this user (no "
                         f"{rel} folder): set browser to the one you use for the "
                         "Stripe Dashboard")
    dbs = sorted(set(glob.glob(str(root / "*/Cookies")))
                 | set(glob.glob(str(root / "*/Network/Cookies"))))
    now = time.time()
    found: list[tuple[float, str, list[tuple[str, str]]]] = []
    undecryptable = 0
    with tempfile.TemporaryDirectory() as tmp:
        for db in map(Path, dbs):
            profile = db.parent.parent.name if db.parent.name == "Network" else db.parent.name
            with _copy_of(db, tmp) as con:
                cols = {r[1] for r in con.execute("pragma table_info(cookies)")}
                if not cols:
                    continue
                try:
                    ver = con.execute("select value from meta where key = 'version'").fetchone()
                    version = int(ver[0]) if ver else 0
                except (sqlite3.DatabaseError, TypeError, ValueError):
                    version = 0
                partition = ", top_frame_site_key" if "top_frame_site_key" in cols else ", ''"
                rows = con.execute(
                    "select host_key, path, name, value, encrypted_value, expires_utc, "
                    f"last_access_utc{partition} from cookies "
                    "where host_key like '%stripe.com'").fetchall()
            cookies: dict[str, str] = {}
            last = 0.0
            for host, path, name, value, enc, expires, access, part in rows:
                if part or not applies(host, path):
                    continue        # a partitioned cookie is never sent top-level
                if expires and expires / 1e6 - _CHROMIUM_EPOCH < now:
                    continue
                if enc:
                    v = chromium_decrypt(chromium_key(browser, password_fn), host,
                                         bytes(enc), version)
                    if v is None:
                        undecryptable += 1
                        continue
                else:
                    v = value
                cookies[name] = v
                last = max(last, (access or 0) / 1e6 - _CHROMIUM_EPOCH)
            if cookies:
                found.append((last, profile, list(cookies.items())))
    if not found and undecryptable:
        with _KEYS_LOCK:
            _KEYS.pop(browser, None)    # a wrong key is asked for again next time
        raise Unreadable(f"{browser_name(browser)}'s cookies did not decrypt with the "
                         "key from the Keychain")
    found.sort(key=lambda t: -t[0])
    return [(profile, c) for _, profile, c in found]


def chrome_cookie_sets() -> list[tuple[str, list[tuple[str, str]]]]:
    return chromium_cookie_sets("chrome")


# ---------- Stripe ----------

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):  # a redirect here means "not logged in"
        return None


# No proxy: a system proxy would intercept TLS. Certificates stay verified.
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)


def _get_json(path: str, headers: dict) -> object:
    req = urllib.request.Request(f"{BASE}{path}", headers=headers)
    try:
        with _OPENER.open(req, timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        e.close()
        if e.code >= 500:
            raise Unreachable(f"{path} answered HTTP {e.code}") from e
        raise Fail(f"{path} answered HTTP {e.code}") from e
    except OSError as e:        # URLError, a reset, a timeout
        raise Unreachable(f"{path} unreachable: {getattr(e, 'reason', e)}") from e
    except (ValueError, TypeError) as e:
        # a 200 that is not JSON (a login page, a proxy's page)
        raise Fail(f"{path} did not answer JSON") from e


def preloaded(cookie: str, account: str | None = None) -> dict:
    """The logged-in user's Dashboard bootstrap: user, session_api_key,
    csrf_token. Answers without an account header too (measured 2026-12-15),
    so a first login can be read before any account is known."""
    headers = {"Cookie": cookie, "Origin": BASE, "X-Requested-With": "XMLHttpRequest",
               "Accept": "application/json",
               "Referer": f"{BASE}/{account}/settings" if account else f"{BASE}/dashboard"}
    if account:
        headers["Stripe-Account"] = account
    j = _get_json("/ajax/preloaded", headers)
    out = j.get("json") if isinstance(j, dict) else None
    if not isinstance(out, dict):
        raise Fail("/ajax/preloaded did not answer its JSON envelope")
    return out


def accounts(cookie: str) -> list[dict]:
    """The login's accounts as [{id, sandbox}] — ids only; names are never
    read here (a login can see accounts that are not the user's to surface)."""
    j = _get_json("/ajax/current_user_retrieve", {
        "Cookie": cookie, "Origin": BASE, "Referer": f"{BASE}/dashboard",
        "X-Requested-With": "XMLHttpRequest", "Accept": "application/json"})
    merchants = j.get("merchants") if isinstance(j, dict) else None
    if not isinstance(merchants, list):
        raise Fail("/ajax/current_user_retrieve did not list the login's accounts")
    out, seen = [], set()
    for m in merchants:
        tok = m.get("token") if isinstance(m, dict) else None
        if isinstance(tok, str) and tok.startswith("acct_") and tok not in seen:
            seen.add(tok)
            out.append({"id": tok, "sandbox": bool(m.get("is_sandbox"))})
    return out


# ---------- saving ----------


def write_private(path: Path, text: str) -> None:
    """Atomic 0600 write: temp file in the same dir, fsync, rename."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise


def save_local(dir_: Path, name: str, s: dict) -> Path:
    dir_.mkdir(mode=0o700, parents=True, exist_ok=True)
    if os.stat(dir_).st_uid != os.getuid():
        # /tmp is shared: never write a session into another user's directory
        raise Fail(f"{dir_} belongs to another user; set session.dir to your own")
    os.chmod(dir_, 0o700)
    write_private(dir_ / f"{name}_curl.txt", s["cookie"] + "\n")
    write_private(dir_ / f"{name}_sess.json", json.dumps(
        {"uk": s["uk"], "csrf": s["csrf"], "ts": time.time(), "email": s["email"],
         "user_id": s["user_id"], "account_id": s["account_id"]}))
    return dir_


# ---------- main ----------


def main() -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "strike session fetcher").splitlines()[0])
    p.add_argument("--check", action="store_true", help="fetch and verify only; save nothing")
    a = p.parse_args()
    # standalone: the engine's own config and session manager
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from strike import config as config_mod
    from strike import session as sess_mod
    try:
        mgr = sess_mod.SessionManager(config_mod.load())
        s = mgr.fetch(save=not a.check)
    except (config_mod.ConfigError, sess_mod.SessionError) as e:
        print(f"FAILED: {e}", file=sys.stderr)
        return 1
    print(f"{mgr.browser_label()}: /ajax/preloaded 200, {s.email}"
          + (" — --check, nothing saved" if a.check else f" — saved under {mgr.dir_label()} (0600)"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
