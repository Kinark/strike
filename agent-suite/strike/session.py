"""Session lifecycle for the strike engine: fetch → use → expire → refresh,
without the caller ever seeing a header or a token.

The config (config.py: one file for every front end, or none) names the
user's browser and, optionally, the expected email and account. The cookie
readers, the /ajax/preloaded trade and the 0600 save live in fetcher.py.

Browser "auto" (the default) finds the browser the user is logged in with:
every installed browser strike reads is checked for a Dashboard cookie by
name and date alone (no secret read, no Keychain question), and the ones
that hold one are tried in order — the default browser, then the one the
last session came from, then the most recently used — until one gives a
login. Only the browser being read is asked for its Keychain key. When none
holds a login, the login page opens in the default browser if strike reads
it, else in one it does, and the user is told why.
A first login with no expected email is trusted and remembered
(config.learn), so a later login as someone else is caught.

One refresh at a time: a thread lock inside a process and an flock on a file
in the session dir across processes. A caller that waited behind someone
else's refresh takes the session that refresh produced instead of fetching a
second one — so a 401 seen by five callers at once is one fetch, and a dead
login is one login wall, not five browser windows.

The login wall — when nobody is logged in to the Dashboard in the browser,
on the first call as on a 401 — opens the browser at the login page, tells
the user (the front end's `ui`, below) and waits until the login lands, then
resumes the call. It is not opened when logging in would not help: the
browser's store cannot be read (Full Disk Access, the Keychain), the browser
is logged in as someone else, or Stripe does not answer.

A front end may set `manager.ui` to an object with
  notify(text)        a line for the human (MCP: progress + log message)
  ask(text) -> Prompt or None
                      a question the human answers (MCP: an elicitation);
                      Prompt.answer() is None while open, else "accept",
                      "decline" or "cancel"; Prompt.close() withdraws it.

Sessions live only in the configured dir (0700, files 0600). Never printed,
never logged, never returned to the client.
"""
from __future__ import annotations

from typing import Any

import fcntl
import json
import os
import shutil
import subprocess
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from . import config as config_mod
from . import fetcher as _fetcher_mod

HERE = config_mod.HERE
SUITE_ROOT = config_mod.SUITE_ROOT
REPO_ROOT = config_mod.REPO_ROOT
LOGIN_URL = "https://dashboard.stripe.com/login"
WALL_MEMO_S = 60        # after a wall fails, callers fail fast for this long
WALL_POLL_S = 10        # how often the wall looks for the login on its own
WALL_NOTE_S = 30        # how often the wall says it is still waiting


def _panel_fetcher():
    """The fetcher module (cookie readers, /ajax/preloaded, the 0600 save)."""
    return _fetcher_mod


class SessionError(Exception):
    """Session cannot be established."""


class WrongUser(SessionError):
    """The browser is logged in, as a user the config does not expect."""


class LoginNeeded(SessionError):
    """Nobody usable is logged in to the Dashboard in the browser: the one
    failure a login fixes, so the one that opens the login wall. `target` is
    the browser the login page opens in; `note` says why it is that one when
    it is not the default browser."""

    def __init__(self, msg: str, target: Any = None, note: str = ""):
        super().__init__(msg)
        self.target = target
        self.note = note


class Cancelled(SessionError):
    """The front end stopped waiting (the call was cancelled, the client left)."""


class BrowserUnreadable(SessionError):
    """The browser's cookies cannot be read (permission, Keychain, platform)."""


def _tilde(path) -> str:
    return config_mod.tilde(path) if path else "the strike config"


def _join(items: list[str], last: str = "and") -> str:
    """"A", "A and B", "A, B and C"."""
    items = [i for i in items if i]
    if len(items) < 2:
        return "".join(items)
    return ", ".join(items[:-1]) + f" {last} " + items[-1]


def load_config() -> dict:
    """The one config (see config.py for which file wins)."""
    return config_mod.load()


class Session:
    """The live credential triple plus where it came from. Never a secret in
    repr/str."""

    def __init__(self, cookie: str, uk: str, csrf: str, email: str,
                 user_id: str, account_id: str, fetched_at: float, browser: str = ""):
        self.cookie = cookie
        self.uk = uk
        self.csrf = csrf
        self.email = email
        self.user_id = user_id
        self.account_id = account_id
        self.fetched_at = fetched_at
        self.browser = browser          # the browser key it was read from

    @property
    def age_s(self) -> float:
        return time.time() - self.fetched_at

    def describe(self) -> dict:
        """What a client may see: identity and age, never a secret."""
        return {
            "email": self.email,
            "user_id": self.user_id,
            "account_id": self.account_id,
            "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.fetched_at)),
            "age_s": round(self.age_s, 1),
            "browser": _panel_fetcher().browser_name(self.browser) if self.browser else "",
        }


class SessionManager:
    """load-or-fetch with auto-refresh and the login wall. Safe to share
    between threads, and between processes on one session dir."""

    def __init__(self, cfg: dict, log=None):
        self.cfg = cfg
        self.ui: Any = None     # see the module doc
        self._log = log or (lambda msg: None)
        self._dir = Path(cfg["session"]["dir"])
        self._name = cfg["session"]["name"]
        self._lock = threading.Lock()
        self._wall_failed: tuple[float, str] | None = None
        self._last: str | None = None   # the browser the last session came from

    @contextmanager
    def _exclusive(self):
        """Hold the refresh: threads queue on the lock, processes on an flock
        of <name>.lock in the session dir (closing the fd releases it, so a
        killed holder never leaves it held)."""
        with self._lock:
            self._private()
            fd = os.open(str(self._dir / f"{self._name}.lock"),
                         os.O_CREAT | os.O_RDWR | os.O_CLOEXEC, 0o600)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX)
                yield
            finally:
                os.close(fd)

    # -- which browser -------------------------------------------------------

    @property
    def setting(self) -> str:
        """The browser setting: "auto" or a browser's name."""
        return str(self.cfg["session"]["browser"])

    def _pinned(self):
        """The browser the setting names (a fetcher.Browser); None for auto."""
        if self.setting == "auto":
            return None
        b = _panel_fetcher().find(self.setting)
        if b is None:
            raise BrowserUnreadable(self._way_out(
                f"strike does not read a browser called {self.setting!r}", None))
        return b

    def browser_label(self) -> str:
        """The browser in words: the one set, or for auto where the last
        session came from."""
        pf = _panel_fetcher()
        if self.setting != "auto":
            b = pf.find(self.setting)
            return b.name if b else self.setting
        return pf.browser_name(self._last) if self._last else "the browser you are logged in with"

    def _installed(self) -> list:
        """The browsers strike reads that this user has, app or data folder
        ([] when that cannot be told: advice is never worth failing over)."""
        pf = _panel_fetcher()
        try:
            return list(pf.installed())
        except (OSError, pf.Fail):
            return []

    def _way_out(self, msg: str, b) -> str:
        """`msg`, then the other browsers installed here that strike reads, as
        the other way out (by name; never a bundle id)."""
        msg = msg.rstrip(". ")
        # only browsers whose app is here: a data folder can outlive its app
        alts = [x for x in self._installed() if x.has_app and (b is None or x.key != b.key)]
        if not alts:
            return msg + "."
        if self.setting == "auto":
            return (f"{msg}. Or log in to the Stripe Dashboard in "
                    f"{_join([x.name for x in alts[:4]], 'or')} and call again.")
        return (f"{msg}. Browsers here that strike reads: {_join([x.name for x in alts[:5]])}; "
                f"set browser to {_join([x.key for x in alts[:5]], 'or')}, or to auto (the "
                "one you are logged in to the Dashboard with).")

    def _held(self, found: list, default_key: str | None) -> tuple[list, list]:
        """The browsers among `found` that hold a Dashboard cookie, in the
        order to try them; and [(browser, why)] for stores closed to this
        process. Names and dates only: nothing is decrypted."""
        pf = _panel_fetcher()
        held, blocked = [], []
        for b in found:
            try:
                t = pf.last_dashboard_use(b)
            except pf.Unreadable as e:
                blocked.append((b, str(e)))
                continue
            except pf.Fail as e:
                self._log(f"{b.name}: {e}")
                continue
            if t is not None:
                held.append((b, t))
        held.sort(key=lambda bt: (bt[0].key != default_key, bt[0].key != self._last, -bt[1]))
        return [b for b, _ in held], blocked

    def _wall_target(self, found: list, blocked: list, default: tuple) -> tuple[Any, str]:
        """Where the login page opens when nobody is logged in: the default
        browser when strike reads it, else the first installed one it reads
        (Firefox and its family before the Keychain and Full Disk Access)."""
        closed = {b.key for b, _ in blocked}
        rank = {"gecko": 0, "chromium": 1, "safari": 2}
        usable = sorted((b for b in found if b.key not in closed and b.has_app),
                        key=lambda b: rank.get(b.family, 3))
        for b in usable:
            if b.key == default[0]:
                return b, ""
        if not usable:
            return None, ""
        note = (f"your default browser, {default[1]}, is not one strike reads"
                if default[0] is None else "")
        return usable[0], note

    def dir_label(self) -> str:
        return _tilde(self._dir)

    # -- paths -------------------------------------------------------------

    def _sess_path(self) -> Path:
        return self._dir / f"{self._name}_sess.json"

    def _cookie_path(self) -> Path:
        return self._dir / f"{self._name}_curl.txt"

    # -- load / fetch ------------------------------------------------------

    def _private(self) -> None:
        try:
            config_mod.private_dir(self._dir)
        except config_mod.ConfigError as e:
            raise SessionError(str(e)) from e

    def _load_disk(self) -> Session | None:
        sp, cp = self._sess_path(), self._cookie_path()
        if not sp.exists() or not cp.exists():
            return None
        # a session someone else planted is never loaded
        self._private()
        try:
            j = json.loads(sp.read_text(encoding="utf-8"))
            cookie = cp.read_text(encoding="utf-8").strip()
        except (OSError, ValueError):
            return None
        if not (isinstance(j, dict) and j.get("uk") and j.get("csrf") and cookie):
            return None
        want = self.cfg.get("expected_email")
        if want and str(j.get("email") or "").lower() not in ("", want):
            return None         # saved for someone else: fetch, which says so
        browser = str(j.get("browser") or "")
        if browser:
            self._last = browser
        return Session(cookie, j["uk"], j["csrf"], j.get("email", ""),
                       j.get("user_id", ""), j.get("account_id", ""),
                       float(j.get("ts") or 0), browser)

    def fetch(self, save: bool = True) -> Session:
        """A fresh session from the browser now (no wall). The standalone
        fetcher's entry point."""
        with self._exclusive():
            return self._fetch(save)

    def _fetch(self, save: bool = True) -> Session:
        """Trade the browser's cookies for a fresh session key. Raises
        LoginNeeded when nobody usable is logged in, WrongUser when someone
        else is, BrowserUnreadable when the cookies cannot be read, and
        SessionError when Stripe does not answer."""
        pf = _panel_fetcher()
        pinned = self._pinned()
        default: tuple = (None, "")
        blocked: list = []
        if pinned is not None:
            found, order = [pinned], [pinned]
        else:
            default = pf.default_browser()
            found = self._installed()
            order, blocked = self._held(found, default[0])
        account = self.cfg.get("account_id")
        want = self.cfg.get("expected_email")
        attempts: list[str] = []
        unreachable: list[str] = []
        broken: list[str] = []
        unreadable: list[tuple[Any, str]] = []
        others: dict[str, list[str]] = {}       # email → the browsers logged in as it
        for b in order:
            where = "" if pinned is not None else f"{b.name} "
            try:
                sets = pf.cookie_sets(b)
            except pf.Unreadable as e:
                unreadable.append((b, str(e)))
                continue
            except pf.Fail as e:
                broken.append(f"{b.name}: {e}")
                continue
            if not sets:
                attempts.append(f"{where}nobody is logged in".strip())
            for set_label, cookies in sets:
                cookie = "; ".join(f"{k}={v}" for k, v in cookies)
                try:
                    j = pf.preloaded(cookie, account)
                except pf.Unreachable as e:
                    unreachable.append(str(e))
                    continue
                except pf.Fail as e:
                    attempts.append(f"{where}{set_label}: {e}")
                    continue
                u = j.get("user")
                user: dict = u if isinstance(u, dict) else {}
                email = str(user.get("email") or "").lower()
                if email and want and email != want:
                    attempts.append(f"{where}{set_label}: logged in as someone else")
                    names = others.setdefault(email, [])
                    if b.name not in names:
                        names.append(b.name)
                    continue
                if not email or not j.get("session_api_key") or not j.get("csrf_token"):
                    attempts.append(f"{where}{set_label}: " + (
                        "nobody is logged in" if not email else
                        "the session came back without a key"))
                    continue
                if not want:
                    # the first login is trusted and remembered: from now on a
                    # login as anyone else is caught, not silently used
                    self._learn_email(email)
                s = Session(cookie, j["session_api_key"], j["csrf_token"], email,
                            str(user.get("id") or ""), account or "", time.time(), b.key)
                self._last = b.key
                if pinned is None:
                    self._log(f"auto: the Dashboard login was found in {b.name}")
                if save:
                    self._save(s)
                return s
        if others:
            where_others = _join(list(dict.fromkeys(n for ns in others.values() for n in ns)))
            raise WrongUser(self._wrong_user(where_others, list(others)))
        if unreadable:
            b, why = unreadable[0]
            raise BrowserUnreadable(self._way_out(why, b))
        if unreachable and not attempts:
            raise SessionError("Stripe did not answer: " + "; ".join(unreachable[:2])
                               + ". Check the network and call again.")
        if broken and not attempts:
            raise SessionError("; ".join(broken[:2]))
        tried = (" (" + "; ".join(attempts[:3]) + ")") if attempts else ""
        if pinned is not None:
            raise LoginNeeded(f"nobody usable is logged in to the Stripe Dashboard in "
                              f"{pinned.name}{tried}", target=pinned)
        # a store closed to this process may hold the login; only the default
        # browser's counts (every Mac has Safari, and a Chrome user's login
        # page must not wait on Safari's Full Disk Access)
        for b, why in blocked:
            if b.key == default[0]:
                raise BrowserUnreadable(self._way_out(why, b))
        target, note = self._wall_target(found, blocked, default)
        if target is None:
            why = blocked[0][1] if blocked else (
                "no browser strike reads is installed here (it reads Firefox and the "
                "browsers built on it, Safari, Chrome, Chromium, Brave, Edge, Arc, "
                "Vivaldi, Opera and Opera GX)")
            if default[0] is None and default[1]:
                why = f"your default browser, {default[1]}, is not one strike reads; {why}"
            raise BrowserUnreadable(why.rstrip(". ") + ".")
        checked = _join([b.name for b in found
                         if b.has_app and b.key not in {x.key for x, _ in blocked}])
        raise LoginNeeded(f"nobody is logged in to the Stripe Dashboard in {checked}{tried}",
                          target=target, note=note)

    def _learn_email(self, email: str) -> None:
        self.cfg["expected_email"] = email
        self.cfg.setdefault("origin", {})["expected_email"] = "learned"
        try:
            config_mod.learn(self._name, expected_email=email)
            self._log(f"first login: remembered the Dashboard user in "
                      f"{_tilde(config_mod.identity_path())}")
        except (OSError, config_mod.ConfigError) as e:
            self._log(f"could not remember the Dashboard user: {e}")

    def _wrong_user(self, label: str, others: list[str]) -> str:
        want = self.cfg.get("expected_email")
        origin = (self.cfg.get("origin") or {}).get("expected_email", "file")
        who = _join(others)
        named, label = label, label.replace(" and ", " or ")   # "log in … in A or B"
        if origin == "learned":
            how = (f"strike learned {want} at its first login. To work as {who} now, "
                   "run session action=forget (or the CLI's `session forget`) and call "
                   f"again; to stay {want}, log in as {want} in {label}")
        elif origin.startswith("env "):
            var = origin[4:]
            how = (f"{var} (the strike plugin's expected email setting) names {want}: "
                   f"change it to {who}, or log in as {want} in {label}; a changed "
                   "setting takes effect when the MCP server restarts")
        else:
            how = (f"either log in to the Dashboard in {label} as the expected user, or "
                   f"set expected_email in {_tilde(self.cfg.get('source'))} to the user "
                   "who is logged in (the change takes effect when the MCP server, "
                   "panel or CLI restarts)")
        verb = "are" if " and " in named else "is"
        return f"{named} {verb} logged in to the Dashboard as {who}, not the expected user: {how}."

    def _save(self, s: Session) -> None:
        pf = _panel_fetcher()
        try:
            pf.save_local(self._dir, self._name, {
                "cookie": s.cookie, "uk": s.uk, "csrf": s.csrf, "ts": s.fetched_at,
                "email": s.email, "user_id": s.user_id, "account_id": s.account_id,
                "browser": s.browser,
            })
        except pf.Fail as e:
            raise SessionError(str(e)) from e

    # -- public API ----------------------------------------------------------

    def current(self, wall: bool = False) -> Session:
        """The newest session on disk, fetched if absent. With `wall`, a
        browser nobody is logged in to opens the login wall (the first call
        of a new user); without, it raises LoginNeeded."""
        s = self._load_disk()
        if s:
            return s
        with self._exclusive():
            s = self._load_disk()
            if s:
                return s
            if not wall:
                return self._fetch()
            return self._fetch_or_wall("first call")

    def refresh(self, reason: str = "", stale: Session | None = None) -> Session:
        """A new session; when nobody is logged in, the login wall (blocks up
        to the configured timeout waiting for the human). `stale` is the
        session the caller saw fail: if another caller replaced it while this
        one waited, that replacement is returned and nothing is fetched."""
        with self._exclusive():
            if stale is not None:
                s = self._load_disk()
                if s and s.uk != stale.uk:
                    return s
            return self._fetch_or_wall(reason)

    def _fetch_or_wall(self, reason: str) -> Session:
        try:
            return self._fetch()
        except LoginNeeded as e:
            self._log(f"no session ({reason}): {e}")
            failed = self._wall_failed
            if failed and time.monotonic() - failed[0] < WALL_MEMO_S:
                # a wall just failed for another caller (a batch has several
                # reads in flight): one wall per minute, not one each
                raise SessionError(failed[1]) from e
            try:
                return self._login_wall(e)
            except SessionError as w:
                # remember a wait that ran out or was declined; not a
                # cancelled call, nor a failure a login cannot fix (the
                # next call must see the cause as it is then)
                if type(w) is SessionError:
                    self._wall_failed = (time.monotonic(), str(w))
                raise

    def _open_login(self, b) -> bool:
        """Raise browser `b` at the login page. False when it could not."""
        pf = _panel_fetcher()
        try:
            if pf.MAC:
                app = pf.app_for(b, prefer=pf.default_bundle() or "")
                if app is not None:
                    cmd = ["open", "-a", str(app), LOGIN_URL]
                elif b.bundles:
                    cmd = ["open", "-b", b.bundles[0], LOGIN_URL]
                else:
                    return False
                r = subprocess.run(cmd, check=False, timeout=30, capture_output=True)
                return r.returncode == 0
            if pf.LINUX:
                exe = shutil.which("firefox") or shutil.which("xdg-open")
                if not exe:
                    return False
                subprocess.Popen([exe, LOGIN_URL], stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 start_new_session=True)
                return True
        except (OSError, subprocess.SubprocessError):
            pass
        return False

    def _login_wall(self, cause: Exception) -> Session:
        """Browser up at the login page, the user told, poll until the login
        lands (the probe sweep's 2026-12-12 flow, now on first use too).
        Timeout (config, default 300 s), a declined prompt, or a failure a
        login cannot fix raises."""
        target = getattr(cause, "target", None)
        note = getattr(cause, "note", "")
        label = target.name if target is not None else self.browser_label()
        # the config refuses anything outside 1–3600 s; never wait forever
        cap = min(max(float(self.cfg.get("login_wall_timeout_s") or 0), 1.0), 3600.0)
        opened = self._open_login(target) if target is not None else False
        want = self.cfg.get("expected_email")
        where = (f"the login page is open in {label}" if opened
                 else f"open {LOGIN_URL} in {label}")
        text = (f"Stripe login needed: {where}" + (f" ({note})" if note else "")
                + f". Log in{' as ' + want if want else ''}; "
                f"strike checks every {WALL_POLL_S:.0f} s for up to {cap:.0f} s.")
        self._log(f"login wall: {cause}; {text}")
        ui = self.ui
        self._say(ui, text)
        prompt = self._ask(ui, text + " Accept once you are logged in; Decline to stop waiting.")
        t0 = time.monotonic()
        next_poll = t0 + WALL_POLL_S
        next_note = t0 + WALL_NOTE_S
        try:
            while True:
                if self._gone(ui):
                    raise Cancelled("the call was cancelled while it waited for the "
                                    f"Stripe login; log in at {LOGIN_URL} in {label} "
                                    "and call again")
                answer = prompt.answer() if prompt else None
                if answer == "decline":
                    raise SessionError("you declined the login request, so nothing was "
                                       f"called. Log in at {LOGIN_URL} in {label} and call again")
                if answer == "cancel":
                    # a dismissed dialog, or a client with nobody to ask
                    # (Claude Code -p answers "cancel" at once, measured
                    # 2026-12-15): stop asking, keep checking the browser
                    if prompt is not None:
                        prompt.close()
                    prompt = None
                    answer = None
                now = time.monotonic()
                if answer == "accept" or now >= next_poll:
                    try:
                        s = self._fetch()
                    except LoginNeeded as e:
                        if answer == "accept":
                            prompt = self._ask(ui, f"Still not logged in ({e}). Log in at "
                                               f"{LOGIN_URL} in {label}, then Accept; "
                                               "Decline to stop waiting.")
                    except SessionError as e:
                        if isinstance(e, (WrongUser, BrowserUnreadable)):
                            raise       # a login would not fix these
                        self._log(f"login wall: {e}")
                    else:
                        seen = _panel_fetcher().browser_name(s.browser) if s.browser else ""
                        self._say(ui, f"logged in as {s.email}" + (f" in {seen}" if seen else "")
                                  + "; carrying on")
                        return s
                    next_poll = time.monotonic() + WALL_POLL_S
                elapsed = time.monotonic() - t0
                if elapsed >= cap:
                    raise SessionError(
                        f"no login within {cap:.0f} s "
                        f"({'the login page was opened' if opened else 'the browser could not be opened'}"
                        f" in {label}); log in at {LOGIN_URL} and call again") from cause
                if time.monotonic() >= next_note:
                    self._say(ui, f"still waiting for the Stripe login in {label} "
                                  f"({cap - elapsed:.0f} s left)")
                    next_note = time.monotonic() + WALL_NOTE_S
                time.sleep(max(0.02, min(0.5 if prompt else 1.0,
                                         next_poll - time.monotonic())))
        finally:
            if prompt:
                prompt.close()

    @staticmethod
    def _say(ui, text: str) -> None:
        if ui is not None:
            try:
                ui.notify(text)
            except Exception:  # noqa: BLE001 — telling the user must not end the wait
                pass

    @staticmethod
    def _ask(ui, text: str):
        if ui is None:
            return None
        try:
            return ui.ask(text)
        except Exception:  # noqa: BLE001 — a client that cannot ask still gets the wait
            return None

    @staticmethod
    def _gone(ui) -> bool:
        """True when the front end says nobody is waiting any more (the call
        was cancelled, or the client went away)."""
        check = getattr(ui, "cancelled", None)
        if check is None:
            return False
        try:
            return bool(check())
        except Exception:  # noqa: BLE001 — a broken check must not end the wait
            return False

    def forget(self) -> list[str]:
        """Drop the saved session and what the first login taught (the
        learned email and account), so the next call starts over from the
        browser's login. Returns what was removed."""
        gone = []
        with self._exclusive():
            for p in (self._sess_path(), self._cookie_path()):
                try:
                    p.unlink()
                    gone.append("the saved session")
                except FileNotFoundError:
                    pass
            known = config_mod.identity(self._name)
            if known.get("account_id") or known.get("expected_email"):
                try:
                    config_mod.learn(self._name, account_id=None, expected_email=None)
                except (OSError, config_mod.ConfigError) as e:
                    raise SessionError(f"could not forget the learned identity: {e}") from e
                gone.append("the learned " + " and ".join(
                    k.replace("_", " ") for k in ("expected_email", "account_id") if known.get(k)))
            origin = self.cfg.get("origin") or {}
            for key in ("expected_email", "account_id"):
                if origin.get(key) == "learned":
                    self.cfg[key] = None
                    origin[key] = "default"
            self._wall_failed = None
        return sorted(set(gone))

    def status(self) -> dict:
        """Config check + session facts, secrets never included."""
        origin = self.cfg.get("origin") or {}
        out = {"config": _tilde(self.cfg.get("source")) if self.cfg.get("source") else "none (defaults)",
               "account_id": self.cfg.get("account_id") or "not known yet (learned at the first call)",
               "account_from": origin.get("account_id", "file"),
               "expected_email": self.cfg.get("expected_email") or "the first login (then remembered)",
               "email_from": origin.get("expected_email", "file"),
               "allow_writes": bool(self.cfg.get("allow_writes"))}
        try:
            s = self._load_disk()
        except Exception:  # noqa: BLE001 — status never fails
            s = None
        if self.setting != "auto":
            try:
                pinned = self._pinned()
                out["browser"] = pinned.name if pinned is not None else self.setting
            except SessionError as e:
                out["browser"] = f"{self.setting} — {e}"
        elif s is not None and s.browser:
            out["browser"] = f"auto — the session came from {_panel_fetcher().browser_name(s.browser)}"
        else:
            out["browser"] = "auto — the browser you are logged in to the Dashboard with, found at the first call"
        out["session"] = s.describe() if s else "none on disk (fetched at the first call)"
        return out


def discover_account(mgr: SessionManager) -> str:
    """The account to use when none is configured: the login's one live
    account. Several, or none, is the user's call — refused with how to set
    it; other accounts are counted, never named. Remembered once found."""
    s = mgr.current(wall=True)
    pf = _panel_fetcher()
    try:
        found = pf.accounts(s.cookie)
    except pf.Unreachable as e:
        raise SessionError(f"Stripe did not answer: {e}") from e
    except pf.Fail as e:
        raise SessionError(f"the login's accounts could not be listed: {e}") from e
    live = [a["id"] for a in found if not a["sandbox"]]
    where = ("set account_id — in Claude Code the strike plugin's account setting "
             "(STRIKE_ACCOUNT_ID), else account_id in a config file (agent-suite/"
             "config.example.json shows one)")
    if len(live) != 1:
        n = len(live)
        raise config_mod.ConfigError(
            (f"the Dashboard login {s.email} has {n} accounts and strike will not pick "
             if n else f"the Dashboard login {s.email} has no live account to use, ")
            + f"one for you: {where}. The id is the acct_… in the Dashboard's address "
            "(dashboard.stripe.com/acct_…/…)")
    acct = live[0]
    config_mod.apply_identity(mgr.cfg, "account_id", acct)
    mgr.cfg.setdefault("origin", {})["account_id"] = "learned"
    try:
        config_mod.learn(mgr.cfg["session"]["name"], account_id=acct)
    except (OSError, config_mod.ConfigError) as e:
        mgr._log(f"could not remember the account: {e}")
    return acct

