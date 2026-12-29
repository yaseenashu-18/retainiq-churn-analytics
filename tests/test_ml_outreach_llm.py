import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent.parent / "production"))

from app.anomaly import AnomalyDetector
from app.feedback_cluster import cluster_notes, tag_note
from app.intelligence import answer_question, mask_pii
from app.outreach import action_link


class MlOutreachLlmTests(unittest.TestCase):
    def test_anomaly_filters_noise_triggers_spike(self):
        detector = AnomalyDetector()
        for value in [1, 1, 2, 1, 2, 1, 2, 1]:
            detector.observe("payment_failure", value)
        noise = detector.observe("payment_failure", 2)
        self.assertFalse(noise["trigger_rescore"])
        spike = detector.observe("payment_failure", 25)
        self.assertTrue(spike["anomaly"])
        self.assertTrue(spike["trigger_rescore"])

    def test_feedback_clusterer_themes(self):
        self.assertEqual(tag_note("bill too expensive, payment issue")
                         ["theme"], "billing_price")
        result = cluster_notes([
            "billing too high", "expensive charges",
            "network speed slow", "frequent outage dropped calls",
            "support ticket no response"])
        self.assertTrue(result["clusters"])
        self.assertEqual(sum(c["size"] for c in result["clusters"]), 5)

    def test_action_links(self):
        self.assertEqual(action_link("call", "+919999999999"),
                         "tel:+919999999999")
        self.assertTrue(action_link("email", "a@b.in")
                        .startswith("mailto:"))
        self.assertIn("wa.me/919999999999",
                      action_link("whatsapp", "+91 99999 99999"))

    def test_pii_masking_and_fallback(self):
        masked = mask_pii("Call Rajesh at +91 98765 43210 or "
                          "rajesh@example.com")
        self.assertNotIn("98765", masked)
        self.assertNotIn("rajesh@example.com", masked)
        with patch.dict(os.environ, {"LLM_API_KEY": "bad-key"}), \
                patch("app.intelligence._llm_answer",
                      side_effect=Exception("429")):
            answer = answer_question("Why flagged?", {
                "customers": [{"probability": 0.9,
                               "reasons": ["early_tenure"]}],
                "drivers": ["early_tenure"]})
        self.assertFalse(answer["llm_used"])
        self.assertIn("90%", answer["answer"])


if __name__ == "__main__":
    unittest.main()
