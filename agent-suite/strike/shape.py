"""Reading a JSON value without reading all of it.

A response body is a place, not a payload: `call` stores it and shows its
outline; these functions are how a reader moves around inside it.

  outline(value, budget)   the structure, with real scalar values, cut to a
                           character budget — the cut is always announced
  pick(value, path)        one sub-value by path: a.b[0].c, [-1], [2:5], [*]
  grep(value, pattern)     every leaf whose key or value matches, as paths
  diff(old, new)           which leaf paths were added, removed or changed
  render(value, budget)    the whole value when it fits, its outline when not

Pure functions over parsed JSON: no I/O, no catalog, no session.
"""
from __future__ import annotations

import json
import re
import time

STR_MAX = 72          # a scalar string longer than this is cut in an outline
KEYS_MAX = 24         # keys shown per object before "+N keys"
TOKEN_RE = re.compile(r"""
    \.?([A-Za-z_$@][\w$@-]*)          # .key
  | \[\s*(-?\d+)\s*\]                 # [3]  [-1]
  | \[\s*(-?\d*)\s*:\s*(-?\d*)\s*\]   # [1:4]
  | \[\s*(\*)\s*\]                    # [*]
  | \[\s*"((?:[^"\\]|\\.)*)"\s*\]     # ["any key"]
""", re.X)


class PathError(ValueError):
    """A path that does not parse, or does not exist in the value."""


# -- pick ----------------------------------------------------------------------

def parse_path(path: str) -> list[tuple]:
    """'data[0].requirements.currently_due' → steps. '' is the value itself."""
    path = (path or "").strip()
    steps: list[tuple] = []
    pos = 0
    while pos < len(path):
        m = TOKEN_RE.match(path, pos)
        if not m or m.end() == pos:
            raise PathError(f"cannot read path at {path[pos:]!r} "
                            "(use a.b[0].c, [-1], [1:4], [*], [\"odd key\"])")
        key, idx, lo, hi, star, quoted = m.groups()
        if key is not None:
            steps.append(("key", key))
        elif idx is not None:
            steps.append(("idx", int(idx)))
        elif star:
            steps.append(("all",))
        elif quoted is not None:
            steps.append(("key", quoted.replace('\\"', '"')))
        else:
            steps.append(("slice", int(lo) if lo else None, int(hi) if hi else None))
        pos = m.end()
    return steps


def pick(value, path: str):
    """The sub-value at `path`. After [*] the rest applies to every element,
    and elements that lack it are skipped (a projection, not an error)."""
    return _walk(value, parse_path(path), path)


def _walk(value, steps: list[tuple], path: str):
    for i, st in enumerate(steps):
        kind = st[0]
        if kind == "key":
            if not isinstance(value, dict):
                raise PathError(f"{path!r}: .{st[1]} applied to {_kind(value)}")
            if st[1] not in value:
                near = ", ".join(list(value)[:12])
                raise PathError(f"{path!r}: no key {st[1]!r}; keys here: {near}")
            value = value[st[1]]
        elif kind == "idx":
            if not isinstance(value, list):
                raise PathError(f"{path!r}: [{st[1]}] applied to {_kind(value)}")
            try:
                value = value[st[1]]
            except IndexError:
                raise PathError(f"{path!r}: index {st[1]} out of range "
                                f"(length {len(value)})") from None
        elif kind == "slice":
            if not isinstance(value, list):
                raise PathError(f"{path!r}: a slice applied to {_kind(value)}")
            value = value[st[1]:st[2]]
        else:  # all
            items = value.values() if isinstance(value, dict) else value
            if not isinstance(value, (dict, list)):
                raise PathError(f"{path!r}: [*] applied to {_kind(value)}")
            out = []
            for el in items:
                try:
                    out.append(_walk(el, steps[i + 1:], path))
                except PathError:
                    continue
            return out
    return value


def _kind(v) -> str:
    if isinstance(v, dict):
        return "an object"
    if isinstance(v, list):
        return "a list"
    return f"a scalar ({json.dumps(v)[:40]})"


# -- outline ---------------------------------------------------------------------

def _scalar(v) -> str:
    if isinstance(v, str):
        s = v if len(v) <= STR_MAX else v[:STR_MAX] + f"…(+{len(v) - STR_MAX})"
        return json.dumps(s, ensure_ascii=False)
    return json.dumps(v)


def _sketch(v, depth: int, keys_max: int) -> str:
    if isinstance(v, dict):
        if not v:
            return "{}"
        if depth <= 0:
            return "{" + f"{len(v)} key{'' if len(v) == 1 else 's'}" + "}"
        parts = [f"{k}: {_sketch(x, depth - 1, keys_max)}"
                 for k, x in list(v.items())[:keys_max]]
        if len(v) > keys_max:
            parts.append(f"…+{len(v) - keys_max} keys")
        return "{" + ", ".join(parts) + "}"
    if isinstance(v, list):
        if not v:
            return "[]"
        if all(not isinstance(x, (dict, list)) for x in v):
            shown = ", ".join(_scalar(x) for x in v[:6])
            return f"[{shown}" + (f", …+{len(v) - 6}]" if len(v) > 6 else "]")
        if depth <= 0 or not isinstance(v[0], (dict, list)):
            return f"[{len(v)} items]"
        return f"[{len(v)} × {_sketch(v[0], depth - 1, keys_max)}]"
    return _scalar(v)


def _wide(v: dict, depth: int) -> str:
    """Every top-level key, nested values sketched `depth` deep, null-valued
    keys named once at the end: an object's own fields (status, failure_code)
    must not hide behind the first nested object's detail."""
    parts, nulls = [], []
    for k, x in v.items():
        if x is None:
            nulls.append(k)
        else:
            parts.append(f"{k}: {_sketch(x, depth, KEYS_MAX)}")
    if nulls:
        parts.append("null: " + ", ".join(nulls))
    return "{" + ", ".join(parts) + "}"


# -- lists of objects as rows --------------------------------------------------------

ROWS_MIN = 2           # a list this long reads better as rows than as one exemplar
COLS_MAX = 7
CELL_MAX = 34
ROW_WIDTH = 150
ROWS_WANT = 8          # rows a reader expects before a minor column is worth keeping
SHED_BELOW = 70        # columns ranked under this give way to rows
# the fields that tell objects apart, most telling first; any other field that
# varies from row to row comes after them, in the order the objects list them
COL_RANK = {"id": 100, "name": 92, "display_name": 92, "email": 91, "title": 90,
            "status": 89, "state": 88, "type": 80, "amount": 86, "amount_due": 85,
            "total": 84, "net": 83, "currency": 70, "created": 78, "arrival_date": 79,
            "due_date": 79, "failure_code": 82, "reason": 81, "description": 60,
            "last4": 65, "role": 87, "number": 76, "livemode": -1, "object": -1}
_WHEN_KEY = re.compile(r"(^|_)(created|date|at|on|deadline|expires|due)$")
_SENTINEL = "@@rows@@"


def _rows_at(value) -> tuple[str, list[dict], str] | None:
    """(path, rows, unwrapped key) for the largest list of objects within three
    levels, or None. Rows that each hold one object under one key (GraphQL's
    edges[].node) are read through it."""
    best: list[tuple[str, list]] = []

    def visit(v, path: str, depth: int) -> None:
        if isinstance(v, list):
            if len(v) >= ROWS_MIN and all(isinstance(x, dict) and x for x in v) \
                    and (not best or len(v) > len(best[0][1])):
                best[:] = [(path, v)]
            return
        if isinstance(v, dict) and depth < 3:
            for k, x in v.items():
                visit(x, _join(path, k), depth + 1)

    visit(value, "", 0)
    if not best:
        return None
    path, rows = best[0]
    inner = ""
    first = rows[0]
    if len(first) == 1:
        (k, x), = first.items()
        if isinstance(x, dict) and all(len(r) == 1 and isinstance(r.get(k), dict) for r in rows):
            inner, rows = k, [r[k] for r in rows]
    return path, rows, inner


def _cell(key: str, v) -> str:
    if v is None:
        return "–"
    if v == "":
        return '""'
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)) and _WHEN_KEY.search(key) and 946684800 < v < 4102444800:
        return time.strftime("%Y-%m-%d %H:%MZ", time.gmtime(v))
    s = str(v).replace("\n", " ")
    return s if len(s) <= CELL_MAX else s[:CELL_MAX - 1] + "…"


def _columns(rows: list[dict]) -> tuple[list[str], list[tuple[str, str]]]:
    """(columns, constants): scalar fields most rows carry, the most telling
    first, as many as fit a row; fields with one value in every row are said
    once instead of repeated (nulls in every row are left out)."""
    n = len(rows)
    order: list[str] = []
    seen: dict[str, list] = {}
    for r in rows:
        for k, v in r.items():
            if v is None or isinstance(v, (dict, list)):
                continue                # null reads as absent
            s = seen.get(k)
            if s is None:
                s = seen[k] = [0, set(), 0]
                order.append(k)
            s[0] += 1
            if len(s[1]) < 3:
                s[1].add(json.dumps(v, sort_keys=True))
            s[2] = max(s[2], len(_cell(k, v)))
    constant = [(k, _cell(k, rows[0].get(k))) for k in order
                if seen[k][0] == n and len(seen[k][1]) == 1 and rows[0].get(k) is not None]
    constant.sort(key=lambda kv: -COL_RANK.get(kv[0], 0))     # stable: telling first
    # a field some rows lack tells rows apart as much as one whose value moves
    varying = [k for k in order if seen[k][0] * 2 >= n
               and (len(seen[k][1]) > 1 or seen[k][0] < n) and COL_RANK.get(k, 0) >= 0]
    varying.sort(key=lambda k: (-COL_RANK.get(k, 0), order.index(k)))
    cols, width = [], 4
    for k in varying:
        w = max(len(k), seen[k][2]) + 3
        if len(cols) >= COLS_MAX or width + w > ROW_WIDTH:
            continue
        cols.append(k)
        width += w
    return cols, constant


_SLICE = re.compile(r"\[(-?\d*):(-?\d*)\]$")


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _addr(at: str, path: str) -> str:
    if not at:
        return path
    return at + ("" if not path else path if path.startswith("[") else "." + path)


def _table(value, budget: int, at: str = "", start: int = 0) -> str | None:
    """A list of objects as rows: the envelope with the list folded to its
    count, the values every row shares once, then one aligned line per row
    with the columns that tell rows apart, and the names of the rest. `at` is
    the value's own address (so the rest of the rows are one copyable look
    away); `start` numbers the rows of a slice by their place in the list."""
    found = _rows_at(value)
    if found is None:
        return None
    path, rows, inner = found
    lst = pick(value, path) if path else value
    whole = len(json.dumps(value, default=str))
    if len(json.dumps(lst, default=str)) < 0.6 * whole:
        return None                     # the list is a detail of a bigger object
    cols, constant = _columns(rows)
    if not cols:
        return None
    kinds: list[str] = []
    for r in rows:
        k = r.get("object") or r.get("__typename")
        if isinstance(k, str) and k not in kinds:
            kinds.append(k)
    kind = "/".join(kinds[:3]) + ("/…" if len(kinds) > 3 else "") if kinds else "object"
    fold = f"[{len(rows)} × {kind}]"
    shared = (" · every row: " + " · ".join(f"{k} {v}" for k, v in constant[:8])
              + (f" · +{len(constant) - 8}" if len(constant) > 8 else "")) if constant else ""
    if path:
        env = _replace(value, parse_path(path), _SENTINEL)
        head = _sketch(env, 2, 12)
        if len(head) > 400:
            head = _sketch(env, 1, 8)
        label = path + "[*]" + (f".{inner}" if inner else "")
        lines = [head.replace(json.dumps(_SENTINEL), fold),
                 f"{label} — {_plural(len(rows), 'row')}{shared}"]
    else:                               # the value is the list: its address says where
        lines = [f"{fold[1:-1]}{' · ' + inner if inner else ''}{shared}"]
    first = start if not path else 0      # a slice's rows keep their place in the list
    num = len(str(first + len(rows) - 1))
    used = sum(len(x) + 1 for x in lines)
    while True:
        widths = [max(len(c), *(len(_cell(c, r.get(c))) for r in rows)) for c in cols]
        names = [k for k in rows[0] if k not in cols and k not in dict(constant)]
        tail = (f"row fields not shown ({len(names)}): " + ", ".join(names)) if names else ""
        tail = tail if len(tail) <= 300 else tail[:300].rsplit(", ", 1)[0] + ", …"
        row_w = 4 + num + sum(widths) + 3 * (len(cols) - 1)
        room = budget - used - row_w - 1 - len(tail) - 90
        # rows tell more than a minor column (a foreign id, a description): shed
        # those, least telling first, until the rows a reader expects fit
        # (never below three columns, never one ranked SHED_BELOW or higher)
        if (room // (row_w + 1) >= min(len(rows), ROWS_WANT) or len(cols) <= 3
                or COL_RANK.get(cols[-1], 0) >= SHED_BELOW):
            break
        cols = cols[:-1]
    lines.append(("  " + " " * num + "  "
                  + " | ".join(c.ljust(w) for c, w in zip(cols, widths))).rstrip())
    room += row_w + 1 - len(lines[-1]) - 1
    shown = 0
    for i, r in enumerate(rows):
        line = (f"  {str(first + i).rjust(num)}  "
                + " | ".join(_cell(c, r.get(c)).ljust(w) for c, w in zip(cols, widths))).rstrip()
        if len(line) + 1 > room:
            break
        lines.append(line)
        room -= len(line) + 1
        shown += 1
    if shown < len(rows):
        sl = _SLICE.search(at) if not path else None
        rest = (f"{at[:sl.start()]}[{first + shown}:{sl.group(2)}]" if sl
                else _addr(at, f"{path}[{first + shown}:]"))
        q = "'" if '"' in rest else '"'
        lines.append(f"  … +{_plural(len(rows) - shown, 'row')} — "
                     + (f"look {q}{rest}{q}" if at else f"{rest} shows them"))
    if tail:
        lines.append(tail)
    return "\n".join(lines) if shown else None


def _replace(value, steps: list[tuple], new):
    """A copy of `value` with the node at `steps` replaced (the rest shared)."""
    if not steps:
        return new
    key = steps[0][1] if len(steps[0]) > 1 else None
    if isinstance(value, dict) and key in value:
        out = dict(value)
        out[key] = _replace(value[key], steps[1:], new)
        return out
    if isinstance(value, list) and isinstance(key, int) and -len(value) <= key < len(value):
        out = list(value)
        out[key] = _replace(value[key], steps[1:], new)
        return out
    return value


def outline(value, budget: int = 1400, at: str = "", start: int = 0) -> str:
    """The deepest sketch of `value` that fits `budget` characters. A list of
    objects (or a response that is mostly one) reads as rows. Other lists show
    their length and their first element as the exemplar. An object with more
    keys than an outline shows tries every key first, shallower. When even the
    shallowest sketch is too long it is cut, and says so."""
    table = _table(value, budget, at, start)
    if table is not None and len(table) <= budget:
        return table
    last = ""
    if isinstance(value, dict) and len(value) > KEYS_MAX:
        for depth in (3, 2, 1, 0):
            last = _wide(value, depth)
            if len(last) <= budget:
                return last
        # too many keys even shallow: values for as many as fit, in order,
        # then the names of the rest (a name is what a reader drills by)
        parts, used, rest = [], 2, []
        for k, x in value.items():
            part = f"{k}: {_sketch(x, 0, KEYS_MAX)}"
            if not rest and used + len(part) + 2 <= budget * 0.7:
                parts.append(part)
                used += len(part) + 2
            else:
                rest.append(k)
        head = "{" + ", ".join(parts) + f", …+{len(rest)} keys}}"
        names = ", ".join(rest)
        room = budget - len(head) - 14
        if room > 40:
            head += "\nother keys: " + (names if len(names) <= room
                                        else names[:room].rsplit(", ", 1)[0] + ", …")
        return head
    for depth, keys_max in ((6, KEYS_MAX), (4, KEYS_MAX), (3, KEYS_MAX), (2, KEYS_MAX),
                            (2, 12), (1, KEYS_MAX), (1, 12)):
        last = _sketch(value, depth, keys_max)
        if len(last) <= budget:
            # a name is cheap and is what a reader greps for: when the top
            # level was cut, spend what is left of the budget on the names
            if isinstance(value, dict) and len(value) > keys_max:
                rest = ", ".join(list(value)[keys_max:])
                room = budget - len(last) - 14
                if room > 40:
                    last += "\nother keys: " + (rest if len(rest) <= room
                                                else rest[:room].rsplit(", ", 1)[0] + ", …")
            return last
    return last[:budget] + f" …(outline cut, +{len(last) - budget} chars)"


def render(value, budget: int = 1400, at: str = "", start: int = 0) -> tuple[str, bool]:
    """(text, whole): the value itself as compact JSON when it fits the budget,
    else its outline. `at` is the value's address, so an outline can name the
    look that shows what it left out."""
    whole = json.dumps(value, ensure_ascii=False, separators=(", ", ": "))
    if len(whole) <= budget:
        return whole, True
    return outline(value, budget, at, start), False


# -- grep ------------------------------------------------------------------------

def _leaves(value, prefix: str = ""):
    if isinstance(value, dict):
        for k, v in value.items():
            key = k if re.fullmatch(r"[A-Za-z_$@][\w$@-]*", k) else None
            p = (f"{prefix}.{k}" if prefix else k) if key else f'{prefix}["{k}"]'
            if isinstance(v, (dict, list)) and v:
                yield from _leaves(v, p)
            else:
                yield p, v
    elif isinstance(value, list):
        for i, v in enumerate(value):
            p = f"{prefix}[{i}]"
            if isinstance(v, (dict, list)) and v:
                yield from _leaves(v, p)
            else:
                yield p, v
    else:
        yield prefix, value


def grep(value, pattern: str, limit: int = 40) -> tuple[list[tuple[str, str]], int]:
    """([(path, value)], total): leaves whose path or scalar value matches the
    regex (case-insensitive). The total counts every match, shown or not."""
    try:
        rx = re.compile(pattern, re.I)
    except re.error as e:
        raise PathError(f"grep pattern is not a valid regex: {e}") from None
    hits: list[tuple[str, str]] = []
    total = 0
    for path, v in _leaves(value):
        text = v if isinstance(v, str) else json.dumps(v)
        if rx.search(path) or rx.search(text):
            total += 1
            if len(hits) < limit:
                hits.append((path, _scalar(v) if not isinstance(v, (dict, list)) else json.dumps(v)))
    return hits, total


_IDX = re.compile(r"\[(\d+)\]")


def grep_groups(value, pattern: str, limit: int = 40) -> tuple[list[str], int, int]:
    """(lines, total matches, groups): matches of the same path pattern (list
    indices as [*]) and the same value become one line with a count, so the
    odd one out stands apart from its many identical siblings (a capability
    list's 34 × "active" and its 2 × "blocked")."""
    try:
        rx = re.compile(pattern, re.I)
    except re.error as e:
        raise PathError(f"grep pattern is not a valid regex: {e}") from None
    groups: dict[tuple[str, str], list[str]] = {}
    total = 0
    for path, v in _leaves(value):
        text = v if isinstance(v, str) else json.dumps(v)
        if rx.search(path) or rx.search(text):
            total += 1
            shown = _scalar(v) if not isinstance(v, (dict, list)) else json.dumps(v)
            key = (_IDX.sub("[*]", path), shown)
            groups.setdefault(key, []).append(path)
    lines = []
    for (pat, shown), paths in list(groups.items())[:limit]:
        if len(paths) == 1:
            lines.append(f"{paths[0]}: {shown}")
            continue
        at = ["".join(f"[{i}]" for i in _IDX.findall(p_)) for p_ in paths]
        where = (" — at " + ", ".join(at)) if len(paths) <= 12 else ""
        lines.append(f"{pat}: {shown} × {len(paths)}{where}")
    return lines, total, len(groups)


# -- diff ------------------------------------------------------------------------

def _brief(v) -> str:
    text = _sketch(v, 1, 6)
    return text if len(text) <= 90 else text[:90] + "…"


def _join(prefix: str, key) -> str:
    if isinstance(key, int):
        return f"{prefix}[{key}]"
    if re.fullmatch(r"[A-Za-z_$@][\w$@-]*", key):
        return f"{prefix}.{key}" if prefix else key
    return f'{prefix}["{key}"]'


def _diff(a, b, path: str, out: dict) -> None:
    if isinstance(a, dict) and isinstance(b, dict):
        for k in a:
            if k not in b:
                out["removed"].append(f"- {_join(path, k)}: {_brief(a[k])}")
            else:
                _diff(a[k], b[k], _join(path, k), out)
        for k in b:
            if k not in a:
                out["added"].append(f"+ {_join(path, k)}: {_brief(b[k])}")
    elif isinstance(a, list) and isinstance(b, list):
        for i in range(min(len(a), len(b))):
            _diff(a[i], b[i], _join(path, i), out)
        for i in range(len(b), len(a)):
            out["removed"].append(f"- {_join(path, i)}: {_brief(a[i])}")
        for i in range(len(a), len(b)):
            out["added"].append(f"+ {_join(path, i)}: {_brief(b[i])}")
    elif a != b or type(a) is not type(b):
        out["changed"].append(f"~ {path or '(value)'}: {_brief(a)} → {_brief(b)}")


def diff(old, new, limit: int = 30) -> dict:
    """What differs between two values, at the highest level that says it: a
    whole added or removed subtree is one line, a changed scalar is one line.
    List elements are compared by position — an insertion at the head of a list
    reads as many changes, which is what the wire actually did."""
    out: dict = {"changed": [], "added": [], "removed": []}
    _diff(old, new, "", out)
    lines = out["changed"] + out["added"] + out["removed"]
    return {"same": not lines, "added": len(out["added"]), "removed": len(out["removed"]),
            "changed": len(out["changed"]), "lines": lines[:limit],
            "more": max(0, len(lines) - limit)}


# -- secrets are not for transcripts ----------------------------------------------
# An answer can hold a credential (the account's test secret key, a restricted
# key, a webhook signing secret, a payment's client secret). Text an agent reads
# lands in transcripts and logs, so it shows them the way Stripe's own
# `secret_redacted` does; the stored answer and `keep save=` keep the value.
_SECRET = re.compile(
    r"(?<![A-Za-z0-9])((?:sk|rk|uk|ek)_(?:live|test)_|whsec_"
    r"|[a-z]{2,8}_[A-Za-z0-9]{10,}_secret_)([A-Za-z0-9]{8,})(…\(\+\d+\))?")


def redact(text: str) -> tuple[str, int]:
    """(text with every secret-shaped value cut to its prefix and last four,
    how many were cut). A value an outline already shortened loses its tail.
    Only values shaped like keys count: letters and digits both, so a field
    name such as `webhook_secret_rotation` is left alone."""
    n = 0

    def cut(m: re.Match) -> str:
        nonlocal n
        body = m.group(2)
        if not (re.search(r"\d", body) and re.search(r"[A-Za-z]", body)):
            return m.group(0)
        n += 1
        return m.group(1) + "..." + ("" if m.group(3) else body[-4:])

    return _SECRET.sub(cut, text), n
