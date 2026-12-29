import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "production"))

from app.alerts import evaluate_alerts
from app.db import Database
from app.ssrf import pinned_target


class BlockerTests(unittest.TestCase):
    def setUp(self):
        self.db = Database("sqlite://")
        self.db.create_all()

    def test_dashboard_no_hardcoded_sample_state(self):
        html = (ROOT / "production/dashboard/index.html").read_text()
        for marker in ("Priya Nair", "Rajesh Kulkarni", "Acme Telecom",
                       "26.54%", "AC-4821"):
            self.assertNotIn(marker, html)
        for endpoint in ("/customers/priority", "/segments",
                         "/playbooks", "/team", "/models", "/audit",
                         "/overview", "/me"):
            self.assertIn(endpoint, html)
        self.assertIn("No data yet", html)
        self.assertIn("Could not load live data", html)

    def test_interventions_persist_and_alerts_dedupe(self):
        item = self.db.create_intervention(
            "org-1", "C1", "rescue", owner="u1", sla_hours=-1)
        self.assertEqual(
            len(self.db.list_interventions("org-1")), 1)
        self.db.save_scores("org-1", [{
            "entity_id": "C9", "probability": 0.92, "band": "High",
            "reasons": ["early_tenure"], "model_version": 1}])
        notified = []
        first = evaluate_alerts(
            self.db, "org-1",
            notify=lambda channel, msg: notified.append(msg))
        self.assertEqual(first["count"], 2)
        second = evaluate_alerts(
            self.db, "org-1",
            notify=lambda channel, msg: notified.append(msg))
        self.assertEqual(second["count"], 0)  # duplicate suppression
        escalated = self.db.list_interventions("org-1",
                                               status="escalated")
        self.assertEqual(len(escalated), 1)

    def test_ssrf_pinning(self):
        def resolver(host, port, proto=None):
            return [(2, 1, 6, "", ("93.184.216.34", port))]
        pinned = pinned_target("https://example.com/hook",
                               resolver=resolver)
        self.assertEqual(pinned["pinned_ip"], "93.184.216.34")
        self.assertEqual(pinned["host_header"], "example.com")

        def private_resolver(host, port, proto=None):
            return [(2, 1, 6, "", ("10.0.0.5", port))]
        with self.assertRaises(ValueError):
            pinned_target("https://evil.example/hook",
                          resolver=private_resolver)

    def test_deprecated_api_archived(self):
        self.assertFalse(
            (ROOT / "backend/retainiq/api.py").exists())
        self.assertTrue((ROOT / "archive/deprecated-api.py").exists())

    def test_ci_and_migrations_present(self):
        self.assertTrue(
            (ROOT / ".github/workflows/ci.yml").exists())
        self.assertTrue(
            (ROOT / "alembic/versions/0001_baseline_schema.py")
            .exists())
        requirements = (ROOT / "production/requirements.txt").read_text()
        self.assertIn("fastapi==", requirements)


if __name__ == "__main__":
    unittest.main()
