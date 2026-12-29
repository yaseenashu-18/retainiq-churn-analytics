import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "production"))

from app.mlops import (drift_report, evaluate_and_gate,
                       performance_trigger,
                       population_stability_index)


class MlopsTests(unittest.TestCase):
    def test_psi_stable_vs_major_drift(self):
        random.seed(42)
        reference = [random.gauss(50, 10) for _ in range(2000)]
        same = [random.gauss(50, 10) for _ in range(2000)]
        shifted = [random.gauss(90, 10) for _ in range(2000)]
        self.assertLess(population_stability_index(reference, same), 0.1)
        report = drift_report({"monthly_charges": reference},
                              {"monthly_charges": shifted})
        self.assertEqual(report["overall"], "major")
        self.assertEqual(report["action"], "retrain_challenger")

    def test_performance_triggers(self):
        baseline = {"roc_auc": 0.8419, "ece": 0.0091}
        healthy = performance_trigger(
            baseline, {"roc_auc": 0.84, "ece": 0.012})
        self.assertFalse(healthy["retrain"])
        degraded = performance_trigger(
            baseline, {"roc_auc": 0.80, "ece": 0.06})
        self.assertTrue(degraded["retrain"])
        self.assertTrue(any("roc_auc" in r for r in degraded["reasons"]))
        self.assertTrue(any("calibration" in r
                            for r in degraded["reasons"]))

    def test_champion_challenger_gate(self):
        champion = {"roc_auc": 0.8419, "ece": 0.0091}
        weak = evaluate_and_gate(champion,
                                 {"roc_auc": 0.844, "ece": 0.008})
        self.assertFalse(weak["promote"])
        strong = evaluate_and_gate(champion,
                                   {"roc_auc": 0.86, "ece": 0.008})
        self.assertTrue(strong["promote"])
        self.assertEqual(len(strong["manifest"]["sha256"]), 64)
        miscalibrated = evaluate_and_gate(
            champion, {"roc_auc": 0.87, "ece": 0.08})
        self.assertFalse(miscalibrated["promote"])


if __name__ == "__main__":
    unittest.main()
