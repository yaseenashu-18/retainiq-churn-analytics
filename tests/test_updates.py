import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "production"))

from app.db import Database
from app.events import ingest_event
from app.intelligence import answer_question, talking_points
from app.orchestration import Intervention, crm_callback
from app.outreach import log_contact
from app.semantic import auto_map, normalize_money, validate_schema
from app.treatment import TreatmentRecommender


class UpdateTests(unittest.TestCase):
    def setUp(self):
        self.db = Database("sqlite://")
        self.db.create_all()

    def test_semantic_mapping_and_inr(self):
        result = auto_map(["customer_id", "basket_size", "recency_days",
                           "total_orders", "churn_flag"])
        self.assertEqual(result["mapping"]["monetary"], "basket_size")
        self.assertEqual(result["mapping"]["recency"], "recency_days")
        self.assertEqual(normalize_money("₹1,23,456"), 123456.0)
        self.assertEqual(normalize_money("1.5 lakh"), 150000.0)
        drift = validate_schema(["customer_id", "mrr"],
                                expected={"monetary": "basket_size"})
        self.assertFalse(drift["valid"])

    def test_event_ingestion_rescores(self):
        result = ingest_event(self.db, "org-1", {
            "customer_id": "C1", "type": "payment_failure",
            "timestamp": time.time()})
        self.assertTrue(result["accepted"])
        self.assertEqual(result["feature"], "payment_failures_30d")
        self.assertTrue(result["rescore_job"])

    def test_conversational_layer_grounded(self):
        answer = answer_question("Why is C1 flagged?", {
            "customers": [{"probability": 0.91,
                           "reasons": ["early_tenure"]}],
            "drivers": ["early_tenure"], "sector": "telecom"})
        self.assertIn("91%", answer["answer"])
        self.assertTrue(talking_points({"probability": 0.9,
                                        "reasons": ["x"]}, "saas"))

    def test_contact_mandatory_note_and_feedback(self):
        with self.assertRaises(ValueError):
            log_contact(self.db, "org-1", "C1", "call", "", "", "u1")
        result = log_contact(self.db, "org-1", "C1", "whatsapp",
                             "responded", "billing confusion", "u1")
        self.assertTrue(result["logged"])

    def test_orchestration_sla_and_crm_sync(self):
        item = Intervention("org-1", "C1", "rescue", sla_hours=1)
        item.transition("delivered")
        result = item.check_escalation(now=item.created_at + 7200)
        self.assertTrue(result["escalated"])
        synced = crm_callback(self.db, "org-1", {
            "customer_id": "C1", "outcome": "retained",
            "source": "salesforce"})
        self.assertTrue(synced["synced"])

    def test_treatment_assignment_and_learning(self):
        recommender = TreatmentRecommender()
        sure = recommender.recommend({"probability": 0.1}, uplift=0.0)
        self.assertEqual(sure["treatment"], "no_action")
        persuadable = recommender.recommend(
            {"probability": 0.85}, uplift=0.3, monthly_value=1000)
        self.assertNotEqual(persuadable["treatment"], "no_action")
        before = recommender.weights[persuadable["treatment"]]
        recommender.learn(persuadable["treatment"], retained=True)
        self.assertGreaterEqual(
            recommender.weights[persuadable["treatment"]], before)


if __name__ == "__main__":
    unittest.main()
