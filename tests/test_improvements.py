import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "production"))

from app.db import Database


def scored(n=20, base=0.5):
    return [{"entity_id": f"C{i}", "probability": base,
             "band": "High",
             "reasons": ["visits_per_month", "tenure_months"]}
            for i in range(n)]


class ImprovementTests(unittest.TestCase):
    def setUp(self):
        self.db = Database("sqlite://")
        self.db.create_all()
        self.org = "org-test"
        self.db.ingest_records(self.org, [
            {"customerID": f"C{i}", "monthly_spend": 1000,
             "tenure_months": 6} for i in range(20)])

    def test_saveability_next_best_action_and_why(self):
        self.db.save_scores(self.org, scored(base=0.5))
        rows = self.db.priority_customers(self.org)
        self.assertTrue(rows)
        self.assertEqual(rows[0]["saveability_score"], 100)
        self.assertIn("Act now", rows[0]["next_best_action"])
        self.assertEqual(rows[0]["why"][0], "visits per month")

    def test_revenue_saved_and_drift(self):
        self.db.save_scores(self.org, scored(base=0.5))
        ov = self.db.overview(self.org)
        self.assertEqual(ov["revenue_saved"], 0)
        self.assertEqual(ov["saveable_customers"], 20)
        self.assertFalse(ov["drift"]["available"])
        self.db.assign_customer(
            self.org, "C0", "a@b.c", "A", "a@b.c",
            details={"notes": "call"})
        self.db.resolve_customer(
            self.org, "C0", "Renewal Confirmed. done",
            "A", "a@b.c", actor_email="a@b.c",
            outcome="Renewal Confirmed")
        ov = self.db.overview(self.org)
        self.assertEqual(ov["revenue_saved"], 1000)
        self.assertEqual(ov["revenue_saved_customers"], 1)
        # second scoring run -> drift vs previous upload
        self.db.save_scores(self.org, scored(base=0.7))
        ov = self.db.overview(self.org)
        self.assertTrue(ov["drift"]["available"])
        self.assertEqual(ov["drift"]["mean_risk_before"], 50.0)
        self.assertEqual(ov["drift"]["mean_risk_now"], 70.0)


if __name__ == "__main__":
    unittest.main()
