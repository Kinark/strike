#!/usr/bin/env python3
"""Dev server for the portal (goal 1).

Why this exists: the portal's assets live in portal/ but its data chunks are
generated into public/data/ by tools/build_portal.py. Opening portal/index.html
directly fails (no data/), and editing assets through the build means a full
foundation rebuild per CSS tweak. This server unifies the two trees at one
origin with no copy step:

    http://127.0.0.1:8766/…        → portal/            (live source, edits instant)
    http://127.0.0.1:8766/data/…   → public/data/…      (rebuilt by pnpm build)

Data served here is ALWAYS the scrubbed public/ output — never point this at
the private foundation; refresh data with `pnpm build` from the repo root.

Livereload: --reload (default) watches both trees and pushes one reload to
every open tab over SSE (/__reload). The client snippet is injected into
served index.html BY THIS SERVER ONLY — the source tree stays clean and
`python3 -I tools/build_portal.py` output never contains it.

Run:  python3 -I scripts/dev_server.py [--port 8766] [--no-reload]
      pnpm --filter @strike/portal dev
"""

from __future__ import annotations

import argparse
import os
import queue
import sys
import threading
import time
import urllib.parse
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

PORTAL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.dirname(PORTAL)
DATA = os.path.join(REPO, "public", "data")

# what a change in should reload the tab: portal source + built data
WATCH_DIRS = [os.path.join(PORTAL, "js"), os.path.join(PORTAL, "css"), DATA]
WATCH_FILES = [os.path.join(PORTAL, "index.html")]

RELOAD_SNIPPET = (
    b"<script>/* dev-only livereload, injected by dev_server.py, never present"
    b" in the source tree or the built site */"
    b"new EventSource('/__reload').onmessage=function(){location.reload();};"
    b"</script>"
)

clients: list["queue.Queue[str]"] = []


class PortalHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=PORTAL, **kwargs)

    def translate_path(self, path: str) -> str:
        parsed = urllib.parse.urlparse(path)
        if parsed.path.startswith("/data/"):
            rel = urllib.parse.unquote(parsed.path[len("/data/"):])
            fp = os.path.normpath(os.path.join(DATA, rel))
            # keep mapped lookups inside public/data — traversal stops here
            if os.path.realpath(fp).startswith(os.path.realpath(DATA) + os.sep):
                return fp
            return os.path.join(DATA, " nonexistent")  # → 404
        return super().translate_path(path)

    def do_GET(self):
        p = urllib.parse.urlparse(self.path).path
        if p == "/__reload":
            self.handle_sse()
            return
        if p == "/" or p == "/index.html":
            self.serve_index_injected()
            return
        super().do_GET()

    def serve_index_injected(self):
        try:
            with open(os.path.join(PORTAL, "index.html"), "rb") as fh:
                body = fh.read()
        except OSError:
            self.send_error(404, "portal/index.html not found")
            return
        if b"</body>" in body:
            body = body.replace(b"</body>", RELOAD_SNIPPET + b"</body>", 1)
        else:
            body += RELOAD_SNIPPET
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def handle_sse(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        q: "queue.Queue[str]" = queue.Queue()
        clients.append(q)
        try:
            self.wfile.write(b"retry: 1000\n\n")
            self.wfile.flush()
            while True:
                try:
                    q.get(timeout=15)
                    self.wfile.write(b"data: reload\n\n")
                except queue.Empty:
                    self.wfile.write(b": keepalive\n")
                self.wfile.flush()
        except OSError:
            pass  # tab closed / server shutting down
        finally:
            clients.remove(q)


def snapshot() -> dict[str, int]:
    state: dict[str, int] = {}
    for d in WATCH_DIRS:
        for dirpath, dirnames, filenames in os.walk(d):
            dirnames[:] = [x for x in dirnames if x != "node_modules"]
            for fn in filenames:
                fp = os.path.join(dirpath, fn)
                try:
                    state[fp] = os.stat(fp).st_mtime_ns
                except OSError:
                    pass
    for fp in WATCH_FILES:
        try:
            state[fp] = os.stat(fp).st_mtime_ns
        except OSError:
            pass
    return state


def watch_loop() -> None:
    prev = snapshot()
    while True:
        time.sleep(0.5)
        cur = snapshot()
        if cur == prev:
            continue
        # let editors and the 450-chunk build settle, then notify once
        while True:
            time.sleep(0.3)
            nxt = snapshot()
            if nxt == cur:
                break
            cur = nxt
        prev = cur
        for q in list(clients):
            q.put("reload")


def main() -> int:
    ap = argparse.ArgumentParser(description="portal dev server")
    ap.add_argument("--port", type=int, default=8766)
    ap.add_argument("--reload", dest="reload", action="store_true", default=True)
    ap.add_argument("--no-reload", dest="reload", action="store_false")
    args = ap.parse_args()

    if not os.path.exists(os.path.join(DATA, "manifest.js")):
        print(
            "warning: public/data/manifest.js is missing — run `pnpm build` at the"
            " repo root first, or the site will render empty.",
            file=sys.stderr,
        )

    if args.reload:
        threading.Thread(target=watch_loop, daemon=True).start()

    ThreadingHTTPServer.daemon_threads = True
    httpd = ThreadingHTTPServer(("127.0.0.1", args.port), PortalHandler)
    print(
        f"portal dev: http://127.0.0.1:{args.port}/ — portal/ served live,"
        f" /data from public/data{'' if args.reload else ' (reload off)'}"
    )
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nportal dev: bye")
    return 0


if __name__ == "__main__":
    sys.exit(main())
