"""Production MLOps loop: drift detection, performance triggers,
automated champion-challenger promotion gate.

1. Drift: Population Stability Index (PSI) per feature between
   baseline reference and current feature-store window.
2. Triggers: ROC-AUC drop / calibration (ECE) degradation /
   major drift — not volume alone.
3. Gate: challenger evaluated on holdout; promoted via SHA-256
   manifest ONLY on demonstrable accuracy + calibration gain.
"""
import hashlib
import json
import math

PSI_STABLE = 0.10
PSI_MAJOR = 0.25


def population_stability_index(expected, actual, bins=10):
    expected = [float(x) for x in expected]
    actual = [float(x) for x in actual]
    if not expected or not actual:
        return 0.0
    lo, hi = min(expected), max(expected)
    if hi == lo:
        return 0.0
    width = (hi - lo) / bins

    def proportions(values):
        counts = [0] * bins
        for value in values:
            index = min(bins - 1, max(0, int((value - lo) / width)))
            counts[index] += 1
        return [max(c / len(values), 1e-4) for c in counts]

    exp_p, act_p = proportions(expected), proportions(actual)
    return round(sum((a - e) * math.log(a / e)
                     for e, a in zip(exp_p, act_p)), 4)


def drift_report(reference: dict, current: dict):
    """reference/current: {feature: [values]} from feature store."""
    features = {}
    worst = "stable"
    for feature, ref_values in reference.items():
        if feature not in current:
            continue
        psi = population_stability_index(ref_values, current[feature])
        level = ("major" if psi >= PSI_MAJOR else
                 "moderate" if psi >= PSI_STABLE else "stable")
        features[feature] = {"psi": psi, "level": level}
        if level == "major":
            worst = "major"
        elif level == "moderate" and worst == "stable":
            worst = "moderate"
    return {"features": features, "overall": worst,
            "action": ("retrain_challenger" if worst == "major"
                       else "monitor")}


def performance_trigger(baseline_metrics, current_metrics,
                        max_auc_drop=0.02, max_ece=0.05,
                        max_ece_increase=0.02):
    reasons = []
    auc_drop = baseline_metrics["roc_auc"] - current_metrics["roc_auc"]
    if auc_drop >= max_auc_drop:
        reasons.append(f"roc_auc dropped {round(auc_drop, 4)}")
    if current_metrics["ece"] > max_ece:
        reasons.append(f"calibration ece {current_metrics['ece']} "
                       f"above {max_ece}")
    ece_increase = current_metrics["ece"] - baseline_metrics["ece"]
    if ece_increase >= max_ece_increase:
        reasons.append(f"calibration degraded {round(ece_increase, 4)}")
    return {"retrain": bool(reasons), "reasons": reasons,
            "auc_drop": round(auc_drop, 4)}


def evaluate_and_gate(champion_metrics, challenger_metrics,
                      min_auc_gain=0.005, max_ece=0.05):
    auc_gain = (challenger_metrics["roc_auc"]
                - champion_metrics["roc_auc"])
    calibration_ok = (challenger_metrics["ece"]
                      <= champion_metrics["ece"]
                      and challenger_metrics["ece"] <= max_ece)
    promote = auc_gain >= min_auc_gain and calibration_ok
    manifest = None
    if promote:
        payload = {"challenger": challenger_metrics,
                   "auc_gain": round(auc_gain, 4)}
        manifest = {**payload, "sha256": hashlib.sha256(
            json.dumps(payload, sort_keys=True).encode()).hexdigest()}
    return {"promote": promote, "auc_gain": round(auc_gain, 4),
            "calibration_ok": calibration_ok, "manifest": manifest,
            "decision": ("PROMOTE via SHA-256 manifest" if promote
                         else "RETAIN champion")}
