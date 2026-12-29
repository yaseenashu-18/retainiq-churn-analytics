"""Day 5: train churn models, evaluate honestly, score all customers.

Models: Logistic Regression baseline vs tree model (XGBoost if
installed, otherwise Random Forest). Metrics come only from the
held-out test set. Risk bands are defined before scoring:
Low < 0.30, Medium 0.30-0.60, High >= 0.60.

Run from the project root:
    .venv/bin/python src/05_train_model.py
Outputs: data/processed/scored_customers.csv, reports/model_metrics.json
"""
import json
from pathlib import Path

import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (confusion_matrix, f1_score, precision_score,
                             recall_score, roc_auc_score)
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

try:
    from xgboost import XGBClassifier
    TREE_NAME = "XGBoost"
except ImportError:
    XGBClassifier = None
    TREE_NAME = "Random Forest"

df = pd.read_csv("data/processed/customers_clean.csv")
# TotalCharges dropped: it is ~tenure x MonthlyCharges, redundant with
# those two features. tenure_band dropped: derived from tenure.
DROP = ["customerID", "Churn", "churn_flag", "tenure_band", "TotalCharges"]
X = df.drop(columns=DROP)
y = df["churn_flag"]

numeric = X.select_dtypes(include="number").columns.tolist()
categorical = [c for c in X.columns if c not in numeric]
print(f"Features: {len(numeric)} numeric {numeric}")
print(f"Features: {len(categorical)} categorical")

X_train, X_test, y_train, y_test = train_test_split(
    X, y, test_size=0.2, random_state=42, stratify=y)
print(f"Train {len(X_train)} / Test {len(X_test)} "
      f"(test churn rate {100*y_test.mean():.2f}%)")


def make_pipeline(model, scale_numeric=False):
    numeric_steps = StandardScaler() if scale_numeric else "passthrough"
    pre = ColumnTransformer([
        ("num", numeric_steps, numeric),
        ("cat", OneHotEncoder(handle_unknown="ignore"), categorical),
    ])
    return Pipeline([("pre", pre), ("model", model)])


models = {
    "Logistic Regression": make_pipeline(
        LogisticRegression(max_iter=1000, class_weight="balanced"),
        scale_numeric=True),
    TREE_NAME: make_pipeline(
        XGBClassifier(n_estimators=300, max_depth=4, learning_rate=0.05,
                      subsample=0.9, colsample_bytree=0.9,
                      eval_metric="logloss", random_state=42)
        if XGBClassifier else
        RandomForestClassifier(n_estimators=400, min_samples_leaf=5,
                               class_weight="balanced", random_state=42,
                               n_jobs=-1)),
}

results = {}
fitted = {}
for name, pipe in models.items():
    pipe.fit(X_train, y_train)
    prob = pipe.predict_proba(X_test)[:, 1]
    pred = (prob >= 0.5).astype(int)
    results[name] = {
        "roc_auc": round(float(roc_auc_score(y_test, prob)), 4),
        "precision": round(float(precision_score(y_test, pred)), 4),
        "recall": round(float(recall_score(y_test, pred)), 4),
        "f1": round(float(f1_score(y_test, pred)), 4),
        "confusion_matrix": confusion_matrix(y_test, pred).tolist(),
        "threshold": 0.5,
    }
    fitted[name] = pipe
    print(name, results[name])

best_name = max(results, key=lambda n: results[n]["roc_auc"])
print(f"\nBest model by ROC-AUC: {best_name}")
best = fitted[best_name]

# Feature importance (tree model), grouped back to original features
importance = {}
if best_name == TREE_NAME:
    names = best.named_steps["pre"].get_feature_names_out()
    for feat, imp in zip(names, best.named_steps["model"].feature_importances_):
        original = feat.split("__", 1)[1].rsplit("_", 1)[0] if feat.startswith("cat__") else feat.split("__", 1)[1]
        importance[original] = importance.get(original, 0) + float(imp)
    importance = dict(sorted(importance.items(), key=lambda kv: -kv[1]))
    print("\nTop drivers:", {k: round(v, 4) for k, v in list(importance.items())[:8]})

# Score every customer
df["churn_probability"] = best.predict_proba(X)[:, 1].round(4)
df["risk_band"] = pd.cut(df["churn_probability"], bins=[-0.01, 0.30, 0.60, 1.01],
                         labels=["Low", "Medium", "High"])
scored = df[["customerID", "Contract", "InternetService", "tenure",
             "MonthlyCharges", "Churn", "churn_probability", "risk_band"]]
scored.to_csv("data/processed/scored_customers.csv", index=False)

summary = (df.groupby("risk_band", observed=True)
           .agg(customers=("customerID", "count"),
                actual_churn_pct=("churn_flag", lambda s: round(100 * s.mean(), 2)),
                monthly_revenue=("MonthlyCharges", lambda s: round(s.sum(), 2)))
           .reset_index())
print("\nRisk band summary:\n", summary.to_string(index=False))

Path("reports/model_metrics.json").write_text(json.dumps({
    "best_model": best_name,
    "models": results,
    "top_drivers": {k: round(v, 4) for k, v in list(importance.items())[:10]},
    "risk_bands": summary.to_dict(orient="records"),
    "notes": "Metrics from held-out 20% test set, threshold 0.5. "
             "TotalCharges dropped as redundant with tenure x MonthlyCharges.",
}, indent=2))
print("\nSaved data/processed/scored_customers.csv and reports/model_metrics.json")
