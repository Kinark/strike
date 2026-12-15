#!/usr/bin/env python3
"""Build the Portal (goal 1) from the private foundation into public/.

Parses foundation-resources/ (api-spec.lap, references.tsv, schemas.graphql,
stripe-openapi-specs.yaml), scrubs every emitted string by pattern, emits the
static site into public/ (data chunks + coverage + schema surfaces), copies the
portal/ source tree in (recursively, minus dev tooling — node_modules, scripts,
tests, package.json, eslint config), then runs the scrub gate over the output.
A planted-leak self-test proves the gate catches what it must first.

Run:  python3 -I tools/build_portal.py
"""

from __future__ import annotations

import base64
import binascii
import functools
import json
import os
import re
import shutil
import sys
import tempfile
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import taxonomy  # noqa: E402  (sibling module; -I drops the script dir from sys.path)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FOUNDATION = os.path.join(ROOT, "foundation-resources")
PORTAL_SRC = os.path.join(ROOT, "portal")
OUT = os.path.join(ROOT, "public")
OUT_DATA = os.path.join(OUT, "data")

# The scrub: pattern → placeholder, by shape, not by list. GATE_RE is the
# contract (CLAUDE.md, "Hard rules"); every value it names, the scrub removes.
# Nothing here names a real person, address or account: values that only a
# list can catch (names, the off-limits account) come from a private file
# beside this one (see PRIVATE TERMS below).
#
# OBJECT_ID is every other Stripe object id: a lowercase prefix of up to 12
# characters, `_`, optionally `live_`/`test_`, then 14 or more letters and
# digits that are not a word (`_is_id`): a digit and a letter, or, with no
# digit (`uh_…` and `req_…` were seen), at least a quarter of the letters
# upper case. A random id has about half; a camelCase name joined by `_` has
# about a tenth (`experimental_disableErrorPropagation`: 2 of 33). The
# foundation's observed values carry the account's own payouts, persons, bank
# accounts, charges, workspaces and so on (ch_ po_ person_ ba_ pi_ ic_ wksp_
# … — 20 families in the lap, 30 with the probe overlay); a list of prefixes
# would miss the next family, so the shape is the rule. Words joined by `_`
# never match (the body has no `_`). The prefix is kept: `po_<ID>` still says
# what the value is.
OBJECT_ID = (r"(?<![A-Za-z0-9_])([a-z][a-z0-9]{0,11}_(?:(?:live|test)_)?)"
             r"([A-Za-z0-9]{14,})(?![A-Za-z0-9_])")
_OBJECT_ID_RE = re.compile(OBJECT_ID)


def _is_id(body: str) -> bool:
    if any(c.isdigit() for c in body):
        return any(c.isalpha() for c in body)
    upper = sum(c.isupper() for c in body)
    return upper >= 3 and upper < len(body) and upper * 4 >= len(body)


def _ids(text: str) -> list[re.Match[str]]:
    return [m for m in _OBJECT_ID_RE.finditer(text) if _is_id(m.group(2))]


# Any email address outside the domains that are public by design: the
# documentation domains (RFC 2606) and Stripe's own, in any case (a domain
# is case-insensitive: "A@Example.com" is as public as "a@example.com").
_PUBLIC_MAIL = r"(?i:example\.(?:com|org|net)|(?:[a-z0-9-]+\.)*stripe\.com)(?![A-Za-z0-9-]|\.[A-Za-z0-9])"
EMAIL = (r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@(?!" + _PUBLIC_MAIL + r")"
         r"[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}(?![A-Za-z0-9-])")
# A home directory names its user.
LOCAL_PATH = r"(?<![A-Za-z0-9_.~-])/(?:Users|home)/(?!Shared(?![A-Za-z0-9._-]))[A-Za-z0-9._-]+"

SCRUB_PATTERNS = [
    (re.compile(r"acct_[A-Za-z0-9]{8,}"), "<ACCOUNT_ID>"),
    (re.compile(r"usr_[A-Za-z0-9]{8,}"), "<USER_ID>"),
    (re.compile(r"uk_live_[A-Za-z0-9]+"), "<SESSION_KEY>"),
    (re.compile(r"uk_test_[A-Za-z0-9]+"), "<TEST_SESSION_KEY>"),
    (re.compile(EMAIL), "<EMAIL>"),
    (re.compile(LOCAL_PATH), "~"),
    (_OBJECT_ID_RE, lambda m: m.group(1) + "<ID>" if _is_id(m.group(2)) else m.group(0)),
]

_GATE_FIXED = (r"acct_[A-Za-z0-9]{8,}|usr_[A-Za-z0-9]{8,}|uk_live_[A-Za-z0-9]+|csrf[^ \n]*="
               r"|" + LOCAL_PATH)
GATE_RE = re.compile(_GATE_FIXED + r"|" + EMAIL)  # plus object ids, hidden ids, private terms: `leaks`
_GATE_NO_MAIL = re.compile(_GATE_FIXED)
_EMAIL_RE = re.compile(EMAIL)

# HIDDEN IDS. An observed value can carry an id inside base64 (a protobuf
# cursor or token whose bytes hold `acct_…`); no text pattern sees it. Every
# run of 20+ base64 characters is decoded at the four offsets a run can start
# at (a `%23` before it shifts the alignment), and a run whose bytes hold an
# account or user id, an object id or an email is replaced whole.
_B64_RUN = re.compile(r"[A-Za-z0-9+/_-]{20,}")
_HIDDEN = re.compile(rb"acct_[A-Za-z0-9]{8,}|usr_[A-Za-z0-9]{8,}|" + EMAIL.encode()
                     + rb"|(?<![A-Za-z0-9_])[a-z][a-z0-9]{0,11}_(?=[A-Za-z0-9]*[0-9])"
                       rb"(?=[A-Za-z0-9]*[A-Za-z])[A-Za-z0-9]{14,}")


@functools.lru_cache(maxsize=1 << 16)  # the same runs recur in every file of a build
def _hides_an_id(run: str) -> bool:
    if not _maybe_b64(run):
        return False
    std = run.replace("-", "+").replace("_", "/")
    for off in range(4):
        part = std[off:]
        part = part[: len(part) - len(part) % 4]
        if len(part) < 16:
            break
        try:
            raw = base64.b64decode(part, validate=True)
        except (binascii.Error, ValueError):
            continue
        if _HIDDEN.search(raw):
            return True
    return False


def _hidden_runs(text: str) -> list[str]:
    return [m.group(0) for m in _B64_RUN.finditer(text) if _hides_an_id(m.group(0))]


def _maybe_b64(run: str) -> bool:
    """A cheap first look: base64 of 15+ bytes holding an id has upper and
    lower case; a snake_case or ALL-CAPS identifier has one of them."""
    return not run.islower() and not run.isupper()


# PRIVATE TERMS. Names, addresses, phone numbers and the off-limits account
# have no shape; they are a list, and the list is private: one term per line
# in tools/local/private-terms.txt (gitignored; $STRIKE_PRIVATE_TERMS names
# another file), `term => <PLACEHOLDER>` to choose the placeholder (default
# <PRIVATE>), full-line `#` comments. Matched whole-token, any case. The
# build refuses to run without the file (an empty one is a decision; a
# missing one is an accident); the gate run by hand only warns.
PRIVATE_TERMS_FILE = os.environ.get("STRIKE_PRIVATE_TERMS") or os.path.join(
    ROOT, "tools", "local", "private-terms.txt")


def load_private_terms(path: str) -> list[tuple[re.Pattern[str], str, tuple[str, ...]]] | None:
    """[(pattern, placeholder, terms in lower case, longest first)] per
    placeholder, or None when the file does not exist."""
    try:
        with open(path, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    except FileNotFoundError:
        return None
    by_placeholder: dict[str, list[str]] = {}
    for n, line in enumerate(lines, 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        term, _, ph = line.partition("=>")
        term, ph = term.strip(), ph.strip() or "<PRIVATE>"
        if len(term) < 3:
            raise SystemExit(f"{path}:{n}: a private term needs 3 or more characters")
        by_placeholder.setdefault(ph, []).append(term)
    out = []
    for ph, terms in sorted(by_placeholder.items()):
        terms = sorted(set(terms), key=lambda t: (-len(t), t))
        out.append((re.compile(r"(?<![A-Za-z0-9])(?:" + "|".join(map(re.escape, terms))
                               + r")(?![A-Za-z0-9])", re.IGNORECASE),
                    ph, tuple(t.casefold() for t in terms)))
    return out


_ALNUM = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")


def _has_term(folded: str, lits: tuple[str, ...]) -> bool:
    """Whether a term stands whole in `folded` (the text casefolded): what
    the group's pattern would find, by str.find, which runs in C. One
    case-insensitive alternation over 20 MB takes 1.6 s; this, milliseconds.
    It only decides whether the pattern runs at all, so it errs wide."""
    n = len(folded)
    for t in lits:
        i = folded.find(t)
        while i != -1:
            j = i + len(t)
            if (i == 0 or folded[i - 1] not in _ALNUM) and (j == n or folded[j] not in _ALNUM):
                return True
            i = folded.find(t, i + 1)
    return False


PRIVATE_TERMS = load_private_terms(PRIVATE_TERMS_FILE)


def require_private_terms() -> None:
    if PRIVATE_TERMS is None:
        raise SystemExit(
            f"no private terms file at {PRIVATE_TERMS_FILE}: the scrub cannot remove names it "
            "has not been given. Create it (one term per line: names, addresses, phone "
            "numbers, accounts that must never ship; `term => <PLACEHOLDER>` to choose the "
            "placeholder; an empty file is allowed) and build again.")


def leaks(text: str) -> list[str]:
    """Every gated value in `text`, as labels safe to print: a private term
    is never echoed."""
    out = [m.group(0) for m in _GATE_NO_MAIL.finditer(text)]
    if "@" in text:
        out += [m.group(0) for m in _EMAIL_RE.finditer(text)]
    if "_" in text:
        out += [m.group(0) for m in _ids(text)]
    if PRIVATE_TERMS:
        folded = text.casefold()
        for pat, _ph, lits in PRIVATE_TERMS:
            if _has_term(folded, lits):
                out += ["<private term>"] * len(pat.findall(text))
    out += [f"<base64 hiding an id ({run[:10]}…)>" for run in _hidden_runs(text)]
    return out


# Session-surface routes: proven to invalidate the very session they ride
# (2026-12-12, twice: GET /ajax/sessions killed one browser cookie,
# /ajax/invalidate_session killed the next session mid-sweep) or part of the
# login/handoff surface that clobbers auth state. The portal warns on them
# (`sess`); the agent suite quarantines them (build_agent_suite uses this).
SESS_RE = re.compile(r"/ajax/sessions|/ajax/invalidate_session|/sessions/handoff"
                     r"|/ajax/login/|/login_as_session_role")

AUTH_VOCAB = {
    "V2-SIG+cookie+csrf",
    "uk_+csrf",
    "cookie+csrf",
    "no auth",
    "cookie",
    "uk_",
}
FLAG_VOCAB = {"schema only", "route assumed"}
CAPTURE_RE = re.compile(r"^seen (\d+)/13$")
CAPTURE_MAX = 13  # captures the foundation was merged from

warnings: list[str] = []


def warn(msg: str) -> None:
    warnings.append(msg)


def scrub(s: str) -> str:
    if _B64_RUN.search(s):
        s = _B64_RUN.sub(lambda m: "<TOKEN>" if _hides_an_id(m.group(0)) else m.group(0), s)
    for pat, repl in SCRUB_PATTERNS:
        s = pat.sub(repl, s)
    if PRIVATE_TERMS:
        folded = s.casefold()
        for pat, repl, lits in PRIVATE_TERMS:
            if _has_term(folded, lits):
                s = pat.sub(repl, s)
    return s


def scrub_obj(obj: Any) -> Any:
    """Recursively scrub every string in a structure before it is emitted;
    the result has the shape it was given."""
    if isinstance(obj, str):
        return scrub(obj)
    if isinstance(obj, list):
        return [scrub_obj(x) for x in obj]
    if isinstance(obj, dict):
        return {scrub_obj(k): scrub_obj(v) for k, v in obj.items()}
    return obj


# ---------------------------------------------------------------------------
# .lap parsing
# ---------------------------------------------------------------------------

ENDPOINT_RE = re.compile(r"^@endpoint (\S+) (.+)$")
RETURNS_RE = re.compile(r"^@returns\((\d+)\) ?(.*)$")
NAME_RE = re.compile(r"[A-Za-z0-9_\[\]!.{}-]+")


def split_params(block: str) -> list[list[str]]:
    """Split a @required/@optional body into entries.

    The body is `{name: type=observed # comment, name: …}`. Entries are
    separated by a comma followed by `name: ` at brace depth 0 *inside* the
    outer braces — values contain commas (`str=a,b`, nested `map{k: v, …}`).
    Comments (` # …`) are prose: brackets inside them are not structure.
    (Fixed 2026-12-12: the outer braces used to be counted as depth, so no
    block ever split and every multi-param endpoint showed one mangled row.)
    """
    body = block.strip()
    if body.startswith("{") and body.endswith("}"):
        body = body[1:-1]
    if not body.strip():
        return []
    entries = []
    depth = 0
    start = 0
    in_comment = False
    i = 0
    n = len(body)
    while i < n:
        c = body[i]
        if c == "#" and depth == 0 and (i == 0 or body[i - 1] == " "):
            in_comment = True
        elif not in_comment and c in "{[":
            depth += 1
        elif not in_comment and c in "}]":
            depth = max(0, depth - 1)
        elif c == "," and depth == 0:
            rest = body[i + 1 :].lstrip()
            m = NAME_RE.match(rest)
            if m and rest[m.end() : m.end() + 2] == ": ":
                entries.append(body[start:i])
                start = i + 1
                in_comment = False
        i += 1
    entries.append(body[start:])
    out = []
    for e in entries:
        e = e.strip()
        if not e:
            continue
        m = re.match(r"^([A-Za-z0-9_\[\]!.{}-]+): (.*)$", e, re.S)
        if m:
            out.append([m.group(1), m.group(2).rstrip()])
        else:
            out.append(["", e])
            warn(f"unparsable param entry: {e[:80]}")
    return out


def split_shape_comment(rest: str) -> tuple[str, str]:
    """Split a returns body into `{shape}` + trailing ` # comment`."""
    rest = rest.strip()
    if rest.startswith("{"):
        depth = 0
        for i, c in enumerate(rest):
            if c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    tail = rest[i + 1 :].strip()
                    if tail.startswith("# "):
                        return rest[: i + 1], tail[2:]
                    return rest[: i + 1], tail.strip("# ").strip()
        warn(f"unbalanced returns shape: {rest[:80]}")
        return rest, ""
    if " # " in rest:
        shape, comment = rest.split(" # ", 1)
        return shape.strip(), comment.strip()
    return rest, ""


def parse_errors(block: str) -> list[list[str]]:
    """`{400: Response, 999: Error}` → [[code, desc], ...]"""
    body = block.strip()
    if not (body.startswith("{") and body.endswith("}")):
        return []
    body = body[1:-1]
    out = []
    for m in re.finditer(r"(\d+):\s*([^,}]+)", body):
        out.append([m.group(1), m.group(2).strip()])
    return out


def parse_desc(desc: str) -> dict:
    """`kind · [operation] · [flags…] · [auth] · capture` from both ends."""
    parts = [p.strip() for p in desc.split(" · ")]
    info: dict = {
        "kind": "",
        "operation": "",
        "auth": "",
        "capture": "",
        "captureN": 0,
        "schemaOnly": False,
        "routeAssumed": False,
        "gatewayField": "",
    }
    if not parts:
        return info
    info["capture"] = parts[-1]
    m = CAPTURE_RE.match(parts[-1])
    if m:
        info["captureN"] = int(m.group(1))
    rest = parts[:-1]
    if rest and rest[-1] in AUTH_VOCAB:
        info["auth"] = rest[-1]
        rest = rest[:-1]
    while rest and rest[-1] in FLAG_VOCAB:
        if rest[-1] == "schema only":
            info["schemaOnly"] = True
        if rest[-1] == "route assumed":
            info["routeAssumed"] = True
        rest = rest[:-1]
    info["kind"] = rest[0] if rest else ""
    if len(rest) > 1:
        op = rest[1]
        if op.endswith(" (schema only)"):
            op = op[: -len(" (schema only)")]
            info["schemaOnly"] = True
        if op.endswith(" (route assumed)"):
            op = op[: -len(" (route assumed)")]
            info["routeAssumed"] = True
        m = re.match(r"^(.*) \(\+(\d+)\)$", op)
        if m:
            op = f"{m.group(1)} (+{m.group(2)})"
        info["operation"] = op
    if len(rest) > 2:
        warn(f"desc leftovers {rest[2:][:2]} in: {desc[:80]}")
    if " → " in info["kind"]:
        kind, field = info["kind"].split(" → ", 1)
        info["kind"] = kind
        info["gatewayField"] = field
    return info


def parse_lap(path: str) -> tuple[list[dict], list[str]]:
    eps: list[dict] = []
    groups: list[str] = []
    group_i = -1
    cur: dict | None = None

    def close():
        nonlocal cur
        if cur is not None:
            eps.append(cur)
            cur = None

    with open(path, encoding="utf-8") as fh:
        for line in fh:
            s = line.rstrip("\n")
            if s.startswith("@group "):
                group_i += 1
                groups.append(s[len("@group ") :].strip())
            elif s.startswith("@endpoint "):
                close()
                m = ENDPOINT_RE.match(s)
                if not m:
                    warn(f"bad @endpoint line: {s[:80]}")
                    continue
                cur = {"group": group_i, "method": m.group(1), "path": m.group(2)}
            elif s.startswith("@desc "):
                if cur is not None:
                    cur.update(parse_desc(s[len("@desc ") :]))
            elif s.startswith("@required "):
                if cur is not None:
                    cur["required"] = split_params(s[len("@required ") :])
            elif s.startswith("@optional "):
                if cur is not None:
                    cur["optional"] = split_params(s[len("@optional ") :])
            elif s.startswith("@returns("):
                if cur is not None:
                    m = RETURNS_RE.match(s)
                    if m:
                        shape, comment = split_shape_comment(m.group(2))
                        cur.setdefault("returns", []).append(
                            {"status": m.group(1), "shape": shape, "note": comment}
                        )
            elif s.startswith("@errors "):
                if cur is not None:
                    cur["errors"] = parse_errors(s[len("@errors ") :])
            elif s.startswith("@example_request "):
                if cur is not None:
                    cur["example"] = s[len("@example_request ") :].strip()
            elif s == "":
                close()
    close()
    return eps, groups


# ---------------------------------------------------------------------------
# references.tsv (two stacked TSVs; filter on the source column)
# ---------------------------------------------------------------------------


def normalize_dispatch_path(p: str) -> str:
    """`:account` → `{account}` so dispatch paths join lap paths."""
    return re.sub(r":([A-Za-z0-9_]+)", r"{\1}", p)


def load_references(path: str) -> dict:
    dispatch = []  # field, kind, method, path, permissions
    gfields = []  # field, transport, operation, op_kind, key, method, endpoint, arguments, returns, captured
    with open(path, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    # skip the two header lines (one per stacked section)
    for ln in lines:
        if not ln or ln.startswith("#"):
            continue
        cols = ln.split("\t")
        src = cols[-1]
        if src == "full-api/dispatch.tsv":
            if cols[0] == "field":
                continue
            dispatch.append(cols[:5])
        elif src == "full-api/graphql-fields.tsv":
            if cols[0] == "field":
                continue
            gfields.append(cols[:10])
    perm_by_mp: dict[tuple[str, str], list[str]] = {}
    field_by_mp: dict[tuple[str, str], str] = {}
    for f, kind, method, dpath, perms in dispatch:
        key = (method.upper(), normalize_dispatch_path(dpath))
        if key in field_by_mp:
            warn(f"duplicate dispatch row {key}")
        field_by_mp[key] = f
        plist = [p for p in perms.split(",") if p] if perms else []
        perm_by_mp.setdefault(key, [])
        perm_by_mp[key].extend(plist)
    ops_by_endpoint: dict[str, list[dict]] = {}
    for f, transport, op, op_kind, key, method, endpoint, args, rets, captured in gfields:
        if op == "-":
            continue  # root fields no captured document uses
        ops_by_endpoint.setdefault(endpoint, []).append(
            {
                "op": op,
                "kind": op_kind,
                "alias": key,
                "field": f,
                "transport": transport,
                "captured": captured,
            }
        )
    return {
        "dispatch": dispatch,
        "perm_by_mp": perm_by_mp,
        "field_by_mp": field_by_mp,
        "ops_by_endpoint": ops_by_endpoint,
    }


# ---------------------------------------------------------------------------
# schemas.graphql — root field signatures of both surfaces
# ---------------------------------------------------------------------------


ROOT_FIELD_RE = re.compile(r"^  ([A-Za-z0-9_]+)\s*([(:])")
DISPATCH_SIG_RE = re.compile(r'@v1Dispatch\(method:\s*"([A-Z]+)",\s*path:\s*"([^"]+)"')


def load_schema_roots(path: str) -> list[list[tuple[str, str, str]]]:
    """Every root field of §1 (gateway) and §2 (manage) as (name, root, sig),
    root being "query" or "mutation" and sig the whole definition on one line.

    Three shapes occur, and all three count: `name(args): T @dirs` on one
    line; `name: T` with no arguments; and a definition whose arguments span
    lines (`name(`, one argument per line with optional \"\"\" docs, `): T
    @dirs`), joined here as `name(a: A, b: B): T @dirs`. §2 repeats 368 names
    in both Query and Mutation (the GET and the POST wrapper of one route),
    so a name alone does not identify a field: see `pick_manage_sig`."""
    sections: list[list[tuple[str, str, str]]] = []
    in_root = None  # 'query' | 'mutation' | None
    pending: dict | None = None  # a definition whose arguments span lines
    in_doc = False

    with open(path, encoding="utf-8") as fh:
        for line in fh:
            s = line.rstrip("\n")
            if s.startswith("# SECTION "):
                sections.append([])
                in_root, pending, in_doc = None, None, False
                continue
            if not sections:
                continue
            if pending is not None:
                t = s.strip()
                if t.startswith('"""'):
                    # a doc block: one line ("""x""") or until its closing """
                    if not (len(t) > 3 and t.endswith('"""')):
                        in_doc = not in_doc
                    continue
                if in_doc:
                    continue
                if s.startswith("  )"):
                    sig = f"{pending['name']}({', '.join(pending['args'])}){s.strip()[1:]}"
                    sections[-1].append((pending["name"], pending["root"], sig))
                    pending = None
                elif t:
                    pending["args"].append(t.rstrip(","))
                continue
            if s.startswith("type Query {"):
                in_root = "query"
                continue
            if s.startswith("type Mutation {"):
                in_root = "mutation"
                continue
            if in_root and s == "}":
                in_root = None
                continue
            if not in_root:
                continue
            m = ROOT_FIELD_RE.match(s)
            if not m:
                continue
            if m.group(2) == "(" and s.rstrip().endswith("("):
                pending = {"name": m.group(1), "root": in_root, "args": []}
                continue
            sections[-1].append((m.group(1), in_root, s.strip()))
    if pending is not None:
        warn(f"schema: root field {pending['name']} never closed its arguments")
    if len(sections) != 2:
        warn(f"expected 2 schema sections, got {len(sections)}")
    return sections


def schema_maps(sections) -> tuple[dict[str, str], dict[str, list[tuple[str, str]]]]:
    """§1 by name (its names are unique; a repeat is warned), and §2 by name
    → every (root, sig) under it."""
    s1: dict[str, str] = {}
    for name, _root, sig in sections[0]:
        if name in s1:
            warn(f"gateway schema repeats root field {name}")
        s1.setdefault(name, sig)
    s2: dict[str, list[tuple[str, str]]] = {}
    for name, root, sig in sections[1]:
        s2.setdefault(name, []).append((root, sig))
    return s1, s2


def pick_manage_sig(cands: list[tuple[str, str]], method: str, path: str) -> str | None:
    """The §2 signature that dispatches to exactly this route: the one whose
    @v1Dispatch names the same method and path; else the one with the same
    method; else the only candidate. Never the other verb's wrapper."""
    by_method = []
    for _root, sig in cands:
        m = DISPATCH_SIG_RE.search(sig)
        if not m:
            continue
        if m.group(1) == method and normalize_dispatch_path(m.group(2)) == path:
            return sig
        if m.group(1) == method:
            by_method.append(sig)
    if len(by_method) == 1:
        return by_method[0]
    if len(cands) == 1 and not DISPATCH_SIG_RE.search(cands[0][1]):
        return cands[0][1]
    return None


PERM_SIG_RE = re.compile(r'@permission\(id\s*:\s*"[^"]*",\s*permissions\s*:\s*\[([^\]]*)\]\)')
ROUTE_SIG_RE = re.compile(r'@routeTo\(route\s*:\s*"([^"]*)"\)')


def perms_from_signature(sig: str) -> list[str]:
    m = PERM_SIG_RE.search(sig)
    if not m:
        return []
    return [p.strip().strip('"') for p in m.group(1).split(",") if p.strip().strip('"')]


# ---------------------------------------------------------------------------
# stripe-openapi-specs.yaml — the published spec, two copies
# (line-structured machine-generated YAML; scanned, not fully parsed)
# ---------------------------------------------------------------------------


def load_openapi(path: str) -> dict:
    data = {
        1: {"version": "", "paths": [], "ops": {}, "deprecated": 0, "schemas": 0, "events": []},
        2: {"version": "", "paths": [], "ops": {}, "deprecated": 0, "schemas": 0, "events": []},
    }
    section = 0
    mode = ""  # '', 'paths', 'schemas'
    cur_path = None
    cur_method = None
    cur_opid = None
    cur_dep = False
    cur_schema = None
    cur_event = None  # dict while inside x-stripeEvent block

    def close_op():
        nonlocal cur_opid, cur_dep, cur_method
        if section and cur_path and cur_method:
            prev = data[section]["ops"].get((cur_method, cur_path))
            if prev is None:
                data[section]["ops"][(cur_method, cur_path)] = {
                    "operationId": cur_opid or "",
                    "deprecated": cur_dep,
                }
                if cur_dep:
                    data[section]["deprecated"] += 1
        cur_opid = None
        cur_dep = False
        cur_method = None

    def close_event():
        nonlocal cur_event
        if section and cur_event is not None:
            data[section]["events"].append(cur_event)
        cur_event = None

    def close_schema():
        nonlocal cur_schema
        close_event()
        cur_schema = None

    with open(path, encoding="utf-8") as fh:
        for raw in fh:
            s = raw.rstrip("\n")
            if s.startswith("# SECTION "):
                close_op()
                close_schema()
                section = 1 if "SECTION 1:" in s else 2
                mode = ""
                continue
            if not section:
                continue
            if re.match(r"^  version: ", s) and not data[section]["version"]:
                data[section]["version"] = s.split(":", 1)[1].strip()
            if re.match(r"^[A-Za-z][A-Za-z/]*:", s):  # top-level key
                close_op()
                close_schema()
                key = s.split(":", 1)[0]
                mode = "schemas" if key == "components" else (key if key == "paths" else "")
                continue
            if mode == "schemas" and re.match(r"^  schemas:$", s):
                continue  # nested under components:
            if mode == "paths":
                m = re.match(r"^  (\S.*):$", s)
                if m:
                    close_op()
                    cur_path = m.group(1)
                    if cur_path not in data[section]["paths"]:
                        data[section]["paths"].append(cur_path)
                    continue
                m = re.match(r"^    (get|post|put|delete|patch):$", s)
                if m:
                    close_op()
                    cur_method = m.group(1).upper()
                    continue
                if cur_method and cur_path:
                    m = re.match(r"^      operationId: (.*)$", s)
                    if m:
                        cur_opid = m.group(1).strip()
                        continue
                    m = re.match(r"^  +deprecated: true$", s)
                    if m:
                        cur_dep = True
                        continue
            elif mode == "schemas":
                m = re.match(r"^    ([^ ][^:]*):$", s)
                if m:
                    close_schema()
                    cur_schema = m.group(1)
                    data[section]["schemas"] += 1
                    continue
                if re.match(r"^      x-stripeEvent:", s):
                    close_event()
                    cur_event = {"type": "", "kind": ""}
                    continue
                if cur_event is not None:
                    m = re.match(r"^        type: (.*)$", s)
                    if m and not cur_event["type"]:
                        cur_event["type"] = m.group(1).strip().strip('"')
                        continue
                    m = re.match(r"^        kind: (.*)$", s)
                    if m:
                        cur_event["kind"] = m.group(1).strip().strip('"')
                        continue
    close_op()
    close_schema()
    return data


# What the lap cannot see about a request: the captures recorded headers and
# url-encoded fields, never a multipart body, and nothing says which host an
# operation lives on. The published spec says both — an operation's own
# `servers:` override (POST /v1/files is served by https://files.stripe.com/)
# and its multipart/form-data parts. Scanned from §2, the copy `pub` coverage
# is measured against; the layout is the generator's fixed indentation.
MP_TYPES = {"string": "str", "integer": "int", "boolean": "bool", "number": "float",
            "object": "map", "array": "list"}
OTHER_HOST_RE = re.compile(r"^([a-z0-9.-]+\.[a-z]{2,}):")   # a lap kind "files.stripe.com: …"


def is_header_param(name: str) -> bool:
    """A param row that is a transport header, not a field of the request."""
    return name[:1].isupper() or ("-" in name and "[" not in name)


def load_published_bodies(path: str, section: int = 2) -> dict:
    """{(METHOD, path): {"servers": [url…], "multipart": {"required": […],
    "props": [prop…]}}} for every published operation that has either."""
    out: dict = {}
    sec = 0
    in_paths = False
    cur_path = cur_method = None
    state = ""          # "" | "servers" | "mp" (inside the schema) | "mp-done"
    body = prop = sub = None
    listing = ""        # which "- item" list is open: req | enum | subreq
    subkey = ""         # what an indent-18 key opened: props | items

    with open(path, encoding="utf-8") as fh:
        for raw in fh:
            s = raw.rstrip("\n")
            if s.startswith("# SECTION "):
                sec = 1 if "SECTION 1:" in s else 2
                in_paths = False
                continue
            if sec != section or not s.strip():
                continue
            if re.match(r"^[A-Za-z][A-Za-z/]*:", s):
                in_paths = s.startswith("paths:")
                cur_path = cur_method = None
                state = ""
                continue
            if not in_paths:
                continue
            m = re.match(r"^  (/\S*):$", s)
            if m:
                cur_path, cur_method, state = m.group(1), None, ""
                continue
            m = re.match(r"^    (get|post|put|delete|patch):$", s)
            if m:
                cur_method, state = m.group(1).upper(), ""
                continue
            if not (cur_path and cur_method):
                continue
            key = (cur_method, cur_path)
            ind = len(s) - len(s.lstrip(" "))
            if state == "servers":
                m = re.match(r"^      - url: (\S+)$", s)
                if m:
                    out.setdefault(key, {}).setdefault("servers", []).append(m.group(1))
                    continue
                state = ""
            if state in ("mp", "mp-done") and ind <= 10:
                state = ""
            if s == "      servers:":
                state = "servers"
                continue
            if s == "          multipart/form-data:":
                body = {"required": [], "props": []}
                out.setdefault(key, {})["multipart"] = body
                state, prop, sub, listing, subkey = "mp", None, None, "", ""
                continue
            if state != "mp" or body is None:
                continue
            if ind <= 12 and s.strip() != "schema:":
                state = "mp-done"           # `encoding:` — the schema is over
                continue
            t = s.strip()
            if ind == 14:                     # the schema's own keys and lists
                if t.startswith("- "):
                    if listing == "req":
                        body["required"].append(t[2:].strip().strip('"'))
                    continue
                listing = "req" if t == "required:" else ""
                continue
            if ind == 16 and re.match(r"^[A-Za-z_][A-Za-z0-9_]*:$", t):
                prop = {"name": t[:-1], "type": "", "format": "", "enum": [],
                        "required": [], "props": [], "items": ""}
                body["props"].append(prop)
                sub, listing, subkey = None, "", ""
                continue
            if prop is None:
                continue
            if ind == 18:
                if t.startswith("- "):
                    v = t[2:].strip().strip('"')
                    if listing == "enum":
                        prop["enum"].append(v)
                    elif listing == "subreq":
                        prop["required"].append(v)
                    continue
                listing = {"enum:": "enum", "required:": "subreq"}.get(t, "")
                subkey = {"properties:": "props", "items:": "items"}.get(t, "")
                m = re.match(r"^type: (\w+)$", t)
                if m:
                    prop["type"] = m.group(1)
                m = re.match(r"^format: (\w+)$", t)
                if m:
                    prop["format"] = m.group(1)
                continue
            if ind == 20 and subkey == "props" and re.match(r"^[A-Za-z_][A-Za-z0-9_]*:$", t):
                sub = {"name": t[:-1], "type": ""}
                prop["props"].append(sub)
                continue
            if ind == 20 and subkey == "items":
                m = re.match(r"^type: (\w+)$", t)
                if m:
                    prop["items"] = m.group(1)
                continue
            if ind > 20 and sub is not None and not sub["type"]:
                m = re.match(r"^(?:- )?type: (\w+)$", t)
                if m:
                    sub["type"] = m.group(1)
    return out


def published_param_rows(mp: dict) -> tuple[list[list[str]], list[list[str]]]:
    """A published multipart body → (required, optional) rows in the lap's own
    param notation, so every reader (portal, suite, panel) parses them as is.
    A binary part's type is `file`: it is sent as a file part, not a field."""
    def typ(p: dict) -> str:
        if p.get("format") == "binary":
            return "file"
        t = MP_TYPES.get(p.get("type") or "", "str")
        if t == "map" and p.get("props"):
            inner = ", ".join(f"{s['name']}{'!' if s['name'] in p['required'] else ''}: "
                              f"{MP_TYPES.get(s['type'], 'str') if s['type'] != 'object' else 'map'}"
                              for s in p["props"])
            return "map{" + inner + "}"
        if t == "list":
            return "[" + MP_TYPES.get(p.get("items") or "string", "str") + "]"
        return t

    req, opt = [], []
    for p in mp["props"]:
        note = ("the file's bytes, sent as a multipart file part" if p.get("format") == "binary"
                else ("one of: " + ", ".join(p["enum"])) if p["enum"] else "")
        spec = typ(p) + " # " + (note + " — " if note else "") + "published spec, multipart/form-data"
        (req if p["name"] in mp["required"] else opt).append([p["name"], spec])
    return req, opt


# ---------------------------------------------------------------------------
# assembly
# ---------------------------------------------------------------------------


def transport_of(path: str) -> str:
    if path.startswith("/v1"):
        return "v1"
    if path.startswith("/ajax"):
        return "ajax"
    if path.startswith("/appm"):
        return "appm"
    if path.startswith("/graphql"):
        return "gateway"
    return "other"


def slugify(name: str, taken: set[str]) -> str:
    base = re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_") or "g"
    slug = base
    i = 2
    while slug in taken:
        slug = f"{base}_{i}"
        i += 1
    taken.add(slug)
    return slug


def load_header_overrides() -> dict[str, dict[str, str]]:
    """The engine's per-route headers (agent-suite/strike/tree.py
    HEADER_OVERRIDES: the risk banner's beta Stripe-Version), so the portal's
    curl sends what the suite sends. tree.py imports only the stdlib."""
    import importlib.util
    path = os.path.join(ROOT, "agent-suite", "strike", "tree.py")
    spec = importlib.util.spec_from_file_location("strike_tree_for_portal", path)
    if spec is None or spec.loader is None:
        raise SystemExit(f"cannot load {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return {k: dict(v) for k, v in mod.HEADER_OVERRIDES.items()}


def load_probe_overlay(full: bool = False) -> dict:
    """The probe merge step's output (tools/probe_overlay.json), if present.
    Live-call provenance: statuses observed by the read-only probe of 2026-12-12.
    Never contains bodies or identifiers — only statuses and observed shapes
    (merge_probe scrubs and gates it; scrubbed again here, for an older file).
    `full` returns the whole file ({"source", "endpoints"}), else endpoints."""
    p = os.path.join(os.path.dirname(__file__), "probe_overlay.json")
    data: dict = {}
    if os.path.exists(p):
        try:
            with open(p, encoding="utf-8") as fh:
                loaded = scrub_obj(json.load(fh))
        except (OSError, json.JSONDecodeError) as exc:
            warn(f"probe overlay unreadable, built without it: {exc}")
            loaded = {}
        if isinstance(loaded, dict):
            data = loaded
        else:
            warn("probe overlay is not an object, built without it")
    return data if full else data.get("endpoints", {})


def build_endpoints(eps, groups, refs, s1, s2, openapi) -> list[dict]:
    pub_ops = openapi[2]["ops"]
    sdk_ops = openapi[1]["ops"]
    overlay = load_probe_overlay()
    out = []
    for e in eps:
        path = e["path"]
        method = e["method"]
        key = (method.upper(), path)
        rec = {
            "m": method,
            "p": path,
            "g": groups[e["group"]],
            "t": transport_of(path),
            "k": e.get("kind", ""),
            "op": e.get("operation", ""),
            "a": e.get("auth", ""),
            "cap": e.get("capture", ""),
            "capN": e.get("captureN", 0),
            "so": e.get("schemaOnly", False),
            "ra": e.get("routeAssumed", False),
            "gw": e.get("gatewayField", ""),
        }
        if "required" in e:
            rec["req"] = e["required"]
        if "optional" in e:
            rec["opt"] = e["optional"]
        if "returns" in e:
            rec["ret"] = e["returns"]
        if "errors" in e:
            rec["err"] = e["errors"]
        if "example" in e:
            rec["ex"] = e["example"]

        # manage (§2) root field + permissions for REST wrappers; the field
        # name can be both a Query (the GET) and a Mutation (the POST), so the
        # signature is the one that dispatches to this method and path
        dfield = refs["field_by_mp"].get(key)
        if dfield:
            rec["df"] = dfield
            rec["perm"] = refs["perm_by_mp"].get(key, [])
            sig2 = pick_manage_sig(s2.get(dfield, []), key[0], path)
            if sig2:
                rec["sig2"] = sig2
            elif s2.get(dfield):
                warn(f"no manage signature of {dfield} dispatches to {key[0]} {path}")
        elif rec["t"] in ("v1", "ajax", "appm"):
            pass  # many dashboard-private routes have no manage wrapper

        # gateway (§1) signature + permissions
        gfield = rec["gw"]
        if gfield:
            sig1 = s1.get(gfield)
            if sig1:
                rec["sig1"] = sig1
                rec["perm"] = perms_from_signature(sig1)
                m = ROUTE_SIG_RE.search(sig1)
                if m:
                    rec["route"] = m.group(1)

        # operations using this route
        using = refs["ops_by_endpoint"].get(path)
        if using:
            # an operation appears once per root field; dedupe on op name
            seen, ops = set(), []
            for u in using:
                if u["op"] in seen:
                    continue
                seen.add(u["op"])
                ops.append(u)
            rec["usedBy"] = ops

        # published-API coverage
        pub = pub_ops.get((method.upper(), path))
        if pub:
            rec["pub"] = {"id": pub["operationId"], "dep": pub["deprecated"]}

        # what the published spec knows about the request and the lap cannot:
        # the host (only when it is the host the Dashboard was seen calling)
        # and a multipart body (parts added only where the lap has no fields)
        body = openapi.get("bodies", {}).get((method.upper(), path))
        if body:
            seen_host = OTHER_HOST_RE.match(rec["k"])
            served = [re.sub(r"^https://|/$", "", u) for u in body.get("servers", [])]
            if seen_host and seen_host.group(1) in served:
                rec["srv"] = seen_host.group(1)
            if body.get("multipart"):
                rec["enc"] = "multipart"
                rows = rec.get("req", []) + rec.get("opt", [])
                if not any(not is_header_param(r[0]) for r in rows if r):
                    req, opt = published_param_rows(body["multipart"])
                    rec["req"] = req + rec.get("req", [])
                    rec["opt"] = opt + rec.get("opt", [])

        # live-probe overlay (merge_probe.py): statuses seen, shapes observed
        ov = overlay.get(f"{method.upper()} {path}")
        if ov:
            ok_sts = [s for s in ov["statuses"] if 200 <= s < 300]
            if ok_sts and rec["capN"] == 0:
                # a 2xx answer is a capture: the route exists and answers for this account
                rec["cap"] = "seen probe 2026-12-12"
                rec["capN"] = 1
            rec["probe"] = {"sts": ov["statuses"], "n": ov["probeCount"]}
            if ok_sts and ov.get("observedShape"):
                rec["obs"] = ov["observedShape"]
        out.append(rec)
    return out


AREA_IX = {a["id"]: i for i, a in enumerate(taxonomy.AREAS)}


def prov_code(e: dict) -> str:
    """One letter for list views — mirrors components.js capBadge precedence:
    c organic capture, p probed 2xx, x probed non-2xx, n never seen."""
    organic = e["capN"] > 0 and "probe" not in e["cap"]
    if organic:
        return "c"
    if e.get("probe"):
        return "p" if any(200 <= s < 300 for s in e["probe"]["sts"]) else "x"
    return "c" if e["capN"] > 0 else "n"


def kind_code(e: dict) -> str:
    """r read · w write · d delete · q GraphQL query · u GraphQL mutation · o other."""
    k = e["k"]
    if k.startswith("GraphQL query"):
        return "q"
    if k.startswith("GraphQL mutation"):
        return "u"
    if k == "Read":
        return "r"
    if k == "Write":
        return "w"
    if k == "Delete":
        return "d"
    return "o"


def js_safe(s: str) -> str:
    # JSON text: '</' inside string literals would close a <script> tag.
    return s.replace("</", "<\\/")


def emit_js(path: str, var: str, obj) -> None:
    text = js_safe(json.dumps(obj, ensure_ascii=True, separators=(",", ":")))
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(f"window.{var}={text};\n")


def gate_text(text: str, label: str, require_terms: bool = True) -> list[str]:
    """Hits in `text` as `label:line: what`, printable (a private term is
    reported as `<private term>`, never echoed). The text is checked whole
    first; only text with a hit is split to say where. No rule crosses a
    line break, so whole and per-line agree; if they ever did not, the hit
    is still reported, without a line."""
    if require_terms:
        require_private_terms()
    found = leaks(text)
    if not found:
        return []
    hits = [f"{label}:{i}: {what}"
            for i, line in enumerate(text.split("\n"), 1) for what in leaks(line)]
    return hits or [f"{label}: {what}" for what in found]


def gate(path: str, require_terms: bool = True) -> list[str]:
    """The scrub gate over a file or every file under a directory (symlinks
    are not followed): any hit is a leak."""
    if require_terms:
        require_private_terms()
    if os.path.isfile(path) and not os.path.islink(path):
        files = [path]
    else:
        files = [os.path.join(d, fn) for d, _dirs, fns in sorted(os.walk(path)) for fn in sorted(fns)]
    hits = []
    for fp in files:
        if os.path.islink(fp) or not os.path.isfile(fp):
            continue
        try:
            with open(fp, encoding="utf-8", errors="replace") as fh:
                text = fh.read()
        except OSError:
            continue  # not ours to read (e.g. another user's tmpfile)
        hits += gate_text(text, fp, require_terms=False)
    return hits


def _planted_hidden_id() -> str:
    """A protobuf-ish cursor holding an account id, base64'd and URL-escaped
    the way the foundation's observed values carry one."""
    raw = b"\x12\x17\n\x15" + b"acct_" + b"PLANTED0hidden0id"
    return "app*AYCLGzXoHQAAAEcJ%23" + base64.b64encode(raw).decode().rstrip("=")


def planted_leak_test() -> None:
    """Prove the gate catches each kind of leak, and passes the lookalikes it
    must not catch, before trusting it on real output. Every planted value is
    made up; the private terms are planted from the private file itself."""
    # Assembled at run time, so a sweep of this file stays clean: the gate run
    # over the whole repo has no hits at all, and any hit is news.
    j = "".join
    planted = {
        j(("acct_", "AAAA1234BBBB")): j(("acct_", "AAAA1234BBBB")),
        j(("usr_", "CCCC5678DDDD")): j(("usr_", "CCCC5678DDDD")),
        j(("uk_live_", "EEEE9999FFF")): j(("uk_live_", "EEEE9999FFF")),
        j(("someone@", "private-mail.test")): j(("someone@", "private-mail.test")),
        j(("/Users", "/someone")): j(("path /Users", "/someone/x")),
        j(("/home", "/someone")): j(("at /home", "/someone/.cache")),
        j(("csrf_tok", "=")): j(("csrf_tok", "=abc")),
        j(("po_", "1PLANTED0payout0")): j(("Observed: po_", "1PLANTED0payout0")),
        j(("req_", "qWErTyUiOpAsDf")): j(("req_", "qWErTyUiOpAsDf")),
    }
    lookalikes = ("no-leak <ACCOUNT_ID> po_<ID> <EMAIL> business_representative "
                  "graphql_name_x experimental_disableErrorPropagation "
                  "GetAccountListQueryWithAVeryLongName a@example.com Ops@Example.COM "
                  "support@stripe.com x@connect.stripe.com icon@2x and /users/invite "
                  "/ajax/home/feed /Users/Shared/x")
    hidden = _planted_hidden_id()
    terms = PRIVATE_TERMS or []
    priv = tempfile.mkdtemp(prefix="scrubgate.")
    tmp = os.path.join(priv, "planted.txt")
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(" ".join(planted.values()) + "\n" + lookalikes + "\n" + hidden + "\n")
            for _pat, _ph, lits in terms:
                fh.write("term: " + lits[0] + " end\n")  # one term of each placeholder group
        by_line: dict[int, list[str]] = {}
        for h in gate(priv, require_terms=False):
            n, _, label = h[len(tmp) + 1:].partition(": ")
            by_line.setdefault(int(n), []).append(label)
        missing = {k for k in planted if not any(k in got for got in by_line.get(1, []))}
        if missing:
            raise SystemExit(f"GATE SELF-TEST FAILED, missed: {missing}")
        if len(by_line.get(1, [])) != len(planted):
            raise SystemExit(f"GATE SELF-TEST FAILED, {len(by_line.get(1, []))} hits on "
                             f"{len(planted)} planted values: {by_line.get(1)}")
        if by_line.get(2):
            raise SystemExit(f"GATE SELF-TEST FAILED, false positives: {by_line[2]}")
        if not any(x.startswith("<base64 hiding an id") for x in by_line.get(3, [])):
            raise SystemExit("GATE SELF-TEST FAILED, missed the id hidden in base64")
        for n in range(4, 4 + len(terms)):
            if by_line.get(n) != ["<private term>"]:
                raise SystemExit(f"GATE SELF-TEST FAILED, private term {n - 3} "
                                 f"gave {len(by_line.get(n, []))} hits")
        # csrf is gate-only (a token never reaches data); everything else the
        # gate names, the scrub must remove
        with open(tmp, encoding="utf-8") as fh:
            scrubbed = scrub(fh.read()).replace(j(("csrf_tok", "=")), "")
        if leaks(scrubbed):
            raise SystemExit("SCRUB SELF-TEST FAILED: the scrub left a gated value")
        if lookalikes not in scrubbed:
            raise SystemExit("SCRUB SELF-TEST FAILED: the scrub changed a lookalike")
        print(f"gate self-test ok: catches all {len(planted) + 1 + len(terms)} planted kinds "
              f"({len(terms)} private-term groups), passes {len(lookalikes.split())} lookalikes"
              + ("" if PRIVATE_TERMS is not None else "; NO private terms file"))
    finally:
        shutil.rmtree(priv, ignore_errors=True)


def main() -> None:
    require_private_terms()
    planted_leak_test()

    lap_path = os.path.join(FOUNDATION, "api-spec.lap")
    eps, groups = parse_lap(lap_path)
    print(f"parsed {len(eps)} endpoints in {len(groups)} groups")
    if len(eps) != 5219:
        warn(f"expected 5219 endpoints, got {len(eps)}")

    refs = load_references(os.path.join(FOUNDATION, "references.tsv"))
    print(
        f"dispatch rows: {len(refs['dispatch'])}, "
        f"graphql-field rows: {sum(len(v) for v in refs['ops_by_endpoint'].values())}"
    )
    schema_sections = load_schema_roots(os.path.join(FOUNDATION, "schemas.graphql"))
    s1, s2 = schema_maps(schema_sections)
    print(f"schema roots: gateway §1 {len(schema_sections[0])}, manage §2 {len(schema_sections[1])}")
    openapi = load_openapi(os.path.join(FOUNDATION, "stripe-openapi-specs.yaml"))
    openapi["bodies"] = load_published_bodies(os.path.join(FOUNDATION, "stripe-openapi-specs.yaml"))
    print(f"published request facts: {len(openapi['bodies'])} operations "
          f"({sum(1 for b in openapi['bodies'].values() if 'multipart' in b)} multipart, "
          f"{sum(1 for b in openapi['bodies'].values() if 'servers' in b)} on their own host)")
    for sec in (1, 2):
        d = openapi[sec]
        print(
            f"openapi §{sec}: {len(d['paths'])} paths, {len(d['ops'])} ops, "
            f"{d['deprecated']} deprecated, {d['schemas']} schemas, "
            f"{len(d['events'])} event payloads, version {d['version']}"
        )

    endpoints = build_endpoints(eps, groups, refs, s1, s2, openapi)

    # ---- product-area taxonomy (tools/taxonomy.py) -----------------------
    # The navigation readers use: areas across transports, resources inside.
    # The .lap groups stay as data (chunk files, "by path prefix" browsing).
    classes = taxonomy.classify(endpoints)
    header_overrides = load_header_overrides()
    for e, (area, res) in zip(endpoints, classes):
        e["ar"] = area
        e["rs"] = res
        if SESS_RE.search(e["p"]):
            e["sess"] = 1  # the portal warns: calling it ends the session
        hdr = header_overrides.get(f"{e['m']} {e['p']}")
        if hdr:
            e["hdr"] = hdr  # the curl sends what the suite sends
    nav_areas = []
    for a in taxonomy.AREAS:
        members = [e for e in endpoints if e["ar"] == a["id"]]
        res_count: dict[str, int] = {}
        for e in members:
            res_count[e["rs"]] = res_count.get(e["rs"], 0) + 1
        # resources by size, "Other" always last
        order = sorted(res_count, key=lambda k: (k == "other", -res_count[k], k))
        nav_areas.append({
            "id": a["id"],
            "n": a["name"],
            "d": a["blurb"],
            "c": len(members),
            "t": {t: sum(1 for x in members if x["t"] == t) for t in ("v1", "ajax", "appm", "gateway", "other")
                  if any(x["t"] == t for x in members)},
            "live": sum(1 for x in members if x["capN"] > 0),
            "res": [[k, taxonomy.LABELS.get(k, k), res_count[k]] for k in order],
        })
    print("areas: " + ", ".join(f"{a['id']} {a['c']}/{len(a['res'])}" for a in nav_areas))

    # ---- coverage numbers (all measured, none hand-copied) ---------------
    by_transport = {}
    for e in endpoints:
        by_transport[e["t"]] = by_transport.get(e["t"], 0) + 1
    matched = sum(1 for e in endpoints if "pub" in e)
    lap_keys = {(e["m"].upper(), e["p"]) for e in endpoints}
    v1_eps = [e for e in endpoints if e["t"] == "v1"]
    v1_matched = sum(1 for e in v1_eps if "pub" in e)
    sdk_paths = set(openapi[1]["paths"])
    pub_paths = set(openapi[2]["paths"])
    alias_paths = sorted(pub_paths - sdk_paths)
    sdk_events = openapi[1]["events"]
    thin = sum(1 for ev in sdk_events if ev["kind"] == "thin")
    classic = sum(1 for ev in sdk_events if ev["kind"] != "thin")
    coverage = {
        "snapshots": {
            "captures": "2026-12-02/03",
            "jsCrawl": "2026-12-04",
            "publishedSpec": openapi[2]["version"],
            "probe": str(load_probe_overlay(full=True).get("source", "")).replace("probe ", ""),
            "foundationConsolidated": "2026-12-11",
        },
        "endpoints": len(endpoints),
        "groups": len(groups),
        "byTransport": by_transport,
        "gatewayOps": sum(1 for e in endpoints if e["t"] == "gateway"),
        "restWrappers": len(refs["dispatch"]),
        "captured": sum(1 for e in endpoints if e["capN"] > 0),
        "notCaptured": sum(1 for e in endpoints if e["capN"] == 0),
        "inPublishedApi": matched,
        "notInPublishedApi": len(endpoints) - matched,
        "v1Total": len(v1_eps),
        "v1InPublished": v1_matched,
        "v1Private": len(v1_eps) - v1_matched,
        "published": {
            "sdk": {
                "paths": len(openapi[1]["paths"]),
                "operations": len(openapi[1]["ops"]),
                "deprecated": openapi[1]["deprecated"],
                "eventPayloads": len(sdk_events),
                "thinEvents": thin,
                "classicEvents": classic,
            },
            "public": {
                "paths": len(openapi[2]["paths"]),
                "operations": len(openapi[2]["ops"]),
                "deprecated": openapi[2]["deprecated"],
                "eventPayloads": len(openapi[2]["events"]),
            },
            "aliasPaths": len(alias_paths),
            "aliasExamples": alias_paths[:12],
            # the other direction: published ops the Dashboard never calls verbatim
            "opsCoveredByDashboard": sum(
                1 for k in openapi[2]["ops"] if k in lap_keys
            ),
        },
        "schemas": {
            "gatewayRootFields": len(schema_sections[0]),
            "manageRootFields": len(schema_sections[1]),
        },
    }

    # ---- emit -------------------------------------------------------------
    if os.path.isdir(OUT):
        shutil.rmtree(OUT)
    os.makedirs(OUT_DATA, exist_ok=True)

    taken: set[str] = set()
    group_files: list[str] = []
    groups_index = []
    by_group: dict[int, list[dict]] = {}
    for e, src in zip(endpoints, eps):
        by_group.setdefault(src["group"], []).append(e)
    for gi, g in enumerate(groups):
        slug = slugify(g, taken)
        group_files.append(slug)
        ges = by_group.get(gi, [])
        groups_index.append(
            {
                "n": g,
                "f": slug,
                "c": len(ges),
                "t": {t: sum(1 for x in ges if x["t"] == t) for t in ("v1", "ajax", "appm", "gateway", "other") if any(x["t"] == t for x in ges)},
            }
        )

    for gi, g in enumerate(groups):
        ges = by_group.get(gi, [])
        emit_js(os.path.join(OUT_DATA, f"g-{group_files[gi]}.js"), f'PD["{group_files[gi]}"]', scrub_obj(ges))

    # search index: [groupSlug, method, path, operation] rows — keyed by the
    # endpoint's own group occurrence, so duplicate group names stay distinct.
    # `endpoints` parallels `eps` (same order), so src["group"] is the index.
    search = []
    for e, src in zip(endpoints, eps):
        gi = src["group"]
        search.append([group_files[gi], e["m"], e["p"], e["op"], AREA_IX[e["ar"]], e["rs"],
                       prov_code(e), kind_code(e)])
    manifest = {"groups": groups_index, "areas": nav_areas, "coverage": coverage, "buildUtc": "2026-12-12",
                "searchCols": ["group", "method", "path", "operation", "areaIx", "resource", "prov", "kind"]}
    emit_js(os.path.join(OUT_DATA, "manifest.js"), "PD_MANIFEST", scrub_obj(manifest))
    emit_js(os.path.join(OUT_DATA, "search.js"), "PD_SEARCH", scrub_obj(search))

    # schema surfaces (lazy, one file each: full root-field signature lines)
    emit_js(
        os.path.join(OUT_DATA, "schema1.js"),
        "PD_S1",
        # [name, signature, root]: a §2 name can be both a query and a mutation
        scrub_obj({"name": "Gateway (v2) schema",
                   "fields": sorted([n, sig, r] for n, r, sig in schema_sections[0])}),
    )
    emit_js(
        os.path.join(OUT_DATA, "schema2.js"),
        "PD_S2",
        scrub_obj({"name": "REST-wrapper (manage) schema",
                   "fields": sorted([n, sig, r] for n, r, sig in schema_sections[1])}),
    )

    # portal assets: copy recursively (css/, js/, index.html), excluding dev
    # files that never belong in the published output
    PORTAL_SKIP_DIRS = {"node_modules", "local", "scripts", "static"}
    PORTAL_SKIP_FILES = {"package.json", "README.md", "eslint.config.mjs", ".DS_Store",
                         # dev tooling's lockfiles: the site has no dependencies
                         "bun.lock", "bun.lockb", "pnpm-lock.yaml", "package-lock.json", "yarn.lock"}
    for dirpath, dirnames, filenames in os.walk(PORTAL_SRC):
        dirnames[:] = [d for d in dirnames if d not in PORTAL_SKIP_DIRS]
        rel_dir = os.path.relpath(dirpath, PORTAL_SRC)
        for fn in filenames:
            if fn in PORTAL_SKIP_FILES or fn.startswith("."):
                continue
            src = os.path.join(dirpath, fn)
            if rel_dir == ".":
                dst = os.path.join(OUT, fn)
            else:
                dst = os.path.join(OUT, rel_dir, fn)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)

    # ---- gate -------------------------------------------------------------
    hits = gate(OUT)
    if hits:
        for h in hits[:20]:
            print("LEAK:", h)
        raise SystemExit(f"SCRUB GATE FAILED: {len(hits)} leaks in {OUT}")
    print(f"scrub gate: clean over {OUT}")

    if warnings:
        print(f"{len(warnings)} parse warnings (first 10):")
        for w in warnings[:10]:
            print("  -", w)
    else:
        print("no parse warnings")
    print("done.")


if __name__ == "__main__":
    sys.exit(main())
