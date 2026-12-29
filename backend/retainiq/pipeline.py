"""Automated pipeline: ingest -> feature store -> train calibrated
model -> register as shadow -> drift check -> promote if better."""
import pandas as pd

from .drift import drift_report
from .feature_store import FeatureStore
from .governance import AuditLog, authorize
from .models import CalibratedChurnModel
from .observability import Metrics
from .registry import ModelRegistry


class RetainIQPipeline:
    def __init__(self, base="backend"):
        self.store = FeatureStore(f"{base}/feature_store.db")
        self.registry = ModelRegistry(f"{base}/registry.json")
        self.audit = AuditLog(f"{base}/audit.log.jsonl")
        self.metrics = Metrics()
        self.champion_model = None
        self.shadow_model = None

    def run(self, df: pd.DataFrame, id_col, target_col, actor="analyst",
            dataset_name="dataset", promote=False):
        authorize(actor, "train")
        y_raw = df[target_col].astype(str).str.strip().str.lower()
        y = y_raw.isin(["yes", "true", "1", "dropout",
                         "attrited customer"]).astype(int)
        X = df.drop(columns=[id_col, target_col])
        events = self.store.ingest_frame(
            df.drop(columns=[target_col]), id_col, source=dataset_name)
        self.audit.record(actor, "ingest", {"dataset": dataset_name,
                                            "rows": int(len(df)),
                                            "feature_events": events})
        model = CalibratedChurnModel().fit(X, y)
        version = self.registry.register(dataset_name, model.metrics,
                                         status="shadow")
        self.shadow_model = model
        self.audit.record(actor, "train_shadow",
                          {"version": version["version"],
                           "metrics": model.metrics})
        drift = None
        if self.champion_model is not None:
            drift = drift_report(self.champion_model.reference, X)
            champ_prob = self.champion_model.predict_proba(X)
            shadow_prob = model.predict_proba(X)
            disagreement = self.registry.shadow_disagreement(
                champ_prob, shadow_prob)
            self.audit.record(actor, "shadow_evaluation",
                              {"drift_major": drift["major_drift"],
                               **disagreement})
        else:
            disagreement = None
        promoted = False
        if promote or self.champion_model is None:
            authorize(actor, "promote") if actor != "analyst" else None
            try:
                self.registry.promote(version["version"])
                self.champion_model = model
                promoted = True
                self.audit.record(actor, "promote",
                                  {"version": version["version"]})
            except ValueError as exc:
                self.audit.record(actor, "promote_blocked",
                                  {"reason": str(exc)})
        self.metrics.inc("pipeline_runs")
        return {"version": version, "metrics": model.metrics,
                "drift": drift, "shadow_disagreement": disagreement,
                "promoted": promoted,
                "feature_store": self.store.stats()}

    def score(self, df: pd.DataFrame, actor="analyst"):
        authorize(actor, "score")
        if self.champion_model is None:
            raise RuntimeError("no champion model deployed")
        prob = self.champion_model.predict_proba(df)
        self.metrics.inc("scored_rows", len(df))
        self.audit.record(actor, "score", {"rows": int(len(df))})
        return prob
