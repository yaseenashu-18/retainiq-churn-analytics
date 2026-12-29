"""Calibrated churn model + causal uplift (T-learner).

Calibration: CalibratedClassifierCV (sigmoid/Platt) so predicted
probabilities match observed frequencies; quality reported with
Brier score and Expected Calibration Error (ECE).

Uplift: T-learner estimates P(retain | treated) - P(retain | control)
so playbooks target customers whose outcome the treatment changes,
not merely customers at high risk.
"""
import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, precision_score, recall_score, roc_auc_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder
from xgboost import XGBClassifier


def make_preprocessor(X):
    numeric = X.select_dtypes(include="number").columns.tolist()
    categorical = [c for c in X.columns if c not in numeric]
    return ColumnTransformer([
        ("num", SimpleImputer(strategy="median"), numeric),
        ("cat", Pipeline([
            ("imp", SimpleImputer(strategy="most_frequent")),
            ("oh", OneHotEncoder(handle_unknown="ignore", max_categories=20)),
        ]), categorical),
    ]), numeric, categorical


def expected_calibration_error(y, prob, bins=10):
    y, prob = np.asarray(y), np.asarray(prob)
    edges = np.linspace(0, 1, bins + 1)
    ece = 0.0
    for i in range(bins):
        mask = (prob >= edges[i]) & (prob < edges[i + 1] if i < bins - 1 else prob <= 1)
        if mask.sum():
            ece += mask.mean() * abs(y[mask].mean() - prob[mask].mean())
    return float(ece)


class CalibratedChurnModel:
    def fit(self, X, y):
        X = X.copy()
        for c in X.select_dtypes(exclude="number").columns:
            X[c] = X[c].astype(str)
        self.columns = list(X.columns)
        X_tr, X_te, y_tr, y_te = train_test_split(
            X, y, test_size=0.2, random_state=42, stratify=y)
        base = Pipeline([
            ("pre", make_preprocessor(X)[0]),
            ("model", XGBClassifier(
                n_estimators=300, max_depth=4, learning_rate=0.05,
                subsample=0.9, colsample_bytree=0.9,
                eval_metric="logloss", random_state=42,
                scale_pos_weight=float((y_tr == 0).sum() / max(1, (y_tr == 1).sum())))),
        ])
        self.model = CalibratedClassifierCV(base, method="sigmoid", cv=3)
        self.model.fit(X_tr, y_tr)
        prob = self.model.predict_proba(X_te)[:, 1]
        pred = (prob >= 0.5).astype(int)
        self.metrics = {
            "roc_auc": round(float(roc_auc_score(y_te, prob)), 4),
            "precision": round(float(precision_score(y_te, pred)), 4),
            "recall": round(float(recall_score(y_te, pred)), 4),
            "brier": round(float(brier_score_loss(y_te, prob)), 4),
            "ece": round(expected_calibration_error(y_te, prob), 4),
            "test_rows": int(len(y_te)),
        }
        self.reference = X_tr
        return self

    def predict_proba(self, X):
        X = X.copy()
        for c in self.columns:
            if c not in X.columns:
                X[c] = np.nan
        X = X[self.columns]
        for c in X.select_dtypes(exclude="number").columns:
            X[c] = X[c].astype(str)
        return self.model.predict_proba(X)[:, 1]


class UpliftModel:
    """T-learner for retention-treatment uplift."""

    def fit(self, X, treatment, retained):
        X = X.copy()
        for c in X.select_dtypes(exclude="number").columns:
            X[c] = X[c].astype(str)
        self.columns = list(X.columns)
        self.models = {}
        for arm in (0, 1):
            mask = np.asarray(treatment) == arm
            pipe = Pipeline([
                ("pre", make_preprocessor(X)[0]),
                ("model", LogisticRegression(max_iter=1000)),
            ]).fit(X[mask], np.asarray(retained)[mask])
            self.models[arm] = pipe
        return self

    def uplift(self, X):
        X = X.copy()
        for c in self.columns:
            if c not in X.columns:
                X[c] = np.nan
        X = X[self.columns]
        for c in X.select_dtypes(exclude="number").columns:
            X[c] = X[c].astype(str)
        return (self.models[1].predict_proba(X)[:, 1]
                - self.models[0].predict_proba(X)[:, 1])

    @staticmethod
    def segment(uplift):
        return pd.cut(uplift, [-np.inf, -0.02, 0.02, 0.10, np.inf],
                      labels=["do_not_treat", "neutral", "persuadable",
                              "high_uplift"]).astype(str)
