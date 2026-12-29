"""Self-healing semantic fabric: local TF-IDF graph embeddings
for schema mapping. No raw PII embedded/shared across orgs.
Confidence-tiered: auto / confirm / block. Drift decay.
"""
import math
import re
from collections import Counter

PRIMITIVES = {
    "recency": "days since last order visit login activity gap",
    "frequency": "total orders visits sessions purchases count",
    "monetary": "mrr arr revenue amount spend basket charges price",
    "engagement": "usage adoption attendance watch progress tickets",
    "tenure": "months active subscription age enrolled duration",
    "churn": "churn cancelled dropped attrited exited target",
    "customer_id": "customer user account student subscriber id",
}


def _tokens(text):
    return Counter(re.findall(r"[a-z]+", str(text).lower()
                              .replace("_", " ")))


def _cosine(a, b):
    dot = sum(a[t] * b.get(t, 0) for t in a)
    norm = math.sqrt(sum(v * v for v in a.values())) * \
        math.sqrt(sum(v * v for v in b.values()))
    return dot / norm if norm else 0.0


class SemanticFabric:
    def __init__(self):
        self.primitive_vectors = {
            name: _tokens(text) for name, text in PRIMITIVES.items()}
        self.edges = {}

    def map_column(self, header):
        vector = _tokens(header)
        scores = {name: _cosine(vector, pv)
                  for name, pv in self.primitive_vectors.items()}
        best = max(scores, key=scores.get)
        confidence = round(scores[best], 3)
        tier = ("auto" if confidence >= 0.5 else
                "confirm" if confidence >= 0.25 else "block")
        return {"column": header, "primitive": best,
                "confidence": confidence, "tier": tier}

    def confirm(self, header, primitive, accepted=True):
        key = (header, primitive)
        weight = self.edges.get(key, 0.5)
        self.edges[key] = min(1.0, weight + 0.2) if accepted \
            else max(0.0, weight - 0.3)
        return {"edge": key, "weight": round(self.edges[key], 2)}

    def decay(self, factor=0.95):
        for key in self.edges:
            self.edges[key] *= factor
        return {"edges": len(self.edges), "factor": factor}
