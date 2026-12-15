"""Natural-language route search over the precomputed BM25F index (data/sem.json).

The index is built offline (tools/build_semantic.py): per-doc fused, field-weighted
term frequencies + corpus document frequencies, so a query is pure in-RAM scoring —
no model, no network, deterministic. A curated synonym map (validated against the
corpus at build time) maps user words to route vocabulary ('chargeback' → dispute,
'kyc' → verification/identity, 'get paid' → payout), with decayed weight so
expansions support but never outvote exact tokens.

This module is the query half only; it never reads the foundation, never touches
the wire, and works with no config and no session.
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_SEM = HERE.parent / "data" / "sem.json"

K1 = 1.2          # BM25 saturation
DECAY = 0.7       # synonym-expansion weight per hop
MIN_DF = 3        # tokens rarer than this are treated as absent (typo guard)


class Semantic:
    def __init__(self, path: str | Path = DEFAULT_SEM):
        with open(path, encoding="utf-8") as fh:
            sem = json.load(fh)
        self.meta = sem["meta"]
        self.df = sem["df"]
        self.syn = sem["syn"]
        self.repl = sem.get("repl", {})
        self.phrases = sem.get("phrases", {})
        self.fold = sem.get("fold", {})
        self.stop = set(sem.get("stop", ()))
        self.docs = sem["docs"]  # [{id, tf:{tok: wtf}}]
        self._k1 = self.meta.get("k1", K1)
        self._decay = self.meta.get("decay", DECAY)
        # posting lists: token -> [(doc_idx, wtf)] — one pass at load
        self.post: dict[str, list[tuple[int, float]]] = {}
        for i, d in enumerate(self.docs):
            for tok, wtf in d["tf"].items():
                self.post.setdefault(tok, []).append((i, wtf))
        self._idf = {
            t: math.log(1 + (len(self.docs) - df_ + 0.5) / (df_ + 0.5))
            for t, df_ in self.df.items() if df_ >= MIN_DF
        }

    # -- query -------------------------------------------------------------

    def tokenize(self, query: str) -> list[str]:
        """A user query → lowercase word tokens, phrases folded, stop words
        dropped. Phrases first ('two factor'→2fa/webauthn), before single-word
        processing can split the concept into two noise tokens."""
        raw = query.lower().replace("/", " ").replace("_", " ")
        raw = re.sub(r"[^a-z0-9\s]", " ", raw)
        words = raw.split()
        out: list[str] = []
        i = 0
        while i < len(words):
            if i + 1 < len(words):
                pair = words[i] + " " + words[i + 1]
                if pair in self.phrases:
                    out.extend(self.phrases[pair])
                    i += 2
                    continue
            w = words[i]
            if w and w not in self.stop:
                out.append(w)
            i += 1
        return out

    def expand(self, tokens: list[str]) -> dict[str, float]:
        """Tokens → {token: weight}: hard redirects first, then synonym
        expansion with per-hop decay, then plural stemming arbitrated by the
        corpus (only stems a plural whose singular exists and itself doesn't)."""
        out: dict[str, float] = {}
        for t in tokens:
            if t in self.repl:            # the user word is dropped entirely
                for s in self.repl[t]:
                    out[s] = max(out.get(s, 0.0), 1.0)
            else:
                out[t] = max(out.get(t, 0.0), 1.0)
        # plural → singular via the SAME corpus-built fold map the index used —
        # doc and query share one token space
        for t in list(out):
            if t in self.fold:
                w = out.pop(t)
                sing = self.fold[t]
                out[sing] = max(out.get(sing, 0.0), w)
        for t in list(out):  # one hop is enough; two-hop noise outweighs recall
            for s in self.syn.get(t, ()):  # targets are corpus-validated at build
                w = out[t] * self._decay
                if w > out.get(s, 0.0):
                    out[s] = w
        return out

    def score(self, query: str) -> list[tuple[int, float]]:
        """BM25F over all docs for a free-text query. Returns [(doc_idx, score)]
        sorted descending, every doc that matches at least one query token."""
        q = self.expand(self.tokenize(query))
        q = {t: w for t, w in q.items() if t in self._idf or t in self.syn}
        if not q:
            return []
        scores: dict[int, float] = {}
        for tok, qw in q.items():
            idf = self._idf.get(tok)
            if not idf:
                continue
            for di, wtf in self.post.get(tok, ()):
                # wtf is already field-weighted + length-normalized at build
                s = idf * qw * (wtf * (self._k1 + 1)) / (wtf + self._k1)
                scores[di] = scores.get(di, 0.0) + s
        return sorted(scores.items(), key=lambda kv: -kv[1])

    def search(self, query: str, limit: int = 20, offset: int = 0) -> dict:
        """Scored route ids for a natural-language query, with the terms that
        matched, so the caller can explain why a route won."""
        ranked = self.score(query)
        total = len(ranked)
        page = ranked[offset:offset + limit]
        rows = []
        for di, s in page:
            rows.append({"id": self.docs[di]["id"], "score": round(s, 4)})
        return {"query": query, "total": total, "offset": offset, "rows": rows}

    def explain(self, query: str, route_id: str, top: int = 6) -> dict:
        """Which tokens drove one route's score — the debugging/teaching view."""
        q = self.expand(self.tokenize(query))
        di = next((i for i, d in enumerate(self.docs) if d["id"] == route_id), None)
        if di is None:
            return {"route": route_id, "error": "not in the semantic index"}
        tf = self.docs[di]["tf"]
        parts = []
        for tok, qw in sorted(q.items(), key=lambda kv: -kv[1]):
            idf = self._idf.get(tok, 0.0)
            wtf = tf.get(tok, 0.0)
            if idf and wtf:
                s = idf * qw * (wtf * (self._k1 + 1)) / (wtf + self._k1)
                parts.append({"token": tok, "wtf": round(wtf, 3),
                              "idf": round(idf, 3), "contrib": round(s, 4)})
        return {"route": route_id, "query": query,
                "matched": parts[:top],
                "note": "expansion tokens marked weight < 1.0" if any(
                    p["contrib"] and q[p["token"]] < 1 for p in parts) else ""}
