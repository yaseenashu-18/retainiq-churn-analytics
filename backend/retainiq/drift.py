"""Drift detection via Population Stability Index (PSI).

PSI < 0.1 stable, 0.1-0.25 moderate shift, > 0.25 major drift:
trigger retraining / shadow evaluation.
"""
import numpy as np
import pandas as pd


def psi_numeric(expected, actual, bins=10):
    expected = pd.Series(expected).dropna().astype(float)
    actual = pd.Series(actual).dropna().astype(float)
    if len(expected) < 20 or len(actual) < 20:
        return 0.0
    edges = np.unique(np.quantile(expected, np.linspace(0, 1, bins + 1)))
    if len(edges) < 3:
        return 0.0
    e = np.histogram(expected, bins=edges)[0] / len(expected)
    a = np.histogram(actual, bins=edges)[0] / len(actual)
    e = np.clip(e, 1e-4, None)
    a = np.clip(a, 1e-4, None)
    return float(np.sum((a - e) * np.log(a / e)))


def psi_categorical(expected, actual):
    e = pd.Series(expected).astype(str).value_counts(normalize=True)
    a = pd.Series(actual).astype(str).value_counts(normalize=True)
    keys = set(e.index) | set(a.index)
    total = 0.0
    for k in keys:
        ev, av = max(e.get(k, 0), 1e-4), max(a.get(k, 0), 1e-4)
        total += (av - ev) * np.log(av / ev)
    return float(total)


def drift_report(reference: pd.DataFrame, current: pd.DataFrame):
    report = {}
    for col in reference.columns:
        if col not in current.columns:
            continue
        if pd.api.types.is_numeric_dtype(reference[col]):
            value = psi_numeric(reference[col], current[col])
        else:
            value = psi_categorical(reference[col], current[col])
        level = "stable" if value < 0.1 else "moderate" if value < 0.25 else "major"
        report[col] = {"psi": round(value, 4), "level": level}
    major = [c for c, v in report.items() if v["level"] == "major"]
    return {"features": report, "major_drift": major,
            "action": "retrain_and_shadow" if major else "none"}
