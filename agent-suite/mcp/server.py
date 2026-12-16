"""The agent-suite MCP stdio server (goal 2).

MCP without an SDK: JSON-RPC 2.0 over stdin/stdout, stdlib only. Five tools —
the whole 5,219-route surface is paged in on demand, never listed:

  find     intent → ranked routes, one line each
  look     any address: the map, an area, a route card, a stored response
  call     run a route (same gates as ever); the body is stored, an outline returns
  keep     notes and pins on any address
  session  session facts / refresh / heartbeat

All five live in tools.py and return plain text sized for a context window;
this file is only the protocol. Sessions fetch/refresh automatically; with
nobody logged in, the user's browser opens at the login page and the call
waits, telling the human through progress and log messages and, where the
client can show one, an elicitation (Accept once logged in, Decline to stop).
find, look and keep run on their own worker meanwhile. The agent never sees
a header or token.
"""
from __future__ import annotations

import json
import os
import queue
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from strike import config as config_mod  # noqa: E402
from strike import tools as tools_mod    # noqa: E402

# newest first. A client asking for one of these gets it back; any other ask
# gets the newest (the spec's rule). 2024-11-05 has no tool annotations and
# no progress message, so neither is sent under it.
PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")
SERVER_INFO = {"name": "strike", "version": "2.0.0"}
LOG_NAME = "mcp.log"            # beside the default session dir, 0600
PROMPT_NAME = "working-with-the-suite"


class ToolError(Exception):
    """A tool-level failure to report to the client."""


def _tool_specs(protocol: str = PROTOCOLS[0]) -> list[dict]:
    specs = _all_tool_specs()
    if protocol == "2024-11-05":
        for spec in specs:
            spec.pop("annotations", None)
    return specs


def _all_tool_specs() -> list[dict]:
    find = {
        "name": "find",
        "description": (
            "Find Stripe Dashboard API routes by intent ('why are payouts paused', "
            "'refund a payment') or path fragment ('/v1/refunds'). Returns ranked "
            "one-line cards: route, verb, trust (captured / probed status / how "
            "it answered on this account), what it needs, where it lives. Reads "
            "rank first unless the query leads with a write verb."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "q": {"type": "string",
                      "description": "plain words, a path fragment, or empty to rank a scope"},
                "within": {"type": "string",
                           "description": "an area ('balances'), a resource "
                                          "('balances/payout') or a path prefix"},
                "only": {"type": "string",
                         "description": "comma-separated: read, write, rest, v1, ajax, "
                                        "gateway, proven, callable"},
                "limit": {"type": "integer", "default": 8},
                "offset": {"type": "integer", "default": 0},
            },
        },
        # MCP defaults: readOnly false, destructive true, idempotent false,
        # openWorld true — only what differs is stated
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    }
    look = {
        "name": "look",
        "description": (
            "Show one place, sized to read. at=\"\" the map (curated branches, 19 "
            "areas, your pins and recent calls) · \"start/<branch>\" live-proven "
            "reads · \"<area>\" · \"<area>/<resource>\" · a path prefix "
            "\"/v1/payouts\" · a route id or gateway operation name → its card "
            "(needs, where ids come from, returns, trust, family) · \"r7\" or "
            "\"r7.data[0].status\" → a stored response or a path in it ([n], "
            "[a:b], [*]) · \"kept\" · \"recent\" · \"attention\" (what stored answers "
            "flag, why, and the next step) · \"requirements\" (what Stripe asks, the "
            "field for each). more= opens a route section; grep= filters params, "
            "usedby, attention, or a response's leaves."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "at": {"type": "string", "description": "the address; empty for the map"},
                "more": {"type": "string",
                         "enum": ["params", "returns", "links", "schema", "usedby",
                                  "example", "family", "raw"]},
                "grep": {"type": "string", "description": "case-insensitive regex"},
                "limit": {"type": "integer", "default": 40},
                "offset": {"type": "integer", "default": 0},
                "budget": {"type": "integer",
                           "description": "characters, when the default cut is too tight"},
            },
        },
        "annotations": {"readOnlyHint": True},
    }
    call = {
        "name": "call",
        "description": (
            "Call a route by id ('GET /v1/account'), gateway operation name "
            "('PayoutStatusCountsQuery') or pin name. Auth, session refresh and the "
            "account's own path parameter are handled. Returns status, liveness "
            "(live / TEST) and an outline; the body is stored as rN — read it "
            "with look \"rN.<path>\", don't re-call. Says what changed since the "
            "last same request. A write needs the user's config opt-in, then "
            "dry_run=true (show the preview), then confirm=true with the same "
            "arguments; it is sent once. Gateway mutations are sent only when "
            "hand-verified (their card says so; the rest are defused). "
            "\"start\" runs the 96 curated reads (~35 s; \"start/<branch>\" one branch) "
            "with findings and what changed. \"prepare\" previews the writes that "
            "answer open requirements, filled from known values; sends nothing. "
            "pages=N follows a list; each= runs a read per value (≤100)."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "route": {"type": "string",
                          "description": "route id, gateway operation name, or pin name"},
                "args": {"type": "object",
                         "description": "path parameters and query/form parameters"},
                "variables": {"type": "object", "description": "gateway GraphQL variables"},
                "files": {"type": "object",
                          "additionalProperties": {"type": "string"},
                          "description": ("multipart file parts, part name → absolute "
                                          "local path, e.g. {\"file\": \"/abs/doc.pdf\"}; "
                                          "only POST /v1/files takes them")},
                "document": {"type": "string",
                             "description": "a GraphQL query document (queries only)"},
                "pick": {"type": "string",
                         "description": "return this path of the body instead of the outline"},
                "dry_run": {"type": "boolean",
                            "description": "build and show the exact request without sending"},
                "confirm": {"type": "boolean",
                            "description": "send a write after its dry_run preview"},
                "pages": {"type": "integer", "minimum": 1, "maximum": 100,
                          "description": "follow the list's cursor for up to this many pages"},
                "each": {"type": "object",
                         "description": ("parameter → a list of values, or a stored path "
                                         "that gives one (\"r7.data[*].id\"); the read "
                                         "runs once per value")},
                "budget": {"type": "integer"},
            },
            "required": ["route"],
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": True},
    }
    keep = {
        "name": "keep",
        "description": (
            "Your own organisation, kept across sessions per account. at + note → "
            "a note on any address (shown on its card and in find). at + name → a "
            "pin; on a route, args/variables/pick make it a saved call that "
            "call \"<name>\" runs. forget=true removes. Note what a card doesn't say. "
            "save=\"/abs/file\" with at=\"r7[.path]\" writes a stored answer: .json, "
            ".jsonl, .csv (flattened); mode 0600; overwrite=true replaces a file."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "at": {"type": "string", "description": "a route, area, resource or branch"},
                "note": {"type": "string"},
                "name": {"type": "string",
                         "description": "pin name: lowercase letters, digits, dashes"},
                "args": {"type": "object"},
                "variables": {"type": "object"},
                "pick": {"type": "string"},
                "forget": {"type": "boolean"},
                "save": {"type": "string",
                         "description": "absolute or ~ path; the extension picks the format"},
                "overwrite": {"type": "boolean"},
            },
        },
        # save= with overwrite=true replaces a file and forget=true removes
        # notes: destructive stays at MCP's default (true)
        "annotations": {"openWorldHint": False},
    }
    session = {
        "name": "session",
        "description": (
            "Session facts (identity, account, age, write mode — never a secret). "
            "action: status · refresh (re-fetch from the browser's own login) · "
            "watch / unwatch (read-only heartbeat) · forget (drop the session and "
            "the learned login, to switch users). Rarely needed: calls log in and "
            "refresh by themselves."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string",
                           "enum": ["status", "refresh", "watch", "unwatch", "forget"]},
                "interval_s": {"type": "integer", "default": 3600},
            },
        },
        # forget removes the saved session and the learned login: destructive
        # stays at MCP's default, as for keep
        "annotations": {"idempotentHint": True},
    }
    return [find, look, call, keep, session]


class Server:
    def __init__(self, data_dir=None):
        self.data_dir = Path(data_dir) if data_dir else None
        self.log_f = None
        self._log_lock = threading.Lock()
        self._tools: tools_mod.Tools | None = None
        self._init_lock = threading.Lock()      # the Tools object is built once
        self.protocol = PROTOCOLS[0]
        self.client_caps: dict = {}
        self.log_level: str | None = None       # set by logging/setLevel
        self._out_lock = threading.Lock()
        self._closed = False
        # two lanes, each one call at a time on its own worker: "wire" for
        # what may reach Stripe or wait on a login (call, session, the
        # requirements re-read), "local" for what never does (find, look,
        # keep), so the catalog stays usable while a call waits on a login.
        # ping, cancel and the client's answers are read on the main thread.
        self._lanes: dict[str, queue.Queue] = {}
        self._workers: list[threading.Thread] = []
        self._cancelled: set = set()
        self._eof = threading.Event()
        # questions this server asked the client (elicitations), by id
        self._asked: dict[str, _Prompt] = {}
        self._ask_lock = threading.Lock()
        self._ask_n = 0

    def log(self, msg: str) -> None:
        # two workers and the reader log; one writer at a time keeps lines whole
        with self._log_lock:
            self._log(msg)

    def _log(self, msg: str) -> None:
        try:
            if self.log_f is None:
                d = config_mod.private_dir(Path(config_mod.default_session_dir()).parent)
                fd = os.open(d / LOG_NAME, os.O_WRONLY | os.O_APPEND | os.O_CREAT
                             | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
                self.log_f = os.fdopen(fd, "a", encoding="utf-8", errors="replace")
            self.log_f.write(f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} {msg}\n")
            self.log_f.flush()
        except (OSError, config_mod.ConfigError):
            pass

    # -- MCP plumbing -------------------------------------------------------

    def send(self, obj) -> None:
        line = json.dumps(obj, ensure_ascii=True) + "\n"
        with self._out_lock:
            if self._closed:
                return
            try:
                sys.stdout.write(line)
                sys.stdout.flush()
            except (BrokenPipeError, ValueError, OSError):
                self._closed = True     # the client went away; finish quietly

    def say(self, text: str, level: str = "notice") -> None:
        """A line for the human, as an MCP log message (when the client has
        not asked for less)."""
        if self.log_level is not None and LEVELS.index(level) < LEVELS.index(self.log_level):
            return
        self.send({"jsonrpc": "2.0", "method": "notifications/message",
                   "params": {"level": level, "logger": "strike", "data": text}})

    def can_ask(self) -> bool:
        """Form elicitation: 2025-06-18 and later, when the client offers it
        (an empty object, or one naming "form")."""
        el = self.client_caps.get("elicitation")
        return (self.protocol not in ("2025-03-26", "2024-11-05")
                and isinstance(el, dict) and (not el or "form" in el))

    def ask(self, text: str) -> _Prompt | None:
        """Ask the human to confirm something (no fields, Accept or Decline).
        The answer arrives on the reader thread; see _answered."""
        if not self.can_ask() or self._closed:
            return None
        with self._ask_lock:
            self._ask_n += 1
            rid = f"strike-{self._ask_n}"
            prompt = self._asked[rid] = _Prompt(self, rid)
        self.send({"jsonrpc": "2.0", "id": rid, "method": "elicitation/create",
                   "params": {"message": text,
                              "requestedSchema": {"type": "object", "properties": {}}}})
        return prompt

    def _answered(self, msg: dict) -> None:
        """The client's answer to something this server asked."""
        rid = msg.get("id")
        with self._ask_lock:
            prompt = self._asked.pop(rid, None) if isinstance(rid, str) else None
        if prompt is None:
            self.log(f"answer to nothing we asked: id {rid!r}")
            return
        prompt.settle(msg.get("result"), msg.get("error"))

    def _withdraw(self, prompt: _Prompt) -> None:
        with self._ask_lock:
            open_ = self._asked.pop(prompt.rid, None) is not None
        if open_:
            self.send({"jsonrpc": "2.0", "method": "notifications/cancelled",
                       "params": {"requestId": prompt.rid,
                                  "reason": "no longer needed"}})

    # -- the tools, built once on first use ------------------------------------------

    def tools(self) -> tools_mod.Tools:
        with self._init_lock:
            if self._tools is None:
                self._tools = tools_mod.Tools(self.data_dir, log=self.log)
            return self._tools

    # -- request handlers -------------------------------------------------------

    def handle_initialize(self, args: dict) -> dict:
        asked = args.get("protocolVersion")
        self.protocol = asked if asked in PROTOCOLS else PROTOCOLS[0]
        caps = args.get("capabilities")
        self.client_caps = caps if isinstance(caps, dict) else {}
        mine = {"tools": {"listChanged": False}, "prompts": {"listChanged": False},
                "logging": {}}
        return {"protocolVersion": self.protocol, "capabilities": mine,
                "serverInfo": SERVER_INFO, "instructions": self._instructions()}

    def handle_logging_set_level(self, args: dict) -> dict:
        level = args.get("level")
        if level not in LEVELS:
            raise _InvalidParams(f"level must be one of {', '.join(LEVELS)}")
        self.log_level = level
        return {}

    def _instructions(self) -> str:
        """The guide, plus what this account's memory already holds — so a new
        session starts knowing where its own things are."""
        text = tools_mod.GUIDE
        try:
            mem = self.tools().memory
            pins = list(mem.pins())
            notes = len(mem.view()["notes"])
            if pins or notes:
                text += ("\nKept from earlier sessions: "
                         + (f"pins {', '.join(pins[:12])}" if pins else "no pins")
                         + (f"; notes on {notes} places" if notes else "")
                         + ' — look "kept".')
        except Exception as e:  # noqa: BLE001 — the handshake must not fail on memory
            self.log(f"instructions: memory unreadable: {e!r}")
        return text

    def handle_tools_list(self, args: dict) -> dict:
        return {"tools": _tool_specs(self.protocol)}

    def handle_tools_call(self, args: dict, ui: _CallUI | None = None) -> dict:
        name = args.get("name", "")
        a = args.get("arguments")
        if a is None:
            a = {}
        if not isinstance(a, dict):
            return _tool_error("arguments must be an object")
        if ui is None:
            meta = args.get("_meta")
            token = meta.get("progressToken") if isinstance(meta, dict) else None
            ui = _CallUI(self, None, token, interactive=False)
        wire = _lane(name, a) == "wire"
        t = self.tools() if wire else None
        if t is not None:
            t.use_ui(ui)        # a login wall during this call reaches the human
        try:
            text = self.dispatch(name, a, ui.progress if ui.token is not None else None)
        except (ToolError,) + tools_mod.Tools.ERRORS as e:
            return _tool_error(str(e))
        except (TypeError, ValueError) as e:
            # an argument of the wrong type (limit="x", args="oops"): the
            # caller can fix it, so it is a tool error, not a protocol one
            self.log(f"bad arguments to {name}: {e!r}")
            return _tool_error(f"bad arguments to {name}: {e}")
        finally:
            if t is not None:
                t.use_ui(None)
        return {"content": [{"type": "text", "text": text}]}

    def handle_prompts_list(self, args: dict) -> dict:
        return {"prompts": [{
            "name": PROMPT_NAME,
            "description": "How to explore and call the full Dashboard API surface",
        }]}

    def handle_prompts_get(self, args: dict) -> dict:
        if args.get("name") != PROMPT_NAME:
            raise _InvalidParams(f"unknown prompt {args.get('name')!r}; "
                                 f"the one prompt is {PROMPT_NAME!r}")
        return {"messages": [{
            "role": "user", "content": {"type": "text", "text": tools_mod.GUIDE},
        }]}

    # -- tool dispatch ------------------------------------------------------------

    def dispatch(self, name: str, a: dict, progress=None) -> str:
        t = self.tools()
        if name == "find":
            return t.find(a.get("q", ""), a.get("within"), a.get("only"),
                          a.get("limit", 8), a.get("offset", 0))
        if name == "look":
            return t.look(a.get("at", ""), a.get("more"), a.get("grep"),
                          a.get("limit", 40), a.get("offset", 0), a.get("budget"))
        if name == "call":
            return t.call(a.get("route", ""), args=a.get("args"),
                          variables=a.get("variables"), document=a.get("document"),
                          dry_run=bool(a.get("dry_run")), confirm=bool(a.get("confirm")),
                          pick=a.get("pick"), budget=a.get("budget"),
                          files=a.get("files"), pages=a.get("pages"),
                          each=a.get("each"), progress=progress)
        if name == "keep":
            return t.keep(a.get("at", ""), note=a.get("note"), name=a.get("name"),
                          args=a.get("args"), variables=a.get("variables"),
                          pick=a.get("pick"), forget=bool(a.get("forget")),
                          save=a.get("save"), overwrite=bool(a.get("overwrite")))
        if name == "session":
            return t.session(a.get("action", "status"), a.get("interval_s", 3600))
        raise ToolError(f"unknown tool {name!r}; the tools are find, look, call, keep, session")

    # -- main loop ---------------------------------------------------------------

    HANDLERS = {
        "initialize": "handle_initialize",
        "tools/list": "handle_tools_list",
        "tools/call": "handle_tools_call",
        "prompts/list": "handle_prompts_list",
        "prompts/get": "handle_prompts_get",
        "logging/setLevel": "handle_logging_set_level",
    }

    def handle(self, req, ui: _CallUI | None = None) -> dict | None:
        """One JSON-RPC message → its response, or None for a notification
        and for the client's answer to a question this server asked."""
        if not isinstance(req, dict):
            return _error(None, -32600, "invalid request: not a JSON object")
        has_id = "id" in req
        id_ = req.get("id")
        method = req.get("method")
        if method is None and has_id and ("result" in req or "error" in req):
            self._answered(req)
            return None
        if not isinstance(method, str) or not method:
            return _error(id_, -32600, "invalid request: no method") if has_id else None
        params = req.get("params")
        if params is None:
            params = {}
        if not has_id:
            if method == "notifications/cancelled" and isinstance(params, dict):
                self._cancelled.add(_id_key(params.get("requestId")))
            return None
        if not isinstance(params, dict):
            return _error(id_, -32602, "params must be an object")
        if method == "ping":
            return _result(id_, {})
        handler = self.HANDLERS.get(method)
        if handler is None:
            return _error(id_, -32601, f"method not found: {method}")
        try:
            if method == "tools/call":
                return _result(id_, self.handle_tools_call(params, ui))
            return _result(id_, getattr(self, handler)(params))
        except _InvalidParams as e:
            return _error(id_, -32602, str(e))
        except Exception as e:  # noqa: BLE001 — the loop must survive
            self.log(f"error in {method}: {e!r}")
            return _error(id_, -32603, f"internal error: {e}")

    def _work(self, jobs: queue.Queue) -> None:
        while True:
            req = jobs.get()
            if req is None:
                return
            key = _id_key(req.get("id"))
            if key in self._cancelled:      # cancelled while it queued
                self._cancelled.discard(key)
                continue
            params = req.get("params")
            meta = params.get("_meta") if isinstance(params, dict) else None
            token = meta.get("progressToken") if isinstance(meta, dict) else None
            out = self.handle(req, _CallUI(self, req.get("id"), token, interactive=True))
            if key in self._cancelled:      # cancelled while it ran: no answer
                self._cancelled.discard(key)
                continue
            if out is not None:
                self.send(out)

    def _queue(self, msg: dict) -> None:
        params = msg.get("params")
        p = params if isinstance(params, dict) else {}
        args = p.get("arguments")
        lane = _lane(p.get("name"), args if isinstance(args, dict) else {})
        jobs = self._lanes.get(lane)
        if jobs is None:
            jobs = self._lanes[lane] = queue.Queue()
            w = threading.Thread(target=self._work, args=(jobs,), name=f"tools-{lane}",
                                 daemon=True)
            self._workers.append(w)
            w.start()
        jobs.put(msg)

    def _dispatch_line(self, raw: bytes) -> None:
        # bytes in, decoded here: one stray non-UTF-8 byte must not end the
        # server (text-mode stdin raises on it under some Pythons and locales)
        line = raw.decode("utf-8", "replace").strip()
        if not line:
            return
        try:
            msg = json.loads(line)
        except ValueError:
            self.send(_error(None, -32700, "parse error"))
            return
        if isinstance(msg, list):
            # a JSON-RPC batch (2025-03-26 allows them): answered as one array,
            # here on the reader thread, in order
            if not msg:
                self.send(_error(None, -32600, "invalid request: empty batch"))
                return
            out = [r for r in (self.handle(m) for m in msg) if r is not None]
            if out:
                self.send(out)
            return
        if isinstance(msg, dict) and msg.get("method") == "tools/call" and "id" in msg:
            self._queue(msg)
            return
        out = self.handle(msg)
        if out is not None:
            self.send(out)

    def serve(self, stdin=None) -> None:
        stream = stdin if stdin is not None else sys.stdin.buffer
        try:
            for raw in stream:
                self._dispatch_line(raw)
        finally:
            # stdin closed: nobody will answer a question now, so a login
            # wait ends; a call already running finishes (a write in flight
            # is never abandoned mid-send), then the server exits
            self._eof.set()
            for jobs in self._lanes.values():
                jobs.put(None)
            for w in self._workers:
                w.join()
            self.close_log()

    def close_log(self) -> None:
        with self._log_lock:
            f, self.log_f = self.log_f, None
        if f is not None:
            try:
                f.close()
            except OSError:
                pass


LEVELS = ("debug", "info", "notice", "warning", "error", "critical", "alert", "emergency")


def _lane(name, args: dict) -> str:
    """Which worker runs a tool: the one that may reach Stripe or wait on a
    login, or the one that never does."""
    if name in ("call", "session"):
        return "wire"
    if name == "look" and str(args.get("at") or "").strip() == "requirements":
        return "wire"           # re-reads the account when its copy is stale
    return "local"


class _Prompt:
    """One question put to the human (see session.py's ui contract)."""

    def __init__(self, server: Server, rid: str):
        self.server = server
        self.rid = rid
        self._answer: str | None = None

    def settle(self, result, error) -> None:
        action = result.get("action") if isinstance(result, dict) else None
        # an error answer means the client could not ask: like a dismissal
        self._answer = action if action in ("accept", "decline", "cancel") else "cancel"

    def answer(self) -> str | None:
        return self._answer

    def close(self) -> None:
        self.server._withdraw(self)


class _CallUI:
    """How one tool call reaches the human: progress notifications on the
    call's token (one rising counter shared by a batch's count and the login
    notes), MCP log messages, and an elicitation when the client can show one."""

    def __init__(self, server: Server, req_id, token, interactive: bool):
        self.server = server
        self.key = _id_key(req_id)
        self.token = token
        self.interactive = interactive
        self._value = 0.0
        self._lock = threading.Lock()

    def _progress(self, value: float, total, message: str) -> None:
        if self.token is None:
            return
        with self._lock:
            # the spec wants every value above the last one
            value = max(float(value), round(self._value + 0.001, 3))
            self._value = value
        params: dict = {"progressToken": self.token, "progress": value}
        if total is not None and total >= value:
            params["total"] = total
        if self.server.protocol != "2024-11-05":
            params["message"] = message
        self.server.send({"jsonrpc": "2.0", "method": "notifications/progress",
                          "params": params})

    def progress(self, done: int, total: int, what: str) -> None:
        self._progress(done, total, what)

    def notify(self, text: str) -> None:
        self.server.log(f"to the user: {text}")
        self._progress(self._value, None, text)
        self.server.say(text)

    def ask(self, text: str) -> _Prompt | None:
        return self.server.ask(text) if self.interactive else None

    def cancelled(self) -> bool:
        return self.key in self.server._cancelled or self.server._eof.is_set()


class _InvalidParams(Exception):
    """A request whose params name something that does not exist (-32602)."""


def _result(id_, result) -> dict:
    return {"jsonrpc": "2.0", "id": id_, "result": result}


def _error(id_, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": id_, "error": {"code": code, "message": message}}


def _tool_error(text: str) -> dict:
    return {"content": [{"type": "text", "text": text}], "isError": True}


def _id_key(id_) -> str:
    # ids are strings or numbers; 7 and "7" are different requests
    return json.dumps(id_)


def main() -> int:
    Server().serve()
    return 0


if __name__ == "__main__":
    sys.exit(main())
