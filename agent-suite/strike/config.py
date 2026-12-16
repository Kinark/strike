"""One config for every front end of the strike engine (MCP server, CLI,
panel), and where the engine keeps its state.

Nothing has to be configured: with no file at all, strike reads the login of
the default browser, learns the email it belongs to at the first call and
uses the login's account when it has exactly one (both remembered in
identity.json beside the memory; see `learn`).

Which file is read, first match wins:

  1. $STRIKE_CONFIG                      an explicit file; it must exist
  2. <strike home>/config.json           $STRIKE_HOME, else
                                         ${XDG_CONFIG_HOME:-~/.config}/strike —
                                         used only when that directory exists;
                                         nothing here creates it
  3. $CLAUDE_PLUGIN_DATA/config.json     a Claude Code plugin install's own
                                         data dir (kept across updates)
  4. agent-suite/local/config.json       the suite's file (gitignored)
  5. panel/local/config.json             the panel's file (gitignored, repo only)

Then the environment, when set and not empty: STRIKE_ACCOUNT_ID,
STRIKE_EXPECTED_EMAIL and STRIKE_BROWSER override the file (the Claude Code
plugin passes its settings this way). Then what a first login taught
(identity.json), for a key still unset. Then the defaults.

State follows the home: memory.json, identity.json and details.json live in
the strike home when it exists; else where an older install already keeps
them (agent-suite/local/); else in $CLAUDE_PLUGIN_DATA; else agent-suite/local/.
Sessions default to /tmp/strike-<uid>/session — tokens die in /tmp — unless
the config names a dir.

Validation never echoes a value: errors name the key, not what it held.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SUITE_ROOT = HERE.parent
REPO_ROOT = SUITE_ROOT.parent

# "auto" finds the browser the user is logged in to the Dashboard with
# (session.py). The others name one: these keys, a browser's or app's name
# ("Google Chrome"), or an installed browser built on Firefox ("zen",
# "librewolf"), which is why a name is checked for shape here and resolved
# against what is installed when it is used (fetcher.find). The Chromium
# family keeps its cookies encrypted with a key in the Keychain, which macOS
# asks the user to release the first time (fetcher.py).
BROWSERS = ("auto", "firefox", "safari", "chrome", "chromium", "brave", "edge",
            "arc", "vivaldi", "opera", "opera-gx")
BROWSER_RE = re.compile(r"[a-z0-9][a-z0-9 ._+-]{0,39}")
# the environment names a setting per key; empty (an unset plugin option) is unset
ENV = {"account_id": "STRIKE_ACCOUNT_ID", "expected_email": "STRIKE_EXPECTED_EMAIL",
       "browser": "STRIKE_BROWSER"}
ACCOUNT_RE = re.compile(r"acct_[A-Za-z0-9]+")
V1_VERSION = "2025-06-30.basil"
GATEWAY_VERSION = "2026-12-02-19.internal"
LOGIN_WALL_S = 300

SUITE_CONFIG = SUITE_ROOT / "local" / "config.json"
PANEL_CONFIG = REPO_ROOT / "panel" / "local" / "config.json"


class ConfigError(Exception):
    """No usable config: missing, not JSON, or a key that cannot be right."""


def home() -> Path | None:
    """The strike home if the user made one: $STRIKE_HOME, else
    ${XDG_CONFIG_HOME:-~/.config}/strike when that directory exists."""
    env = os.environ.get("STRIKE_HOME")
    if env:
        return Path(env).expanduser()
    base = os.environ.get("XDG_CONFIG_HOME") or "~/.config"
    d = Path(base).expanduser() / "strike"
    return d if d.is_dir() else None


def plugin_data() -> Path | None:
    """A Claude Code plugin's data dir ($CLAUDE_PLUGIN_DATA): kept across
    plugin updates, unlike the plugin's own folder."""
    env = _env("CLAUDE_PLUGIN_DATA")
    return Path(env).expanduser() if env else None


def _env(name: str) -> str:
    """An environment value, or "" — also for a placeholder a client did not
    expand (a plugin option read by a Claude Code too old to fill it in)."""
    v = os.environ.get(name, "").strip()
    return "" if v.startswith("${") else v


def candidates() -> list[Path]:
    env = os.environ.get("STRIKE_CONFIG")
    if env:
        return [Path(env).expanduser()]
    h, pd = home(), plugin_data()
    return (([h / "config.json"] if h else []) + ([pd / "config.json"] if pd else [])
            + [SUITE_CONFIG, PANEL_CONFIG])


def find() -> Path | None:
    """The config file in use, or None: no file is needed."""
    paths = candidates()
    for p in paths:
        if p.is_file():
            return p
    if os.environ.get("STRIKE_CONFIG"):
        raise ConfigError(f"STRIKE_CONFIG names {paths[0]}, which does not exist")
    return None


def tilde(path) -> str:
    """A path as the user would type it: ~ for the home directory."""
    p, h = str(path), str(Path.home())
    return "~" + p[len(h):] if p == h or p.startswith(h + "/") else p


def default_session_dir() -> str:
    return f"/tmp/strike-{os.getuid()}/session"


def private_dir(path: Path | str) -> Path:
    """Make (or accept) a directory that only this user can enter, for the
    session, the response store and the log. /tmp is shared: a directory or
    symlink another user planted there first would hold our tokens or hand us
    theirs, so every directory on the way must belong to this user or root,
    and the leaf is forced to 0700."""
    p = Path(path).expanduser()
    p.mkdir(mode=0o700, parents=True, exist_ok=True)
    real = p.resolve()
    uid = os.getuid()
    for d in (real, *real.parents):
        st = os.stat(d)
        # the leaf must be ours; above it, ours or root's
        if st.st_uid != uid and (d == real or st.st_uid != 0):
            raise ConfigError(f"{d} belongs to another user; remove it, or set "
                              "session.dir in the config to a directory of your own")
    if not real.is_dir():
        raise ConfigError(f"{real} is not a directory")
    if os.stat(real).st_mode & 0o077:
        os.chmod(real, 0o700)
    return real


def load(path: Path | str | None = None, env: bool = True,
         learned: bool = True) -> dict:
    """Read and validate the config; return the normalized shape every front
    end uses. `path` overrides the lookup (tests, tools); `env` and `learned`
    switch off the environment and identity.json layers (tests).

    cfg["origin"] says where each identity key came from, for messages:
    "file", "env STRIKE_…", "learned" or "default"."""
    p = Path(path) if path else find()
    raw: dict = {}
    if p is not None:
        if not p.is_file():
            raise ConfigError(f"no config at {p}")
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError) as e:
            raise ConfigError(f"config {p} cannot be read: {e}") from e
        except json.JSONDecodeError as e:
            raise ConfigError(f"config {p} is not valid JSON: {e}") from e
        if not isinstance(raw, dict):
            raise ConfigError(f"config {p} must be a JSON object")
    raw = dict(raw)
    sess = raw.get("session")
    if sess is None:
        sess = {}
    if not isinstance(sess, dict):
        raise ConfigError("config session must be an object")
    raw["session"] = dict(sess)
    origin = {"account_id": "file" if raw.get("account_id") else "default",
              "expected_email": "file" if raw.get("expected_email") else "default",
              "browser": "file" if raw["session"].get("browser") else "default"}
    if env:
        for key, var in ENV.items():
            v = _env(var)
            if not v:
                continue
            if key == "browser":
                raw["session"]["browser"] = v.lower()
            else:
                raw[key] = v
            origin[key] = f"env {var}"
    cfg = normalize(raw)
    cfg["source"] = str(p) if p is not None else None
    cfg["origin"] = origin
    if learned:
        known = identity(cfg["session"]["name"])
        for key in ("account_id", "expected_email"):
            if not cfg.get(key) and known.get(key):
                apply_identity(cfg, key, known[key])
                origin[key] = "learned"
    return cfg


def apply_identity(cfg: dict, key: str, value: str) -> None:
    """Set a learned account or email on a loaded config, keeping its
    derived fields (the account allowlist) in step."""
    if key == "account_id":
        value = _account(value)
        cfg["account_id"] = value
        rest = [a for a in cfg["accounts"] if a["id"] != value]
        cfg["accounts"] = [{"id": value, "label": cfg.get("label") or ""}] + rest
    elif key == "expected_email":
        cfg["expected_email"] = _email(value)
    else:
        raise KeyError(key)


def _account(v) -> str:
    v = str(v or "").strip()
    if not ACCOUNT_RE.fullmatch(v):
        raise ConfigError("an account id must look like acct_… (letters and digits)")
    return v


def _email(v) -> str:
    v = str(v or "").strip().lower()
    if "@" not in v or any(c.isspace() for c in v):
        raise ConfigError("expected_email must be an email address")
    return v


def normalize(raw: dict) -> dict:
    cfg = {k: v for k, v in raw.items() if not k.startswith("//")}
    sess = cfg.get("session")
    if sess is None:
        sess = {}
    if not isinstance(sess, dict):
        raise ConfigError("config session must be an object")
    sess = dict(sess)
    browser = " ".join(str(sess.get("browser") or "auto").lower().split())
    if not BROWSER_RE.fullmatch(browser):
        raise ConfigError("config session.browser must be auto or a browser's name "
                          f"({', '.join(BROWSERS[1:])}, or one built on Firefox)")
    sess["browser"] = browser
    sess["dir"] = str(Path(sess.get("dir") or default_session_dir()).expanduser())
    name = str(sess.get("name") or "me")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", name):
        # it names files in the session dir
        raise ConfigError("config session.name must be letters, digits, '.', '_' or '-'")
    sess["name"] = name
    cfg["session"] = sess
    # both may be absent: learned at the first login (see `learn`)
    cfg["account_id"] = _account(cfg["account_id"]) if cfg.get("account_id") else None
    cfg["expected_email"] = (_email(cfg["expected_email"]) if cfg.get("expected_email")
                             else None)

    # the account allowlist: the configured account first, then any extras;
    # nothing outside it is ever called, whatever a response lists
    accounts = ([{"id": cfg["account_id"], "label": cfg.get("label") or ""}]
                if cfg["account_id"] else [])
    for extra in cfg.get("accounts") or []:
        item = {"id": extra, "label": ""} if isinstance(extra, str) else dict(extra)
        if item.get("id") and all(a["id"] != item["id"] for a in accounts):
            accounts.append({"id": _account(item["id"]), "label": item.get("label") or ""})
    cfg["accounts"] = accounts

    # two versions, as measured: /v1 and /ajax reject the gateway's internal
    # version ("unknown_api_version"). An old single `stripe_version` key held
    # the internal one, so it only ever seeds the gateway default.
    legacy = str(cfg.get("stripe_version") or "")
    cfg.setdefault("stripe_version_v1", V1_VERSION)
    cfg.setdefault("stripe_version_gateway",
                   legacy if legacy.endswith(".internal") else GATEWAY_VERSION)
    wall = cfg.get("login_wall_timeout_s", LOGIN_WALL_S)
    if isinstance(wall, bool) or not isinstance(wall, (int, float)) or not 1 <= wall <= 3600:
        # 0 or null used to mean "wait forever" by accident
        raise ConfigError("config login_wall_timeout_s must be a number of seconds, 1–3600")
    cfg["login_wall_timeout_s"] = wall
    cfg["allow_writes"] = cfg.get("allow_writes") is True
    return cfg


def state_dir() -> Path:
    """Where memory.json and identity.json live (see the module doc)."""
    h = home()
    if h:
        return h
    legacy = SUITE_ROOT / "local"
    if (legacy / "memory.json").exists() or (legacy / "identity.json").exists():
        return legacy
    return plugin_data() or legacy


def memory_path() -> Path:
    return state_dir() / "memory.json"


def identity_path() -> Path:
    return state_dir() / "identity.json"


def identity(name: str) -> dict:
    """What the first login taught for this session name: {account_id,
    expected_email, learned_at}. Unreadable or odd → nothing learned."""
    try:
        doc = json.loads(identity_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    got = doc.get(name) if isinstance(doc, dict) else None
    if not isinstance(got, dict):
        return {}
    out = {}
    for key, check in (("account_id", _account), ("expected_email", _email)):
        try:
            if got.get(key):
                out[key] = check(got[key])
        except ConfigError:
            pass
    if out and isinstance(got.get("learned_at"), str):
        out["learned_at"] = got["learned_at"]
    return out


def learn(name: str, **values) -> Path:
    """Remember what a login taught (account_id, expected_email) for this
    session name, so the next start knows it. Written atomically, 0600; a
    value given as None is forgotten."""
    p = identity_path()
    d = p.parent
    d.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        doc = {}
    if not isinstance(doc, dict):
        doc = {}
    got = doc.get(name)
    cur: dict[str, str] = dict(got) if isinstance(got, dict) else {}
    for key, v in values.items():
        if key not in ("account_id", "expected_email"):
            raise KeyError(key)
        if v is None:
            cur.pop(key, None)
        else:
            cur[key] = _account(v) if key == "account_id" else _email(v)
    if any(k in cur for k in ("account_id", "expected_email")):
        cur["learned_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        doc[name] = cur
    else:
        doc.pop(name, None)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".identity.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(doc, f, indent=1, sort_keys=True)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, p)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return p


def details_path() -> Path:
    h = home()
    return h / "details.json" if h else REPO_ROOT / "panel" / "local" / "details.json"
