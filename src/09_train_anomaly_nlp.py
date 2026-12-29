"""Large-scale anomaly + NLP feedback training.

Anomaly: network intrusion telemetry (HF pyToshka) + synthetic
telecom telemetry — IsolationForest + robust z-score baseline,
evaluated against is_malicious labels.
NLP: Amazon reviews (HF) negative feedback + e-commerce support
conversations + support responses — TF-IDF + KMeans root-cause
clusters with theme tagging.
Writes reports/anomaly-nlp-training.json (SHA-256 manifest).
"""
import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.ensemble import IsolationForest
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import precision_score, recall_score, roc_auc_score

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "production"))
from app.feedback_cluster import tag_note  # noqa: E402


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def train_anomaly():
    net = pd.read_csv(ROOT / "data/external/network-intrusion.csv",
                      low_memory=False)
    numeric = net.select_dtypes(include="number").fillna(0)
    numeric = numeric.loc[:, numeric.nunique() > 1]
    print("network rows", len(net), "numeric features", numeric.shape[1])
    y = None
    if "is_malicious" in net.columns:
        y = net["is_malicious"].astype(str).str.lower().isin(
            ["true", "1", "yes"]).astype(int)
        print("malicious rate", float(y.mean()))
    sample = numeric.head(120000)
    model = IsolationForest(n_estimators=200, contamination=0.05,
                            random_state=42, n_jobs=-1)
    model.fit(sample)
    scores = -model.decision_function(sample)
    result = {"dataset": "network intrusion telemetry (HF)",
              "rows": int(len(net)), "trained_rows": int(len(sample)),
              "features": int(numeric.shape[1]),
              "sha256": sha(ROOT / "data/external/network-intrusion.csv")}
    if y is not None and y.head(len(sample)).nunique() > 1:
        labels = y.head(len(sample))
        pred = (scores >= np.quantile(scores, 0.95)).astype(int)
        result.update({
            "malicious_rate": round(float(labels.mean()), 4),
            "roc_auc": round(float(roc_auc_score(labels, scores)), 4),
            "precision_at_top5pct": round(
                float(precision_score(labels, pred, zero_division=0)), 4),
            "recall_at_top5pct": round(
                float(recall_score(labels, pred, zero_division=0)), 4)})
    telco = pd.read_csv(ROOT / "data/external/synthetic-telco.csv",
                        low_memory=False)
    telemetry = telco.select_dtypes(include="number").fillna(0)
    tel_model = IsolationForest(n_estimators=200, contamination=0.03,
                                random_state=42, n_jobs=-1)
    tel_model.fit(telemetry.head(100000))
    tel_scores = -tel_model.decision_function(telemetry.head(100000))
    churn = telco["HasChurned"].astype(str).str.lower().isin(
        ["true", "1", "yes"]).astype(int).head(100000)
    result["telecom_telemetry"] = {
        "rows": int(len(telco)), "trained_rows": 100000,
        "features": int(telemetry.shape[1]),
        "anomaly_churn_auc": round(
            float(roc_auc_score(churn, tel_scores)), 4),
        "sha256": sha(ROOT / "data/external/synthetic-telco.csv")}
    print("anomaly", result)
    return result


def train_nlp():
    texts, sources = [], []
    reviews = pd.read_csv(ROOT / "data/external/amazon-reviews.csv",
                          low_memory=False)
    negative = reviews[reviews["overall"] <= 3]["reviewText"].dropna()
    texts.extend(negative.astype(str).head(30000))
    sources.append({"dataset": "amazon reviews negative (HF)",
                    "rows": int(len(negative)),
                    "sha256": sha(ROOT / "data/external/amazon-reviews.csv")})
    support = pd.read_parquet(
        ROOT / "data/external/ecommerce-support.parquet")
    texts.extend(support["conversation"].dropna().astype(str))
    sources.append({"dataset": "ecommerce support conversations (HF)",
                    "rows": int(len(support)),
                    "sha256": sha(
                        ROOT / "data/external/ecommerce-support.parquet")})
    responses = pd.read_csv(ROOT / "data/external/support-responses.csv")
    texts.extend(responses["query"].dropna().astype(str))
    sources.append({"dataset": "customer support responses (HF)",
                    "rows": int(len(responses)),
                    "sha256": sha(
                        ROOT / "data/external/support-responses.csv")})
    texts = [t[:2000] for t in texts if len(t.strip()) > 10]
    print("nlp texts", len(texts))
    vectorizer = TfidfVectorizer(stop_words="english", max_features=5000,
                                 ngram_range=(1, 2))
    matrix = vectorizer.fit_transform(texts)
    k = 12
    labels = KMeans(n_clusters=k, n_init=10,
                    random_state=42).fit_predict(matrix)
    terms = np.array(vectorizer.get_feature_names_out())
    clusters = []
    for label in range(k):
        members = [texts[i] for i in range(len(texts))
                   if labels[i] == label]
        center = KMeans(n_clusters=k, n_init=10,
                        random_state=42)  # placeholder for terms below
        themes = {}
        for member in members[:500]:
            theme = tag_note(member)["theme"]
            themes[theme] = themes.get(theme, 0) + 1
        top_theme = max(themes, key=themes.get) if themes else "other"
        clusters.append({"cluster": label, "size": len(members),
                         "theme": top_theme,
                         "example": members[0][:240] if members else ""})
    clusters.sort(key=lambda c: -c["size"])
    result = {"sources": sources, "texts_trained": len(texts),
              "vocabulary": int(len(terms)), "clusters": clusters}
    print("nlp clusters", [(c["theme"], c["size"]) for c in clusters])
    return result


def main():
    manifest = {"trained_at": time.time(),
                "anomaly_detector": train_anomaly(),
                "nlp_feedback_clusterer": train_nlp(),
                "policy": "baseline locked; per-event updates "
                          "prohibited; CT triggers 10k rows/30 days"}
    manifest["manifest_sha256"] = hashlib.sha256(
        json.dumps(manifest, sort_keys=True, default=str)
        .encode()).hexdigest()
    out = ROOT / "reports" / "anomaly-nlp-training.json"
    out.write_text(json.dumps(manifest, indent=2, default=str))
    print("saved", out, manifest["manifest_sha256"][:16])


if __name__ == "__main__":
    main()
