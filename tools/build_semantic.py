#!/usr/bin/env python3
"""Build the agent-suite semantic index (BM25F sparse vectors) for natural-language route search.

Input: agent-suite/data/catalog.jsonl — the full, already-scrubbed catalog records.
Output: agent-suite/data/sem.json — a compact sparse-vector database:

  docs   [{id: route id, tf: {token: weighted term frequency}}]  one per route,
         field-weighted and per-field length-normalized at build time, so query
         scoring is a plain dict lookup per (doc, term)
  df     {token: document frequency} -> idf at query time
  syn    the synonym map (curated here, validated against the corpus, shipped as data)
  meta   field weights, normalization params, stats

Tokenizer: path segments + camel/snake case splits; single-character and pure-digit
tokens dropped. Every field's text comes from the scrubbed catalog, so the output is
re-scrubbed (belt and braces) and passed through the scrub gate before it is trusted.

Deterministic: dict order follows field-then-scan order, JSON is stable, a clean
rebuild is byte-identical (test_build asserts the shape; checksums proved it).

Run:  python3 -I tools/build_semantic.py     (after tools/build_agent_suite.py)
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_portal as bp  # scrub + gate, shared with the portal build

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "agent-suite" / "data"
SRC = DATA / "catalog.jsonl"
OUT = DATA / "sem.json"

# -- tokenizer ---------------------------------------------------------------

CAMEL_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])|_+")
SEP_RE = re.compile(r"[/{}._\-?&=:;,()\[\]]+")
IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?=[:\s])")
DROP_HOST_TLDS = {"com", "io", "net", "org"}


def words(text: str) -> list[str]:
    """Split one text blob into lowercase word tokens."""
    out: list[str] = []
    for chunk in SEP_RE.split(text or ""):
        if not chunk:
            continue
        for part in CAMEL_RE.split(chunk):
            p = part.strip().lower()
            if len(p) >= 2 and not p.isdigit():
                out.append(p)
    return out


def shape_words(shape: str, cap: int = 40) -> list[str]:
    """Field names from a returns-shape string ({id: str, data: [map]{…}})."""
    out: list[str] = []
    for m in IDENT_RE.finditer(shape or ""):
        w = m.group(0).lower()
        if len(w) >= 2 and not w.isdigit() and w not in out:
            out.append(w)
        if len(out) >= cap:
            break
    return out


# -- fields -------------------------------------------------------------------
# name -> (weight, b) — how much a field's match counts, and how hard its length
# is normalized (paths barely: a long path is not a worse path).
FIELDS: list[tuple[str, float, float]] = [
    ("path", 3.0, 0.40),
    ("ops", 2.0, 0.75),    # gateway op + dashboard op names (intent-bearing)
    ("fields", 1.5, 0.75), # root fields (gateway id + manage field)
    ("group", 1.2, 0.75),
    ("params", 1.2, 0.75), # param names (REST rows only; gateway rows carry headers)
    ("shape", 1.0, 0.75),  # response field names — 'which route returns X'
    ("host", 0.8, 0.75),
    ("kind", 0.5, 0.75),
    ("method", 0.5, 0.75),
]


def doc_text(rec: dict) -> dict[str, list[str]]:
    """The per-field token lists for one catalog record."""
    f: dict[str, list[str]] = {name: [] for name, _, _ in FIELDS}
    f["path"] += words(rec["p"])
    f["method"] += [rec["m"].lower()]
    f["group"] += words(rec.get("group") or "")
    f["kind"] += words(rec.get("kind") or "")
    f["ops"] += words(rec.get("gwop") or "") + words(rec.get("dashop") or "")
    f["fields"] += words(rec.get("gwid") or "") + words(rec.get("manageField") or "")
    if rec.get("t") != "gateway":  # gateway params rows are header recipes, not params
        for rows in (rec.get("params") or [], rec.get("optional") or []):
            for row in rows:
                if row and row[0]:
                    f["params"] += words(row[0])
    for ret in rec.get("returns") or []:
        f["shape"] += shape_words(ret.get("shape") or "")
    if rec.get("host"):
        f["host"] += [w for w in words(rec["host"]) if w not in DROP_HOST_TLDS]
    return f


# -- the synonym map -----------------------------------------------------------
# User-word -> corpus words. CURATED: every key and target must exist in the corpus
# vocabulary (df >= 3) — the build asserts it and warns loudly on drift. Decay at
# query time (0.7) keeps expansions from overwhelming exact matches.

SYNONYMS: dict[str, list[str]] = {
    # disputes
    "chargeback": ["dispute"], "disputed": ["dispute"], "dispute": ["chargeback", "dispute"],
    "evidence": ["dispute", "evidence"],
    # money movement
    "payouts": ["payout"], "pay": ["payment", "payout"],
    "money": ["payout", "balance", "transfer"], "settlement": ["settlement", "payout", "balance"],
    "transfer": ["transfer"], "withdraw": ["payout", "bank"],
    # compliance
    "kyc": ["verification", "identity"], "verification": ["identity", "verification"],
    "identity": ["verification", "identity"], "onboard": ["onboarding"],
    "taxes": ["tax"], "vat": ["tax"], "w8": ["w8", "tax"], "w9": ["w9", "tax"],
    "sanction": ["sigma", "merchant"],  # the surface is /v1/sigma/is_merchant_sanctioned
    # fraud / risk
    "fraud": ["radar", "fraud"], "risk": ["risk", "radar"], "block": ["radar", "rule", "block"],
    # people
    "team": ["user", "member"], "staff": ["user", "member"], "teammate": ["user", "member"],
    "employee": ["user", "member"], "permission": ["permission", "role"],
    # surface words
    "login": ["session", "login"], "signin": ["session", "login"],
    "notification": ["email", "notification"], "webhook": ["event", "webhook"],
    "receipt": ["invoice", "receipt"], "bill": ["billing", "invoice"],
    "subscribe": ["subscription"], "billing": ["billing"],
    "price": ["price", "pricing"], "discount": ["coupon", "discount"],
    "promo": ["promo", "coupon"], "giftcard": ["gift", "card"],
    "fx": ["fx", "currency"], "exchange": ["currency", "exchange"],
    "report": ["reporting", "sigma", "export"], "export": ["report", "export"],
    "download": ["export", "report"], "analytics": ["sigma", "reporting", "analytics"],
    "secret": ["key", "secret", "token"], "token": ["token", "secret"],
    "setting": ["settings", "config"], "configure": ["config", "settings"],
    "setup": ["config", "onboarding", "settings"],
    "hardware": ["hardware", "terminal"], "reader": ["hardware", "terminal"],
    "screening": ["verification", "identity"],
    # verbs (match op-name vocab: retrieve/create/list/update/delete)
    "find": ["search", "retrieve", "list", "get"], "show": ["retrieve", "list", "get"],
    "get": ["retrieve", "list"], "add": ["create", "add"], "new": ["create"],
    "make": ["create"], "edit": ["update", "settings"], "change": ["update"],
    "remove": ["delete"], "cancel": ["cancel", "delete"], "view": ["retrieve", "get"],
    "enable": ["update", "config"], "disable": ["update", "config"],
    "turn": ["update", "config"],
    # Stripe expires keys/sessions rather than deleting them: delete-intent
    # queries must also rank the expire-token routes
    "delete": ["delete", "expire"],
}

# Hard redirects: the user word is DROPPED and replaced by its targets. For words
# whose literal corpus presence is a different thing than the intent ('paid' is
# the paid_support plan surface, not getting paid; 'see' matches the Dashboard's
# should_see_* feature-flag routes) — expansion-only would keep losing to the
# literal token's rarity-boosted idf.
REPLACEMENTS: dict[str, list[str]] = {
    "paid": ["payout"],
    "see": ["retrieve", "list", "get"],
    # 'recent' literally matches the Dashboard's recent_* feature-flag routes;
    # the intent is just "list" — 'latest' over-attracts to latest-named routes
    "recent": ["list"],
}

# Two-word phrases → tokens. Some concepts are spelled as two plain words by
# users but as one token in the corpus ('two factor' vs the 2fa/webauthn surface,
# whose 'two'/'factor' halves sit below the df>=3 idf floor and score nothing).
# Applied to consecutive query tokens only; targets validated like synonyms.
PHRASES: dict[str, list[str]] = {
    "two factor": ["2fa", "webauthn"],
    "log in": ["login", "session"],
    "sign in": ["login", "session"],
    # Stripe's word is "case"; the literal token 'ticket' is the add-funds
    # (top-up) surface and outranked /ajax/support/create_case for this intent
    "support ticket": ["support", "case"],
}

# free function words stripped at query time (df-checked: 'all' and 'the' appear
# as real path segments a few dozen times, but as *user intent* they are noise —
# 'list all payouts' should score payouts routes, not every path containing /all/)
STOPWORDS = {"the", "a", "an", "of", "to", "in", "on", "for", "is", "are", "was",
             "were", "be", "been", "i", "me", "my", "we", "our", "you", "your",
             "it", "its", "this", "that", "these", "those", "there", "here",
             "what", "which", "who", "when", "where", "why", "how", "do", "does",
             "did", "can", "could", "should", "would", "will", "shall", "with",
             "from", "by", "at", "as", "and", "or", "not", "no", "all", "any",
             "some", "such", "than", "then", "so", "if", "but"}


def main() -> int:
    if not SRC.exists():
        print("no catalog: run tools/build_agent_suite.py first", file=sys.stderr)
        return 1

    records = [json.loads(line) for line in SRC.read_text(encoding="utf-8").splitlines()]
    print(f"semantic: {len(records)} catalog records")

    # pass 1: tokenize raw, compute raw df, and build the plural fold map from
    # the corpus itself: plural -> singular ONLY where the singular is the more
    # common form ('payouts'→'payout', 'webhooks'→'webhook'; never
    # 'settings'→'setting' or 'events'→'event', whose plurals dominate). The
    # same map is applied at index time here and at query time in the server,
    # so docs and queries live in one token space — the mismatch was the bug
    # that kept GET /v1/payouts and /settings/webhooks out of their own results.
    texts = [doc_text(r) for r in records]
    raw_df: dict[str, int] = {}
    for t in texts:
        for name, _, _ in FIELDS:
            for w in t[name]:
                raw_df[w] = raw_df.get(w, 0) + 1
    fold: dict[str, str] = {}
    for tok, n in raw_df.items():
        if tok.endswith("s") and len(tok) > 3:
            sing = tok[:-1]
            if raw_df.get(sing, 0) > n:
                fold[tok] = sing
    print(f"fold map: {len(fold)} plural→singular folds from the corpus")

    counts: list[dict[str, dict[str, int]]] = []
    for f in texts:
        per_field: dict[str, dict[str, int]] = {}
        for name, _, _ in FIELDS:
            tf: dict[str, int] = {}
            for w in f[name]:
                w = fold.get(w, w)
                tf[w] = tf.get(w, 0) + 1
            per_field[name] = tf
        counts.append(per_field)
    avg_len = {
        name: (sum(sum(c[name].values()) for c in counts) / len(texts)) or 1.0
        for name, _, _ in FIELDS
    }
    # pass 2: fused weighted tf, per-field length-normalized
    docs = []
    df: dict[str, int] = {}
    for rec, per_field in zip(records, counts):
        tf_fused: dict[str, float] = {}
        for name, w, b in FIELDS:
            flen = sum(per_field[name].values())
            if not flen:
                continue
            norm = 1.0 - b + b * (flen / avg_len[name])
            for tok, n in per_field[name].items():
                tf_fused[tok] = round(tf_fused.get(tok, 0.0) + w * n / norm, 4)
        docs.append({"id": rec["id"], "tf": tf_fused})
        for tok in tf_fused:
            df[tok] = df.get(tok, 0) + 1

    # validate the synonym map: keys are user words (corpus presence optional);
    # targets must be real corpus tokens (df >= 3) or the expansion is noise.
    warned = 0
    for key, targets in SYNONYMS.items():
        off = [t for t in targets if df.get(t, 0) < 3]
        if off:
            raise SystemExit(
                f"synonym {key!r} -> off-corpus targets {off}: remove them "
                f"(targets must be real route vocabulary)")
        if df.get(key, 0) < 3:
            warned += 1  # a user word with no corpus presence: expansion-only, fine
    for key, targets in REPLACEMENTS.items():
        off = [t for t in targets if df.get(t, 0) < 3]
        if off:
            raise SystemExit(f"replacement {key!r} -> off-corpus targets {off}")
    for key, targets in PHRASES.items():
        off = [t for t in targets if df.get(t, 0) < 3]
        if off:
            raise SystemExit(f"phrase {key!r} -> off-corpus targets {off}")
    print(f"synonym map: {len(SYNONYMS)} entries, {warned} expansion-only keys; "
          f"{len(REPLACEMENTS)} hard redirects; {len(PHRASES)} phrases")

    sem = bp.scrub_obj({
        "meta": {
            "docs": len(docs),
            "vocab": len(df),
            "fields": [{"name": n, "w": w, "b": b} for n, w, b in FIELDS],
            "k1": 1.2,
            "decay": 0.7,
            "buildUtc": "2026-12-12",
            "source": "agent-suite/data/catalog.jsonl (scrubbed, gated)",
        },
        "df": df,
        "syn": SYNONYMS,
        "repl": REPLACEMENTS,
        "phrases": PHRASES,
        "fold": fold,
        "stop": sorted(STOPWORDS),  # a list: JSON has no set literal
        "docs": docs,
    })
    text = json.dumps(sem, ensure_ascii=True, separators=(", ", ": "))
    hits = bp.gate_text(text, str(OUT))  # before writing: a leak leaves the old file
    if hits:
        for h in hits[:20]:
            print("LEAK:", h)
        raise SystemExit(f"SCRUB GATE FAILED: {len(hits)} leaks in {OUT}; not written")
    tmp = OUT.with_suffix(".json.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, OUT)
    print(f"sem.json: {len(docs)} docs, {len(df)} vocab tokens, "
          f"{OUT.stat().st_size / 1e6:.1f} MB — scrub gate clean")
    return 0


if __name__ == "__main__":
    sys.exit(main())
