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

Browsers: Firefox (macOS, Linux) and, on macOS, every browser built on it
(Zen, LibreWolf, Waterfox, Floorp, …: found from the app's own
application.ini, not from a list); Safari (needs Full Disk Access for the app
running strike); and the Chromium family — Chrome, Chromium, Brave, Edge, Arc,
Vivaldi, Opera, Opera GX — whose cookies are encrypted with a key macOS keeps
in the Keychain: the first read asks the user to allow it ("Always Allow"
stops the question). The key lives in this process only.

`installed` lists the ones this user has; `last_dashboard_use` says whether a
store holds a Dashboard login from cookie names and dates alone (nothing is
decrypted, the Keychain is not asked), so "auto" (session.py) can find the
browser the user is logged in with before reading any secret.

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
import re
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
from dataclasses import dataclass, replace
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


# ---------- which browsers ----------

APP_SUPPORT = "Library/Application Support"
SAFARI_COOKIES = "Library/Containers/com.apple.Safari/Data/Library/Cookies"
# where installed browsers are looked for, one level deep
APP_DIRS: tuple[str, ...] = ("/Applications", "~/Applications", "/Applications/Setapp")


@dataclass(frozen=True)
class Browser:
    """A cookie store strike reads, and the app that keeps it."""
    key: str                            # the `browser` setting that names it
    name: str                           # what its user calls it
    family: str                         # "gecko", "chromium" or "safari"
    roots: tuple[Path, ...]             # its data folder(s)
    apps: tuple[str, ...] = ()          # its app bundles' file names
    bundles: tuple[str, ...] = ()       # their bundle ids, lowercase
    keychain: tuple[str, str] | None = None     # Chromium: (service, account)
    has_app: bool = False               # its app is installed (set by `installed`):
                                        # a data folder can outlive the app

    @property
    def asks(self) -> str:
        """What macOS may ask before strike reads it ("" for nothing)."""
        return {"chromium": "the Keychain", "safari": "Full Disk Access"}.get(self.family, "")


# The Chromium family. A fork's data folder and Keychain item cannot be read
# off its app, so each row was checked against sources (2026-12-15):
# Chromium's components/os_crypt/common/keychain_password_mac.mm (Chrome,
# Chromium); yt-dlp 2026.12.12 cookies.py and rookie 0.5.6 config.json (Brave,
# Edge, Vivaldi, Opera; rookie alone for Arc and Opera GX); Homebrew's casks
# (folders, app names, bundle ids). Opera keeps its cookies at the top of its
# folder, not in profile folders. A wrong Keychain item is reported as
# missing, never guessed at.
CHROMIUM = {
    # key: (name, folder under Application Support, (Keychain service, account),
    #       app bundles, bundle ids)
    "chrome": ("Google Chrome", "Google/Chrome", ("Chrome Safe Storage", "Chrome"),
               ("Google Chrome.app",), ("com.google.chrome",)),
    "chromium": ("Chromium", "Chromium", ("Chromium Safe Storage", "Chromium"),
                 ("Chromium.app",),
                 ("org.chromium.chromium", "io.ungoogled-software.ungoogled-chromium")),
    "brave": ("Brave", "BraveSoftware/Brave-Browser", ("Brave Safe Storage", "Brave"),
              ("Brave Browser.app",), ("com.brave.browser",)),
    "edge": ("Microsoft Edge", "Microsoft Edge",
             ("Microsoft Edge Safe Storage", "Microsoft Edge"),
             ("Microsoft Edge.app",), ("com.microsoft.edgemac",)),
    "arc": ("Arc", "Arc/User Data", ("Arc Safe Storage", "Arc"),
            ("Arc.app",), ("company.thebrowser.browser",)),
    "vivaldi": ("Vivaldi", "Vivaldi", ("Vivaldi Safe Storage", "Vivaldi"),
                ("Vivaldi.app",), ("com.vivaldi.vivaldi",)),
    "opera": ("Opera", "com.operasoftware.Opera", ("Opera Safe Storage", "Opera"),
              ("Opera.app",), ("com.operasoftware.opera",)),
    "opera-gx": ("Opera GX", "com.operasoftware.OperaGX", ("Opera Safe Storage", "Opera"),
                 ("Opera GX.app",), ()),
}
# Firefox, its Developer Edition and Nightly share one data folder
FIREFOX_APPS = ("Firefox.app", "Firefox Developer Edition.app", "Firefox Nightly.app")
FIREFOX_BUNDLES = ("org.mozilla.firefox", "org.mozilla.firefoxdeveloperedition",
                   "org.mozilla.nightly")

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


def _firefox_browser() -> Browser:
    return Browser("firefox", "Firefox", "gecko", tuple(_firefox_roots()),
                   FIREFOX_APPS, FIREFOX_BUNDLES)


def _safari_browser() -> Browser:
    return Browser("safari", "Safari", "safari", (Path.home() / SAFARI_COOKIES,),
                   ("Safari.app",), ("com.apple.safari",))


def _chromium_browser(key: str) -> Browser:
    name, folder, keychain, apps, bundles = CHROMIUM[key]
    return Browser(key, name, "chromium", (Path.home() / APP_SUPPORT / folder,),
                   apps, bundles, keychain)


def curated() -> list[Browser]:
    """The browsers strike knows by name on this system, installed or not.
    Nothing is read."""
    if LINUX:
        return [_firefox_browser()]
    if not MAC:
        return []
    return ([_firefox_browser()] + [_chromium_browser(k) for k in CHROMIUM]
            + [_safari_browser()])


def _canon(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def _names(b: Browser) -> set[str]:
    return {_canon(b.key), _canon(b.name)} | {_canon(a.removesuffix(".app")) for a in b.apps}


def find(setting: str) -> Browser | None:
    """The browser a `browser` setting names: a key ("brave", "opera-gx"), a
    name ("Google Chrome"), an app ("Brave Browser"), or an installed browser
    built on Firefox by its app's name ("zen", "librewolf"). None when strike
    reads no such browser here. Known names are resolved without reading
    anything."""
    want = _canon(setting)
    if not want:
        return None
    for b in curated():
        if want in _names(b):
            return b
    for b in installed():
        if b.family == "gecko" and want in _names(b):
            return b
    return None


def browser_name(browser: str) -> str:
    b = next((x for x in curated() if x.key == browser), None)
    return b.name if b else browser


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


# -- installed apps (macOS) --

def _plist(path: Path) -> dict:
    try:
        with open(path, "rb") as f:
            doc = plistlib.load(f)
    except (OSError, ValueError):       # InvalidFileException is a ValueError
        return {}
    return doc if isinstance(doc, dict) else {}


def _app_paths() -> list[Path]:
    out: list[Path] = []
    for d in APP_DIRS:
        base = Path(d).expanduser()
        try:
            names = sorted(n for n in os.listdir(base) if n.endswith(".app"))
        except OSError:
            continue
        out += [base / n for n in names]
    return out


def _app_info(app: Path) -> tuple[str, str]:
    """(bundle id lowercased, the name the user sees) of an app; "" when unknown."""
    info = _plist(app / "Contents/Info.plist")
    bid = info.get("CFBundleIdentifier")
    name = info.get("CFBundleDisplayName") or info.get("CFBundleName") or app.stem
    return (bid.lower() if isinstance(bid, str) else ""), str(name)


def _gecko(app: Path) -> Browser | None:
    """A browser built on Firefox, from its own declarations. application.ini
    names its data folder — on macOS Gecko keeps profiles in
    ~/Library/Application Support/<Profile, else Name> and ignores the vendor
    (toolkit/xre/nsXREDirProvider.cpp, AppendProfilePath) — and Info.plist
    says it opens web links (Thunderbird is Gecko too)."""
    ini_path = app / "Contents/Resources/application.ini"
    if not ini_path.is_file():
        return None
    info = _plist(app / "Contents/Info.plist")
    schemes = {s for t in info.get("CFBundleURLTypes") or [] if isinstance(t, dict)
               for s in t.get("CFBundleURLSchemes") or [] if isinstance(s, str)}
    if "https" not in schemes:
        return None
    ini = configparser.ConfigParser(interpolation=None)
    try:
        ini.read(ini_path, encoding="utf-8")
        sect = ini["App"]
        folder = (sect.get("Profile") or sect.get("Name") or "").strip()
    except (configparser.Error, UnicodeDecodeError, KeyError):
        return None
    rel = Path(folder)
    if not folder or rel.is_absolute() or ".." in rel.parts:
        return None
    bid = info.get("CFBundleIdentifier")
    name = str(info.get("CFBundleDisplayName") or info.get("CFBundleName") or app.stem)
    return Browser(_slug(name) or _slug(folder), name, "gecko",
                   (Path.home() / APP_SUPPORT / rel,), (app.name,),
                   (bid.lower(),) if isinstance(bid, str) else ())


def _same_dir(a: Path, b: Path) -> bool:
    return str(a).lower() == str(b).lower()     # APFS is case-insensitive by default


def installed() -> list[Browser]:
    """The browsers strike reads that this user has (the app is installed or
    its data folder exists): Firefox and its family first (nothing to ask),
    then the Chromium family (the Keychain), then Safari (Full Disk Access)."""
    if LINUX:
        ff = replace(_firefox_browser(), has_app=bool(shutil.which("firefox")))
        return [ff] if ff.has_app or any(r.is_dir() for r in ff.roots) else []
    if not MAC:
        return []
    paths = _app_paths()
    files = {p.name for p in paths}
    ff = _firefox_browser()
    gecko = [replace(g, has_app=True) for g in map(_gecko, paths) if g is not None]
    ff_app = bool(files & set(ff.apps)) or any(_same_dir(g.roots[0], ff.roots[0]) for g in gecko)
    out: list[Browser] = []
    if ff_app or any(r.is_dir() for r in ff.roots):
        out.append(replace(ff, has_app=ff_app))
    for g in gecko:
        if not any(_same_dir(g.roots[0], b.roots[0]) for b in out):
            out.append(g)
    for k in CHROMIUM:
        b = _chromium_browser(k)
        has = bool(files & set(b.apps))
        if has or b.roots[0].is_dir():
            out.append(replace(b, has_app=has))
    out.append(replace(_safari_browser(), has_app=True))    # part of macOS
    return out


def app_for(b: Browser, prefer: str = "") -> Path | None:
    """The installed app that keeps b's store; the one whose bundle id is
    `prefer` when several do (Firefox, its Developer Edition and Nightly)."""
    if not MAC:
        return None
    hits = sorted((p for p in _app_paths() if p.name in b.apps),
                  key=lambda p: b.apps.index(p.name))
    if prefer:
        for p in hits:
            if _app_info(p)[0] == prefer:
                return p
    if hits:
        return hits[0]
    safari = Path("/Applications/Safari.app")
    return safari if b.key == "safari" and safari.exists() else None


def _bundle_key(bid: str) -> str | None:
    """The browser key of an app's bundle id, or None when strike does not read it."""
    for b in curated():
        if bid in b.bundles:
            return b.key
    for p in _app_paths():
        if _app_info(p)[0] != bid:
            continue
        for b in curated():
            if p.name in b.apps:
                return b.key
        g = _gecko(p)
        if g is None:
            return None
        return "firefox" if _same_dir(g.roots[0], _firefox_browser().roots[0]) else g.key
    return None


def app_name(bid: str) -> str:
    """What the user calls the app with this bundle id ("" when it is not found)."""
    if MAC and re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,254}", bid or ""):
        for p in _app_paths():
            got, name = _app_info(p)
            if got == bid:
                return name
    return ""


def default_bundle() -> str | None:
    """The bundle id (lowercased) of the app macOS opens https links with:
    LaunchServices' handler, Safari when none is set. None when unreadable."""
    p = (Path.home() / "Library/Preferences/com.apple.LaunchServices"
         / "com.apple.launchservices.secure.plist")
    try:
        doc = plistlib.loads(p.read_bytes())
    except FileNotFoundError:
        return "com.apple.safari"
    except (OSError, ValueError):
        return None
    found = {}
    for h in doc.get("LSHandlers", []) if isinstance(doc, dict) else []:
        if isinstance(h, dict) and h.get("LSHandlerURLScheme") in ("https", "http"):
            found[h["LSHandlerURLScheme"]] = str(h.get("LSHandlerRoleAll") or "").lower()
    return found.get("https") or found.get("http") or "com.apple.safari"


def default_browser() -> tuple[str | None, str]:
    """The system's default browser as (browser key or None, what the user
    calls it). macOS: LaunchServices' https handler (Safari when none is set);
    Linux: Firefox, the one browser read there."""
    if LINUX:
        return "firefox", "Firefox"
    if not MAC:
        return None, sys.platform
    bid = default_bundle()
    if bid is None:
        return None, "unknown (LaunchServices' preferences could not be read)"
    key = _bundle_key(bid)
    if key is not None:
        b = next((x for x in curated() if x.key == key), None)
        return key, (b.name if b else app_name(bid) or key)
    return None, app_name(bid) or "an app strike does not know"


def cookie_sets(browser: Browser | str) -> list[tuple[str, list[tuple[str, str]]]]:
    """Every cookie set (profile, container) of `browser` that carries
    dashboard.stripe.com cookies, most likely first."""
    b = browser if isinstance(browser, Browser) else find(browser)
    if b is None:
        raise Unreadable(f"strike does not read a browser called {browser!r}")
    if b.family == "gecko":
        return firefox_cookie_sets(b.roots, b.name)
    if b.family == "safari":
        return safari_cookie_sets()
    return chromium_cookie_sets(b.key, b.roots[0])


def last_dashboard_use(b: Browser) -> float | None:
    """When b's store last sent an unexpired cookie of the Dashboard's own
    (host-only on dashboard.stripe.com: the Stripe website sets its cookies on
    .stripe.com, so only a store used for the Dashboard has one), in unix
    seconds; None when it holds none. Reads names and dates only: nothing is
    decrypted and the Keychain is not asked. Unreadable when the store is
    closed to this process (Safari without Full Disk Access)."""
    now = time.time()
    best: float | None = None
    if b.family == "safari":
        path = b.roots[0] / "Cookies.binarycookies"
        try:
            data = path.read_bytes()
        except FileNotFoundError:
            return None
        except PermissionError as e:
            raise Unreadable(_safari_denied()) from e
        if data[:4] != b"cook":
            return None
        try:
            for dom, _path, _name, _val, expiry, created in _binarycookies(data):
                if dom.lower() == HOST and expiry >= now:
                    best = max(best or 0.0, created)
        except (struct.error, ValueError, IndexError):
            return None
        return best
    with tempfile.TemporaryDirectory() as tmp:
        if b.family == "gecko":
            for prof in _gecko_profiles(b.roots):
                with _copy_of(prof / "cookies.sqlite", tmp) as con:
                    rows = con.execute("select expiry, lastAccessed from moz_cookies "
                                       "where host = ?", (HOST,)).fetchall()
                for expiry, last in rows:
                    exp = expiry / 1000 if expiry > 1e11 else expiry
                    if not (exp and exp < now):
                        best = max(best or 0.0, (last or 0) / 1e6)
            return best
        for db in _chromium_dbs(b.roots[0]):
            with _copy_of(db, tmp) as con:
                cols = {r[1] for r in con.execute("pragma table_info(cookies)")}
                if not cols:
                    continue
                part = "top_frame_site_key" if "top_frame_site_key" in cols else "''"
                rows = con.execute(f"select expires_utc, last_access_utc, {part} "
                                   "from cookies where host_key = ?", (HOST,)).fetchall()
            for expires, access, partition in rows:
                if partition or (expires and expires / 1e6 - _CHROMIUM_EPOCH < now):
                    continue
                best = max(best or 0.0, (access or 0) / 1e6 - _CHROMIUM_EPOCH)
    return best


# ---------- Firefox and its family ----------

def _firefox_roots() -> list[Path]:
    h = Path.home()
    if MAC:
        return [h / APP_SUPPORT / "Firefox"]
    if LINUX:
        xdg = Path(os.environ.get("XDG_CONFIG_HOME") or h / ".config")
        # Firefox 147+ keeps new installs under XDG_CONFIG_HOME (bug 259356)
        return [xdg / "mozilla/firefox", h / ".mozilla/firefox",
                h / "snap/firefox/common/.mozilla/firefox",
                h / ".var/app/org.mozilla.firefox/config/mozilla/firefox",
                h / ".var/app/org.mozilla.firefox/.mozilla/firefox"]
    return []


def _gecko_profiles(roots) -> list[Path]:
    """Every profile folder under these data folders that has a cookie store."""
    profiles: set[Path] = set()
    for root in roots:
        if not root.is_dir():
            continue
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
    return sorted(p for p in profiles if (p / "cookies.sqlite").exists())


def firefox_cookie_sets(roots=None, name: str = "Firefox") -> list[tuple[str, list[tuple[str, str]]]]:
    roots = [r for r in (_firefox_roots() if roots is None else roots) if r.is_dir()]
    if not roots:
        if not (MAC or LINUX):
            raise Unreadable(f"strike reads browser logins on macOS and Linux, not {sys.platform}")
        raise Unreadable(f"{name} has never run for this user (no profile folder)")
    now = time.time()
    out = []
    with tempfile.TemporaryDirectory() as tmp:  # 0700; the copy holds live cookies
        for prof in _gecko_profiles(roots):
            with _copy_of(prof / "cookies.sqlite", tmp) as con:
                rows = con.execute(
                    "select host, path, name, value, expiry, originAttributes, lastAccessed "
                    "from moz_cookies where host like '%stripe.com'").fetchall()
            groups: dict[str, dict] = {}
            for host, path, cname, value, expiry, oattr, last in rows:
                exp = expiry / 1000 if expiry > 1e11 else expiry  # newer Firefox stores ms
                if exp and exp < now or not applies(host, path):
                    continue
                g = groups.setdefault(oattr or "", {"last": 0, "c": {}})
                g["c"][cname] = value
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

def _safari_denied() -> str:
    app = host_app()
    return (f"macOS keeps Safari's cookies behind Full Disk Access, and {app} does not "
            f"have it. Give {app} Full Disk Access (System Settings → Privacy & Security "
            "→ Full Disk Access), quit and reopen it, then call again")


def safari_cookie_sets() -> list[tuple[str, list[tuple[str, str]]]]:
    if not MAC:
        raise Unreadable("Safari is read on macOS only")
    path = Path.home() / SAFARI_COOKIES / "Cookies.binarycookies"
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        return []
    except PermissionError as e:
        raise Unreadable(_safari_denied()) from e
    if data[:4] != b"cook":
        raise Fail(f"{path.name} is not a binarycookies file")
    try:
        found = _parse_binarycookies(data)
    except (struct.error, ValueError, IndexError) as e:
        raise Fail(f"Safari's cookie file could not be parsed ({e})") from e
    return [("Safari", list(found.items()))] if found else []


_MAC_EPOCH = 978307200      # seconds from 1970-01-01 to 2001-01-01


def _binarycookies(data: bytes):
    """Every cookie in a Cookies.binarycookies file as (domain, path, name,
    value, expiry, created), times in unix seconds."""
    (npages,) = struct.unpack(">I", data[4:8])
    sizes = struct.unpack(f">{npages}I", data[8:8 + 4 * npages])
    pos = 8 + 4 * npages
    for size in sizes:
        page = data[pos:pos + size]
        pos += size
        (n,) = struct.unpack("<I", page[4:8])
        for off in struct.unpack(f"<{n}I", page[8:8 + 4 * n]):
            (csize,) = struct.unpack("<I", page[off:off + 4])
            c = page[off:off + csize]
            dom_o, name_o, path_o, val_o = struct.unpack("<4I", c[16:32])
            expiry, created = struct.unpack("<2d", c[40:56])

            def s(o: int) -> str:
                return c[o:c.index(b"\0", o)].decode("utf-8", "replace")

            yield (s(dom_o), s(path_o), s(name_o), s(val_o),
                   expiry + _MAC_EPOCH, created + _MAC_EPOCH)


def _parse_binarycookies(data: bytes) -> dict[str, str]:
    now, found = time.time(), {}
    for dom, path, name, value, expiry, _created in _binarycookies(data):
        if expiry >= now and applies(dom, path):
            found[name] = value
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
                         "Allow (Always Allow stops the question)")
    return r.stdout.rstrip(b"\r\n")


def chromium_key(browser: str, password_fn=None) -> bytes:
    """The AES key Chromium derives from the Keychain password (PBKDF2-SHA1,
    salt 'saltysalt', 1003 rounds, 16 bytes). Asked once per process."""
    with _KEYS_LOCK:
        key = _KEYS.get(browser)
        if key is None:
            service, account = CHROMIUM[browser][2]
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
    rel = CHROMIUM[browser][1]
    root = root or Path.home() / APP_SUPPORT / rel
    if not root.is_dir():
        raise Unreadable(f"{browser_name(browser)} has never run for this user (no "
                         f"{rel} folder)")
    dbs = _chromium_dbs(root)
    now = time.time()
    found: list[tuple[float, str, list[tuple[str, str]]]] = []
    undecryptable = 0
    with tempfile.TemporaryDirectory() as tmp:
        for db in dbs:
            home = db.parent.parent if db.parent.name == "Network" else db.parent
            profile = "Default" if home == root else home.name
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


def _chromium_dbs(root: Path) -> list[Path]:
    """A Chromium store's cookie databases: one per profile folder (Default,
    Profile 1, …; Network/Cookies since Chrome 96), or at the top of the
    folder (Opera)."""
    found: set[str] = set()
    for pattern in ("Cookies", "Network/Cookies", "*/Cookies", "*/Network/Cookies"):
        found |= set(glob.glob(str(root / pattern)))
    return sorted(map(Path, found))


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
         "user_id": s["user_id"], "account_id": s["account_id"],
         "browser": s.get("browser", "")}))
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
    print(f"{browser_name(s.browser) or mgr.browser_label()}: /ajax/preloaded 200, {s.email}"
          + (" — --check, nothing saved" if a.check else f" — saved under {mgr.dir_label()} (0600)"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
