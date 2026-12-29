import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent.parent / "backend"))

from retainiq.drift import drift_report
from retainiq.feature_store import FeatureStore
from retainiq.governance import AuditLog, authorize
from retainiq.models import CalibratedChurnModel, UpliftModel
from retainiq.pipeline import RetainIQPipeline
from retainiq.registry import ModelRegistry
from retainiq.reporting import nl_report
from retainiq.webhooks import OutcomeStore, sign


def sample(n=1500, seed=1):
    rng = np.random.default_rng(seed)
    tenure = rng.integers(0, 72, n)
    charges = rng.normal(65, 25, n).clip(18, 120)
    contract = rng.choice(["Month-to-month", "One year", "Two year"], n)
    logit = (-0.6 + (contract == "Month-to-month") * 1.8
             - tenure * 0.055 + (charges - 65) * 0.03)
    churn = rng.random(n) < 1 / (1 + np.exp(-logit))
    return pd.DataFrame({
        "customerID": [f"C{i}" for i in range(n)],
        "Contract": contract, "tenure": tenure,
        "MonthlyCharges": charges,
        "Churn": np.where(churn, "Yes", "No")})


class BackendTests(unittest.TestCase):
    def test_feature_store_point_in_time(self):
        with tempfile.TemporaryDirectory() as d:
            store = FeatureStore(f"{d}/fs.db")
            store.ingest("C1", {"tenure": 3}, event_time=100)
            store.ingest("C1", {"tenure": 9}, event_time=200)
            self.assertEqual(store.latest("C1")["tenure"], 9)
            self.assertEqual(store.point_in_time("C1", 150)["tenure"], 3)

    def test_audit_chain_and_rbac(self):
        with tempfile.TemporaryDirectory() as d:
            log = AuditLog(f"{d}/audit.jsonl")
            log.record("admin", "train", {"v": 1})
            log.record("admin", "promote", {"v": 1})
            self.assertTrue(log.verify())
            with self.assertRaises(PermissionError):
                authorize("viewer", "promote")

    def test_calibrated_model_and_uplift(self):
        df = sample()
        y = (df.Churn == "Yes").astype(int)
        model = CalibratedChurnModel().fit(df.drop(columns=["customerID", "Churn"]), y)
        self.assertGreater(model.metrics["roc_auc"], 0.6)
        self.assertLess(model.metrics["ece"], 0.15)
        rng = np.random.default_rng(2)
        treatment = rng.integers(0, 2, len(df))
        retained = ((rng.random(len(df)) <
                     0.55 + treatment * 0.25 - y * 0.2).astype(int))
        uplift = UpliftModel().fit(
            df.drop(columns=["customerID", "Churn"]), treatment, retained)
        scores = uplift.uplift(df.drop(columns=["customerID", "Churn"]))
        self.assertGreater(scores.mean(), 0.05)

    def test_drift_and_registry(self):
        ref = sample()
        shifted = sample(seed=3)
        shifted["MonthlyCharges"] += 80
        report = drift_report(ref, shifted)
        self.assertIn("MonthlyCharges", report["major_drift"])
        with tempfile.TemporaryDirectory() as d:
            reg = ModelRegistry(f"{d}/reg.json")
            reg.register("m", {"roc_auc": 0.84}, status="champion")
            reg.register("m", {"roc_auc": 0.80}, status="shadow")
            with self.assertRaises(ValueError):
                reg.promote(2)

    def test_webhook_signature_and_report(self):
        store = OutcomeStore()
        body = json.dumps({"event": "customer.retained",
                           "data": {"id": "C1"}}).encode()
        result = store.handle("secret", body, sign("secret", body))
        self.assertTrue(result["accepted"])
        with self.assertRaises(PermissionError):
            store.handle("secret", body, "bad")
        text = nl_report("Demo", {
            "churn_rate": 0.2654, "customers": 7043,
            "revenue_at_risk": 139131, "revenue_at_risk_share": 0.305,
            "active_high_risk": 223, "active_high_risk_revenue": 18055},
            [("Contract", 0.93), ("tenure", 0.59)],
            [{"name": "Rescue", "customers": 223, "revenue": 18055,
              "action": "Call within 7 days."}])
        self.assertIn("26.54%", text)
        self.assertIn("Contract", text)

    def test_pipeline_end_to_end(self):
        with tempfile.TemporaryDirectory() as d:
            pipe = RetainIQPipeline(base=d)
            result = pipe.run(sample(), "customerID", "Churn",
                              actor="admin", dataset_name="sample")
            self.assertTrue(result["promoted"])
            prob = pipe.score(sample(20).drop(columns=["customerID", "Churn"]),
                              actor="analyst")
            self.assertEqual(len(prob), 20)
            self.assertTrue(pipe.audit.verify())


if __name__ == "__main__":
    unittest.main()
