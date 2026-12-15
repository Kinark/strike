"""Product-area taxonomy: every endpoint → (area, resource).

The `.lap` groups are the literal first path segment, which puts 1,366 rows
under `/ajax` and 1,584 under `/graphql` and scatters one product (disputes,
say) across `/v1/disputes`, `/ajax/...` and a dozen gateway operations. This
module derives the organization a reader actually needs: product areas that
cut across transports, resources inside each area.

Signals, all taken from the record itself (nothing hand-listed per route):
  REST (v1/ajax/appm)  path segments; namespaces like `/v1/terminal/*` are
                       split one level deeper (data-driven, see `umbrellas`)
  gateway              the `@v2Dispatch` Java package (`com.stripe.<pkg>`),
                       the root field(s) and the operation name
  other hosts          path tokens; the rest are Dashboard internals

Scoring is keyword hits per area, weighted by signal strength; ties go to the
earlier area in AREAS. Deterministic: same input, same output.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict

# Area order is the navigation order: money in → money out → products →
# platform → account → internals. Keywords match at token boundaries as
# prefixes ("dispute" matches "disputes", "dispute_evidence").
AREAS: list[dict] = [
    {
        "id": "payments", "name": "Payments",
        "blurb": "Charges, payment intents and methods, refunds, Checkout, payment links and the payment-method settings behind them.",
        "kw": ["charge", "payment_intent", "payment_method", "payment_link", "payment_page", "payment_record",
               "payment_attempt", "payment_detail", "payment_orchestration", "payment_optimizer", "payment_provider",
               "payment_reservation", "payments", "payments_config", "payments_insight", "refund", "checkout",
               "setup_intent", "setup_attempt", "mandate", "three_d_secure", "apple_pay", "paypal", "lpm", "source",
               "token", "ways_to_pay", "managed_payment", "adaptive_pricing", "custom_payment_method", "forwarding",
               "buy_button", "off_session", "vault", "link_intelligence", "valid_payment_method", "wallet",
               "pmonboarding", "fr_meal_voucher", "pan", "transaction_receipt", "elements", "card_present",
               "authorization", "capture", "multicaptcha_never"],
    },
    {
        "id": "risk", "name": "Fraud, risk & disputes",
        "blurb": "Radar rules and reviews, risk controls, disputes and evidence, chargeback protection and reserves held for risk.",
        "kw": ["radar", "review", "rule", "ruleset", "risk", "dispute", "chargeback", "fraud", "refund_hold",
               "signal", "sentinel", "human_security", "hcaptcha", "multicaptcha", "unauthorized_activity",
               "early_fraud", "block", "allow_list", "value_list", "mm_dispute", "cdad", "udap", "free_trial_abuse"],
    },
    {
        "id": "billing", "name": "Billing & invoicing",
        "blurb": "Subscriptions, invoices, quotes, credit notes, the customer portal, usage meters, contracts and revenue recovery.",
        "kw": ["billing", "subscription", "invoice", "invoiceitem", "invoicing", "credit_note", "credit_memo", "quote",
               "entitlement", "customer_portal", "revenue_recovery", "dunning", "retry_polic", "token_billing", "meter",
               "billingmeter", "metronome", "contract", "test_clock", "pricing_plan", "rate_card", "license_fee",
               "licensed_item", "metered_item", "cadence", "credit_grant", "service_action", "earned_credit",
               "async_payment_reminder", "payment_plan", "billingscript", "script_customization", "dunning", "usage"],
    },
    {
        "id": "catalog", "name": "Products & commerce",
        "blurb": "The product catalog — products, prices, coupons, promotion codes, shipping rates — plus orders, inventory, gift cards and agentic commerce.",
        "kw": ["product", "price", "pricing", "coupon", "promotion_code", "shipping_rate", "inventor", "order",
               "commerce", "gift_card", "sku", "listing", "agentic", "offer", "seller", "catalog", "feature"],
    },
    {
        "id": "customers", "name": "Customers",
        "blurb": "Customer records, cash balances, segments, insights and the guest-customer surface.",
        "kw": ["customer", "guest_customer", "unified_customer", "related_customer", "all_customer",
               "unified_lightning_customer", "customer_segment", "customer_consent"],
    },
    {
        "id": "balances", "name": "Balances & payouts",
        "blurb": "Balance and balance transactions, payouts and instant payouts, transfers, top-ups, currency conversion, fees and bank accounts.",
        "kw": ["balance", "payout", "transfer", "topup", "currency_conversion", "fx", "exchange_rate", "settlement",
               "reserve", "bank_account", "external_account", "validate_bank_account", "bank_suggest", "fee",
               "statement", "debit_agreement", "debit", "ach", "funding_transaction", "multicurrency", "multipsp",
               "rcpt_payout", "batch_payout", "payout_method", "payout_methods", "available_balance", "all_currencies", "allowed_settlement",
               "user_settlement", "minimum_balance", "faster_settlement", "brazil_anticipation", "transaction_availability"],
    },
    {
        "id": "connect", "name": "Connect & platforms",
        "blurb": "Connected accounts, onboarding and account links, embedded components, Express, platform controls and application fees.",
        "kw": ["connect$", "accounts$", "account_link", "account_link", "account_session", "application_fee",
               "express", "platform", "embedded", "bulk_onboarding", "light_account", "unified_account",
               "capability_activation", "connected_account", "oauth", "standard_oauth", "pricing_group", "account_group",
               "controlling_platform", "w8_w9", "tax_reporting_config", "sharded_onboarding", "recipient", "directify"],
    },
    {
        "id": "money", "name": "Money management & treasury",
        "blurb": "Financial accounts and addresses, inbound and outbound money movement, bill pay, spend management and banking.",
        "kw": ["treasury", "financial_account", "financial_address", "money_management", "banking", "inbound_transfer",
               "inbound_mandate", "inbound_flow", "outbound", "received_flow", "received_debit", "fa", "bill_pay",
               "spend_management", "spending_mandate", "funding", "open_banking", "paper_check", "us_paper_check",
               "verification_of_payee", "financial_service", "financial_partner", "add_funds", "gb_bank_account",
               "payout_link", "payout_intent", "ozone", "transaction", "financial_connection", "bank_connection"],
    },
    {
        "id": "issuing", "name": "Issuing & cards",
        "blurb": "Issuing cards and cardholders, card programs, rewards and Stripe's own managed card.",
        "kw": ["issuing", "stripe_card", "managed_charge_card", "cardholder", "card_program", "issuing_reward", "card"],
    },
    {
        "id": "capital", "name": "Capital & financing",
        "blurb": "Stripe Capital offers, loans, cash advances and financing transactions.",
        "kw": ["capital", "financing", "flex_loan", "cash_advance", "connect_financing", "fortuna", "loan"],
    },
    {
        "id": "tax", "name": "Tax",
        "blurb": "Stripe Tax registrations, calculations, rates and codes, tax reporting and forms, and third-party tax integrations.",
        "kw": ["tax", "tax_product", "tax_reporting", "tax_form", "global_tax_reporting", "nta_corporate_number", "vat", "1099"],
    },
    {
        "id": "terminal", "name": "Terminal",
        "blurb": "In-person payments: readers, locations, configurations and hardware orders.",
        "kw": ["terminal", "reader", "location", "hardware"],
    },
    {
        "id": "identity", "name": "Identity & compliance",
        "blurb": "Stripe Identity, verification and requirements, persons, compliance surveys and documents.",
        "kw": ["identity", "gelato", "verification", "person", "aadhaar", "myinfo", "compliance", "risa",
               "cdd", "info_request", "requirement", "pci", "legal_entit", "stripe_verified", "singapore_cdd",
               "japan_address", "mexico", "mexican", "address", "business_intent", "kyc", "underwriting"],
    },
    {
        "id": "reporting", "name": "Reporting & data",
        "blurb": "Reports and report runs, Sigma and Data Pipeline, charts and metrics, revenue recognition, accounting and exports.",
        "kw": ["report", "sigma", "data", "stripe_data_pipeline", "chart", "metric", "analytics", "scheduled_quer",
               "query", "quer", "export", "revenue_recognition", "revenue_reporting", "accounting", "reconciliation",
               "recon", "financial_reporting", "intelligence", "shareable_metric", "earnings_chart",
               "data_portability", "insight", "managed_report", "explorer", "studio", "flow_search", "search_list", "sync",
               "ytd"],
    },
    {
        "id": "developers", "name": "Developers & apps",
        "blurb": "API keys, webhooks and event destinations, request logs, Workbench, sandboxes, test helpers, the CLI and Stripe Apps.",
        "kw": ["webhook", "event", "request_log", "log", "api_key", "apikey", "workbench", "stripecli", "test_helper",
               "sandbox", "app", "applications", "developer", "console", "mcp", "error_group", "api_request",
               "integration", "integ_hlth", "health_alert", "doc", "version", "api_enum", "automation", "workflow",
               "script", "stax", "llama", "agent", "feature_flag", "experiment", "gate", "test_data", "sdk",
               "durable_flow", "fabric", "custom_object", "custom_column", "compartment", "event_destination", "client_application",
               "custom_domain", "domain_verifier", "data_api"],
    },
    {
        "id": "account", "name": "Account & settings",
        "blurb": "Your business profile and settings, onboarding and activation, plans and support, notifications, emails and approvals.",
        "kw": ["account", "setting", "profile", "business", "onboarding", "communication", "notification", "email",
               "brand", "close_own_account", "live_mode_trial", "paid_support", "support", "controlled_content",
               "lifecycle_management", "approval", "merchant", "startup", "workspace", "organization", "mhns",
               "health", "activation", "plans_and_fee", "nickname", "locale", "notice", "task", "preference",
               "marketing_consent", "repricing", "volume_limit", "conversation", "question", "feedback"],
    },
    {
        "id": "team", "name": "Team & security",
        "blurb": "Users, roles and permissions, invitations, SSO/SAML, sign-in, two-factor and account recovery.",
        "kw": ["user", "current_user", "iam", "role", "saml", "scim", "session", "login", "auth_challenge",
               "account_security", "two_factor", "tfa", "advanced_authentication", "invite", "invitation",
               "team", "user_device", "account_recovery", "recover", "permission", "otp", "password", "anomaly"],
    },
    {
        "id": "more", "name": "More Stripe products",
        "blurb": "Climate, crypto, Atlas, ads and growth tools, Tailor and the other smaller products the Dashboard hosts.",
        "kw": ["climate", "crypto", "atlas", "ads", "tailor", "growth_studio", "revenue_studio", "startup_partner",
               "enterprise_project", "monetization", "marketing", "emerald", "scale", "commercial_milestone"],
    },
    {
        "id": "internals", "name": "Dashboard internals",
        "blurb": "The Dashboard's own plumbing: layout and module state, search, telemetry, feature gates, the generic gateway endpoints and third-party hosts.",
        "kw": [],
    },
]
AREA_BY_ID = {a["id"]: a for a in AREAS}
AREA_ORDER = {a["id"]: i for i, a in enumerate(AREAS)}

# Tokens that say nothing about the product (verbs, transport words, ids).
NOISE = {
    "v1", "v2", "v3", "ajax", "appm", "graphql", "multiregion", "onlinelz", "api", "inline", "list", "retrieve",
    "get", "create", "update", "delete", "search", "query", "mutation", "schema", "count", "counts", "by", "for",
    "with", "and", "the", "of", "to", "in", "on", "all", "new", "set", "add", "remove", "cancel", "activate",
    "deactivate", "submit", "confirm", "routing", "secondary", "lazy", "polling", "batch", "bulk", "page",
    "index", "internal", "fetch", "load", "use", "do", "is", "has", "my", "own", "com", "stripe", "pub", "manage",
}

# Gateway Java packages whose names describe a team, not a product: rely on
# the root field and operation name instead.
OPAQUE_PACKAGES = {"fabric", "user_facing_functionality", "dashplat", "compartments", "compartments_graph",
                   "stax_playground", "stax_ruby_playground", "llama_factory", "ruby_llama_factory",
                   "cia_canary_rb", "acf_hzn_test", "security_demo_horizon", "selsysdevproductivity",
                   "experience_engine", "user_level_experiment", "commerce", "transactions", "adjustments",
                   "features", "rewards", "inspect", "ep_grpc_srv", "integration_data"}

INTERNAL_HINTS = ("layout", "module_state", "bento", "rank_dynamic", "camo", "client_init_error", "csp", "coop",
                  "envelope", "store", "preloaded", "route_validator", "dashboard_search", "app_view",
                  "custom_section", "shadow_config", "greeting", "session_switch", "deploy_status")

CAMEL_RE = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+")
PKG_RE = re.compile(r"com\.stripe\.([a-z0-9_]+)")
VERB_RE = re.compile(
    r"^(?:v[123])?(?:Secondary)?(?:RoutingOf)?(?:Routing)?"
    r"(?:List|Retrieve|Get|Create|Update|Delete|Search|Cancel|Activate|Deactivate|Archive|Unarchive|Expire|"
    r"Confirm|Acknowledge|Approve|Reject|Submit|Add|Remove|Set|Send|Resend|Enable|Disable|Validate|Compute|"
    r"Count|Preview|Fetch|Query|Close|Open|Start|Stop|Finalize|Void|Pay|Refund|Capture|Upsert|Patch|Mark|"
    r"Generate|Request|Accept|Decline|Revoke|Rotate|Test|Run|Publish|Unpublish|Duplicate|Restore|Reset|"
    r"Attach|Detach|Link|Unlink|Verify|Resolve|Dismiss|Schedule|Trigger|Process|Export|Import|Upload|"
    r"Download|Lookup|Check|Calculate|Simulate|Reopen|Release|Hold|Pause|Resume|Apply|Invite|Assign)+(?=[A-Z])"
)


def camel_tokens(s: str) -> list[str]:
    return [t.lower() for t in CAMEL_RE.findall(s or "")]


def snake_tokens(s: str) -> list[str]:
    return [t for t in re.split(r"[^a-z0-9]+", (s or "").lower()) if t]


def fold(word: str) -> str:
    """Crude singular for resource keys: 'payouts'→'payout', 'policies'→'policy'."""
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith(("xes", "ches", "shes", "sses")):
        return word[:-2]
    if word.endswith(("ss", "us", "is", "as", "os", "ics")):
        return word
    if word.endswith("s") and len(word) > 3 and not word.endswith("_s"):
        return word[:-1]
    return word


def _bag(tokens: list[str]) -> str:
    return "_" + "_".join(t for t in tokens if t and t not in NOISE) + "_"


def _hits(bag: str, kw: str) -> bool:
    if kw.endswith("$"):
        return ("_" + kw[:-1] + "_") in bag
    return ("_" + kw) in bag


def _score(bags: list[tuple[str, float]]) -> tuple[str, float]:
    best, best_s = "internals", 0.0
    for area in AREAS:
        s = 0.0
        for bag, w in bags:
            for kw in area["kw"]:
                if _hits(bag, kw):
                    # longer keywords are more specific: weight by length
                    s += w * (1.0 + min(len(kw), 20) / 10.0)
        if s > best_s:
            best, best_s = area["id"], s
    return best, best_s


def rest_segments(path: str) -> list[str]:
    segs = [p for p in path.split("?")[0].split("/") if p]
    if segs and segs[0] in ("v1", "ajax", "appm"):
        segs = segs[1:]
    return segs


def umbrellas(endpoints: list[dict]) -> set[str]:
    """REST namespaces to split one level deeper: big, and mostly addressed by
    a literal second segment rather than an id (`/v1/terminal/readers` yes,
    `/v1/customers/{customer}` no). Measured from the data, not listed."""
    total, literal = Counter(), Counter()
    for e in endpoints:
        if e["t"] not in ("v1", "ajax", "appm"):
            continue
        segs = rest_segments(e["p"])
        if not segs:
            continue
        total[segs[0]] += 1
        if len(segs) > 1 and not segs[1].startswith("{"):
            literal[segs[0]] += 1
    return {s for s, n in total.items() if n >= 12 and literal[s] / n >= 0.6}


def _gw_fields(e: dict) -> list[str]:
    fields = []
    if e.get("gw"):
        fields += [f.strip() for f in re.split(r"[,×]", e["gw"]) if f.strip() and not f.strip().isdigit()]
    for u in e.get("usedBy") or []:
        if u.get("field") and u["field"] not in fields:
            fields.append(u["field"])
    return [re.sub(r"\s.*$", "", f) for f in fields]


def _gw_noun(field: str) -> str:
    stem = re.sub(r"^(v[123]|inline|ajax)", "", field)
    stem = VERB_RE.sub("", "v" + stem if field.startswith("v") else stem) if stem else ""
    stem = re.sub(r"^v", "", stem) if stem[:1] == "v" and stem[1:2].isupper() else stem
    toks = [t for t in camel_tokens(stem) if t not in NOISE]
    return "_".join(toks)


PLAYGROUND_PACKAGES = {"stax_playground", "stax_ruby_playground", "llama_factory", "ruby_llama_factory",
                       "cia_canary_rb", "acf_hzn_test", "security_demo_horizon", "selsysdevproductivity"}
# meta-namespaces: their name says where in the Dashboard, not what product —
# classify by what is inside them
META_HEADS = {"legacy_graphql", "dashboard", "settings", "developers", "charts", "bulk_action", "test_helpers",
              "profiles", "accdash", "alert"}
MIN_RESOURCE = 3  # smaller resources fold into their namespace / package


def classify(endpoints: list[dict]) -> list[tuple[str, str]]:
    """Return [(areaId, resourceKey)] parallel to `endpoints`."""
    umb = umbrellas(endpoints)
    out: list[list[str] | None] = [None] * len(endpoints)
    parent: dict[int, str] = {}  # fallback key when a resource is too small
    rest_keys_by_area: dict[str, Counter] = defaultdict(Counter)

    # pass 1: REST + other hosts
    for i, e in enumerate(endpoints):
        if e["t"] == "gateway":
            continue
        segs = [s for s in rest_segments(e["p"]) if not s.startswith("{")]
        low = e["p"].lower()
        if e["t"] == "other":
            if not segs or any(h in low for h in INTERNAL_HINTS) or re.match(r"^/(\d|[a-z]$|api/\d)", e["p"]) \
                    or "/sdk/" in low:
                out[i] = ["internals", "telemetry" if segs else "root"]
                continue
        if not segs:
            out[i] = ["internals", "root"]
            continue
        head = segs[0]
        key = head + "/" + segs[1] if head in umb and len(segs) > 1 else head
        parent[i] = head
        if any(h in low for h in INTERNAL_HINTS):
            out[i] = ["internals", key]
            continue
        sub = snake_tokens(segs[1]) if len(segs) > 1 else []
        deeper = [t for s in segs[2:4] for t in snake_tokens(s)]
        op = camel_tokens(e.get("op") or "")
        if head in META_HEADS:
            bags = [(_bag(sub), 3.0), (_bag(deeper), 1.0), (_bag(op), 1.0), (_bag(snake_tokens(head)), 0.3)]
        else:
            bags = [(_bag(snake_tokens(head)), 4.0), (_bag(sub), 1.2), (_bag(deeper), 0.6), (_bag(op), 0.4)]
        area, _ = _score(bags)
        if head == "connect":
            area = "connect"
        out[i] = [area, key]
        rest_keys_by_area[area][fold(key.split("/")[-1])] += 1
        rest_keys_by_area[area][fold(head)] += 1

    # pass 2: gateway — package, root fields, op name
    for i, e in enumerate(endpoints):
        if e["t"] != "gateway":
            continue
        name = e["p"].split("name=")[-1] if "name=" in e["p"] else ""
        if not name:
            out[i] = ["internals", "gateway"]
            continue
        fields = _gw_fields(e)
        m = PKG_RE.search(e.get("sig1") or "")
        pkg = m.group(1) if m else ""
        if pkg in PLAYGROUND_PACKAGES:
            out[i] = ["internals", "playground"]
            continue
        ftoks = []
        for f in fields[:3]:
            ftoks += camel_tokens(re.sub(r"^(v[123]|inline|ajax)", "", f))
        bags = [(_bag(ftoks), 2.0), (_bag(camel_tokens(name)), 1.0)]
        if pkg and pkg not in OPAQUE_PACKAGES:
            bags.append((_bag(snake_tokens(pkg)), 3.0))
        area, _ = _score(bags)
        nl = "_".join(camel_tokens(name))
        if any(h in nl for h in ("shadow_config", "greeting", "test_subscription", "fake")):
            area = "internals"
        noun = fold(_gw_noun(fields[0])) if fields else ""
        rk = rest_keys_by_area.get(area, Counter())
        if noun and noun in rk:
            key = noun
        elif noun and noun.split("_")[-1] in rk and len(noun.split("_")) <= 2:
            key = noun.split("_")[-1]
        else:
            key = noun or "_".join(t for t in camel_tokens(name) if t not in NOISE) or "gateway"
        parent[i] = pkg if pkg and pkg not in OPAQUE_PACKAGES else "other"
        out[i] = [area, key]

    # fold resources too small to be worth a heading into their parent
    # (namespace for REST, Java package for gateway), twice: a fold can
    # itself land in a small parent, which then folds to "other".
    for _ in range(2):
        size = Counter((o[0], o[1]) for o in out if o)
        for i, o in enumerate(out):
            if o and size[(o[0], o[1])] < MIN_RESOURCE and o[1] != "playground":
                pk = parent.get(i)
                o[1] = pk if pk and pk != o[1] else "other"
                parent[i] = "other"
    # merge plural/singular twins: 'financial_account' + 'financial_accounts'.
    # The display label keeps the spelling the routes actually use most.
    spelled: dict[str, Counter] = defaultdict(Counter)
    for o in out:
        if o:
            raw = o[1]
            parts = raw.split("/")
            parts[-1] = fold(parts[-1])
            o[1] = "/".join(parts)
            spelled[o[1]][raw] += 1
    LABELS.clear()
    for key, c in spelled.items():
        LABELS[key] = resource_label(c.most_common(1)[0][0])
    return [(o[0], o[1]) if o else ("internals", "misc") for o in out]


LABELS: dict[str, str] = {}  # resource key → display label, filled by classify()


ACRONYMS = {"api", "fx", "sso", "saml", "scim", "iam", "pci", "lpm", "ach", "us", "gb", "vat", "kyc", "pdf",
            "csv", "sql", "ui", "url", "ip", "oauth", "mcp", "cli", "otp", "tfa", "v2", "v1", "sdk", "fa", "ai",
            "cdd", "w8", "w9", "1099", "1099k", "mhns", "udap", "cdad", "ytd", "nta", "smor", "cbmp", "mma",
            "acp", "mcs", "le", "gl", "sbfe", "rcpt", "fr", "mm"}
# words whose house spelling isn't plain upper-casing
WORD_FORMS = {"graphql": "GraphQL", "oauth": "OAuth", "vtwo": "v2", "integ": "integration",
              "hlth": "health", "srv": "service", "apikeys": "API keys"}


def resource_label(key: str) -> str:
    """'terminal/readers' → 'Terminal › Readers'; 'payment_intents' → 'Payment intents'."""
    if key == "other":
        return "Other"
    if key == "playground":
        return "Test & playground schemas"
    parts = key.split("/")
    pretty = []
    for p in parts:
        p = p.replace("-", "_").strip("_")
        p = p.replace("version_two", "v2")
        words = [WORD_FORMS.get(w) or (w.upper() if w in ACRONYMS else w) for w in p.split("_") if w]
        if not words:
            continue
        s = " ".join(words)
        pretty.append(s[:1].upper() + s[1:])
    return " › ".join(pretty) or key
