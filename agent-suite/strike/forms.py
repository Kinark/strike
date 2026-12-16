"""Catalog parameter specs → form fields, and the minimal-patch diff.

Every write route in the catalog carries its parameters as `[name, spec]`
pairs in the lap's type grammar:

    type  := '[' type ']' | 'map' ('{' field (',' field)* '}')? | ident ('(' Enum ')')?
    field := name '!'? ':' type
    spec  := type ('=' observed)? (' # ' comment)?

`describe()` flattens that into the leaf fields a form needs, named exactly as
they travel on the wire (`company[address][city]`), so one generic form covers
every route — the panel never hand-writes a form.

Pure functions, no I/O: the whole module is unit-tested without a session.
"""
from __future__ import annotations

import re

MISSING = object()

# parameters that are really request headers or transport plumbing: the engine
# sets them (or the gateway body carries them); a form must never offer them
HEADERISH = re.compile(r"^(x-|stripe-|authorization$|session-key$|cookie$)", re.I)
PLUMBING = {"include_only[]", "operationName", "query", "variables"}

PLACEHOLDER_RE = re.compile(r"\{([A-Za-z0-9_]+)\}")
NAME_RE = re.compile(r"[^:,{}\[\]]+")
IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")

SCALARS = ("str", "int", "num", "bool", "any")


class _Parser:
    def __init__(self, text: str):
        self.s = text
        self.i = 0

    def ws(self) -> None:
        while self.i < len(self.s) and self.s[self.i] == " ":
            self.i += 1

    def eat(self, ch: str) -> bool:
        self.ws()
        if self.s.startswith(ch, self.i):
            self.i += len(ch)
            return True
        return False

    def type(self) -> dict:
        self.ws()
        if self.eat("["):
            item = self.type()
            if not self.eat("]"):
                raise ValueError("unclosed list type")
            return {"k": "list", "item": item}
        m = IDENT_RE.match(self.s, self.i)
        if not m:
            raise ValueError(f"type expected at {self.i}")
        self.i = m.end()
        head = m.group(0)
        if head == "map":
            node: dict = {"k": "map", "fields": []}
            if self.eat("{"):
                while True:
                    self.ws()
                    if self.eat("}"):
                        break
                    nm = NAME_RE.match(self.s, self.i)
                    if not nm:
                        raise ValueError(f"field name expected at {self.i}")
                    self.i = nm.end()
                    name = nm.group(0).strip()
                    required = name.endswith("!")
                    if not self.eat(":"):
                        raise ValueError(f"':' expected after {name}")
                    node["fields"].append(
                        {"name": name.rstrip("!"), "req": required, "type": self.type()})
                    self.eat(",")
            return node
        node = {"k": head if head in SCALARS else "str"}
        if self.s.startswith("(", self.i):
            end = self.s.find(")", self.i)
            if end > 0:
                node["enum"] = self.s[self.i + 1:end]
                self.i = end + 1
        return node


def parse_spec(spec: str) -> tuple[dict, str, str]:
    """`spec` → (type tree, observed value, comment). A spec the grammar does
    not cover degrades to a free-text field — a form field is still offered."""
    spec = spec or "str"
    p = _Parser(spec)
    try:
        ty = p.type()
        rest = spec[p.i:]
    except ValueError:
        ty, rest = {"k": "str"}, ""
    observed = comment = ""
    if " # " in rest or rest.lstrip().startswith("#"):
        rest, _, comment = rest.partition("#")
        comment = comment.strip()
    rest = rest.strip()
    if rest.startswith("="):
        observed = rest[1:].strip()
    return ty, observed, comment


ONE_OF_RE = re.compile(r"one of: ([a-z0-9_]+(?:, [a-z0-9_]+)+)(?: — |$)")


def _leaf(name: str, ty: dict, top: str, req: bool, is_list: bool,
          observed: str = "", note: str = "") -> dict:
    out = {"n": name, "ty": ty["k"], "top": top, "req": req, "list": is_list}
    if ty.get("enum"):
        out["enum"] = ty["enum"]
    if observed:
        out["obs"] = observed
    if note:
        out["note"] = note
        m = ONE_OF_RE.match(note)
        if m:       # the published spec's enum, spelled in the note: a choice list
            out["values"] = [v.strip() for v in m.group(1).split(",") if v.strip()]
    return out


def _flatten(name: str, ty: dict, top: str, req: bool, out: list,
             observed: str = "", note: str = "") -> None:
    k = ty["k"]
    if k == "map":
        if not ty["fields"]:
            # an opaque map (metadata, …): key=value lines, sent as name[key]
            out.append(_leaf(name, {"k": "map"}, top, req, False, observed, note))
            return
        for f in ty["fields"]:
            _flatten(f"{name}[{f['name']}]", f["type"], top, req and f["req"], out)
        return
    if k == "list":
        item = ty["item"]
        if item["k"] == "map" and item["fields"]:
            # a list of objects: the first element's fields; more elements are
            # added as custom parameters (name[1][field])
            base = name[:-2] if name.endswith("[]") else name
            for f in item["fields"]:
                _flatten(f"{base}[0][{f['name']}]", f["type"], top, req and f["req"], out)
            return
        out.append(_leaf(name, item if item["k"] in SCALARS else {"k": "str"},
                         top, req, True, observed, note))
        return
    out.append(_leaf(name, ty, top, req, False, observed, note))


def is_form_param(name: str) -> bool:
    return not HEADERISH.match(name) and name not in PLUMBING


def describe(full: dict) -> dict:
    """A catalog record → what a form needs: the path parameters to fill and
    every leaf field, required first, named as on the wire."""
    path_params = PLACEHOLDER_RE.findall(full["p"])
    fields: list[dict] = []
    seen: set[str] = set()
    for required, key in ((True, "params"), (False, "optional")):
        for pair in full.get(key) or []:
            name = pair[0]
            if not is_form_param(name) or name in path_params:
                continue
            ty, observed, note = parse_spec(pair[1] if len(pair) > 1 else "")
            top = name.split("[", 1)[0]
            leaves: list[dict] = []
            _flatten(name, ty, top, required, leaves, observed, note)
            for leaf in leaves:
                if leaf["n"] not in seen:
                    seen.add(leaf["n"])
                    fields.append(leaf)
    return {"pathParams": path_params, "fields": fields}


# -- wire names ↔ response paths ---------------------------------------------

def bracket_path(name: str) -> list[str]:
    """`company[address][city]` → ['company', 'address', 'city'] (a trailing
    `[]` list marker carries no path segment)."""
    return [seg for seg in re.split(r"\[|\]", name) if seg != ""]


def lookup(body, name: str):
    """The live value a wire field corresponds to in a response body, or
    MISSING when the response does not carry it."""
    cur = body
    for seg in bracket_path(name):
        if isinstance(cur, dict) and seg in cur:
            cur = cur[seg]
        elif isinstance(cur, list) and seg.isdigit() and int(seg) < len(cur):
            cur = cur[int(seg)]
        else:
            return MISSING
    return cur


def wire_value(v) -> str | list[str]:
    """How a value travels form-encoded (and how a live value compares)."""
    if isinstance(v, bool):
        return "true" if v else "false"
    if v is None:
        return ""
    if isinstance(v, list):
        return [str(wire_value(x)) for x in v]
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _expand(name: str, value, out: dict) -> None:
    """A nested object in Stripe's bracket form: {"a": {"b": 1}} → a[b]=1;
    a list of objects → a[0][b]; a list of scalars → a[]."""
    if isinstance(value, dict):
        for k, v in value.items():
            _expand(f"{name}[{k}]", v, out)
    elif isinstance(value, list) and any(isinstance(v, dict) for v in value):
        for i, v in enumerate(value):
            _expand(f"{name}[{i}]", v, out)
    elif isinstance(value, list):
        out[name if name.endswith("[]") else name + "[]"] = [str(wire_value(v)) for v in value]
    else:
        out[name] = wire_value(value)


def normalize(args: dict, fields: list[dict], path_params: list[str]) -> dict:
    """Client form values → wire arguments: list fields gain their `[]`
    suffix, objects (opaque maps, or nested values an agent passes) expand to
    `name[key]`, booleans and numbers become their wire spelling. Unknown
    names pass through (custom parameters)."""
    by_name = {f["n"]: f for f in fields}
    out: dict = {}
    for name, value in args.items():
        f = by_name.get(name)
        if name in path_params:
            out[name] = str(value)
            continue
        if isinstance(value, dict) or (
                isinstance(value, list) and any(isinstance(v, dict) for v in value)):
            _expand(name, value, out)
            continue
        if isinstance(value, list) or (f and f["list"]):
            vals = value if isinstance(value, list) else [value]
            key = name if name.endswith("[]") else name + "[]"
            out[key] = [str(wire_value(v)) for v in vals]
            continue
        out[name] = wire_value(value)
    return out


def minimal_patch(wire_args: dict, path_params: list[str], live) -> dict:
    """Split wire arguments against the live object: what actually changes
    (sent), what already equals the live value (dropped — never sent), and
    what the live object does not expose (sent, flagged as unverifiable)."""
    changes, unchanged, send = [], [], {}
    for name, value in wire_args.items():
        if name in path_params:
            send[name] = value
            continue
        before = lookup(live, name) if live is not None else MISSING
        if value == "" and (before is MISSING or before is None or before == ""):
            unchanged.append(name)          # clearing what is already empty
            continue
        if before is MISSING:
            changes.append({"field": name, "before": None, "after": value, "known": False})
            send[name] = value
            continue
        before_wire = wire_value(before)
        if before_wire == value:
            unchanged.append(name)
            continue
        changes.append({"field": name, "before": before_wire, "after": value, "known": True})
        send[name] = value
    return {"changes": changes, "unchanged": unchanged, "send": send}
