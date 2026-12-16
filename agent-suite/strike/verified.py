"""Gateway mutations that may be sent: the allowlist, checked by hand.

Why a list. On 2026-12-12 replaying the captured document of a gateway
mutation executed it (eleven real writes; one deleted our own session token).
Since then every mutation is *defused* (agents) or only *described* (panel).
A mutation leaves this engine only when it is written down here, one at a
time, with:

- the exact document sent, written from the captured one: the operation's
  own name and variable declarations, one root field, a selection that only
  reads back what changed (fields copied from the Dashboard's own fragment);
- every variable the user may set, its type, and for an enum the allowed
  values (from the Dashboard's GraphQL schema), so nothing else rides along;
- what it does in plain words, the mutation that undoes it, and the read
  that shows the result.

Everything not listed stays defused/described. Never bulk-enable: each entry
is a decision. `tests/test_verified.py` proves every entry against the
catalog (the route exists and is a mutation, the document parses to exactly
one mutation of that name calling the named root field, the declared
variables are exactly the listed ones plus the injected `v2Context`).

The send itself is the REST write path: preview → single-use token →
confirm, the transport interlock armed for exactly this document and these
variables, sent once and never resent.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field


class Invalid(ValueError):
    """Variables a verified mutation does not take, or values it refuses."""


@dataclass(frozen=True)
class Var:
    name: str                       # the $variable, as declared in the document
    gql: str                        # its declared GraphQL type
    label: str
    required: bool
    values: tuple[str, ...] = ()    # an enum's allowed values; () = any non-empty text
    ids_from: str = ""              # the read whose answer lists valid values
    note: str = ""


@dataclass(frozen=True)
class Mutation:
    op: str
    route: str
    root: str                       # the one root field the document calls
    document: str
    variables: tuple[Var, ...]
    what: str                       # what it does, in plain words
    undo: str = ""                  # the op that reverses it
    after: tuple[str, str] = ("", "")   # (read route, the variable its id goes in)
    verified: str = ""              # when and against what
    reads: tuple[str, ...] = field(default=())   # reads worth opening first

    def var(self, name: str) -> Var | None:
        return next((v for v in self.variables if v.name == name), None)


_INSIGHT_FIELDS = """    id
    status
    title
    dueDate: due_date
    lastUpdated: last_updated
    manualResolution: manual_resolution {
      state
      suppressedUntil: suppressed_until
    }"""

_INSIGHT_ID = Var("id", "ID!", "Health insight", True,
                  ids_from="ListHealthInsightsQuery",
                  note="the insight's id, from the list of health insights")

_LIST = ("POST /graphql/multiregion?name=ListHealthInsightsQuery",)
_ONE = "POST /graphql/multiregion?name=RetrieveHealthInsightQuery"

MUTATIONS: tuple[Mutation, ...] = (
    Mutation(
        op="AcknowledgeHealthInsightMutation",
        route="POST /graphql/multiregion?name=AcknowledgeHealthInsightMutation",
        root="v2AcknowledgeHealthInsight",
        document=(
            "mutation AcknowledgeHealthInsightMutation($v2Context: StripeContextInput!, "
            "$id: ID!, $action: V2MhnsInsightsInsightAcknowledgementAction!, "
            "$reason: V2MhnsInsightsInsightSuppressionReason) {\n"
            "  v2AcknowledgeHealthInsight(context: $v2Context, id: $id, action: $action, "
            "reason: $reason) {\n" + _INSIGHT_FIELDS + "\n  }\n}"),
        variables=(
            _INSIGHT_ID,
            Var("action", "V2MhnsInsightsInsightAcknowledgementAction!", "Action", True,
                values=("silence_for_90_days", "dont_show_again"),
                note="silence it for 90 days, or stop showing it"),
            Var("reason", "V2MhnsInsightsInsightSuppressionReason", "Reason", False,
                values=("already_addressed", "not_relevant")),
        ),
        what=("Silences one of the Dashboard's account health insights, for 90 days "
              "or for good. It changes what the Dashboard shows you, nothing on "
              "payments or payouts."),
        undo="ClearHealthInsightSuppressionMutation",
        after=(_ONE, "id"),
        verified=("2026-12-15: document written from the captured operation; root "
                  "field, arguments and both enums checked against the Dashboard's "
                  "schema (§1, mhns_write). Not sent live: the account had no insights."),
        reads=_LIST,
    ),
    Mutation(
        op="ClearHealthInsightSuppressionMutation",
        route="POST /graphql/multiregion?name=ClearHealthInsightSuppressionMutation",
        root="v2ClearHealthInsightSuppression",
        document=(
            "mutation ClearHealthInsightSuppressionMutation($v2Context: StripeContextInput!, "
            "$id: ID!) {\n"
            "  v2ClearHealthInsightSuppression(context: $v2Context, id: $id) {\n"
            + _INSIGHT_FIELDS + "\n  }\n}"),
        variables=(_INSIGHT_ID,),
        what="Shows a silenced health insight again (undoes an acknowledgement).",
        undo="AcknowledgeHealthInsightMutation",
        after=(_ONE, "id"),
        verified=("2026-12-15: document written from the captured operation; root "
                  "field and arguments checked against the Dashboard's schema (§1, "
                  "mhns_write). Not sent live: the account had no insights."),
        reads=_LIST,
    ),
)

BY_OP = {m.op: m for m in MUTATIONS}
BY_ROUTE = {m.route: m for m in MUTATIONS}
INJECTED = ("v2Context",)           # filled from the config, never by the user

_DECL_RE = re.compile(r"\$(\w+)\s*:")


def of(route_or_op: str | None) -> Mutation | None:
    if not route_or_op:
        return None
    return BY_ROUTE.get(route_or_op) or BY_OP.get(route_or_op)


def declared(document: str) -> list[str]:
    """The $variables a document's operation declares (its header only)."""
    head = document.split("{", 1)[0]
    return _DECL_RE.findall(head)


def check(m: Mutation, given: dict | None) -> dict:
    """The variables to send: only the listed ones, each valid. Raises Invalid
    naming every problem at once. Empty values are dropped (not sent)."""
    given = {k: v for k, v in (given or {}).items() if v not in (None, "", [])}
    problems = []
    unknown = sorted(k for k in given if not m.var(k))
    if unknown:
        problems.append(f"{m.op} does not take {', '.join(unknown)} "
                        f"(it takes {', '.join(v.name for v in m.variables)})")
    out = {}
    for v in m.variables:
        val = given.get(v.name)
        if val is None:
            if v.required:
                problems.append(f"{v.name} is required ({v.label})")
            continue
        if not isinstance(val, str) or not val.strip():
            problems.append(f"{v.name} must be text")
            continue
        val = val.strip()
        if v.values and val not in v.values:
            problems.append(f"{v.name} must be one of {', '.join(v.values)}")
            continue
        out[v.name] = val
    if problems:
        raise Invalid("; ".join(problems))
    return out


def form_fields(m: Mutation) -> list[dict]:
    """The form the panel draws: one field per variable, in the shape
    forms.describe gives REST routes."""
    out = []
    for v in m.variables:
        f = {"n": v.name, "ty": "str", "top": v.name, "req": v.required, "list": False,
             "label": v.label}
        if v.values:
            f["values"] = list(v.values)
        if v.note:
            f["note"] = v.note
        out.append(f)
    return out


def describe(m: Mutation) -> dict:
    """What a card or the panel says about it."""
    return {"op": m.op, "what": m.what, "undo": m.undo,
            "undoRoute": BY_OP[m.undo].route if m.undo in BY_OP else "",
            "after": m.after[0], "reads": list(m.reads), "verified": m.verified,
            "idsFrom": {v.name: v.ids_from for v in m.variables if v.ids_from}}
