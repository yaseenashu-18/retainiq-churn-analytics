import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "production"))
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.db import Database
from app.model_service import ModelService
from app.predict import predict, validate_payload


def training_records(n=400):
    records = []
    for i in range(n):
        churn = 1 if i % 3 == 0 else 0
        records.append({
            "customerID": f"C{i}", "tenure": 2 if churn else 40,
            "MonthlyCharges": 95.0 if churn else 45.0,
            "Contract": "Month-to-month" if churn else "Two year",
            "InternetService": "Fiber optic" if churn else "DSL",
            "Churn": "Yes" if churn else "No"})
    return records


class PredictTests(unittest.TestCase):
    def setUp(self):
        self.db = Database("sqlite://")
        self.db.create_all()
        self.tmp = tempfile.mkdtemp()
        self.models = ModelService(self.db, artifact_root=self.tmp)

    def test_validate_payload_missing_features(self):
        with self.assertRaises(ValueError):
            validate_payload({})
        with self.assertRaises(ValueError):
            validate_payload({"records": [{"tenure": 5}]})
        self.assertEqual(
            len(validate_payload({"record": {"customerID": "C1"}})), 1)

    def test_no_champion_rejected(self):
        with self.assertRaises(LookupError):
            predict(self.db, self.models, "org-1",
                    {"record": {"customerID": "C1", "tenure": 3}},
                    actor="u1")

    def test_full_prediction_lifecycle(self):
        import pandas as pd
        trained = self.models.train_and_register(
            "org-1", pd.DataFrame(training_records()))
        self.assertTrue(trained)
        result = predict(self.db, self.models, "org-1", {
            "records": [{
                "customerID": "C-risk", "tenure": 1,
                "MonthlyCharges": 99.0, "Contract": "Month-to-month",
                "InternetService": "Fiber optic",
                "email": "secret@example.com"}]}, actor="u1")
        prediction = result["predictions"][0]
        self.assertIn("churn_probability", prediction)
        self.assertIn(prediction["risk_band"],
                      ("High", "Medium", "Low"))
        self.assertTrue(prediction["shap_drivers"])
        self.assertIn("treatment",
                      prediction["recommended_action"])
        self.assertIn("priority_tier",
                      prediction["recommended_action"])
        self.assertEqual(len(result["model"]["sha256"]), 64)
        audit = self.db.audit_entries("org-1")
        predict_entries = [a for a in audit
                           if a["action"] == "mlops_predict"]
        self.assertTrue(predict_entries)
        self.assertNotIn("secret@example.com",
                         str(predict_entries[0]["detail"]))


if __name__ == "__main__":
    unittest.main()
