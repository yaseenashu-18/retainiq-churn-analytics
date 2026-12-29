"""Real-time anomaly detector for streaming events.

Robust z-score (median/MAD) per event type over a rolling baseline.
Normal noise is filtered; adverse anomalies trigger re-scoring.
"""
import statistics

BASELINE_MIN = 5
Z_THRESHOLD = 3.5


class AnomalyDetector:
    def __init__(self, z_threshold=Z_THRESHOLD):
        self.z_threshold = z_threshold
        self.history = {}

    def observe(self, event_type, value):
        series = self.history.setdefault(event_type, [])
        result = self._score(series, value)
        series.append(float(value))
        if len(series) > 500:
            del series[:100]
        return result

    def _score(self, series, value):
        value = float(value)
        if len(series) < BASELINE_MIN:
            # Cold start: adverse event types still re-score.
            return {"anomaly": True, "reason": "cold_start_adverse_event",
                    "z_score": None, "trigger_rescore": True}
        median = statistics.median(series)
        mad = statistics.median([abs(x - median) for x in series]) or 1e-9
        z = 0.6745 * (value - median) / mad
        anomaly = z >= self.z_threshold and (value - median) >= 3
        return {"anomaly": anomaly, "z_score": round(z, 3),
                "median": median,
                "reason": "adverse_spike" if anomaly else "normal_noise",
                "trigger_rescore": anomaly}


_DETECTOR = AnomalyDetector()


def check_event(event):
    value = event.get("value", 1)
    try:
        value = float(value)
    except (TypeError, ValueError):
        value = 1.0
    return _DETECTOR.observe(event.get("type", "custom"), value)
