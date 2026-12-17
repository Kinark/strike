"""Getting around 5,219 routes without reading them.

The catalog (catalog.py) knows what every route is and the semantic index
(semantic.py) knows which words it answers to. This module is the layer a
reader actually uses:

  addresses   every place has a short name, and one function shows any of them
                ""                      the map
                start, start/<branch>   the curated, live-proven branches
                <area>, <area>/<res>    the 19 product areas and their resources
                /v1/payouts             every route under a path prefix
                GET /v1/payouts         a route card (or a gateway op name)
  find        intent → routes, ranked by what a caller needs to be true, not
              only by text: has it answered live, does the Dashboard itself
              lean on it, does it need an id, is it the read or the write that
              was asked for — and, when a memory is attached, how it answered
              on THIS account
  cards       one route in the fewest lines that let it be called: what it
              needs and where those ids come from, what it returns, how far it
              can be trusted, its CRUD family

Every rendering has a character budget and says what it left out and how to
get it. Nothing here touches the wire or a session.
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

from . import catalog as cat_mod
from .memory import ago
from . import verified as verified_mod

CALLABLE = ("v1", "ajax", "appm", "gateway")
AUTO_PARAMS = ("account", "account_id")   # filled from the configured account
PLACEHOLDER_RE = re.compile(r"\{([A-Za-z0-9_]+)\}")
CAMEL_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])|_+")
SEP_RE = re.compile(r"[/{}._\-?&=:;,()\[\]\s]+")
ID_TOKEN_RE = re.compile(r"\b[a-z]{2,6}_[A-Za-z0-9]{6,}\b")
NAME_NOISE = {"v1", "v2", "ajax", "appm", "graphql", "multiregion", "onlinelz",
              "query", "mutation", "schema", "internal", "name"}

# -- ranking constants (tuned on tests/test_nav.py's query set; see the numbers
#    of record in CLAUDE.md before changing any of them) ---------------------------
W_EXACT = 1.0        # the route's own name is what was asked for
W_LANDMARK = 1.4     # a curated, live-proven title says what was asked for
TRUST = {"captured": 1.0, "probed 200": 0.95, "never probed": 0.55,
         "probed 400": 0.8, "probed 403": 0.65, "probed 401": 0.65,
         "probed 500": 0.55, "probed 404": 0.5, "probed 302": 0.55,
         "probed 404 id": 0.75}
TRUST_UNCALLABLE = 0.25
READ_INTENT_WRITE = 0.5      # no write was asked for: writes sink
WRITE_INTENT_READ = 0.4      # a write was asked for: reads sink
TITLE_CLASS_MATCH = 1.3      # "revoke a key" ↔ the task titled "Delete a key"
TITLE_CLASS_MISS = 0.6       # …and not the one titled "Create a secret key"
WRITE_CLASS_MATCH = 1.25     # create↔create, update↔update, delete↔delete
WRITE_CLASS_MISS = 0.7       # asked to delete, this route creates
GATEWAY_MUTATION = 0.8       # a gateway mutation ranks below a REST write
NEEDS_ID = 0.8               # a read that cannot be called without an id
NEEDS_VARS = 0.9             # a query that needs variables it has no capture of
SPECIFIC_ITEM = 1.25         # "get a customer": the item route was asked for
SPECIFIC_LIST = 0.85         # …and the collection was not
YOU_OK = 1.15                # answered 2xx on this account, per the journal
YOU_GONE = 0.35              # answered 404 on this account

READ_VERBS = {"list", "show", "get", "see", "view", "find", "fetch", "retrieve",
              "check", "read", "display", "lookup"}
# verbs that name a class of write unambiguously…
CREATE_VERBS = {"create", "add", "new", "make", "register"}
UPDATE_VERBS = {"update", "change", "edit", "set", "modify", "rename", "upsert"}
DELETE_VERBS = {"delete", "remove", "cancel", "revoke", "expire", "stop", "end",
                "terminate"}
# …and verbs that only say "this is a write": which class depends on the route
# ("accept a dispute" closes it, "request a capability" updates it), so they
# stay in the query as words and match action names and task titles by text
WRITE_VERBS = {"open", "start", "issue", "generate", "send", "submit", "request",
               "refund", "email", "pay", "contact", "upload", "enable", "disable",
               "configure", "pause", "resume", "respond", "roll", "rotate", "retry",
               "accept", "approve", "close", "deactivate", "detach", "void",
               "archive", "unarchive", "withdraw", "invite", "reply", "attach",
               "reactivate"}
# a leading verb of a named class says what to do, not what the thing is: it
# becomes the intent and leaves the text ("revoke an api key" → api key, delete)
PURE_VERBS = READ_VERBS | CREATE_VERBS | UPDATE_VERBS | DELETE_VERBS
# every route here is Stripe's and the Dashboard's: the words carry nothing
NOISE_WORDS = {"stripe", "dashboard"}
LEAD_FILLER = {"how", "do", "does", "can", "could", "i", "we", "to", "want", "need",
               "let", "me", "please", "help", "would", "like", "should", "is",
               "there", "way", "a", "the", "my", "our"}
ARTICLES = {"a", "an", "one", "single", "specific", "this", "that"}
# verbs that are also adjectives: a write only when an article follows
NEEDS_ARTICLE = {"open", "new", "close", "email", "refund", "pay", "request",
                 "issue", "start"}


def verb_class(word: str) -> str:
    """create | update | delete | write (a write of no named class) | ''."""
    if word in CREATE_VERBS:
        return "create"
    if word in UPDATE_VERBS:
        return "update"
    if word in DELETE_VERBS:
        return "delete"
    if word in WRITE_VERBS:
        return "write"
    return ""


def kind_label(verb: str, write: bool, card: bool = False) -> str:
    """The route's verb and its read/write class, without saying a word twice
    ("write WRITE", "read · read")."""
    if write:
        return "WRITE" if verb == "write" else f"{verb} WRITE" if not card else f"{verb} · WRITE"
    return verb if verb == "read" or not card else f"{verb} · read"


def words(text: str) -> list[str]:
    """Split a path or an identifier into lowercase word tokens."""
    out: list[str] = []
    for chunk in SEP_RE.split(text or ""):
        for part in CAMEL_RE.split(chunk):
            p = part.strip().lower()
            if len(p) >= 2 and not p.isdigit():
                out.append(p)
    return out


def path_params(path: str) -> list[str]:
    return PLACEHOLDER_RE.findall(path.split("?")[0])


def clip(text: str, budget: int, hint: str = "") -> str:
    """Cut text at a line boundary to fit the budget — and say that it was cut."""
    if len(text) <= budget:
        return text
    cut = text[:budget]
    nl = cut.rfind("\n")
    if nl > budget // 2:
        cut = cut[:nl]
    left = len(text) - len(cut)
    return cut + f"\n… cut ({left} more chars{'; ' + hint if hint else ''})"


class Intent:
    """What a query's first words say about the kind of route wanted."""

    def __init__(self, query: str):
        raw = [w for w in re.sub(r"[^a-z0-9_\s]", " ", query.lower()).split()
               if w not in NOISE_WORDS]
        i = 0
        while i < len(raw) and raw[i] in LEAD_FILLER:
            i += 1
        lead = raw[i] if i < len(raw) else ""
        nxt = raw[i + 1] if i + 1 < len(raw) else ""
        # "", "create", "update", "delete" — a verb that is also an adjective
        # ("open invoices") counts only when an article follows ("open a case")
        adjective = lead in NEEDS_ARTICLE and nxt not in ARTICLES | {"new", "my", "the", "all"}
        self.write = "" if adjective else verb_class(lead)
        # "get a customer" / an id in the query: one object, not the collection
        self.specific = bool((lead in READ_VERBS and nxt in ARTICLES)
                             or ID_TOKEN_RE.search(query))
        # words that only say what to do with the thing, not what the thing is
        self.drop = lead if (lead in PURE_VERBS and len(raw) - i > 1) else ""
        kept = [w for j, w in enumerate(raw) if not (j == i and self.drop)]
        if len(kept) > 1 and kept[-1] in ("list", "lists"):   # "customer list"
            kept.pop()
        self.text = " ".join(kept)


class Nav:
    def __init__(self, cat: cat_mod.Catalog, sem, data_dir: str | Path | None = None,
                 memory=None):
        self.cat = cat
        self.sem = sem
        self.memory = memory
        # handles still in the response store (set by the caller before a
        # find/look); None = unknown, cite every handle
        self.held: set[str] | None = None
        data_dir = Path(data_dir) if data_dir else cat_mod.DEFAULT_DATA
        with open(data_dir / "nav.json", encoding="utf-8") as fh:
            nav = json.load(fh)
        self.meta = nav["meta"]
        self.info: dict[str, list] = nav["routes"]   # id → [verb, family, needs, usedBy, probe]
        self.landmarks: list[dict] = nav["landmarks"]
        missing = [r["id"] for r in cat.rows if r["id"] not in self.info]
        if missing:
            raise cat_mod.NotFound(
                f"nav.json is stale: {len(missing)} catalog routes are not in it "
                "(run tools/build_nav.py)")
        self._load_links(data_dir / "links.json")

        self.areas = {a["id"]: a for a in cat.meta["areas"]}
        self.res_label = {(a["id"], rid): label
                          for a in cat.meta["areas"] for rid, label, _n in a["res"]}
        self.by_area: dict[str, list[dict]] = {}
        self.by_res: dict[tuple[str, str], list[dict]] = {}
        self.families: dict[str, list[str]] = {}
        for r in cat.rows:
            self.by_area.setdefault(r["ar"], []).append(r)
            self.by_res.setdefault((r["ar"], r["rs"]), []).append(r)
            fam = self.info[r["id"]][1]
            if fam:
                self.families.setdefault(fam, []).append(r["id"])

        fold = sem.fold
        stop = sem.stop

        def norm(toks) -> frozenset:
            return frozenset(fold.get(t, t) for t in toks if t not in stop)

        self._norm = norm
        # how much a word tells routes apart: a word the corpus has never seen
        # ("sso") is the most telling of all, "settings" hardly counts
        idf = sem._idf
        unseen = max(idf.values())
        self._w = lambda t: idf.get(t, unseen)
        self._vocab = sem.df
        # what a route is called: its path words (placeholders out) or op name
        self.name: dict[str, frozenset] = {}
        for r in cat.rows:
            src = r["gwop"] if (r["t"] == "gateway" and r["gwop"]) else \
                PLACEHOLDER_RE.sub("", r["p"].split("?")[0])
            self.name[r["id"]] = norm(w for w in words(src) if w not in NAME_NOISE)

        # titles by route: [(branch | None, title, args | None, title tokens)].
        # A landmark carries its branch; an alias (another name for the route)
        # has none. Titles go through the query tokenizer: one token space.
        def toks(title: str) -> frozenset:
            return norm(sem.tokenize(Intent(title).text))

        # … and a task title carries the class of its verb ("Delete a key")
        self.lm: dict[str, list[tuple]] = {}
        for b in self.landmarks:
            for title, rid, args in b["leaves"]:
                self.lm.setdefault(rid, []).append((b["id"], title, args, toks(title), ""))
            for title, rid in b["tasks"]:
                self.lm.setdefault(rid, []).append(
                    (b["id"], title, None, toks(title), Intent(title).write))
        for rid, names in nav.get("aliases", {}).items():
            for title in names:
                self.lm.setdefault(rid, []).append((None, title, None, toks(title), ""))

        # what kind of write a write is: from the route's shape, else from the
        # verb in its last path segment or its operation name
        self.wclass: dict[str, str] = {}
        for r in cat.rows:
            if not r["w"]:
                continue
            verb = self.info[r["id"]][0]
            if verb in ("create", "update", "delete"):
                self.wclass[r["id"]] = verb
                continue
            src = r["gwop"] if verb == "mutation" else r["p"].split("?")[0].rsplit("/", 1)[-1]
            first = next((w for w in words(src) if w not in NAME_NOISE), "")
            self.wclass[r["id"]] = verb_class(first)

    # ---------------------------------------------------------------------------
    # facts about one route
    # ---------------------------------------------------------------------------

    # -- links: where a write's values and ids already live (tools/build_links.py)

    def _load_links(self, path: Path) -> None:
        try:
            with open(path, encoding="utf-8") as fh:
                links = json.load(fh)
        except FileNotFoundError:
            links = {}              # an older data dir: cards just say less
        self.values: dict[str, list] = links.get("values", {})
        self.ids: dict[str, list] = links.get("ids", {})
        self.objects: dict[str, dict] = links.get("objects", {})
        # the other direction: what a read's answer fills, what a list's ids go to
        self.fills: dict[str, list[tuple[str, list]]] = {}
        for wid, srcs in sorted(self.values.items()):
            for rid, _score, pairs in srcs:
                self.fills.setdefault(rid, []).append((wid, pairs))
        for v in self.fills.values():
            v.sort(key=lambda x: (-sum(p[2] for p in x[1]), x[0]))
        self.id_for: dict[str, list[tuple[str, str, list]]] = {}
        slots: dict[str, dict[str, list[str]]] = {}
        for wid, refs in sorted(self.ids.items()):
            for param, obj in refs:
                slots.setdefault(obj, {}).setdefault(wid, []).append(param)
        for obj, by_w in slots.items():
            for rid in self.objects.get(obj, {}).get("list", []):
                for wid, params in by_w.items():
                    self.id_for.setdefault(rid, []).append((obj, wid, params))

    @staticmethod
    def _pairs_brief(pairs: list, keep: int = 4) -> str:
        """`a[b][c]←x.c` pairs, a run that shares both parents folded into one
        `a[b][…]←x.…` — the address block is one fact, not six."""
        groups: dict[tuple[str, str], list] = {}
        for param, pick, _s in pairs:
            pp = param.rsplit("[", 1)[0] if param.endswith("]") else ""
            qp = pick.rsplit(".", 1)[0] if "." in pick else ""
            groups.setdefault((pp, qp), []).append((param, pick))
        out = []
        for (pp, qp), items in groups.items():
            if len(items) >= 3 and pp:
                out.append(f"{pp}[…]←{qp + '.' if qp else ''}… ({len(items)})")
            else:
                out += [f"{p}←{q}" for p, q in items]
        return " · ".join(out[:keep]) + (f" · +{len(out) - keep}" if len(out) > keep else "")

    def _link_lines(self, rid: str) -> list[str]:
        out = []
        srcs = self.values.get(rid) or []
        if srcs:
            out.append("  values   these reads hold fields of this write (matched by name — "
                       "read one, check, pass as args):")
            for src, _s, pairs in srcs[:2]:
                out.append(f"           {self.handle(self.cat.by_id[src])}: "
                           + self._pairs_brief(pairs))
            if len(srcs) > 2:
                out.append(f'           +{len(srcs) - 2} more (more="links")')
        by_obj: dict[str, list[str]] = {}
        for param, obj in self.ids.get(rid) or []:
            by_obj.setdefault(obj, []).append(param)
        for obj, params in list(by_obj.items())[:4]:
            o = self.objects.get(obj) or {}
            src = " · ".join(o.get("list", [])[:1] + [f"new: {c}" for c in o.get("create", [])[:1]])
            shown = ", ".join(params[:3]) + (f" +{len(params) - 3}" if len(params) > 3 else "")
            out.append(f"  ids      {obj} ← {src or 'no list route'}: {shown}")
        if len(by_obj) > 4:
            out.append(f'           +{len(by_obj) - 4} more objects (more="links")')
        fed = self.fills.get(rid) or []
        if fed:
            out.append(f"  fills    fields of {len(fed)} write{'s' if len(fed) != 1 else ''}: "
                       + " · ".join(f"{self.handle(self.cat.by_id[w])} ({len(p)})"
                                    for w, p in fed[:3])
                       + (' · … (more="links")' if len(fed) > 3 else ""))
        takes = self.id_for.get(rid) or []
        if takes:
            n = sum(len(p) for _o, _w, p in takes)
            out.append(f"  ids for  its items' ids go into {n} params of {len(takes)} writes: "
                       + " · ".join(f"{self.handle(self.cat.by_id[w])} {p[0]}"
                                    for _o, w, p in takes[:2])
                       + ' (more="links")')
        return out

    def _links_section(self, row: dict, rx) -> list[str]:
        rid = row["id"]
        name = self.handle(row)
        lines = [f"{name} — links (by field name and object id; check a value before use)"]

        def block(head: str, items: list[str]) -> None:
            # grep reads the whole line, heading included; a heading no line
            # under it matched is not shown
            if rx is not None and not rx.search(head):
                items = [i for i in items if rx.search(i)]
            if items:
                lines.append(head)
                lines.extend(items)

        for src, score, pairs in self.values.get(rid) or []:
            sname = self.handle(self.cat.by_id[src])
            block(f"  from {sname} (score {score}) — call \"{sname}\", then "
                  f'look "rN.<pick>":', [f"    {p} ← {q}" for p, q, _s in pairs])
        by_obj: dict[str, list[str]] = {}
        for param, obj in self.ids.get(rid) or []:
            by_obj.setdefault(obj, []).append(param)
        for obj, params in by_obj.items():
            o = self.objects.get(obj) or {}
            block(f"  {obj} ids — list: {', '.join(o.get('list') or ['none'])}"
                  + (f" · create: {', '.join(o['create'])}" if o.get("create") else ""),
                  [f"    {p}" for p in params])
        for wid, pairs in self.fills.get(rid) or []:
            block(f"  fills {self.handle(self.cat.by_id[wid])}:",
                  [f"    {p} ← {q}" for p, q, _s in pairs])
        takes: dict[str, list[str]] = {}
        for obj, wid, params in self.id_for.get(rid) or []:
            takes.setdefault(obj, []).append(
                f"    {self.handle(self.cat.by_id[wid])}: {', '.join(params)}")
        for obj, items in takes.items():
            block(f"  {obj} ids go into:", items)
        if len(lines) == 1:
            lines.append("  none" + (" matching that grep" if rx is not None else
                                     ": no other read holds this route's fields by name, "
                                     "and it takes or lists no object ids the catalog can name"))
        return lines

    def handle(self, row: dict) -> str:
        """The shortest name `call` accepts: the op name for a gateway op."""
        op = row.get("gwop")
        if op and self.cat.op_index.get(op) == row["id"]:
            return op
        return row["id"]

    def callable(self, row: dict) -> bool:
        return True

    def trust(self, row: dict) -> tuple[str, float]:
        """(label, weight) from capture provenance and the probe census."""
        if row["t"] not in CALLABLE and not row["tp"] and row["m"] == "GET":
            return "a Dashboard page: answers HTML", TRUST_UNCALLABLE
        if row["prov"] == "c":
            return f"captured {row['capN']}/13", TRUST["captured"]
        if row["prov"] == "p":
            return "probed 200", TRUST["probed 200"]
        sts = self.info[row["id"]][4]
        if row["prov"] == "x" and sts == [404] and self.needs(row)[0]:
            # probed with a placeholder id: "no such object", not "no such route"
            return "probed 404 on a placeholder id", TRUST["probed 404 id"]
        if row["prov"] == "x" and sts:
            for code, key in ((400, "probed 400"), (422, "probed 400"), (402, "probed 400"),
                              (409, "probed 400"), (410, "probed 400"), (403, "probed 403"),
                              (401, "probed 401"), (500, "probed 500"), (302, "probed 302"),
                              (404, "probed 404")):
                if code in sts:
                    return f"probed {code}", TRUST[key]
        return "never probed", TRUST["never probed"]

    def needs(self, row: dict) -> tuple[list[str], list[str]]:
        """(ids, inputs): path params the caller must supply (the configured
        account fills itself), and other required inputs."""
        pp = path_params(row["p"])
        ids = [p for p in pp if p not in AUTO_PARAMS]
        inputs = [n for n in self.info[row["id"]][2] if n not in pp]
        return ids, inputs

    def needs_text(self, row: dict) -> str:
        if row["t"] == "gateway" and row["w"]:
            m = verified_mod.of(row["id"])
            if not m:
                return "mutation · captured document"
            req = [v.name for v in m.variables if v.required]
            return "verified · needs " + ", ".join(req) if req else "verified"
        ids, inputs = self.needs(row)
        if not ids and not inputs:
            return "no args"
        parts = [("{" + i + "}") for i in ids] + inputs
        shown = ", ".join(parts[:4]) + (f" +{len(parts) - 4}" if len(parts) > 4 else "")
        return "needs " + shown

    def producer(self, row: dict, param: str) -> str | None:
        """The list route whose items carry the ids a `{param}` wants."""
        segs = row["p"].split("?")[0].split("/")
        token = "{" + param + "}"
        if token not in segs:
            return None
        coll = "/".join(segs[:segs.index(token)])
        rid = f"GET {coll}"
        return rid if rid in self.cat.by_id else None

    def where(self, row: dict) -> str:
        return f"{row['ar']}/{row['rs']}"

    def you(self, rid: str) -> tuple[str, float]:
        """What the journal says about this route on this account."""
        if self.memory is None:
            return "", 1.0
        j = self.memory.route(rid)
        if not j or not j.get("last"):
            return "", 1.0
        ts, status, live, handle = j["last"]
        held = self.held
        # a handle whose answer is no longer stored is not cited: look would fail
        kept = held is None or str(handle).split("[")[0] in held
        label = (f"you: {status}{' ' + live if live else ''} {ago(ts)}"
                 + (f" ({handle})" if kept and handle else ""))
        if 200 <= status < 300:
            return label, YOU_OK
        if status == 404:
            return label, YOU_GONE
        return label, 1.0

    def marks(self, rid: str) -> str:
        """Pins and notes kept on a route, as a short suffix."""
        if self.memory is None:
            return ""
        out = []
        pins = self.memory.pins_at(rid)
        if pins:
            out.append("pin " + ", ".join(pins))
        n = len(self.memory.notes(rid))
        if n:
            out.append(f"{n} note{'s' if n > 1 else ''}")
        return " · ".join(out)

    def line(self, row: dict, where: bool = True, star: tuple | None = None) -> str:
        """One route in one line: enough to decide and, often, enough to call."""
        verb = self.info[row["id"]][0]
        bits = [self.handle(row), kind_label(verb, row["w"]),
                self.trust(row)[0], self.needs_text(row)]
        if where:
            bits.append(self.where(row))
        if star and star[0]:     # a landmark; an alias is vocabulary, not a place
            args = " " + json.dumps(star[2], separators=(",", ":")) if star[2] else ""
            bits.append(f"★ {star[1]}{args}")
        you = self.you(row["id"])[0]
        if you:
            bits.append(you)
        m = self.marks(row["id"])
        if m:
            bits.append(m)
        return " · ".join(bits)

    # ---------------------------------------------------------------------------
    # find
    # ---------------------------------------------------------------------------

    def _scope(self, within: str | None):
        """A predicate for `within`: an area, area/resource, or a path prefix."""
        if not within:
            return None
        w = within.strip()
        if w.startswith("/"):
            return lambda r: r["p"].startswith(w)
        if "/" in w:
            a, rs = w.split("/", 1)
            if (a, rs) not in self.by_res:
                raise cat_mod.NotFound(f"no resource {w!r}; look {a!r} lists them")
            return lambda r: r["ar"] == a and r["rs"] == rs
        if w not in self.areas:
            raise cat_mod.NotFound(
                f"no area {w!r}; areas: {', '.join(self.areas)}")
        return lambda r: r["ar"] == w

    def _only(self, only: str | None):
        if not only:
            return None
        tests = []
        for word in re.split(r"[,\s]+", only.strip().lower()):
            if not word:
                continue
            if word in ("read", "reads"):
                tests.append(lambda r: not r["w"])
            elif word in ("write", "writes"):
                tests.append(lambda r: bool(r["w"]))
            elif word == "rest":
                tests.append(lambda r: r["t"] in ("v1", "ajax", "appm"))
            elif word in cat_mod.TRANSPORTS:
                tests.append(lambda r, t=word: r["t"] == t)
            elif word == "proven":
                tests.append(lambda r: r["prov"] in ("c", "p") or self.you(r["id"])[1] > 1)
            elif word == "callable":
                tests.append(self.callable)
            else:
                raise cat_mod.NotFound(
                    f"only={word!r} is not a filter; use read, write, rest, v1, ajax, "
                    "gateway, proven, callable (comma-separated)")
        return lambda r: all(t(r) for t in tests)

    def rank(self, query: str, within: str | None = None, only: str | None = None
             ) -> tuple[list[tuple[float, dict, tuple | None]], Intent]:
        """Every matching route, best first: [(score, row, landmark | None)]."""
        scope, filt = self._scope(within), self._only(only)
        intent = Intent(query)
        q = (query or "").strip()

        # an exact id or operation name is not a search
        exact_row = None
        if q in self.cat.by_id:
            exact_row = self.cat.by_id[q]
        elif q in self.cat.op_index:
            exact_row = self.cat.by_id[self.cat.op_index[q]]

        text = intent.text
        qtoks = self.sem.tokenize(text)
        # "api keys" is one word in the routes (apikeys): add the compounds
        # that exist in the corpus vocabulary
        joined = []
        for a, b in zip(qtoks, qtoks[1:]):
            for c in (a + b, a + b + "s", (a + b)[:-1]):
                c = self.sem.fold.get(c, c)
                if self._vocab.get(c, 0) >= 3 and c not in joined and c not in qtoks:
                    joined.append(c)
        if joined:
            text += " " + " ".join(joined)
        qx = self.sem.expand(self.sem.tokenize(text))  # {token: weight}
        qset = self._norm(qtoks)
        w = self._w
        qmass = sum(w(t) for t in qset) or 1.0
        bm = {}
        if qx:
            ranked = self.sem.score(text)
            top = ranked[0][1] if ranked else 1.0
            docs = self.sem.docs
            bm = {docs[di]["id"]: s / top for di, s in ranked}
        cand = set(bm)
        if qset:
            for rid, entries in self.lm.items():
                if any(qset & e[3] for e in entries):
                    cand.add(rid)
        # a path fragment ("/v1/payouts/{payout}") is a lookup by containment:
        # the closest path wins, reads before writes, text ranking stays out
        if "/" in q and exact_row is None:
            frag = q.split(" ", 1)[-1].strip().lower() if q[:1].isupper() else q.lower()
            hits = [r for r in self.cat.rows if frag and frag in r["p"].lower()]
            if hits:
                out: list[tuple[float, dict, tuple | None]] = [
                    (len(frag) / len(r["p"]) + 0.05 * self.trust(r)[1]
                     + (0.02 if not r["w"] else 0.0), r, None)
                    for r in hits
                    if not (scope and not scope(r)) and not (filt and not filt(r))]
                out.sort(key=lambda x: (-x[0], len(x[1]["p"]), x[1]["id"]))
                return out, intent
        if not q:
            cand = {r["id"] for r in self.cat.rows}

        out = []
        for rid in cand:
            row = self.cat.by_id.get(rid)
            if row is None or (scope and not scope(row)) or (filt and not filt(row)):
                continue
            verb, _fam, _needs, used, _sts = self.info[rid]
            base = bm.get(rid, 0.0)

            # how exactly the route's own name is what was asked for
            name = self.name[rid]
            exact = 0.0
            if name and qset:
                hit = sum(qx[t] * w(t) for t in name if t in qx)
                cov_q = min(1.0, hit / qmass)
                cov_n = sum(w(t) for t in name if t in qx) / sum(w(t) for t in name)
                exact = cov_q * cov_n

            # a curated title that says the same thing
            star, lm = None, 0.0
            for e in self.lm.get(rid, ()):
                t = e[3]
                if not t or not qset:
                    continue
                inter = sum(qx[x] * w(x) for x in t if x in qx)
                j = min(1.0, inter / sum(w(x) for x in qset | t))
                if intent.write != "write" and e[4] not in ("", "write") and intent.write:
                    j = min(1.0, j * (TITLE_CLASS_MATCH if e[4] == intent.write
                                      else TITLE_CLASS_MISS))
                if intent.specific and not path_params(row["p"]):
                    j = 0.0     # "get a dispute": the list's title is not the answer
                if j > lm:
                    lm, star = j, e
            score = base + W_EXACT * exact + W_LANDMARK * lm if q else 1.0

            score *= self.trust(row)[1]
            score *= 1 + 0.06 * math.log2(1 + used) + 0.05 * math.log2(1 + row["capN"])
            score *= self.you(rid)[1]

            ids, inputs = self.needs(row)
            if intent.write:
                if not row["w"]:
                    score *= WRITE_INTENT_READ
                else:
                    wc = self.wclass.get(rid, "")
                    if intent.write != "write" and wc not in ("", "write"):
                        score *= WRITE_CLASS_MATCH if wc == intent.write else WRITE_CLASS_MISS
                    if row["t"] == "gateway":
                        score *= GATEWAY_MUTATION
            else:
                if row["w"]:
                    score *= READ_INTENT_WRITE
                elif intent.specific:
                    score *= SPECIFIC_ITEM if ids else SPECIFIC_LIST
                elif ids:
                    score *= NEEDS_ID
                elif row["t"] == "gateway" and inputs:
                    score *= NEEDS_VARS
            if exact_row is not None and rid == exact_row["id"]:
                score = float("inf")
            out.append((score, row, star))
        if exact_row is not None and not any(r is exact_row for _s, r, _l in out):
            if not (scope and not scope(exact_row)) and not (filt and not filt(exact_row)):
                out.append((float("inf"), exact_row, None))
        out.sort(key=lambda x: (-x[0], len(x[1]["p"]), x[1]["id"]))
        return out, intent

    def find(self, query: str, within: str | None = None, only: str | None = None,
             limit: int = 8, offset: int = 0) -> str:
        limit = max(1, min(int(limit or 8), 50))
        offset = max(0, int(offset or 0))
        ranked, intent = self.rank(query, within, only)
        scope = f" in {within}" if within else ""
        filt = f" [{only}]" if only else ""
        if not ranked:
            sub = self.cat.search(query, limit=limit)["rows"] if query else []
            if sub:
                lines = [f'find "{query}"{scope}{filt} — no ranked match; '
                         f"{len(sub)} by substring:"]
                lines += [f" {i + 1} {self.line(r)}" for i, r in enumerate(sub)]
                return "\n".join(lines)
            return (f'find "{query}"{scope}{filt} — nothing. Try the thing\'s noun '
                    f"(\"payout\", \"dispute\"), a path fragment (\"/v1/refunds\"), or "
                    f"look \"\" for the map.")
        page = ranked[offset:offset + limit]
        mode = ("writes first" if intent.write
                else "reads first — lead with a verb (create/update/cancel…) for writes")
        head = (f'find "{query}"{scope}{filt} — {len(ranked)} match, '
                f"showing {offset + 1}–{offset + len(page)} ({mode})")
        lines = [head]
        for i, (_s, row, star) in enumerate(page):
            lines.append(f" {offset + i + 1} {self.line(row, star=star)}")
        if offset + len(page) < len(ranked):
            lines.append(f"more: offset={offset + len(page)} · narrow: within=\"<area>\" "
                         f"only=\"read|write|rest|gateway|proven\"")
        lines.append('next: look "<route>" for the card · call "<route>"')
        return "\n".join(lines)

    # ---------------------------------------------------------------------------
    # look: places
    # ---------------------------------------------------------------------------

    def root(self) -> str:
        m = self.cat.meta
        s = m["snapshots"]
        lines = [
            f"Stripe Dashboard API — {m['endpoints']:,} routes "
            f"({m['restWrappers']:,} REST, {m['gatewayOps']:,} gateway ops) · "
            f"captures {s['captures']}, JS crawl {s['jsCrawl']}, "
            f"published spec {s['publishedSpec']}",
            "",
            'START — live-proven branches (look "start/<id>")',
        ]
        for b in self.landmarks:
            nt = len(b["tasks"])
            lines.append(f"  {b['id']:<13}{b['title']} — {len(b['leaves'])} reads"
                         + (f", {nt} task{'s' if nt != 1 else ''}" if nt else ""))
        lines += ["", 'AREAS — everything (look "<area>")']
        row, cur = [], 0
        for a in m["areas"]:
            item = f"{a['id']} {a['c']}"
            if cur + len(item) > 86:
                lines.append("  " + " · ".join(row))
                row, cur = [], 0
            row.append(item)
            cur += len(item) + 3
        if row:
            lines.append("  " + " · ".join(row))
        return "\n".join(lines)

    def start(self, branch: str | None = None) -> str:
        if not branch:
            lines = ['START — curated branches; every read answered live on 2026-12-12']
            for b in self.landmarks:
                lines.append(f"  start/{b['id']:<13}{b['title']} — {b['blurb']}")
            return "\n".join(lines)
        b = next((x for x in self.landmarks if x["id"] == branch), None)
        if b is None:
            raise cat_mod.NotFound(
                f"no branch {branch!r}; branches: "
                + ", ".join(x["id"] for x in self.landmarks))
        lines = [f"start/{b['id']} — {b['title']}: {b['blurb']}", "reads"]
        for title, rid, args in b["leaves"]:
            row = self.cat.by_id[rid]
            a = " " + json.dumps(args, separators=(",", ":")) if args else ""
            you = self.you(rid)[0]
            lines.append(f"  {title}: {self.handle(row)}{a}"
                         + (f" · {self.needs_text(row)}" if self.needs(row)[0] else "")
                         + (f" · {you}" if you else ""))
        if b["tasks"]:
            lines.append("tasks (writes: sent when called; dry_run=true shows one)")
            for title, rid in b["tasks"]:
                row = self.cat.by_id[rid]
                lines.append(f"  {title}: {self.handle(row)} · {self.needs_text(row)}")
        return "\n".join(lines)

    def area(self, area_id: str) -> str:
        a = self.areas.get(area_id)
        if a is None:
            raise cat_mod.NotFound(f"no area {area_id!r}; areas: {', '.join(self.areas)}")
        rows = self.by_area.get(area_id, [])
        reads = sum(1 for r in rows if not r["w"])
        t = " · ".join(f"{k} {v}" for k, v in a["t"].items())
        lines = [f"{a['id']} — {a['n']}: {a['d']}",
                 f"{a['c']} routes ({t}) · {reads} reads, {a['c'] - reads} writes · "
                 f"{a['live']} answered live",
                 f'resources (look "{a["id"]}/<id>")']
        row, cur = [], 0
        for rid, _label, n in a["res"]:
            item = f"{rid} {n}"
            if cur + len(item) > 86:
                lines.append("  " + " · ".join(row))
                row, cur = [], 0
            row.append(item)
            cur += len(item) + 3
        if row:
            lines.append("  " + " · ".join(row))
        lines.append(f'best here: find "" within="{a["id"]}" · search here: '
                     f'find "<words>" within="{a["id"]}"')
        return "\n".join(lines)

    def _order(self, rows: list[dict]) -> list[dict]:
        """Family together, the collection's own routes first, reads before writes."""
        rank = {"list": 0, "read": 1, "get": 2, "query": 3, "create": 4, "update": 5,
                "write": 6, "action": 7, "mutation": 8, "delete": 9, "page": 10,
                "external": 11}

        def key(r):
            verb, fam = self.info[r["id"]][0], self.info[r["id"]][1]
            return (fam or r["p"].split("?")[0], rank.get(verb, 12), len(r["p"]), r["id"])
        return sorted(rows, key=key)

    def listing(self, title: str, rows: list[dict], limit: int = 40, offset: int = 0,
                where: bool = False) -> str:
        limit = max(1, min(int(limit or 40), 200))
        offset = max(0, int(offset or 0))
        rows = self._order(rows)
        page = rows[offset:offset + limit]
        lines = [f"{title} — {len(rows)} routes"
                 + (f", showing {offset + 1}–{offset + len(page)}" if len(page) < len(rows) else "")]
        lines += ["  " + self.line(r, where=where) for r in page]
        if offset + len(page) < len(rows):
            lines.append(f"more: offset={offset + len(page)}")
        return "\n".join(lines)

    def resource(self, area_id: str, res: str, limit: int = 40, offset: int = 0) -> str:
        rows = self.by_res.get((area_id, res))
        if not rows:
            if area_id not in self.areas:
                raise cat_mod.NotFound(f"no area {area_id!r}; areas: {', '.join(self.areas)}")
            near = [r for r, _l, _n in self.areas[area_id]["res"] if res.lower() in r.lower()]
            raise cat_mod.NotFound(
                f"no resource {res!r} in {area_id}"
                + (f"; close: {', '.join(near[:8])}" if near else f'; look "{area_id}" lists them'))
        label = self.res_label.get((area_id, res), res)
        return self.listing(f"{area_id}/{res} — {label}", rows, limit, offset)

    def prefix(self, path: str, limit: int = 40, offset: int = 0) -> str:
        rows = [r for r in self.cat.rows if r["p"].startswith(path)]
        if not rows:
            raise cat_mod.NotFound(f"no route path starts with {path!r}")
        return self.listing(f"{path}*", rows, limit, offset, where=True)

    # ---------------------------------------------------------------------------
    # look: one route
    # ---------------------------------------------------------------------------

    def card(self, key: str, more: str | None = None, grep: str | None = None,
             budget: int = 1900) -> str:
        rid = self.cat.resolve(key)
        row = self.cat.by_id[rid]
        rec = self.cat.full(rid)
        if more:
            return self._section(row, rec, more.strip().lower(), grep, max(budget, 3000))
        verb, fam, _needs, used, _sts = self.info[rid]
        name = self.handle(row)
        L = [name if name == rid else f"{name} — {rid}"]
        label = self.res_label.get((row["ar"], row["rs"]), row["rs"])
        L.append(f"  {kind_label(verb, row['w'], card=True)} · "
                 f"{self.where(row)} ({label}) · {row['t']}"
                 + (f" · {row['host']}" if row.get("host") else ""))

        trust = self.trust(row)[0]
        if row["prov"] == "x" and "404" in trust:
            trust += " (unrouted for the probe account; may differ on yours)"
        tline = f"  trust    {trust} · used by {used} Dashboard operation{'s' if used != 1 else ''}"
        you = self.you(rid)[0]
        if you:
            j = self.memory.route(rid) if self.memory else None
            tline += f" · {you}" + (f", {j['ok']}/{j['n']} ok" if j else "")
        L.append(tline)

        if not self.callable(row):
            L.append("  call     never: " + self.trust(row)[0])
        else:
            L.append("  call     " + self._call_hint(row, rec))
            for p in path_params(row["p"]):
                if p in AUTO_PARAMS:
                    L.append(f"  needs    {{{p}}} — filled from your configured account")
                    continue
                prod = self.producer(row, p)
                L.append(f"  needs    {{{p}}}"
                         + (f" ← {prod} (an item's id)" if prod else " — no list route for it in the catalog"))
        if row["t"] == "gateway":
            L += self._gateway_lines(row, rec)
        else:
            L += self._param_lines(rec)
        L += self._link_lines(rid)

        for ret in (rec.get("returns") or [])[:2]:
            shape = ret.get("shape") or ""
            L.append(f"  returns  {ret.get('status', '')} "
                     + (shape if len(shape) <= 200 else shape[:200] + "… (more=\"returns\")"))
        for code, text in (rec.get("errors") or [])[:2]:
            L.append(f"  error    {code} {text[:160]}")
        if rec.get("perms"):
            L.append("  perms    " + ", ".join(rec["perms"][:6]))
        if rec.get("published"):
            L.append(f"  public   in Stripe's published API as {rec['published'].get('id')}")

        if fam:
            sibs = [s for s in self.families.get(fam, []) if s != rid]
            if sibs:
                ordered = self._order([self.cat.by_id[s] for s in sibs])
                shown = [f"{self.handle(r)} ({self.info[r['id']][0]})" for r in ordered[:7]]
                L.append("  family   " + " · ".join(shown)
                         + (f" · +{len(sibs) - 7} (more=\"family\")" if len(sibs) > 7 else ""))
        if verb == "list":
            takers = 0
            for s in self.families.get(fam, []):
                srow = self.cat.by_id[s]
                if any(self.producer(srow, p) == rid for p in path_params(srow["p"])):
                    takers += 1
            if takers:
                L.append(f"  feeds    its items' ids fill the path id of {takers} family routes")
        for e in self.lm.get(rid, ()):
            if e[0]:
                args = " " + json.dumps(e[2], separators=(",", ":")) if e[2] else ""
                L.append(f"  landmark ★ {e[1]}{args} (start/{e[0]})")
        aka = [e[1] for e in self.lm.get(rid, ()) if not e[0]]
        if aka:
            L.append("  aka      " + " · ".join(aka))
        if self.memory is not None:
            for name_ in self.memory.pins_at(rid):
                p = self.memory.pins()[name_]
                L.append(f"  pin      {name_}"
                         + (f" args={json.dumps(p['args'], separators=(',', ':'))}" if p.get("args") else "")
                         + (f" pick={p['pick']}" if p.get("pick") else "")
                         + (f" — {p['note']}" if p.get("note") else ""))
            for _ts, text in self.memory.notes(rid):
                L.append(f"  note     {text}")
        L.append('  more     more="params" | "returns" | "links" | "schema" | "usedby" | '
                 '"example" | "family" | "raw"')
        return clip("\n".join(L), budget, 'more="raw" has everything')

    def _call_hint(self, row: dict, rec: dict) -> str:
        name = self.handle(row)
        if row["t"] == "gateway":
            m = verified_mod.of(row["id"]) if row["w"] else None
            if m:
                v = ", ".join(f'"{x.name}": …' for x in m.variables if x.required)
                return (f'call "{name}" variables={{{v}}} dry_run=true — a verified '
                        f"mutation: {m.what}"
                        + (f" Undo: {m.undo}." if m.undo else ""))
            if not rec.get("example"):
                return (f'call "{name}" document="…" — no document was captured: pass '
                        "your own (a mutation executes)")
            if row["w"]:
                return (f'call "{name}" — sends the captured mutation: a real change. '
                        "dry_run=true shows it first")
            inputs = self.needs(row)[1]
            if inputs:
                v = ", ".join(f'"{i[1:]}": …' for i in inputs[:5])
                return f'call "{name}" variables={{{v}}}'
            return f'call "{name}" — replays the captured document, no variables needed'
        ids, inputs = self.needs(row)
        args: dict = {}
        j = self.memory.route(row["id"]) if self.memory else None
        if j and j.get("args"):
            return (f'call "{name}" args={json.dumps(j["args"], separators=(",", ":"))}'
                    " — the arguments that last answered 2xx here")
        for e in self.lm.get(row["id"], ()):
            if e[2]:
                args = dict(e[2])
                break
        files = []
        if row.get("enc") == "multipart":
            # a file part is a path the suite reads, not an argument value
            files = [p[0] for p in rec.get("params") or []
                     if p and len(p) > 1 and p[1].split("#")[0].strip() == "file"]
            inputs = [i for i in inputs if i not in files]
        hint = ", ".join([f'"{i}": …' for i in ids + inputs]
                         + [f'"{k}": {json.dumps(v)}' for k, v in args.items()])
        fhint = ", ".join(f'"{f}": "/absolute/path"' for f in files)
        tail = " — sends a write; dry_run=true shows it first" if row["w"] else ""
        return (f'call "{name}"' + (f" args={{{hint}}}" if hint else "")
                + (f" files={{{fhint}}}" if fhint else "") + tail)

    @staticmethod
    def _is_header(name: str) -> bool:
        return name[:1].isupper() or ("-" in name and "[" not in name)

    def _param_lines(self, rec: dict) -> list[str]:
        req = [r for r in rec.get("params") or [] if r and not self._is_header(r[0])]
        opt = [r for r in rec.get("optional") or [] if r and not self._is_header(r[0])]
        out = []
        if req:
            out.append("  required " + " · ".join(self._param_brief(r) for r in req[:10])
                       + (f" · +{len(req) - 10}" if len(req) > 10 else ""))
        if opt:
            out.append("  optional " + " · ".join(self._param_brief(r) for r in opt[:10])
                       + (f" · +{len(opt) - 10} (more=\"params\", grep=\"<word>\")" if len(opt) > 10 else ""))
        return out

    @staticmethod
    def _param_brief(row: list) -> str:
        """name, or name=observed when the capture kept a value."""
        spec = row[1] if len(row) > 1 else ""
        m = re.match(r"^[^=#\s]*=([^#]+?)\s*(?:#|$)", spec)
        val = m.group(1).strip() if m else ""
        return row[0] + (f"={val[:24]}" if val and len(val) <= 40 else "")

    def _gateway_lines(self, row: dict, rec: dict) -> list[str]:
        out = []
        for prow in rec.get("params") or []:
            if prow and prow[0] == "variables" and len(prow) > 1 and "GraphQL variables:" in prow[1]:
                decl = prow[1].split("GraphQL variables:", 1)[1].strip()
                out.append("  vars     " + (decl if len(decl) <= 320 else decl[:320] + "… (more=\"params\")"))
        ex = rec.get("example")
        if ex:
            try:
                exj = json.loads(ex) if isinstance(ex, str) else ex
            except json.JSONDecodeError:
                exj = None
            if isinstance(exj, dict) and exj.get("query"):
                given = ", ".join((exj.get("variables") or {}).keys()) or "none"
                out.append(f"  document captured, {len(exj['query']):,} chars "
                           f"(more=\"example\") · captured variables: {given}")
        if row.get("gwid"):
            out.append(f"  root     {row['gwid']} (more=\"schema\" for the signature)")
        return out

    def _section(self, row: dict, rec: dict, more: str, grep: str | None,
                 budget: int) -> str:
        name = self.handle(row)
        rx = None
        if grep:
            try:
                rx = re.compile(grep, re.I)
            except re.error as e:
                raise cat_mod.NotFound(f"grep is not a valid regex: {e}") from None
        if more == "params":
            lines, headers = [], []
            for kind in ("params", "optional"):
                for r in rec.get(kind) or []:
                    if not r:
                        continue
                    if self._is_header(r[0]):
                        headers.append(r[0])
                        continue
                    tag = "req" if kind == "params" else "opt"
                    spec = r[1] if len(r) > 1 else ""
                    text = f"  {tag}  {r[0]}: {spec}"
                    if rx is not None and not rx.search(text):
                        continue
                    if len(text) > 260:
                        # a nested map spec runs to kilobytes: show where the
                        # match is, or just the head of it
                        if rx is not None:
                            wins, end = [], -1
                            for m in rx.finditer(spec):
                                if m.start() < end:
                                    continue          # already inside a window
                                end = m.end() + 90
                                wins.append(spec[max(0, m.start() - 70):end])
                                if len(wins) == 3:
                                    break
                            text = f"  {tag}  {r[0]}: … " + " … ".join(wins) + " …"
                        else:
                            text = text[:260] + f"… (+{len(text) - 260}; grep to see inside)"
                    lines.append(text)
            head = f"{name} — params" + (f" matching /{grep}/" if grep else "") + f": {len(lines)}"
            if headers and rx is None:
                lines.append("  headers the suite sends itself: " + ", ".join(sorted(set(headers))))
            return clip(head + "\n" + "\n".join(lines), budget, 'narrow with grep="<word>"')
        if more == "returns":
            lines = [f"{name} — returns"]
            for ret in rec.get("returns") or []:
                lines.append(f"  {ret.get('status', '')} {ret.get('shape', '')}")
                if ret.get("note"):
                    lines.append(f"      {ret['note']}")
            if rec.get("observed"):
                lines.append(f"  observed (probe): {rec['observed']}")
            for code, text in rec.get("errors") or []:
                lines.append(f"  error {code}: {text}")
            return clip("\n".join(lines), budget)
        if more == "schema":
            lines = [f"{name} — schema"]
            if rec.get("sig1"):
                lines.append("  gateway §1: " + rec["sig1"])
            if rec.get("sig2"):
                lines.append("  manage §2: " + rec["sig2"])
            if rec.get("perms"):
                lines.append("  permissions: " + ", ".join(rec["perms"]))
            if len(lines) == 1:
                lines.append("  no root-field signature recorded for this route")
            return clip("\n".join(lines), budget)
        if more == "usedby":
            ub = rec.get("usedBy") or []
            lines = [f"{name} — used by {len(ub)} Dashboard operations"]
            for u in ub:
                text = f"  {u.get('op')} ({u.get('kind')}, {u.get('captured')})"
                if rx is None or rx.search(text):
                    lines.append(text)
            return clip("\n".join(lines), budget, 'narrow with grep="<word>"')
        if more == "example":
            ex = rec.get("example")
            if not ex:
                return f"{name} — no captured example request"
            return clip(f"{name} — captured example request\n"
                        + (ex if isinstance(ex, str) else json.dumps(ex)), budget,
                        "raise budget to read on")
        if more == "family":
            fam = self.info[row["id"]][1]
            sibs = self.families.get(fam, []) if fam else []
            if not sibs:
                return f"{name} — no family (a route on its own)"
            return self.listing(f"family {fam}", [self.cat.by_id[s] for s in sibs],
                                limit=60, where=False)
        if more == "links":
            return clip("\n".join(self._links_section(row, rx)), budget,
                        'narrow with grep="<word>"')
        if more == "raw":
            return clip(json.dumps(rec, ensure_ascii=False, separators=(", ", ": ")),
                        max(budget, 12000), "raise budget to read on")
        raise cat_mod.NotFound(
            f'more={more!r} is not a section; use "params", "returns", "links", "schema", '
            '"usedby", "example", "family" or "raw"')

    # ---------------------------------------------------------------------------
    # look: the address switch (catalog places only; responses live in tools.py)
    # ---------------------------------------------------------------------------

    def look(self, at: str = "", more: str | None = None, grep: str | None = None,
             limit: int = 40, offset: int = 0, budget: int = 1900) -> str:
        at = (at or "").strip()
        if not at or at in ("/", "map"):
            return self.root()
        if at == "start" or at.startswith("start/"):
            return self.start(at[6:] or None)
        if at in self.cat.by_id or at in self.cat.op_index:
            return self.card(at, more, grep, budget)
        if at.startswith("/"):
            return self.prefix(at, limit, offset)
        if at in self.areas:
            return self.area(at)
        if "/" in at and " " not in at:
            a, rs = at.split("/", 1)
            return self.resource(a, rs, limit, offset)
        # a route in another spelling (method case, op-name case, real ids in
        # the path) opens its card
        try:
            rid, params = self.cat.match(at)
        except cat_mod.NotFound:
            rid, params = None, {}
        if rid:
            text = self.card(rid, more, grep, budget)
            if params:
                text = (f"({at} = {rid} with "
                        + ", ".join(f"{k}={v}" for k, v in params.items()) + ")\n" + text)
            return text
        # a near miss should say what was close, not just "no": spelling first
        # (a typo, a plural), then the words inside it (an op name's camel case)
        near = self.cat.nearest(at)
        if not near:
            ranked, _ = self.rank(" ".join(words(at)))
            near = [self.handle(r) for _s, r, _l in ranked[:4]]
        raise cat_mod.NotFound(
            f"no place called {at!r}"
            + (f"; closest routes: {' · '.join(near)}" if near else "")
            + ' — look "" shows the map, find "<words>" searches')
