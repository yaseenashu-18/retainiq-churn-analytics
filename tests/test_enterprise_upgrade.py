import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "production"))

from app.agent import NegotiationAgent  # noqa: E402
from app.macaroons import mint, verify  # noqa: E402
from app.metering import Metering  # noqa: E402
from app.policy import evaluate  # noqa: E402
from app.rebac import ReBAC  # noqa: E402
from app.semantic_fabric import SemanticFabric  # noqa: E402


class EnterpriseUpgradeTests(unittest.TestCase):
    def test_rebac_computed_usersets_and_parent(self):
        rebac = ReBAC()
        rebac.write("org:acme", "admin", "user:priya")
        rebac.write("workspace:prod", "parent", "org:acme")
        rebac.write("customer:C1", "parent", "workspace:prod")
        self.assertTrue(rebac.check("user:priya", "viewer",
                                    "customer:C1"))
        self.assertFalse(rebac.check("user:other", "viewer",
                                     "customer:C1"))

    def test_policy_default_deny_mfa_cooling(self):
        self.assertFalse(evaluate(["viewer"], "export",
                                  {"mfa": True})["allow"])
        self.assertFalse(evaluate(["admin"], "export",
                                  {"mfa": False})["allow"])
        self.assertTrue(evaluate(["admin"], "export",
                                 {"mfa": True})["allow"])
        self.assertFalse(evaluate(
            ["admin"], "delete", {"customers": 20000})["allow"])

    def test_macaroon_caveats(self):
        token = mint("org-1", "events:write",
                     caveats=["max_records=100", "mfa=required"])
        self.assertTrue(verify(token, "org-1", "events:write",
                               {"records": 10, "mfa": True})["valid"])
        self.assertFalse(verify(token, "org-1", "events:write",
                                {"records": 500, "mfa": True})["valid"])
        self.assertFalse(verify(token, "org-2", "events:write",
                                {"mfa": True})["valid"])

    def test_metering_thresholds(self):
        metering = Metering(limits={"predictions": 10})
        for i in range(10):
            status = metering.record("org-1", "predictions",
                                     idempotency_key=f"k{i}")
        self.assertTrue(status["hard_limit"])
        self.assertFalse(metering.authorize(
            "org-1", "predict", "predictions")["allow"])
        self.assertTrue(metering.authorize("org-1", "export")["allow"])
        duplicate = metering.record("org-1", "predictions",
                                    idempotency_key="k0")
        self.assertEqual(duplicate["used"], 10)

    def test_agent_shadow_and_semantic_fabric(self):
        agent = NegotiationAgent("org-1", shadow=True)
        proposal = agent.propose({"probability": 0.9}, uplift=0.3)
        self.assertEqual(proposal["action"], "propose_offer")
        self.assertFalse(proposal["executed"])
        fabric = SemanticFabric()
        mapped = fabric.map_column("monthly_recurring_revenue")
        self.assertEqual(mapped["primitive"], "monetary")
        self.assertIn(mapped["tier"], ("auto", "confirm", "block"))

    def test_frontend_enterprise_markers_no_mock(self):
        html = (ROOT / "production/dashboard/index.html").read_text()
        for marker in ("commandPalette", "inspectorDrawer",
                       "RetainAILive",
                       "toastQueue", "bulkBar", "data-theme"):
            self.assertIn(marker, html)
        for mock in ("Priya Nair", "Acme Telecom", "Rajesh Kulkarni",
                     "admin@acmetelecom.in"):
            self.assertNotIn(mock, html)


if __name__ == "__main__":
    unittest.main()
