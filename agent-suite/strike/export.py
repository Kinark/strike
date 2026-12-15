"""Write a stored answer (or a path in it) to a file the user named.

The format follows the extension:

    .json    the value, indented
    .jsonl   one line per item: a list's elements, a Stripe list's data[],
             or a batch's answers ({key, body} per line)
    .csv     one row per item, nested keys flattened to a.b[0].c columns
             (in first-seen order); a cell a spreadsheet would run as a
             formula (= + - @ at the start of a string) is prefixed with '

Bodies are account data, so the file is created 0600. The write is atomic: a
temp file in the same directory, fsync, then a hard link into place (which
fails if the name exists, so nothing is clobbered by accident) or, with
overwrite, a rename over the old file. The path must be absolute or start
with ~, and its directory must already exist.
"""
from __future__ import annotations

import csv
import io
import json
import os
import tempfile
from pathlib import Path

FORMULA_START = ("=", "+", "-", "@", "\t", "\r")
MAX_COLUMNS = 2000


class ExportError(Exception):
    """An export the caller got wrong: a relative path, a name that exists, a
    value with no rows."""


def resolve(path: str) -> Path:
    raw = (path or "").strip()
    if not raw:
        raise ExportError('save needs a file path, e.g. save="~/Downloads/payouts.csv"')
    p = Path(raw).expanduser()
    if not p.is_absolute():
        raise ExportError(f"{raw!r}: give an absolute path or one starting with ~ "
                          "(a relative path would land wherever the server was started)")
    if not p.parent.is_dir():
        raise ExportError(f"{p.parent} does not exist; create the directory first")
    if p.is_dir():
        raise ExportError(f"{p} is a directory; name a file inside it")
    return p


def rows_of(value) -> list:
    """The items an export writes one per line or row."""
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        if isinstance(value.get("data"), list):
            return value["data"]
        # a gateway list: data.<field>.data
        data = value.get("data")
        if isinstance(data, dict):
            for node in data.values():
                if isinstance(node, dict) and isinstance(node.get("data"), list):
                    return node["data"]
        # a batch or a fan-out: one answer per key
        if value and all(isinstance(v, (dict, list)) for v in value.values()):
            return [{"key": k, "body": v} for k, v in value.items()]
    raise ExportError("this value is not a list (no items to write one per line); "
                      "save it as .json, or point at the list inside it")


def _flat(v, prefix: str, out: dict) -> None:
    if isinstance(v, dict):
        if not v and prefix:
            out[prefix] = "{}"
        for k, x in v.items():
            _flat(x, f"{prefix}.{k}" if prefix else str(k), out)
    elif isinstance(v, list):
        if not v and prefix:
            out[prefix] = "[]"
        for i, x in enumerate(v):
            _flat(x, f"{prefix}[{i}]", out)
    else:
        out[prefix or "value"] = v


def _cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, str):
        return "'" + v if v.startswith(FORMULA_START) else v
    return str(v)


def render(value, fmt: str) -> tuple[bytes, str]:
    """(file bytes, a one-line description of what they hold)."""
    if fmt == "json":
        return _json_bytes(lambda ascii_: json.dumps(value, indent=2, ensure_ascii=ascii_,
                                                     default=str) + "\n"), "JSON"
    rows = rows_of(value)
    if fmt == "jsonl":
        data = _json_bytes(lambda ascii_: "".join(
            json.dumps(r, ensure_ascii=ascii_, default=str) + "\n" for r in rows))
        return data, f"{len(rows):,} line{'s' if len(rows) != 1 else ''}"
    flat = []
    cols: dict[str, None] = {}
    for r in rows:
        f: dict = {}
        _flat(r, "", f)
        flat.append(f)
        for k in f:
            cols.setdefault(k, None)
    if len(cols) > MAX_COLUMNS:
        raise ExportError(f"{len(cols):,} columns after flattening; save as .jsonl, or "
                          "point at a narrower path (e.g. data[*] of one list)")
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    names = list(cols)
    w.writerow(names)
    guarded = 0
    for f in flat:
        cells = []
        for k in names:
            c = _cell(f.get(k))
            if isinstance(f.get(k), str) and c != f.get(k):
                guarded += 1
            cells.append(c)
        w.writerow(cells)
    note = f"{len(flat):,} row{'s' if len(flat) != 1 else ''} · {len(names)} columns"
    if guarded:
        note += f" · {guarded} cell{'s' if guarded != 1 else ''} prefixed with ' (formula guard)"
    # a lone surrogate (legal in JSON, not in UTF-8) becomes U+FFFD's "?"
    return buf.getvalue().encode("utf-8", "replace"), note


def _json_bytes(dump) -> bytes:
    """Readable UTF-8; escaped ASCII when the answer holds a lone surrogate
    ("\\ud83d" is legal JSON and cannot be written as UTF-8)."""
    try:
        return dump(False).encode("utf-8")
    except UnicodeEncodeError:
        return dump(True).encode("ascii")


def fmt_of(p: Path) -> str:
    ext = p.suffix.lower()
    return {".jsonl": "jsonl", ".ndjson": "jsonl", ".csv": "csv"}.get(ext, "json")


def save(value, path: str, overwrite: bool = False) -> dict:
    """Write `value` to `path`. Returns {path, bytes, format, note}."""
    p = resolve(path)
    fmt = fmt_of(p)
    data, note = render(value, fmt)
    if p.exists() and not overwrite:
        raise ExportError(f"{p} exists; pass overwrite=true to replace it, or pick another name")
    fd, tmp = tempfile.mkstemp(prefix=f".{p.name}.", suffix=".tmp", dir=p.parent)
    try:
        with os.fdopen(fd, "wb") as fh:     # mkstemp made it 0600 already
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        if overwrite:
            os.replace(tmp, p)
        else:
            try:
                os.link(tmp, p)         # fails if the name appeared meanwhile
                os.unlink(tmp)
            except FileExistsError:
                raise ExportError(f"{p} exists; pass overwrite=true to replace it") from None
            except OSError:
                # a volume without hard links (exFAT, some network mounts):
                # checked above, so only a writer racing us could be clobbered
                if p.exists():
                    raise ExportError(f"{p} exists; pass overwrite=true to replace it") from None
                os.rename(tmp, p)
        tmp = ""
        try:
            dfd = os.open(p.parent, os.O_RDONLY)
            try:
                os.fsync(dfd)
            finally:
                os.close(dfd)
        except OSError:
            pass
    finally:
        if tmp:
            try:
                os.unlink(tmp)
            except OSError:
                pass
    return {"path": str(p), "bytes": len(data), "format": fmt, "note": note}
