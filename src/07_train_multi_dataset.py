"""Train churn models on multiple public datasets (backend only).

Datasets (Hugging Face):
- IBM Telco (local Kaggle copy)
- ZZHHJ/bank_churners (bank credit-card customers)
- kusha7/bank-churn (European bank)
- Omer1234567/telco-churn-synthetic (synthetic telecom)

Each dataset gets its own model because schemas differ; results are
written to reports/multi-dataset-training.json for backend records.
Nothing from this file is displayed in the client dashboard.
"""
import json
from pathlib import Path

import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.metrics import precision_score, recall_score, roc_auc_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder
from xgboost import XGBClassifier

DATASETS = [
    ("IBM Telco", "data/processed/customers_clean.csv", "Churn",
     ["customerID", "churn_flag", "tenure_band", "TotalCharges"]),
    ("Bank credit-card (HF ZZHHJ/bank_churners)",
     "data/external/bank-credit-card.csv", "Attrition_Flag",
     ["CLIENTNUM"]),
    ("European bank (HF kusha7/bank-churn)",
     "data/external/european-bank.csv", "Exited",
     ["RowNumber", "CustomerId", "Surname"]),
    ("Synthetic telecom (HF Omer1234567/telco-churn-synthetic)",
     "data/external/synthetic-telco.csv", "HasChurned",
     ["CustomerID", "BillingCycleStart", "BillingCycleEnd",
      "PaymentDueDate", "LastInteractionDate"]),
    ("B2B SaaS (HF MPSynthetics2026/b2b-saas-churn-dataset)",
     "data/external/saas-b2b.csv", "Is_Churned",
     ["Customer_ID", "Company_Name", "Signup_Date", "Last_Active_Date",
      "Churn_Risk_Score"]),
    ("E-commerce retail (HF SantoshDN/retail-ecommerce-churn)",
     "data/external/ecommerce-retail.csv", "churn_flag",
     ["customer_id", "predicted_churn_prob"]),
    ("Edtech student dropout (HF Bashifu/EDA_Assignment)",
     "data/external/edtech-student-dropout.csv", "Target", []),
]

results = []
for name, path, target, drop in DATASETS:
    df = pd.read_csv(path, low_memory=False)
    # Drop leakage columns shipped inside some datasets
    drop += [c for c in df.columns if c.startswith("Naive_Bayes")]
    y_raw = df[target].astype(str).str.strip().str.lower()
    y = y_raw.isin(["yes", "true", "1", "attrited customer", "dropout"]).astype(int)
    X = df.drop(columns=[target] + [c for c in drop if c in df.columns])
    numeric = X.select_dtypes(include="number").columns.tolist()
    categorical = [c for c in X.columns if c not in numeric]
    for c in categorical:
        X[c] = X[c].astype(str)
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=42, stratify=y)
    pre = ColumnTransformer([
        ("num", SimpleImputer(strategy="median"), numeric),
        ("cat", Pipeline([
            ("imp", SimpleImputer(strategy="most_frequent")),
            ("oh", OneHotEncoder(handle_unknown="ignore", max_categories=20)),
        ]), categorical),
    ])
    model = XGBClassifier(n_estimators=300, max_depth=4, learning_rate=0.05,
                          subsample=0.9, colsample_bytree=0.9,
                          eval_metric="logloss", random_state=42,
                          scale_pos_weight=float((y_train == 0).sum() / max(1, (y_train == 1).sum())))
    pipe = Pipeline([("pre", pre), ("model", model)]).fit(X_train, y_train)
    prob = pipe.predict_proba(X_test)[:, 1]
    pred = (prob >= 0.5).astype(int)
    result = {
        "dataset": name, "rows": int(len(df)),
        "churn_rate": round(float(y.mean()), 4),
        "features": int(X.shape[1]),
        "test_rows": int(len(y_test)),
        "roc_auc": round(float(roc_auc_score(y_test, prob)), 4),
        "precision": round(float(precision_score(y_test, pred)), 4),
        "recall": round(float(recall_score(y_test, pred)), 4),
    }
    results.append(result)
    print(result)

Path("reports/multi-dataset-training.json").write_text(
    json.dumps(results, indent=2))
print("Saved reports/multi-dataset-training.json")
