import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "production"))

from app.continuous_training import (PER_EVENT_UPDATE_PROHIBITED,
                                     BaselineLock,
                                     ContinuousTrainingPolicy)


class ContinuousTrainingTests(unittest.TestCase):
    def test_baseline_locked_per_event_prohibited(self):
        self.assertTrue(PER_EVENT_UPDATE_PROHIBITED)
        lock = BaselineLock({"roc_auc": 0.84})
        self.assertEqual(len(lock.sha256), 64)
        with self.assertRaises(PermissionError):
            lock.update_parameters({"roc_auc": 0.9})
        self.assertEqual(lock.manifest["roc_auc"], 0.84)

    def test_retrain_triggers(self):
        policy = ContinuousTrainingPolicy(volume_threshold=10000,
                                          max_age_days=30)
        now = time.time()
        self.assertFalse(policy.should_retrain(500, now, now)["retrain"])
        self.assertEqual(
            policy.should_retrain(10000, now, now)["trigger"],
            "volume_threshold")
        self.assertEqual(
            policy.should_retrain(10, now - 31 * 86400, now)["trigger"],
            "elapsed_time")

    def test_champion_challenger_promotion_gate(self):
        policy = ContinuousTrainingPolicy()
        champion = {"roc_auc": 0.84, "ece": 0.02}
        weak = policy.champion_challenger(
            champion, {"roc_auc": 0.842, "ece": 0.01})
        self.assertFalse(weak["promote"])
        strong = policy.champion_challenger(
            champion, {"roc_auc": 0.86, "ece": 0.015})
        self.assertTrue(strong["promote"])
        self.assertEqual(len(strong["manifest"]["sha256"]), 64)
        badly_calibrated = policy.champion_challenger(
            champion, {"roc_auc": 0.87, "ece": 0.09})
        self.assertFalse(badly_calibrated["promote"])


if __name__ == "__main__":
    unittest.main()
