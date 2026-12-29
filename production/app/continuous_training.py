"""Drift-proof continuous training policy.

Baseline parameters are LOCKED. Per-event fine-tuning is explicitly
prohibited (catastrophic forgetting). Retraining triggers only on
volume or elapsed-time thresholds, then champion-challenger
validation on a fresh holdout; promotion via SHA-256 manifest only
if accuracy AND calibration measurably improve.
"""
import hashlib
import json
import time

PER_EVENT_UPDATE_PROHIBITED = True


class BaselineLock:
    """Immutable baseline: any attempt to mutate locked parameters
    raises. New versions are created, never edited in place."""

    def __init__(self, manifest):
        self._manifest = json.loads(json.dumps(manifest))
        self.sha256 = hashlib.sha256(
            json.dumps(manifest, sort_keys=True).encode()).hexdigest()
        self.locked_at = time.time()

    @property
    def manifest(self):
        return json.loads(json.dumps(self._manifest))

    def update_parameters(self, *_args, **_kwargs):
        raise PermissionError(
            "Baseline parameters are locked. Per-event updating is "
            "prohibited; retrain via champion-challenger instead.")


class ContinuousTrainingPolicy:
    def __init__(self, volume_threshold=10000, max_age_days=30,
                 min_auc_gain=0.005, max_ece=0.05):
        self.volume_threshold = volume_threshold
        self.max_age_seconds = max_age_days * 86400
        self.min_auc_gain = min_auc_gain
        self.max_ece = max_ece

    def should_retrain(self, new_rows_since_baseline,
                       baseline_created_at, now=None):
        now = now or time.time()
        if new_rows_since_baseline >= self.volume_threshold:
            return {"retrain": True, "trigger": "volume_threshold",
                    "new_rows": new_rows_since_baseline}
        if now - baseline_created_at >= self.max_age_seconds:
            return {"retrain": True, "trigger": "elapsed_time",
                    "age_days": round((now - baseline_created_at)
                                      / 86400, 1)}
        return {"retrain": False,
                "reason": "below volume and time thresholds; "
                          "per-event updates prohibited"}

    def champion_challenger(self, champion, challenger):
        """Promote only on measurable AUC gain AND calibration
        (ECE) not worse than champion and within bound."""
        auc_gain = challenger["roc_auc"] - champion["roc_auc"]
        calibration_ok = (challenger["ece"] <= champion["ece"]
                          and challenger["ece"] <= self.max_ece)
        promote = auc_gain >= self.min_auc_gain and calibration_ok
        manifest = None
        if promote:
            manifest = {
                "promoted": True,
                "sha256": hashlib.sha256(json.dumps(
                    challenger, sort_keys=True).encode()).hexdigest(),
                "auc_gain": round(auc_gain, 4),
                "challenger": challenger}
        return {"promote": promote, "auc_gain": round(auc_gain, 4),
                "calibration_ok": calibration_ok,
                "manifest": manifest,
                "reason": ("measurable improvement; promote via "
                           "SHA-256 manifest" if promote else
                           "challenger did not measurably improve; "
                           "champion retained")}
