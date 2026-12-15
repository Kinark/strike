"""The query set `find` is measured on.

Each entry: (what an agent would type, the route ids that are a right answer).
A hit is the first acceptable route's rank. Two sets:

  DEV      the ranking constants and aliases were tuned looking at these
  HOLDOUT  written before any tuning and scored only after it — the number
           that says whether the tuning generalised

Run the scoreboard (baseline `ask` beside `find`):
    python3 -I agent-suite/tests/nav_queries.py
"""
from __future__ import annotations

PAUSED = ["GET /ajax/alert/paused_payouts", "GET /ajax/paused_payouts_status",
          "GET /ajax/banking/payouts_paused"]
KEYS = ["GET /ajax/developers/apikeys", "GET /ajax/settings/apikeys_new",
        "GET /v1/workbench/apikeys"]
REQS = ["GET /ajax/verification_requirements", "GET /v1/account/requirements/",
        "GET /v1/account", "GET /v1/risk/account_status"]
BANKS = ["GET /v1/accounts/{account}/external_accounts", "GET /ajax/external_accounts",
         "GET /ajax/settings/payouts"]

DEV: list[tuple[str, list[str]]] = [
    ("why are my payouts paused", PAUSED),
    ("list my api keys", KEYS),
    ("what capabilities does my account have", ["GET /v1/accounts/{account}/capabilities"]),
    ("open a support case", ["POST /ajax/support/create_case"]),
    ("update business address", ["POST /v1/account"]),
    ("recent charges", ["GET /v1/charges"]),
    ("refund a payment", ["POST /v1/refunds"]),
    ("account requirements past due", REQS),
    ("bank account for payouts", BANKS),
    ("webhook endpoints", ["GET /v1/webhook_endpoints"]),
    ("team members", ["GET /ajax/users"]),
    ("balance", ["GET /v1/balance"]),
    ("disputes", ["GET /v1/disputes"]),
    ("invoices for a customer", ["GET /v1/invoices"]),
    ("tax settings", ["GET /v1/tax/settings"]),
    ("who am i", ["GET /ajax/current_user_retrieve"]),
    ("is my account restricted", ["GET /v1/risk/account_status",
                                  "GET /v1/risk/ui/account_status_banner"]),
    ("cancel a subscription", ["DELETE /v1/subscriptions/{subscription_exposed_id}"]),
    ("create a payout", ["POST /v1/payouts"]),
    ("payout schedule", ["GET /ajax/settings/payouts", "GET /ajax/account/payout_intervals",
                         "GET /v1/balance_settings"]),
    ("customers", ["GET /v1/customers"]),
    ("get a customer", ["GET /v1/customers/{customer}"]),
    ("subscriptions past due", ["GET /v1/subscriptions"]),
    ("two factor authentication", ["GET /ajax/two_factor_settings"]),
    ("reserve", ["GET /v1/reserve/holds", "GET /v1/reserve/plans", "GET /v1/reserve/releases"]),
    ("respond to a dispute", ["POST /v1/disputes/{dispute}"]),
    ("payment links", ["GET /v1/payment_links"]),
    ("add a bank account", ["POST /v1/accounts/{account}/external_accounts"]),
    ("roll secret key", ["POST /ajax/settings/apikeys_new/secret/{token}/roll"]),
    ("products", ["GET /v1/products"]),
    ("terminal readers", ["GET /v1/terminal/readers"]),
    ("issuing cards", ["GET /v1/issuing/cards"]),
    ("upcoming payouts", ["GET /v1/money_management/future_payouts", "GET /v1/payouts"]),
    ("balance transactions", ["GET /v1/balance_transactions"]),
    ("people on the account", ["GET /v1/accounts/{account}/persons"]),
    ("change statement descriptor", ["POST /v1/account"]),
    ("events", ["GET /v1/events"]),
    ("sigma queries", ["GET /v1/sigma/queries", "GET /v1/sigma/scheduled_queries"]),
    ("AccountStatusQuery", ["POST /graphql/multiregion?name=AccountStatusQuery"]),
    ("/v1/webhook_endpoints/{webhook_endpoint}",
     ["GET /v1/webhook_endpoints/{webhook_endpoint}"]),
    ("chargeback", ["GET /v1/disputes"]),
    ("kyc", REQS + ["GET /v1/accounts/{account}/persons"]),
    ("email support", ["POST /v1/support/email"]),
    ("delete webhook", ["DELETE /v1/webhook_endpoints/{webhook_endpoint}"]),
    ("transfers", ["GET /v1/transfers"]),
]

HOLDOUT: list[tuple[str, list[str]]] = [
    ("show me failed payouts", ["GET /v1/payouts"]),
    ("customer list", ["GET /v1/customers"]),
    ("what's my current balance", ["GET /v1/balance"]),
    ("pending verification documents", REQS),
    ("stop a subscription", ["DELETE /v1/subscriptions/{subscription_exposed_id}"]),
    ("send money to my bank", ["POST /v1/payouts"]),
    ("invoice list", ["GET /v1/invoices"]),
    ("subscription schedules", ["GET /v1/subscription_schedules"]),
    ("connected bank accounts", BANKS + ["GET /v1/financial_connections/accounts"]),
    ("contact stripe support", ["POST /ajax/support/create_case", "POST /v1/support/email"]),
    ("fraud warnings", ["GET /v1/radar/early_fraud_warnings"]),
    ("sso settings", ["GET /ajax/saml/settings"]),
    ("checkout sessions", ["GET /v1/checkout/sessions"]),
    ("tax registrations", ["GET /v1/tax/registrations"]),
    ("create a webhook", ["POST /v1/webhook_endpoints"]),
    ("issuing cardholders", ["GET /v1/issuing/cardholders"]),
    ("coupons", ["GET /v1/coupons"]),
    ("revoke an api key", ["POST /ajax/settings/apikeys_new/{token}/delete"]),
    ("report runs", ["GET /v1/reporting/report_runs"]),
    ("members of my team", ["GET /ajax/users"]),
    ("account activity log", ["GET /ajax/account/activities"]),
    ("top ups", ["GET /v1/topups"]),
    ("credit notes", ["GET /v1/credit_notes"]),
    ("payment intents", ["GET /v1/payment_intents"]),
    ("who can log in to this account", ["GET /ajax/users"]),
]

# written after the holdout was opened (its failures led to class fixes: more
# verbs, noise words, write classes) and before those fixes were scored
CHECK: list[tuple[str, list[str]]] = [
    ("list refunds", ["GET /v1/refunds"]),
    ("how much money do i have", ["GET /v1/balance"]),
    ("quotes", ["GET /v1/quotes"]),
    ("update payout schedule", ["PUT /ajax/settings/payouts", "POST /v1/balance_settings"]),
    ("terminal locations", ["GET /v1/terminal/locations"]),
    ("early fraud warnings", ["GET /v1/radar/early_fraud_warnings"]),
    ("accept a dispute", ["POST /v1/disputes/{dispute}/close"]),
    ("prices", ["GET /v1/prices"]),
    ("single sign on", ["GET /ajax/saml/settings"]),
    ("treasury financial accounts", ["GET /v1/treasury/financial_accounts"]),
    ("retry failed payouts", ["POST /ajax/payouts/retry"]),
    ("meters", ["GET /v1/billing/meters"]),
    ("capital financing offers", ["GET /v1/capital/offers",
                                  "GET /v1/capital/financing/accepted"]),
    ("negative balance", ["GET /ajax/alert/negative_balance"]),
    ("get a dispute", ["GET /v1/disputes/{dispute}"]),
    ("create a customer", ["POST /v1/customers"]),
    ("delete a customer", ["DELETE /v1/customers/{customer}"]),
    ("update a subscription", ["POST /v1/subscriptions/{subscription_exposed_id}"]),
    ("list invoices", ["GET /v1/invoices"]),
    ("security anomalies", ["GET /v1/account_security/anomalies"]),
    ("open reviews", ["GET /ajax/task/open_reviews"]),
    ("request a capability", ["POST /v1/accounts/{account}/capabilities/{capability}"]),
    ("payment method configurations", ["GET /v1/payment_method_configurations"]),
    ("application fees", ["GET /v1/application_fees"]),
    ("locale settings", ["GET /ajax/account/globalization_settings"]),
]

# written after the last change to the ranking and scored exactly once: the
# number of record for "does it generalise"
FINAL: list[tuple[str, list[str]]] = [
    ("list subscriptions", ["GET /v1/subscriptions"]),
    ("delete a product", ["DELETE /v1/products/{id}"]),
    ("create an invoice", ["POST /v1/invoices"]),
    ("get a charge", ["GET /v1/charges/{charge}"]),
    ("payout settings", ["GET /ajax/settings/payouts"]),
    ("issuing authorizations", ["GET /v1/issuing/authorizations"]),
    ("sanctions", ["GET /v1/atlas/sanctions_blocked"]),
    ("update a customer", ["POST /v1/customers/{customer}"]),
    ("financial connections accounts", ["GET /v1/financial_connections/accounts"]),
    ("terminal configurations", ["GET /v1/terminal/configurations"]),
    ("compliance programs", ["GET /ajax/compliance_refresh/programs"]),
    ("incidents", ["GET /ajax/alert/incidents"]),
    ("create a price", ["POST /v1/prices"]),
    ("radar reviews", ["GET /v1/reviews"]),
    ("anomalous api keys", ["GET /v1/account_security/anomaly_api_keys"]),
    ("product list", ["GET /v1/products"]),
    ("remove a bank account", ["DELETE /ajax/settings/payouts/bank_account/{id}",
                               "DELETE /v1/accounts/{account}/external_accounts/{id}"]),
    ("payouts disabled because of risk", ["GET /ajax/payouts/payout_disabled_due_to_risk"]),
    ("edit a person", ["POST /v1/accounts/{account}/persons/{person}"]),
    ("money management actions", ["GET /v1/money_management/actions"]),
]


# written 2026-12-15 from an agent's chair, BEFORE the aliases added that day
# (balance, team access) and scored once before and once after them: the
# honest number for that change. No phrase here is an alias verbatim.
AGENT: list[tuple[str, list[str]]] = [
    ("failed payouts", ["GET /v1/payouts"]),
    ("account balance", ["GET /v1/balance"]),
    ("pending balance", ["GET /v1/balance"]),
    ("who has access to the dashboard", ["GET /ajax/users"]),
    ("invite a teammate", ["POST /v1/invite_a_teammate"]),
    ("list customers", ["GET /v1/customers"]),
    ("get a payout", ["GET /v1/payouts/{payout}"]),
    ("risk review status", ["GET /v1/risk/account_status"]),
    ("list disputes", ["GET /v1/disputes"]),
    ("balance transactions", ["GET /v1/balance_transactions"]),
    ("payment links", ["GET /v1/payment_links"]),
    ("create a refund", ["POST /v1/refunds"]),
    ("transfers", ["GET /v1/transfers"]),
    ("api request logs", ["GET /v1/request_logs"]),
    ("what does stripe need from me", REQS),
    ("users", ["GET /ajax/users"]),
    ("money available to pay out", ["GET /v1/balance"]),
    ("subscription list", ["GET /v1/subscriptions"]),
]

# written after the 2026-12-15 change (verbs invite/reply/attach/reactivate, the
# balance/users/requirements aliases) and scored exactly once: AGENT's failures
# led to that change, so this set is its honest number
AGENT2: list[tuple[str, list[str]]] = [
    ("how much is in my balance", ["GET /v1/balance"]),
    ("people with dashboard access", ["GET /ajax/users"]),
    ("invite a user", ["POST /v1/invite_a_teammate"]),
    ("list payouts", ["GET /v1/payouts"]),
    ("get a customer", ["GET /v1/customers/{customer}"]),
    ("payout failures", ["GET /v1/payouts"]),
    ("show my account requirements", REQS),
    ("cancel a subscription", ["DELETE /v1/subscriptions/{subscription_exposed_id}"]),
    ("upcoming invoice", ["GET /v1/invoices/upcoming"]),
    ("list charges", ["GET /v1/charges"]),
    ("events", ["GET /v1/events"]),
    ("customer list", ["GET /v1/customers"]),
    ("bank accounts", BANKS),
    ("reserve holds", ["GET /v1/reserve/holds"]),
    ("issuing cards", ["GET /v1/issuing/cards"]),
]

def rank_of(ids: list[str], want: list[str], depth: int = 10) -> int:
    """1-based rank of the first acceptable id within `depth`, else 0."""
    for i, rid in enumerate(ids[:depth]):
        if rid in want:
            return i + 1
    return 0


def score(ranks: list[int]) -> dict:
    n = len(ranks)
    return {"n": n,
            "top1": sum(1 for r in ranks if r == 1) / n,
            "top3": sum(1 for r in ranks if 1 <= r <= 3) / n,
            "mrr": sum(1 / r for r in ranks if r) / n}


def main() -> int:
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from strike import catalog, nav, semantic
    cat = catalog.Catalog()
    sem = semantic.Semantic()
    n = nav.Nav(cat, sem)
    missing = sorted({w for qs in (DEV, HOLDOUT, CHECK, FINAL, AGENT, AGENT2) for _q, want in qs for w in want
                      if w not in cat.by_id})
    if missing:
        print("NOT IN CATALOG:", missing)
        return 1
    verbose = "-v" in sys.argv
    for name, qs in (("dev", DEV), ("holdout", HOLDOUT), ("check", CHECK), ("final", FINAL),
                     ("agent", AGENT), ("agent2", AGENT2)):
        base, new = [], []
        for q, want in qs:
            b = rank_of([h["id"] for h in sem.search(q, limit=10)["rows"]], want)
            f = rank_of([r["id"] for _s, r, _l in n.rank(q)[0][:10]], want)
            base.append(b)
            new.append(f)
            if verbose or f != 1:
                top = n.rank(q)[0][:1]
                print(f"  {name:8} ask #{b or '-':<2} find #{f or '-':<2} {q!r}"
                      + (f"   (find top: {top[0][1]['id']})" if f != 1 and top else ""))
        sb, sn = score(base), score(new)
        print(f"{name:8} n={sb['n']}  ask: top1 {sb['top1']:.0%} top3 {sb['top3']:.0%} "
              f"mrr {sb['mrr']:.2f}   find: top1 {sn['top1']:.0%} top3 {sn['top3']:.0%} "
              f"mrr {sn['mrr']:.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
