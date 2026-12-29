"""NLP feedback clusterer for outreach root-cause notes.

TF-IDF + KMeans when scikit-learn is available; keyword-theme
fallback otherwise. Automates root-cause tagging without manual
labeling.
"""
import re
from collections import Counter

THEMES = {
    "billing_price": ["bill", "billing", "price", "cost", "expensive",
                      "charge", "payment", "refund"],
    "service_quality": ["network", "speed", "slow", "outage", "dropped",
                        "quality", "delivery", "delay"],
    "competitor_switch": ["competitor", "switched", "better offer",
                          "jio", "airtel", "amazon", "flipkart"],
    "support_experience": ["support", "rude", "ticket", "no response",
                           "complaint", "escalation"],
    "product_fit": ["not using", "no need", "features", "plan",
                    "course", "content", "fit"],
    "relocation_life": ["moved", "relocated", "job", "marriage",
                        "closed", "shifted"],
}


def tag_note(note):
    text = (note or "").lower()
    scores = {theme: sum(1 for kw in keywords if kw in text)
              for theme, keywords in THEMES.items()}
    best = max(scores, key=scores.get) if scores else "other"
    if scores.get(best, 0) == 0:
        return {"theme": "other", "confidence": 0.3}
    total = sum(scores.values())
    return {"theme": best,
            "confidence": round(scores[best] / total, 2)}


def cluster_notes(notes, n_clusters=5):
    notes = [n for n in notes if n and n.strip()]
    if not notes:
        return {"clusters": [], "method": "empty"}
    try:
        from sklearn.cluster import KMeans
        from sklearn.feature_extraction.text import TfidfVectorizer
        k = max(1, min(n_clusters, len(notes)))
        matrix = TfidfVectorizer(stop_words="english").fit_transform(notes)
        labels = KMeans(n_clusters=k, n_init=10,
                        random_state=42).fit_predict(matrix)
        clusters = []
        for label in range(k):
            members = [notes[i] for i in range(len(notes))
                       if labels[i] == label]
            themes = Counter(tag_note(m)["theme"] for m in members)
            clusters.append({
                "cluster": label, "size": len(members),
                "theme": themes.most_common(1)[0][0] if themes else "other",
                "examples": members[:3]})
        return {"clusters": sorted(clusters, key=lambda c: -c["size"]),
                "method": "tfidf_kmeans"}
    except Exception:
        grouped = {}
        for note in notes:
            grouped.setdefault(tag_note(note)["theme"], []).append(note)
        return {"clusters": [
            {"cluster": i, "size": len(members), "theme": theme,
             "examples": members[:3]}
            for i, (theme, members) in enumerate(
                sorted(grouped.items(), key=lambda kv: -len(kv[1])))],
            "method": "keyword_themes"}
