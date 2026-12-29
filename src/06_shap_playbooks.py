"""Day 6: SHAP explanations + retention playbook numbers.

Retrains the Day 5 XGBoost model with identical settings/split, then:
- global SHAP drivers (grouped to original features) + chart
- top-3 churn reasons per customer, added to scored_customers.csv
- playbook segment sizes/revenue for ACTIVE customers (Churn = No)

Run from the project root:
    .venv/bin/python src/06_shap_playbooks.py
"""
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
import shap
from sklearn.compose import ColumnTransformer
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder
from xgboost import XGBClassifier

df = pd.read_csv("data/processed/customers_clean.csv")
DROP = ["customerID", "Churn", "churn_flag", "tenure_band", "TotalCharges"]
X, y = df.drop(columns=DROP), df["churn_flag"]
numeric = X.select_dtypes(include="number").columns.tolist()
categorical = [c for c in X.columns if c not in numeric]

X_train, X_test, y_train, y_test = train_test_split(
    X, y, test_size=0.2, random_state=42, stratify=y)
pre = ColumnTransformer([
    ("num", "passthrough", numeric),
    ("cat", OneHotEncoder(handle_unknown="ignore"), categorical),
])
model = XGBClassifier(n_estimators=300, max_depth=4, learning_rate=0.05,
                      subsample=0.9, colsample_bytree=0.9,
                      eval_metric="logloss", random_state=42)
pipe = Pipeline([("pre", pre), ("model", model)]).fit(X_train, y_train)

# --- SHAP on all customers ---
X_all = pre.transform(X)
feature_names = list(pre.get_feature_names_out())
explainer = shap.TreeExplainer(model)
shap_values = explainer.shap_values(X_all)
if isinstance(shap_values, list):  # older shap returns per-class list
    shap_values = shap_values[1]


def original_feature(name):
    clean = name.split("__", 1)[1]
    for col in sorted(categorical, key=len, reverse=True):
        if clean.startswith(col + "_"):
            return col, f"{col} = {clean[len(col) + 1:]}"
    return clean, clean


# Global drivers: mean |SHAP| grouped to original feature
grouped = {}
for j, name in enumerate(feature_names):
    original, _ = original_feature(name)
    grouped[original] = grouped.get(original, 0) + abs(shap_values[:, j]).mean()
grouped = dict(sorted(grouped.items(), key=lambda kv: -kv[1]))
print("Global SHAP drivers (mean |SHAP|):")
for k, v in list(grouped.items())[:10]:
    print(f"  {k}: {v:.4f}")

top = dict(list(grouped.items())[:8])
fig, ax = plt.subplots(figsize=(8, 4.5))
ax.barh(list(top.keys())[::-1], list(top.values())[::-1], color="#0E7C7B")
ax.set_title("Top churn drivers (SHAP)", fontsize=13, fontweight="bold", color="#1A2B3C")
ax.set_xlabel("Mean |SHAP value| (impact on churn prediction)")
ax.spines[["top", "right"]].set_visible(False)
plt.tight_layout()
Path("reports/charts").mkdir(parents=True, exist_ok=True)
fig.savefig("reports/charts/07_shap_drivers.png", dpi=200)
plt.close(fig)

# Per-customer top-3 positive reasons (pushing toward churn)
readable = [original_feature(n)[1] for n in feature_names]
reasons = []
for i in range(len(df)):
    order = shap_values[i].argsort()[::-1]
    picked = [readable[j] for j in order if shap_values[i][j] > 0][:3]
    reasons.append(picked + [""] * (3 - len(picked)))
scored = pd.read_csv("data/processed/scored_customers.csv")
scored["top_reason_1"] = [r[0] for r in reasons]
scored["top_reason_2"] = [r[1] for r in reasons]
scored["top_reason_3"] = [r[2] for r in reasons]
scored.to_csv("data/processed/scored_customers.csv", index=False)
print("\nAdded top_reason_1..3 to scored_customers.csv")

examples = (scored[scored.Churn == "No"]
            .sort_values("churn_probability", ascending=False).head(3))
print("\nExample ACTIVE high-risk customers:")
print(examples.to_string(index=False))

# --- Playbook segments: ACTIVE customers only (still retainable) ---
active = df[df.Churn == "No"].copy()
active["churn_probability"] = scored["churn_probability"].values[df.Churn == "No"]
segments = {
    "High risk band (p>=0.60)": active.churn_probability >= 0.60,
    "Medium risk band (0.30-0.60)": active.churn_probability.between(0.30, 0.60),
    "Month-to-month contract": active.Contract == "Month-to-month",
    "Tenure 0-6 months": active.tenure <= 6,
    "Fiber, no TechSupport, no OnlineSecurity":
        (active.InternetService == "Fiber optic") &
        (active.TechSupport == "No") & (active.OnlineSecurity == "No"),
    "Electronic check payment": active.PaymentMethod == "Electronic check",
}
print("\nPlaybook segments (active customers):")
playbook = {}
for name, mask in segments.items():
    seg = active[mask]
    playbook[name] = {
        "active_customers": int(len(seg)),
        "monthly_revenue": round(float(seg.MonthlyCharges.sum()), 2),
        "avg_churn_probability": round(float(seg.churn_probability.mean()), 3) if len(seg) else 0,
    }
    print(f"  {name}: {playbook[name]}")

Path("reports/shap_playbook.json").write_text(json.dumps({
    "global_shap_drivers": {k: round(float(v), 4) for k, v in list(grouped.items())[:10]},
    "playbook_segments_active": playbook,
    "examples_active_high_risk": examples.to_dict(orient="records"),
}, indent=2))
print("\nSaved reports/shap_playbook.json and reports/charts/07_shap_drivers.png")
