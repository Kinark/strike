"""Follow a list's cursor: one read, many pages, one merged answer.

The catalog carries three ways a Dashboard list says "there is more":

    cursor   v1 and ajax lists   {has_more: true, data: [{id: …}, …]}
             next page: starting_after=<the last item's id>
    token    search lists        {next_page: "<token>", data: […]}
             next page: page=<token>
    gateway  v2 list operations  {data: {<field>: {next_page: "<token>", data: […]}}}
             next page: the $page variable, when the document declares one

Offset paging is not followed: a route that pages by offset and never says
whether there is more cannot be walked without guessing where it ends.

`walk` takes the fetch as a function, so it runs on any wire (and on a fake
one in tests). It never loops: a page that does not move the cursor, or that
comes back empty while claiming more, ends the walk and says so.
"""
from __future__ import annotations

import copy
import json
import re

MAX_PAGES = 100            # what pages= accepts
MAX_ITEMS = 10_000         # items held in one merged answer
MAX_BYTES = 32 << 20       # the suite's memory bound for one answer (as uploads)
PAGE_LIMIT = 100           # Stripe's list maximum, asked for when the route takes limit

PAGE_VAR_RE = re.compile(r"\$page\s*:")


def _gateway_list(body) -> tuple[str, dict] | None:
    """(root field, its node) of a gateway answer that is a paged list."""
    data = body.get("data") if isinstance(body, dict) else None
    if not isinstance(data, dict):
        return None
    for field, node in data.items():
        if isinstance(node, dict) and isinstance(node.get("data"), list) \
                and "next_page" in node:
            return field, node
    return None


def items(body, gateway: bool) -> list | None:
    """The item list of one page, or None when the answer is not a list."""
    if gateway:
        found = _gateway_list(body)
        return found[1]["data"] if found else None
    if isinstance(body, dict) and isinstance(body.get("data"), list):
        return body["data"]
    return None


def next_step(body, gateway: bool, takes_page_var: bool) -> tuple[str, str] | None:
    """('starting_after' | 'page', value) for the next page, or None at the end.
    Raises ValueError when there is more but no way to ask for it."""
    if gateway:
        found = _gateway_list(body)
        if not found:
            return None
        tok = found[1].get("next_page")
        if not tok:
            return None
        if not takes_page_var:
            raise ValueError("the answer has a next page, but this operation's document "
                             "declares no $page variable to ask for it")
        return "page", str(tok)
    if not isinstance(body, dict):
        return None
    tok = body.get("next_page")
    if isinstance(tok, str) and tok:
        return "page", tok
    if body.get("has_more") is True:
        data = body.get("data")
        last = data[-1] if isinstance(data, list) and data else None
        if isinstance(last, dict) and isinstance(last.get("id"), str) and last["id"]:
            return "starting_after", last["id"]
        raise ValueError("has_more is true, but the last item carries no id to continue from")
    return None


def _merge(acc, body, gateway: bool) -> None:
    if gateway:
        a, b = _gateway_list(acc), _gateway_list(body)
        assert a is not None and b is not None      # both checked as lists by the caller
        node, new = a[1], b[1]
        node["data"].extend(new["data"])
        for k in ("next_page", "previous_page"):
            if k in new:
                node[k] = new[k]
        return
    acc["data"].extend(body["data"])
    for k in ("has_more", "next_page", "url"):
        if k in body:
            acc[k] = body[k]


def walk(fetch, args: dict, variables: dict | None, *, gateway: bool,
         takes_page_var: bool = False, takes_limit: bool = False,
         pages: int = 1, errors: tuple = ()) -> dict:
    """Fetch up to `pages` pages. `fetch(args, variables)` returns a transport
    result ({status, ms, liveness, json|text, …}). Returns that result for the
    merged answer, plus `paging`: {pages, items, complete, why, next}, where
    `next` is the argument that would continue the walk (None when complete).
    An exception in `errors` on a later page ends the walk like a non-2xx
    page does: the pages already fetched are kept (the first page's raises).
    """
    pages = max(1, min(int(pages), MAX_PAGES))
    args = dict(args or {})
    variables = dict(variables or {}) if variables is not None else None
    asked_limit = False
    if takes_limit and not gateway and "limit" not in args:
        args["limit"] = PAGE_LIMIT
        asked_limit = True

    first = fetch(args, variables)
    if asked_limit and first.get("status") == 400:
        # some ajax lists cap limit lower than v1 does: ask with the route's own default
        args.pop("limit")
        first = fetch(args, variables)
    info = {"pages": 1, "items": 0, "complete": True, "why": "", "next": None}
    first["paging"] = info
    body = first.get("json")
    status = first.get("status", 0)
    got = items(body, gateway) if 200 <= status < 300 else None
    if got is None:
        info["why"] = (f"the first page answered {status}" if not 200 <= status < 300
                       else "the answer is not a list; nothing to follow")
        info["items"] = 0
        return first
    acc = copy.deepcopy(body)
    total_ms = first.get("ms") or 0
    size = len(json.dumps(body, default=str))
    seen: set[str] = set()
    live = first.get("liveness", "")
    info["items"] = len(got)

    while True:
        try:
            step = next_step(body, gateway, takes_page_var)
        except ValueError as e:
            info.update(complete=False, why=str(e))
            break
        if step is None:
            break
        key, value = step
        info["next"] = {key: value}
        if info["pages"] >= pages:
            info.update(complete=False, why=f"stopped after {pages} page"
                        f"{'s' if pages != 1 else ''} (pages={pages})")
            break
        if info["items"] >= MAX_ITEMS or size >= MAX_BYTES:
            info.update(complete=False, why=f"stopped at the suite's cap of "
                        f"{MAX_ITEMS:,} items / {MAX_BYTES >> 20} MiB")
            break
        if value in seen:
            info.update(complete=False, why="the route did not move its cursor "
                                            f"({key}={value} came back twice)")
            break
        seen.add(value)
        try:
            if gateway:
                nvars = dict(variables or {})
                nvars["page"] = value
                res = fetch(args, nvars)
            else:
                nargs = dict(args)
                nargs.pop("page" if key == "starting_after" else "starting_after", None)
                nargs[key] = value
                res = fetch(nargs, variables)
        except errors as e:
            info.update(complete=False, why=f"page {info['pages'] + 1} failed: "
                                            f"{str(e)[:160] or type(e).__name__}")
            break
        total_ms += res.get("ms") or 0
        st = res.get("status", 0)
        nbody = res.get("json")
        got = items(nbody, gateway) if 200 <= st < 300 else None
        if got is None:
            info.update(complete=False,
                        why=f"page {info['pages'] + 1} answered {st}" if not 200 <= st < 300
                        else f"page {info['pages'] + 1} was not a list")
            break
        if not got:
            try:
                more = next_step(nbody, gateway, takes_page_var)
            except ValueError:
                more = ("", "")         # claims more, with nothing to continue from
            info["pages"] += 1
            if more:
                info.update(complete=False, why="a page came back empty while claiming more")
                info["next"] = {more[0]: more[1]} if more[0] else None
            else:
                info["next"] = None
            _merge(acc, nbody, gateway)
            break
        _merge(acc, nbody, gateway)
        info["pages"] += 1
        info["items"] += len(got)
        size += len(json.dumps(nbody, default=str))
        if res.get("liveness") == "test":
            live = "test"      # one sandbox page marks the whole answer
        body = nbody
    if info["complete"]:
        info["next"] = None
    out = {k: v for k, v in first.items() if k not in ("json", "text")}
    out.update(json=acc, ms=total_ms, liveness=live, paging=info)
    return out
