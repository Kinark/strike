"""File parts for multipart requests — today exactly one route needs them:
`POST /v1/files` on files.stripe.com (every other route that takes a file
takes the `file_…` id this one returns).

A file is read once, into memory, and the bytes that were hashed are the bytes
that are sent: the preview shows the digest, the confirm re-reads the file and
must produce the same digest, so a file edited between preview and confirm is
refused instead of silently sent. Nothing here ever prints the bytes.
"""
from __future__ import annotations

import hashlib
import mimetypes
import os
import re
import secrets
import stat
from dataclasses import dataclass, field

# The suite's bound on what it holds in memory for one file — not Stripe's
# limit (Stripe answers its own, per purpose, and the answer is shown).
MAX_BYTES = 32 << 20

# builtin table only: the answer must not depend on /etc/mime.types
_TYPES = mimetypes.MimeTypes()
_SNIFF = ((b"%PDF-", "application/pdf"), (b"\x89PNG\r\n\x1a\n", "image/png"),
          (b"\xff\xd8\xff", "image/jpeg"), (b"GIF8", "image/gif"))


class UploadError(Exception):
    """A file that cannot be sent as given (missing, not a regular file, too
    big, empty, relative path)."""


@dataclass(frozen=True)
class Upload:
    part: str            # the multipart part name, e.g. "file"
    path: str            # where it was read from, shown in the preview
    filename: str        # what Stripe is told: the base name, never the path
    ctype: str
    size: int
    sha256: str
    data: bytes = field(repr=False)

    def describe(self) -> dict:
        """Everything a preview may show about the file — never its bytes."""
        return {"part": self.part, "path": self.path, "filename": self.filename,
                "type": self.ctype, "size": self.size, "sha256": self.sha256}

    def stamp(self) -> list:
        """What makes two uploads the same request (for preview matching)."""
        return [self.filename, self.ctype, self.size, self.sha256]


def load(part: str, path: str) -> Upload:
    if not isinstance(path, str) or not path.strip():
        raise UploadError(f"file part {part!r}: give a file path")
    p = os.path.expanduser(path)
    if not os.path.isabs(p):
        raise UploadError(f"file part {part!r}: {path!r} is relative — give an absolute "
                          "path (or ~/…); the server's working directory is not yours")
    try:
        # O_NONBLOCK: a FIFO or device answers fstat instead of hanging open()
        fd = os.open(p, os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_CLOEXEC", 0))
    except OSError as e:
        raise UploadError(f"file part {part!r}: cannot open {p}: {e.strerror}") from e
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise UploadError(f"file part {part!r}: {p} is not a regular file")
        if st.st_size > MAX_BYTES:
            raise UploadError(f"file part {part!r}: {p} is {st.st_size} bytes; the suite "
                              f"sends at most {MAX_BYTES} in one part")
        chunks, n = [], 0
        while True:
            b = os.read(fd, 1 << 20)
            if not b:
                break
            n += len(b)
            if n > MAX_BYTES:
                raise UploadError(f"file part {part!r}: {p} grew past {MAX_BYTES} bytes "
                                  "while being read")
            chunks.append(b)
    finally:
        os.close(fd)
    return _made(part, p, os.path.basename(p), b"".join(chunks))


# A name a browser hands over is the user's file name, not a path we trust:
# keep its last segment, drop control characters, cap its length.
_NAME_BAD = re.compile(r"[\x00-\x1f\x7f]")


def from_bytes(part: str, filename: str, data: bytes) -> Upload:
    """An upload whose bytes arrived over the wire (the panel's file picker)
    instead of from a path: the same checks, the same digest, the same record."""
    if not isinstance(data, (bytes, bytearray)):
        raise UploadError(f"file part {part!r}: no file bytes")
    if len(data) > MAX_BYTES:
        raise UploadError(f"file part {part!r}: the file is {len(data)} bytes; the panel "
                          f"sends at most {MAX_BYTES} in one part")
    name = _NAME_BAD.sub("", str(filename or "")).replace("\\", "/").rsplit("/", 1)[-1]
    name = name.strip()[:200] or "upload"
    if name in (".", ".."):
        name = "upload"
    return _made(part, f"(picked in the panel) {name}", name, bytes(data))


def _made(part: str, where: str, name: str, data: bytes) -> Upload:
    if not data:
        raise UploadError(f"file part {part!r}: {where} is empty")
    ctype = _TYPES.guess_type(name, strict=False)[0]
    if not ctype:
        ctype = next((t for magic, t in _SNIFF if data.startswith(magic)),
                     "application/octet-stream")
    return Upload(part=part, path=where, filename=name, ctype=ctype, size=len(data),
                  sha256=hashlib.sha256(data).hexdigest(), data=data)


def fields(body: dict | None) -> list[tuple[str, str]]:
    """Arguments → multipart text fields, in Stripe's bracket notation: a map
    becomes `k[sub]`, a list `k[0]`, `k[1]` (or repeats `k[]` when the caller
    wrote the brackets), a bool `true`/`false` — what Stripe's parser reads."""
    out: list[tuple[str, str]] = []

    def put(k: str, v) -> None:
        if isinstance(v, dict):
            for sk, sv in v.items():
                put(f"{k}[{sk}]", sv)
        elif isinstance(v, (list, tuple)):
            for i, item in enumerate(v):
                put(k if k.endswith("[]") else f"{k}[{i}]", item)
        elif isinstance(v, bool):
            out.append((k, "true" if v else "false"))
        elif v is None:
            out.append((k, ""))
        else:
            out.append((k, str(v)))

    for k, v in (body or {}).items():
        put(str(k), v)
    return out


def _quote(s: str) -> str:
    # the HTML form encoding of a name in Content-Disposition (WHATWG): a
    # quote or a line break cannot end the header or start a new one
    return s.replace('"', "%22").replace("\r", "%0D").replace("\n", "%0A")


def encode(text: list[tuple[str, str]], files: list[Upload]) -> tuple[bytes, str]:
    """(body, content type) of a multipart/form-data request."""
    payloads = [v.encode() for _, v in text] + [u.data for u in files]
    while True:
        boundary = "strike-" + secrets.token_hex(16)
        bb = boundary.encode()
        if not any(bb in p for p in payloads):
            break
    out = bytearray()
    for name, value in text:
        out += (f'--{boundary}\r\nContent-Disposition: form-data; name="{_quote(name)}"'
                "\r\n\r\n").encode() + value.encode() + b"\r\n"
    for u in files:
        out += (f'--{boundary}\r\nContent-Disposition: form-data; name="{_quote(u.part)}"; '
                f'filename="{_quote(u.filename)}"\r\nContent-Type: {u.ctype}\r\n\r\n'
                ).encode() + u.data + b"\r\n"
    out += f"--{boundary}--\r\n".encode()
    return bytes(out), f"multipart/form-data; boundary={boundary}"
