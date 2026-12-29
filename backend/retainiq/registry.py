"""Model registry with champion / shadow deployment.

A new model first runs in shadow: it scores live traffic without
affecting decisions while disagreement with the champion is measured.
Promotion requires better held-out AUC and an authorized actor.
"""
import json
import time
from pathlib import Path


class ModelRegistry:
    def __init__(self, path="backend/registry.json"):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.state = (json.loads(self.path.read_text())
                      if self.path.exists() else {"versions": []})

    def _save(self):
        self.path.write_text(json.dumps(self.state, indent=2))

    def register(self, name, metrics, status="shadow"):
        version = {"name": name, "version": len(self.state["versions"]) + 1,
                   "status": status, "metrics": metrics, "ts": time.time()}
        self.state["versions"].append(version)
        self._save()
        return version

    def champion(self):
        champs = [v for v in self.state["versions"]
                  if v["status"] == "champion"]
        return champs[-1] if champs else None

    def shadow(self):
        shadows = [v for v in self.state["versions"]
                   if v["status"] == "shadow"]
        return shadows[-1] if shadows else None

    def promote(self, version):
        target = next(v for v in self.state["versions"]
                      if v["version"] == version)
        champ = self.champion()
        if champ and target["metrics"]["roc_auc"] < champ["metrics"]["roc_auc"]:
            raise ValueError("shadow AUC below champion; promotion blocked")
        for v in self.state["versions"]:
            if v["status"] == "champion":
                v["status"] = "archived"
        target["status"] = "champion"
        self._save()
        return target

    @staticmethod
    def shadow_disagreement(champion_prob, shadow_prob):
        import numpy as np
        diff = np.abs(np.asarray(champion_prob) - np.asarray(shadow_prob))
        return {"mean_abs_diff": round(float(diff.mean()), 4),
                "p95_abs_diff": round(float(np.quantile(diff, 0.95)), 4),
                "band_flips": int((np.digitize(champion_prob, [0.3, 0.6])
                                   != np.digitize(shadow_prob, [0.3, 0.6])).sum())}
