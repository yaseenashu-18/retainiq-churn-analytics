import datetime
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "production"))

from app.data_quality import mapping_wizard, quality_report
from app.db import Database
from app.reporting_export import (delete_workspace, export_workspace,
                                  monthly_report)


class Phase2Tests(unittest.TestCase):
    def setUp(self):
        self.db = Database("sqlite://")
        self.db.create_all()
        self.db.ingest_records("org-1", [
            {"customerID": "C1", "MonthlyCharges": 99}])
        self.db.save_scores("org-1", [{
            "entity_id": "C1", "probability": 0.9, "band": "High",
            "reasons": ["early_tenure"], "model_version": 1}])

    def test_mapping_wizard_previews(self):
        result = mapping_wizard(
            ["customer_id", "basket_size", "recency_days"],
            [{"customer_id": "C1", "basket_size": "₹500",
              "recency_days": 12}])
        self.assertEqual(result["mapping"]["monetary"], "basket_size")
        self.assertEqual(
            result["previews"]["monetary"]["samples"], ["₹500"])

    def test_quality_blocking_vs_warnings(self):
        rows = [
            {"customer_id": "C1", "MonthlyCharges": -50,
             "signup_date": "2999-01-01"},
            {"customer_id": "C1", "MonthlyCharges": 80,
             "signup_date": "2026-01-01"}]
        report = quality_report(
            ["customer_id", "MonthlyCharges", "signup_date"], rows,
            today=datetime.date(2026, 12, 29))
        self.assertFalse(report["valid"])
        self.assertTrue(any("negative" in e
                            for e in report["blocking_errors"]))
        self.assertTrue(any("future" in e
                            for e in report["blocking_errors"]))
        self.assertTrue(any("duplicate" in w
                            for w in report["warnings"]))
        missing = quality_report(["foo"], [{"foo": 1}])
        self.assertFalse(missing["valid"])

    def test_monthly_report_and_export(self):
        report = monthly_report(self.db, "org-1", "2026-12")
        self.assertIn("Monthly Executive Summary", report["markdown"])
        self.assertGreaterEqual(report["kpis"]["customers"], 1)
        csv_export = export_workspace(self.db, "org-1", "csv")
        self.assertIn("C1", csv_export["content"])
        json_export = export_workspace(self.db, "org-1", "json")
        self.assertIn("C1", json_export["content"])

    def test_deletion_requires_typed_confirmation(self):
        with self.assertRaises(PermissionError):
            delete_workspace(self.db, "org-1", "delete", "u1")
        result = delete_workspace(self.db, "org-1",
                                  "DELETE MY DATA", "u1")
        self.assertGreaterEqual(result["deleted"]["scores"], 1)
        self.assertEqual(self.db.overview("org-1")["scores"], 0)
        audit = self.db.audit_entries("org-1")
        self.assertTrue(any(a["action"] == "workspace_data_deleted"
                            for a in audit))


if __name__ == "__main__":
    unittest.main()
