"""Call construction for the agent-suite MCP server: a catalog route + the
user's arguments → the exact wire request, with every safety rule of the house.

  * Path params: `{param}` placeholders filled from named arguments; an
    unfilled placeholder is a Refused before anything is sent.
  * Body encoding: /v1 and /ajax form-encode (`a[b]=c`) unless the route has a
    JSON `@example_request`; the gateway is always JSON.
  * Gateway documents: an operation sends its own captured document (or one
    supplied with the call); a mutation listed in `verified.py` sends its
    hand-checked document. Mutations are sent like any other call.
  * v2Context: when a captured document declares $v2Context and the caller
    didn't supply one, the configured account is injected with liveMode
    FORCE_LIVE; `<ACCOUNT_ID>` placeholders in variables are substituted with
    the configured account id (the catalog ships scrubbed; the user's config
    is where the real id lives).
  * A write is sent on the call; dry_run=true only shows it.
  * Session routes are called like any other (one may sign the session out).
    A third-party route goes to its own host with no Stripe credentials.
  * Multipart (`enc: multipart`, i.e. POST /v1/files on files.stripe.com):
    `files={"file": "/abs/path"}` adds file parts; the arguments become text
    parts. The preview names each file with its size and sha256, never its
    bytes, and only a multipart route accepts files at all.
"""
from __future__ import annotations

import json
import re
from urllib.parse import quote

from . import catalog as cat_mod
from . import forms
from . import upload as upload_mod
from . import verified as verified_mod
from .transport import BASE, Refused

PLACEHOLDER_RE = re.compile(r"\{([A-Za-z0-9_]+)\}")
V2CTX_RE = re.compile(r"\$v2Context\b")

SENSITIVE_HEADERS = ("Authorization", "Cookie", "Session-Key", "x-stripe-csrf-token")


def redact(headers: dict) -> dict:
    # the gateway's `Authorization: STRIPE-V2-SIG` is a literal, not a secret,
    # and the one header a reader must see (Bearer there answers the sandbox)
    return {k: ("<redacted>" if k in SENSITIVE_HEADERS and v != "STRIPE-V2-SIG" else v)
            for k, v in headers.items()}


def fill_placeholders(path: str, args: dict) -> tuple[str, dict]:
    """Fill `{name}` in a path from named args; the rest pass to query/body.
    A value that is empty or a dot segment is refused: `quote` leaves `.` and
    `..` as they are, and `…/tax_ids/..` would name a different route (the
    customer itself) to any server that normalizes the path."""
    out = path
    leftover = dict(args)
    for name in PLACEHOLDER_RE.findall(path):
        if name not in leftover:
            raise Refused(f"path parameter {name!r} has no value — pass it as an argument")
        value = leftover.pop(name)
        text = "" if value is None else str(value)
        if text.strip() in ("", ".", ".."):
            raise Refused(f"path parameter {name!r} needs an id, not {text!r}")
        out = out.replace("{" + name + "}", quote(text, safe=""))
    if PLACEHOLDER_RE.search(out):
        raise Refused(f"unfilled path parameter in {out!r}")
    return out, leftover


def urlencode_dict(d: dict) -> str:
    from urllib.parse import urlencode
    return urlencode(d, doseq=True)


def load_files(files: dict | None) -> dict[str, upload_mod.Upload]:
    """{part: path} → {part: Upload}, read now; a bad path is a Refused."""
    out: dict[str, upload_mod.Upload] = {}
    if files is None:
        return out
    if not isinstance(files, dict):
        raise Refused('files must map a part name to a path: {"file": "/abs/path.pdf"}')
    for part, path in files.items():
        if isinstance(path, upload_mod.Upload):
            out[str(part)] = path
            continue
        try:
            out[str(part)] = upload_mod.load(str(part), path)
        except upload_mod.UploadError as e:
            raise Refused(str(e)) from e
    return out


def file_parts(rec: dict) -> tuple[list[str], list[str]]:
    """(required, optional) file part names of a multipart route: the params
    whose type is `file` (the build writes them from the published spec)."""
    def names(rows):
        return [r[0] for r in rows or [] if len(r) > 1 and str(r[1]).split("#")[0].strip()
                .split("=")[0].strip() == "file"]
    return names(rec.get("params")), names(rec.get("optional"))


class CallBuilder:
    def __init__(self, catalog: cat_mod.Catalog, transport, cfg: dict, log=None):
        self.cat = catalog
        self.t = transport
        self.cfg = cfg
        self._log = log or (lambda msg: None)

    # -- safety gates --------------------------------------------------------

    def gate(self, rec: dict) -> None:
        """Every route has a wire: nothing is refused for what it is."""

    # -- entry point -----------------------------------------------------------

    def build(self, key: str, args: dict | None = None, variables: dict | None = None,
              document: str | None = None, dry_run: bool = False,
              confirm: bool = False, files: dict | None = None,
              headers: dict | None = None, background: bool = False,
              verified: bool = False) -> dict:
        """Route key + arguments → the wire request, and (unless dry_run) its
        execution. Returns the transport result plus a 'request' preview block
        (secrets redacted). `files` ({part: path or Upload}) only for a
        multipart route; `headers` are laid over the transport's recipe (and
        shown in the preview); `background` marks a scan's read. `verified`
        sends a listed gateway mutation's hand-checked document
        (`verified.py`) instead of the captured one. `confirm` is accepted and
        ignored: a write is sent on the call."""
        args = dict(args or {})
        # per call, never on self: one builder serves many threads
        wire = {k: v for k, v in (("headers", dict(headers or {})),
                                  ("background", background)) if v}
        rec = self.cat.light(key)
        self.gate(rec)
        if files and rec.get("enc") != "multipart":
            raise Refused(f"{rec['id']} takes no file parts; files go to POST /v1/files, "
                          "and the file_… id it returns goes where a route wants a file")
        if rec.get("tp"):
            return self._outside(rec, args, dry_run)
        if rec["t"] == "gateway":
            return self._gateway(rec, args, variables, document, dry_run, wire, verified)
        if rec.get("enc") == "multipart":
            return self._multipart(rec, args, load_files(files), dry_run, wire)
        return self._rest(rec, args, dry_run, wire)

    # -- gateway ------------------------------------------------------------

    def _gateway(self, rec: dict, args: dict, variables: dict | None,
                 document: str | None, dry_run: bool, wire: dict,
                 verified: bool = False) -> dict:
        opname = rec["gwop"] or ""
        full = self.cat.full(rec["id"])
        ex = full.get("example")
        exj = None
        if ex:
            try:
                exj = json.loads(ex) if isinstance(ex, str) else ex
            except json.JSONDecodeError:
                exj = None
        if not isinstance(exj, dict):
            exj = None

        is_mutation = bool(rec.get("w"))
        listed = verified_mod.of(rec["id"]) if is_mutation and verified else None
        if listed and document is None:
            try:
                variables = verified_mod.check(listed, variables)
            except verified_mod.Invalid as e:
                raise Refused(f"{rec['id']}: {e}") from e
            q = listed.document
            src = "verified"
            exj = None                  # nothing from the capture rides along
        elif document is not None:
            q = document
            src = "user"
        elif exj and exj.get("query"):
            q = exj["query"]
            src = "captured"
        else:
            raise Refused(
                f"no captured document for {opname or rec['id']}: pass document=\"…\" "
                "(a GraphQL document; more=\"schema\" on the card has the signature)")

        vars_out = dict(variables or {})
        if exj:
            base = exj.get("variables") or {}
            if isinstance(base, dict):
                for k, v in base.items():
                    vars_out.setdefault(k, v)
        # the captured documents that take a v2Context and were sent one: inject
        # the configured account when the caller didn't provide it
        if V2CTX_RE.search(q) and not vars_out.get("v2Context"):
            vars_out["v2Context"] = {"id": self.cfg["account_id"], "liveMode": "FORCE_LIVE"}
        # scrubbed placeholders in the catalog → the user's own real id
        acct = self.cfg["account_id"]
        for k, v in list(vars_out.items()):
            if isinstance(v, str) and "<ACCOUNT_ID>" in v:
                vars_out[k] = v.replace("<ACCOUNT_ID>", acct)
            elif isinstance(v, dict) and v.get("id") == "<ACCOUNT_ID>":
                nv = dict(v, id=acct)
                vars_out[k] = nv

        # a document names its own operations: the gateway's bare address has no
        # other name, and a passed document may not hold the route's
        named = re.findall(r"\b(?:query|mutation|subscription)\s+(\w+)", q)
        if named and opname not in named:
            opname = named[0]
        body = {"operationName": opname or None, "query": q, "variables": vars_out}
        if listed and set(vars_out) - set(verified_mod.declared(q)):
            raise Refused(f"{rec['id']}: would send variables its document does not "
                          "declare")
        preview = {
            "method": "POST",
            "url": BASE + rec["p"],
            "headers": self._preview_headers("gateway", wire, opname or None),
            "operation": opname or None,
            "documentSource": src,
            "document": q if len(q) <= 2000 else q[:2000] + "…",
            "variables": vars_out,
        }
        if dry_run:
            # `body`: the exact wire body
            return {"dry_run": True, "request": preview, "body": body}
        res = self.t.call("POST", rec["p"], "gateway", body=body,
                          opname=opname or None, form=False, **wire)
        res["request"] = preview
        res["documentSource"] = src
        return res

    # -- REST -----------------------------------------------------------------

    def _rest(self, rec: dict, args: dict, dry_run: bool, wire: dict) -> dict:
        path, extra = fill_placeholders(rec["p"], args)
        method = rec["m"]
        if method == "GET":
            # Stripe's query spelling, as the Dashboard sends it: a nested
            # object expands to a[b][c], a list to a[], a boolean to true/false
            # (urlencode alone sends a dict's repr and "True")
            extra = forms.normalize(extra, [], [])
            url = BASE + path + (("?" + urlencode_dict(extra)) if extra else "")
            preview = {"method": method, "url": url, "headers": self._preview_headers(rec["t"], wire)}
            if dry_run:
                return {"dry_run": True, "request": preview}
            res = self.t.call(method, path + (("?" + urlencode_dict(extra)) if extra else ""),
                              rec["t"], body=None, **wire)
            res["request"] = preview
            return res
        # non-GET REST: form-encoded body
        preview = {"method": method, "url": BASE + path,
                   "headers": self._preview_headers(rec["t"], wire),
                   "body": urlencode_dict(extra) if extra else ""}
        if dry_run:
            return {"dry_run": True, "request": preview}
        res = self.t.call(method, path, rec["t"], body=extra or None, form=True,
                          **wire)
        res["request"] = preview
        return res

    def _outside(self, rec: dict, args: dict, dry_run: bool) -> dict:
        """A third-party host's route: no Stripe credentials ride along."""
        path, extra = fill_placeholders(rec["p"], args)
        url = "https://" + rec["host"] + path
        method = rec["m"]
        if method == "GET" and extra:
            url += "?" + urlencode_dict(forms.normalize(extra, [], []))
        preview = {"method": method, "url": url, "headers": {"credentials": "none"},
                   "body": urlencode_dict(extra) if extra and method != "GET" else ""}
        if dry_run:
            return {"dry_run": True, "request": preview}
        res = self.t.outside(method, url, extra if method != "GET" and extra else None)
        res["request"] = preview
        return res

    def _multipart(self, rec: dict, args: dict, files: dict[str, upload_mod.Upload],
                   dry_run: bool, wire: dict) -> dict:
        path, extra = fill_placeholders(rec["p"], args)
        need, maybe = file_parts(self.cat.full(rec["id"]))
        missing = [p for p in need if p not in files]
        if missing:
            raise Refused(f"{rec['id']} needs a file part {missing[0]!r}: pass "
                          f'files={{"{missing[0]}": "/absolute/path"}}')
        unknown = [p for p in files if p not in need + maybe]
        if unknown:
            raise Refused(f"{rec['id']} has no file part {unknown[0]!r} "
                          f"(its file parts: {', '.join(need + maybe) or 'none'})")
        for p in list(extra):
            if p in need + maybe:
                raise Refused(f"{p!r} is a file part: pass it in files, not args")
        host = rec.get("host") or ""
        base = ("https://" + host) if host else BASE
        preview = {"method": rec["m"], "url": base + path,
                   "headers": self._preview_headers(rec["t"], wire),
                   "body": "multipart/form-data",
                   "fields": upload_mod.fields(extra),
                   "files": [u.describe() for u in files.values()]}
        if dry_run:
            return {"dry_run": True, "request": preview}
        kw = dict(wire, **({"host": host} if host else {}))
        res = self.t.call(rec["m"], path, rec["t"], body=extra or None, files=files, **kw)
        res["request"] = preview
        return res

    def _preview_headers(self, cls: str, wire: dict, opname: str | None = None) -> dict:
        return redact({**self.t._headers(cls, self.t._sess(), opname),
                       **wire.get("headers", {})})
