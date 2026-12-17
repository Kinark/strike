"""The shape of the account tree.

Two layers, both drawn from the one route catalog (agent-suite/data):

  * ESSENTIALS — a curated first pass: the reads that answer "what is the
    state of my account right now", grouped by the question they answer, plus
    the tasks people most often need (edit, request, cancel, open a case).
    Curation only orders and names; it hides nothing — every route here is
    also in its product area below.
  * EVERYTHING — all 5,219 routes of the catalog by product area and
    resource, exactly as the portal organises them. Any read can be run; any
    write opens as a form.

The catalog is structural, so navigation is too: the routes "on each item"
of a list and "under" a route are found by path shape, never by a
hand-written table — which is why every list in the surface gets its
edit/cancel/delete actions without anyone enumerating them.
"""
from __future__ import annotations

import re

PLACEHOLDER_RE = re.compile(r"\{([A-Za-z0-9_]+)\}")
CALLABLE = ("v1", "ajax", "appm", "gateway")

# path params the engine fills on its own (the configured account)
AUTO_PARAMS = {"account"}

# routes that only answer under a specific header (measured live)
HEADER_OVERRIDES = {
    "GET /v1/risk/ui/account_status_banner": {
        "Stripe-Version": "2025-06-30.basil;account_status_banner_beta=v1"},
}

SUPPORT_CASES_ARGS = {
    "report_type": "support_center.list_view.merchant",
    "parameters[search_params]": '{"limit":20}',
    "parameters[livemode]": "true",
    "include_only[]": "id,columns,rows,total_rows_count",
}

# leaves are (title, route id, args); tasks are (title, route id)
ESSENTIALS: list[dict] = [
    {"id": "status", "title": "Status and restrictions",
     "blurb": "Everything Stripe currently holds against the account: risk tasks, "
              "paused payouts, reviews, notices, reserves.",
     "leaves": [
         ("Risk status and open tasks", "GET /v1/risk/account_status", {}),
         ("Account status banner", "GET /v1/risk/ui/account_status_banner", {}),
         ("Verification remediation", "GET /ajax/verification_requirements", {}),
         ("Paused payouts", "GET /ajax/alert/paused_payouts", {}),
         ("Paused payouts status", "GET /ajax/paused_payouts_status", {}),
         ("Payouts paused by banking", "GET /ajax/banking/payouts_paused", {}),
         ("Payouts disabled due to risk", "GET /ajax/payouts/payout_disabled_due_to_risk",
            {"currency": "usd"}),
         ("Negative balance", "GET /ajax/alert/negative_balance", {}),
         ("Incidents", "GET /ajax/alert/incidents", {}),
         ("SCA fraud alert", "GET /ajax/alert/radar_sca_fraud", {}),
         ("Sanctions block", "GET /v1/atlas/sanctions_blocked", {}),
         ("Open reviews", "GET /ajax/task/open_reviews", {}),
         ("Unanswered disputes", "GET /ajax/task/unanswered_disputes", {}),
         ("Compliance programs", "GET /ajax/compliance_refresh/programs", {}),
         ("Banking notices", "GET /ajax/banking/notices_retrieve", {}),
         ("Money management reviews", "GET /v1/money_management/user_reviews", {}),
         ("Reserve holds", "GET /v1/reserve/holds", {}),
         ("Reserve plans", "GET /v1/reserve/plans", {}),
         ("Reserve releases", "GET /v1/reserve/releases", {}),
         ("Activation forms", "GET /v1/account/activation_forms", {}),
     ],
     "tasks": [
         ("Ask Stripe about a restriction", "POST /v1/risk/stripe_verified/create_and_link_support_case"),
     ]},
    {"id": "account", "title": "Account and business details",
     "blurb": "The account object itself, the people on it, and its company records.",
     "leaves": [
         ("Account", "GET /v1/account", {}),
         ("Persons", "GET /v1/accounts/{account}/persons", {}),
         ("Locale and region settings", "GET /ajax/account/globalization_settings", {}),
         ("Recent account activity", "GET /ajax/account/activities", {"limit": "20"}),
         ("Atlas company", "GET /ajax/atlas/company", {}),
         ("Atlas registered agent", "GET /ajax/atlas/registered_agent", {}),
         ("Atlas overview", "GET /ajax/atlas/overview", {}),
     ],
     "tasks": [
         ("Edit business details", "POST /v1/account"),
         ("Edit a person", "POST /v1/accounts/{account}/persons/{person}"),
         ("Add a person", "POST /v1/accounts/{account}/persons"),
     ]},
    {"id": "capabilities", "title": "Capabilities",
     "blurb": "Every capability on the account — active, pending, restricted or never "
              "requested — with what each one still requires.",
     "leaves": [
         ("Capabilities", "GET /v1/accounts/{account}/capabilities", {}),
     ],
     "tasks": [
         ("Request or withdraw a capability",
          "POST /v1/accounts/{account}/capabilities/{capability}"),
     ]},
    {"id": "money", "title": "Balance and payouts",
     "blurb": "What the account holds, what is on its way out, and where it goes.",
     "leaves": [
         ("Balance", "GET /v1/balance", {}),
         ("Balance summary", "GET /v1/balance/summary", {}),
         ("Balance settings", "GET /v1/balance_settings", {}),
         ("Payout overview", "GET /v1/money_management/payout", {}),
         ("Upcoming payouts", "GET /v1/money_management/future_payouts", {}),
         ("Money management summary", "GET /v1/money_management/balance_summary", {}),
         ("Money management actions", "GET /v1/money_management/actions", {}),
         ("Recent payouts", "GET /v1/payouts", {"limit": "20"}),
         ("Failed payouts", "GET /v1/payouts", {"limit": "30", "status": "failed"}),
         ("Payout settings", "GET /ajax/settings/payouts", {}),
         ("Payout schedule options", "GET /ajax/account/payout_intervals", {}),
         ("Bank accounts and cards", "GET /v1/accounts/{account}/external_accounts", {}),
         ("External accounts", "GET /ajax/external_accounts", {}),
         ("Financial accounts", "GET /ajax/external_accounts/financial_accounts", {}),
         ("Balance transactions", "GET /v1/balance_transactions", {"limit": "20"}),
         ("Top-ups", "GET /v1/topups", {"limit": "10"}),
         ("Payout reconciliation", "GET /v1/payouts/settings/bank_to_payout_reconciliation", {}),
     ],
     "tasks": [
         ("Change payout settings", "PUT /ajax/settings/payouts"),
         ("Change balance settings", "POST /v1/balance_settings"),
         ("Add a bank account", "POST /v1/accounts/{account}/external_accounts"),
         ("Create a payout", "POST /v1/payouts"),
         ("Retry failed payouts", "POST /ajax/payouts/retry"),
     ]},
    {"id": "keys", "title": "API keys and webhooks",
     "blurb": "Every key that can act on the account, and every endpoint Stripe notifies.",
     "leaves": [
         ("API keys", "GET /ajax/developers/apikeys", {}),
         ("API keys (settings view)", "GET /ajax/settings/apikeys_new", {}),
         ("API keys (Workbench view)", "GET /v1/workbench/apikeys", {}),
         ("Keys flagged as anomalous", "GET /v1/account_security/anomaly_api_keys", {}),
         ("Webhook endpoints", "GET /v1/webhook_endpoints", {}),
     ],
     "tasks": [
         ("Create a secret key", "POST /ajax/settings/apikeys_new/secret"),
         ("Roll a secret key", "POST /ajax/settings/apikeys_new/secret/{token}/roll"),
         ("Delete a key", "POST /ajax/settings/apikeys_new/{token}/delete"),
         ("Add a webhook endpoint", "POST /v1/webhook_endpoints"),
     ]},
    {"id": "security", "title": "Team and security",
     "blurb": "Who can sign in, from where, and what protects the login.",
     "leaves": [
         ("Your user", "GET /ajax/current_user_retrieve", {}),
         ("Team members", "GET /ajax/users", {}),
         ("Two-step authentication", "GET /ajax/two_factor_settings", {}),
         ("Single sign-on", "GET /ajax/saml/settings", {}),
         ("Anomaly detection settings", "GET /ajax/account_security/anomaly_detection_settings", {}),
         ("Security anomalies", "GET /v1/account_security/anomalies", {}),
     ],
     "tasks": []},
    {"id": "support", "title": "Support",
     "blurb": "Your cases with Stripe, and the ways to open a new one.",
     "leaves": [
         ("Support cases", "GET /v1/reporting/execute_data_story", SUPPORT_CASES_ARGS),
         ("Accounts you can open cases for", "GET /ajax/support_case_merchants", {}),
     ],
     "tasks": [
         ("Open a support case", "POST /ajax/support/create_case"),
         ("Email support", "POST /v1/support/email"),
     ]},
    {"id": "payments", "title": "Payments, refunds and disputes",
     "blurb": "Recent money in, money back, and anything contested.",
     "leaves": [
         ("Charges", "GET /v1/charges", {"limit": "10"}),
         ("Payment intents", "GET /v1/payment_intents", {"limit": "10"}),
         ("Refunds", "GET /v1/refunds", {"limit": "20"}),
         ("Disputes", "GET /v1/disputes", {"limit": "100"}),
         ("Radar reviews", "GET /v1/reviews", {"limit": "10"}),
         ("Early fraud warnings", "GET /v1/radar/early_fraud_warnings", {"limit": "10"}),
         ("Checkout sessions", "GET /v1/checkout/sessions", {"limit": "10"}),
         ("Payment links", "GET /v1/payment_links", {"limit": "10"}),
         ("Payment method configurations", "GET /v1/payment_method_configurations", {"limit": "20"}),
     ],
     "tasks": [
         ("Refund a payment", "POST /v1/refunds"),
         ("Respond to a dispute", "POST /v1/disputes/{dispute}"),
         ("Accept a dispute", "POST /v1/disputes/{dispute}/close"),
     ]},
    {"id": "billing", "title": "Billing and catalog",
     "blurb": "Subscriptions, invoices and what you sell.",
     "leaves": [
         ("Subscriptions", "GET /v1/subscriptions", {"limit": "100"}),
         ("Past-due subscriptions", "GET /v1/subscriptions", {"limit": "100", "status": "past_due"}),
         ("Unpaid subscriptions", "GET /v1/subscriptions", {"limit": "100", "status": "unpaid"}),
         ("Open invoices", "GET /v1/invoices", {"limit": "100", "status": "open"}),
         ("Subscription schedules", "GET /v1/subscription_schedules", {"limit": "10"}),
         ("Quotes", "GET /v1/quotes", {"limit": "10"}),
         ("Credit notes", "GET /v1/credit_notes", {"limit": "10"}),
         ("Coupons", "GET /v1/coupons", {"limit": "10"}),
         ("Meters", "GET /v1/billing/meters", {"limit": "10"}),
         ("Products", "GET /v1/products", {"limit": "10"}),
         ("Prices", "GET /v1/prices", {"limit": "10"}),
     ],
     "tasks": [
         ("Cancel a subscription", "DELETE /v1/subscriptions/{subscription_exposed_id}"),
         ("Change a subscription", "POST /v1/subscriptions/{subscription_exposed_id}"),
     ]},
    {"id": "issuing", "title": "Issuing, Treasury and Capital",
     "blurb": "Cards you issue, accounts you hold, financing on offer.",
     "leaves": [
         ("Issuing programs", "GET /ajax/issuing/programs", {}),
         ("Issuing account statuses", "GET /ajax/issuing/account_statuses", {}),
         ("Cardholders", "GET /v1/issuing/cardholders", {"limit": "20"}),
         ("Cards", "GET /v1/issuing/cards", {"limit": "20"}),
         ("Authorizations", "GET /v1/issuing/authorizations", {"limit": "20"}),
         ("Card designs", "GET /v1/issuing/personalization_designs", {}),
         ("Treasury financial accounts", "GET /v1/treasury/financial_accounts", {"limit": "10"}),
         ("Linked bank connections", "GET /v1/financial_connections/accounts", {}),
         ("Financing offers", "GET /v1/capital/offers", {}),
         ("Accepted financing", "GET /v1/capital/financing/accepted", {}),
     ],
     "tasks": []},
    {"id": "tax", "title": "Tax and reporting",
     "blurb": "Tax setup and the reports Stripe has run for you.",
     "leaves": [
         ("Tax settings", "GET /v1/tax/settings", {}),
         ("Tax registrations", "GET /v1/tax/registrations", {"limit": "20"}),
         ("Report runs", "GET /v1/reporting/report_runs", {"limit": "10"}),
         ("Report types", "GET /v1/reporting/report_types", {}),
         ("Scheduled Sigma queries", "GET /v1/sigma/scheduled_queries", {"limit": "10"}),
     ],
     "tasks": []},
    {"id": "terminal", "title": "Terminal",
     "blurb": "In-person readers and where they are.",
     "leaves": [
         ("Readers", "GET /v1/terminal/readers", {"limit": "10"}),
         ("Locations", "GET /v1/terminal/locations", {"limit": "10"}),
         ("Configurations", "GET /v1/terminal/configurations", {"limit": "10"}),
     ],
     "tasks": []},
]


def path_params(path: str) -> list[str]:
    return PLACEHOLDER_RE.findall(path.split("?")[0])


def is_gateway_itself(row: dict) -> bool:
    """`POST /graphql` with no operation: the gateway's own address. Every
    operation it serves is its own route (`?name=…`); this one has no document,
    so there is nothing to send (the full read of 2026-12-15 planned the three
    of them as reads; none has a document to send)."""
    return row["t"] == "gateway" and not row.get("gwop")


def is_read(row: dict) -> bool:
    """A route that only reads: what a check may run on its own."""
    return (not row["w"] and (row["t"] in CALLABLE or row["tp"])
            and not is_gateway_itself(row)
            and (row["t"] == "gateway" or row["m"] == "GET"))


def is_bulk_readable(row: dict) -> bool:
    """A read a scan may run unattended: answered live before (organic capture
    or probe 2xx) and needing nothing the panel cannot supply itself."""
    # a session route signs the scan out, and a third-party host is not the
    # account: both are read on request, not swept
    return (is_read(row) and not row["tp"] and not row["sess"]
            and row["prov"] in ("c", "p")
            and all(p in AUTO_PARAMS for p in path_params(row["p"])))


def route_kind(row: dict) -> str:
    """read | write | delete | page | upload | gateway — what the UI offers.
    An upload is the multipart route (POST /v1/files); `gateway` is the
    gateway's own address, which has no document to send. A third-party
    route is read or written on its own host, without Stripe credentials."""
    if row["t"] not in CALLABLE and not row["tp"] and row["m"] == "GET":
        return "page"      # a Dashboard page: it answers HTML
    if is_gateway_itself(row):
        return "gateway"
    if row.get("enc") == "multipart":
        return "upload"
    if row["w"]:
        return "delete" if (row["m"] == "DELETE" or row["kind"].startswith("Delete")) else "write"
    return "read"


class Tree:
    def __init__(self, catalog):
        self.cat = catalog
        self.areas = catalog.meta["areas"]
        self.by_path: dict[str, list[dict]] = {}
        self.by_area: dict[str, list[dict]] = {}
        for r in catalog.rows:
            self.by_path.setdefault(r["p"], []).append(r)
            self.by_area.setdefault(r["ar"], []).append(r)
        self._paths = sorted(p for p in self.by_path if "?" not in p)
        self.essentials, self.missing = self._validated()
        self.essential_ids = {leaf["id"] for b in self.essentials for leaf in b["leaves"]}

    # -- essentials ----------------------------------------------------------

    def _validated(self) -> tuple[list[dict], list[str]]:
        """Curation checked against the catalog: a route that is gone from the
        surface is reported (and tested for), never silently shown."""
        out, missing = [], []
        for b in ESSENTIALS:
            leaves = []
            for title, rid, args in b["leaves"]:
                if rid in self.cat.by_id and is_read(self.cat.by_id[rid]):
                    leaves.append({"title": title, "id": rid, "args": dict(args)})
                else:
                    missing.append(rid)
            tasks = []
            for title, rid in b["tasks"]:
                if rid in self.cat.by_id:
                    tasks.append({"title": title, "id": rid,
                                  "kind": route_kind(self.cat.by_id[rid])})
                else:
                    missing.append(rid)
            out.append({"id": b["id"], "title": b["title"], "blurb": b["blurb"],
                        "leaves": leaves, "tasks": tasks})
        return out, missing

    def essentials_plan(self) -> list[tuple[str, dict]]:
        return [(leaf["id"], leaf["args"]) for b in self.essentials for leaf in b["leaves"]]

    def area_plan(self, area_id: str | None) -> list[tuple[str, dict]]:
        rows = self.cat.rows if area_id is None else self.by_area.get(area_id, [])
        return [(r["id"], {}) for r in rows if is_bulk_readable(r)]

    # -- everything ----------------------------------------------------------

    def area_index(self) -> list[dict]:
        out = []
        for a in self.areas:
            rows = self.by_area.get(a["id"], [])
            out.append({"id": a["id"], "name": a["n"], "blurb": a["d"], "count": len(rows),
                        "reads": sum(1 for r in rows if is_read(r)),
                        "bulk": sum(1 for r in rows if is_bulk_readable(r)),
                        "writes": sum(1 for r in rows if r["w"])})
        return out

    def area(self, area_id: str) -> dict | None:
        meta = next((a for a in self.areas if a["id"] == area_id), None)
        if not meta:
            return None
        labels = {rid: label for rid, label, _n in meta["res"]}
        groups: dict[str, list[dict]] = {}
        for r in self.by_area.get(area_id, []):
            groups.setdefault(r["rs"], []).append(r)
        res = [{"id": rid, "label": labels.get(rid, rid or "Other"), "rows": rows}
               for rid, rows in groups.items()]
        res.sort(key=lambda g: (-len(g["rows"]), g["label"]))
        return {"id": area_id, "name": meta["n"], "blurb": meta["d"], "resources": res}

    # -- structure-derived neighbours ------------------------------------------

    def related(self, row: dict) -> dict:
        """Routes around one route, by path shape: other methods on the same
        path, routes on each item of it (`P/{id}…`), routes under it
        (`P/word…`), and the nearest route above it."""
        p = row["p"]
        if row["t"] == "gateway" or "?" in p:
            same_field = [r for r in self.cat.rows
                          if r["gwid"] and r["gwid"] == row["gwid"] and r["id"] != row["id"]]
            return {"same": same_field[:40], "items": [], "under": [], "above": []}
        same = [r for r in self.by_path.get(p, []) if r["id"] != row["id"]]
        items, under = [], []
        prefix = p.rstrip("/") + "/"
        for q in self._paths:
            if not q.startswith(prefix):
                continue
            first = q[len(prefix):].split("/", 1)[0]
            (items if first.startswith("{") else under).extend(self.by_path[q])
        above: list[dict] = []
        segs = p.strip("/").split("/")
        for n in range(len(segs) - 1, 0, -1):
            cand = "/" + "/".join(segs[:n])
            if cand in self.by_path:
                above = self.by_path[cand]
                break
        return {"same": same, "items": items[:80], "under": under[:80], "above": above}

    def item_param(self, list_path: str, item_route_path: str) -> str | None:
        """The path parameter of an item route that one list item's id fills."""
        rest = item_route_path[len(list_path.rstrip("/")) + 1:]
        first = rest.split("/", 1)[0]
        return first[1:-1] if first.startswith("{") and first.endswith("}") else None
