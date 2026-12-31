"""Calibrated XGBoost model service, native UBJSON artifacts.

Artifact bundle per org/version:
  {artifact_root}/{org_id}/model-v{n}/model.ubj   (XGBoost UBJSON)
  {artifact_root}/{org_id}/model-v{n}/meta.json   (preprocessing
    schema, calibration coefficients, metrics, feature names)
Checksums for both files are stored in model_artifacts (sha256 of
the bundle manifest) and verified on load. No pickle anywhere.
Scoring uses only computed model probabilities, sigmoid calibration
and SHAP values from the loaded booster.
"""
import hashlib
import json
import math
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import shap
import xgboost as xgb

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from .calibrated import CalibratedChurnModel


TARGET_RE = re.compile(r"churn|attrition|exit|left|cancel", re.I)
ID_RE = re.compile(r"(_id$|^id$|customer_?id|user|member|clientnum|account_?id)", re.I)
DATE_RE = re.compile(r"date|time|_at$", re.I)


def detect_column(columns, pattern, fallback=None):
    for c in columns:
        if pattern.search(str(c)):
            return c
    return fallback


def add_temporal_features(df):
    """Date columns -> Recency (days since activity, relative to the
    latest date in the file) features for XGBoost."""
    df = df.copy()
    for col in list(df.columns):
        if not DATE_RE.search(str(col)):
            continue
        parsed = pd.to_datetime(df[col], errors="coerce")
        if parsed.notna().mean() < 0.8:
            continue
        ref = parsed.max()
        name = "days_since_" + re.sub(r"[^0-9a-z]+", "_",
                                      str(col).lower()).strip("_")
        df[name] = (ref - parsed).dt.days.astype(float)
        df = df.drop(columns=[col])
    return df


def _sha256(blob: bytes) -> str:
    return hashlib.sha256(blob).hexdigest()


class LoadedModel:
    def __init__(self, booster, meta):
        self.booster, self.meta = booster, meta

    def transform(self, df):
        df = add_temporal_features(df)
        rows = []
        for _, record in df.iterrows():
            row = []
            for col in self.meta["numeric"]:
                value = record.get(col)
                try:
                    value = float(value)
                    if math.isnan(value):
                        value = self.meta["numeric_medians"][col]
                except (TypeError, ValueError):
                    value = self.meta["numeric_medians"][col]
                row.append(value)
            for col in self.meta["categorical"]:
                value = str(record.get(col))
                for category in self.meta["categories"][col]:
                    row.append(1.0 if value == category else 0.0)
            rows.append(row)
        return np.array(rows, dtype=np.float32)

    def predict_proba(self, df):
        matrix = xgb.DMatrix(self.transform(df),
                             feature_names=self.meta["feature_names"])
        raw = self.booster.predict(matrix, output_margin=True)
        a, b = self.meta["calibration"]["a"], self.meta["calibration"]["b"]
        # sklearn sigmoid calibration: p = 1 / (1 + exp(a * raw + b))
        return 1.0 / (1.0 + np.exp(a * raw + b))

    def shap_reasons(self, df):
        matrix = self.transform(df)
        values = shap.TreeExplainer(self.booster).shap_values(
            xgb.DMatrix(matrix, feature_names=self.meta["feature_names"]))
        if isinstance(values, list):
            values = values[1]
        names = self.meta["feature_names"]
        reasons = []
        for i in range(len(df)):
            order = np.argsort(values[i])[::-1]
            picked = [names[j].split("__", 1)[-1] for j in order
                      if values[i][j] > 0][:3]
            reasons.append(picked)
        return reasons


class ModelService:
    def __init__(self, db, artifact_root="production/artifacts",
                 storage=None):
        self.db = db
        self.root = Path(artifact_root)
        self.models = {}
        if storage is None and __import__("os").environ.get("S3_BUCKET"):
            from .storage import ObjectStorage
            storage = ObjectStorage()
        self.storage = storage

    def bundle_dir(self, org_id, version):
        return self.root / str(org_id) / f"model-v{version}"

    def train_and_register(self, org_id, df, target_col="Churn",
                           id_col="customerID", actor="system"):
        # regex target/ID detection (churn|attrition|exit|left,
        # *_id|user|member) instead of static lists
        if target_col not in df.columns:
            target_col = detect_column(df.columns, TARGET_RE,
                                       target_col)
        if id_col not in df.columns:
            id_col = detect_column(df.columns, ID_RE, id_col)
        y_raw = df[target_col].astype(str).str.strip().str.lower()
        y = y_raw.isin(["yes", "true", "1", "dropout",
                         "attrited customer"]).astype(int)
        X = df.drop(columns=[c for c in [id_col, target_col]
                             if c in df.columns]).copy()
        X = add_temporal_features(X)
        # CSV uploads arrive as strings: coerce numeric-looking columns,
        # drop ID-like high-cardinality text columns
        for col in list(X.columns):
            coerced = pd.to_numeric(X[col], errors="coerce")
            if coerced.notna().mean() >= 0.9:
                X[col] = coerced
            elif X[col].nunique(dropna=True) > 50:
                X = X.drop(columns=[col])
        trained = CalibratedChurnModel().fit(X, y)
        calibrated = trained.model.calibrated_classifiers_[0]
        pipeline = calibrated.estimator
        pre = pipeline.named_steps["pre"]
        booster = pipeline.named_steps["model"].get_booster()
        sigmoid = calibrated.calibrators[0]

        numeric = list(X.select_dtypes(include="number").columns)
        categorical = [c for c in X.columns if c not in numeric]
        # Match ColumnTransformer order: numeric block, categorical block
        feature_names = list(pre.get_feature_names_out())
        # all-numeric files have no fitted categorical encoder
        try:
            encoder = pre.named_transformers_["cat"].named_steps["oh"]
            categories = {col: [str(v) for v in cats]
                          for col, cats in zip(
                              categorical, encoder.categories_)}
        except Exception:
            categories = {}
        meta = {
            "format": "xgboost-ubjson",
            "numeric": numeric, "categorical": categorical,
            "categories": categories,
            "numeric_medians": {c: float(X[c].median()) for c in numeric},
            "feature_names": feature_names,
            "calibration": {"method": "sigmoid",
                            "a": float(sigmoid.a_), "b": float(sigmoid.b_)},
            "metrics": trained.metrics,
        }
        version = self.db.next_model_version(org_id)
        bundle = self.bundle_dir(org_id, version)
        bundle.mkdir(parents=True, exist_ok=True)
        ubj = bytes(booster.save_raw(raw_format="ubj"))
        meta_blob = json.dumps(meta, indent=2).encode()
        if self.storage:
            self.storage.put(
                self.storage.model_key(org_id, version, "model.ubj"), ubj)
            self.storage.put(
                self.storage.model_key(org_id, version, "meta.json"),
                meta_blob)
            artifact_uri = (f"s3://{self.storage.bucket}/"
                            f"{org_id}/models/model-v{version}")
        else:
            (bundle / "model.ubj").write_bytes(ubj)
            (bundle / "meta.json").write_bytes(meta_blob)
            artifact_uri = str(bundle)
        manifest = json.dumps(
            {"model.ubj": _sha256(ubj), "meta.json": _sha256(meta_blob)},
            sort_keys=True).encode()
        digest = _sha256(manifest)
        self.db.register_model(
            org_id, version, name="calibrated-xgboost-ubjson",
            status="champion", metrics=trained.metrics,
            artifact_uri=artifact_uri, sha256=digest,
            size_bytes=len(ubj) + len(meta_blob))
        self.models[str(org_id)] = LoadedModel(booster, meta)
        self.db.audit(org_id, actor, "model_trained",
                      {"version": version, "metrics": trained.metrics,
                       "artifact": artifact_uri, "format": "ubjson"})
        return {"version": version, "metrics": trained.metrics,
                "artifact": artifact_uri, "sha256": digest,
                "format": "xgboost-ubjson"}

    def load_champion(self, org_id):
        if str(org_id) in self.models:
            return self.models[str(org_id)]
        meta_row = self.db.champion_model(org_id)
        if not meta_row:
            return None
        uri = meta_row["artifact_uri"]
        if uri.startswith("s3://") and self.storage:
            prefix = uri.split("/", 3)[3]
            ubj = self.storage.get(f"{prefix}/model.ubj")
            meta_blob = self.storage.get(f"{prefix}/meta.json")
        else:
            bundle = Path(uri)
            ubj = (bundle / "model.ubj").read_bytes()
            meta_blob = (bundle / "meta.json").read_bytes()
        manifest = json.dumps(
            {"model.ubj": _sha256(ubj), "meta.json": _sha256(meta_blob)},
            sort_keys=True).encode()
        if _sha256(manifest) != meta_row["sha256"]:
            raise RuntimeError("model artifact checksum mismatch")
        booster = xgb.Booster()
        booster.load_model(bytearray(ubj))
        model = LoadedModel(booster, json.loads(meta_blob))
        self.models[str(org_id)] = model
        return model

    def score(self, org_id, records):
        model = self.load_champion(org_id)
        if model is None:
            raise RuntimeError(
                f"no champion model for org {org_id}; train first")
        df = pd.DataFrame(records)
        prob = model.predict_proba(df)
        # small-dataset Bayesian shrinkage toward the mean risk
        if len(records) < 500 and len(records):
            base = float(prob.mean())
            weight = len(records) / (len(records) + 50.0)
            prob = weight * prob + (1 - weight) * base
        # adaptive High band: >=60% OR top-decile capture (>=25%),
        # so imbalanced churn is not missed by a static cutoff
        decile = float(np.quantile(prob, 0.9)) if len(prob) else 1.0
        high_cut = min(0.6, max(0.25, decile))
        reasons = model.shap_reasons(df)
        out = []
        for i, record in enumerate(records):
            p = float(prob[i])
            out.append({
                "entity_id": str(record.get("customerID")
                                 or record.get("customer_id")
                                 or record.get("id")
                                 or record.get("user_id")
                                 or record.get("account_id")
                                 or record.get("member_id")
                                 or record.get("Member_ID")
                                 or record.get("employee_id")
                                 or record.get("CLIENTNUM") or ""),
                "probability": round(p, 4),
                "band": "High" if p >= high_cut else "Medium" if p >= 0.3 else "Low",
                "reasons": reasons[i],
            })
        return out
