"""Dynamic treatment assignment from causal uplift + feedback.

Segments from T-Learner uplift:
  persuadable/high_uplift -> targeted intervention
  sure_thing -> no action (would stay anyway)
  lost_cause -> no expensive action
Recommendation weights re-learn from closed-loop outcomes
(contact/CRM feedback) with a lightweight bandit-style update.
"""
TREATMENTS = {
    "targeted_discount": {"cost": 150, "base_roi": 0.9},
    "free_addon": {"cost": 80, "base_roi": 0.75},
    "personal_call": {"cost": 40, "base_roi": 0.65},
    "no_action": {"cost": 0, "base_roi": 0.0},
}


class TreatmentRecommender:
    def __init__(self):
        self.weights = {name: spec["base_roi"]
                        for name, spec in TREATMENTS.items()}
        self.counts = {name: 0 for name in TREATMENTS}

    def recommend(self, customer, uplift=None, monthly_value=0):
        risk = float(customer.get("probability") or 0)
        if uplift is not None and uplift <= 0.01:
            segment = "sure_thing" if risk < 0.3 else "lost_cause"
            return {"treatment": "no_action", "segment": segment,
                    "reason": "Uplift shows intervention would not "
                              "change the outcome."}
        if risk < 0.3:
            return {"treatment": "no_action", "segment": "sure_thing",
                    "reason": "Low risk; avoid unnecessary offers."}
        best, best_score = None, -1
        for name, spec in TREATMENTS.items():
            if name == "no_action":
                continue
            expected = (self.weights[name] * max(uplift or risk, 0.05)
                        * max(monthly_value, 100))
            score = expected - spec["cost"]
            if score > best_score:
                best, best_score = name, score
        return {"treatment": best, "segment": "persuadable",
                "expected_net_value": round(best_score, 2),
                "reason": "Highest expected ROI for this customer."}

    def learn(self, treatment, retained: bool, learning_rate=0.1):
        """Closed-loop re-weighting from contact/CRM outcomes."""
        if treatment not in self.weights or treatment == "no_action":
            return self.weights
        self.counts[treatment] += 1
        reward = 1.0 if retained else 0.0
        self.weights[treatment] += learning_rate * (
            reward - self.weights[treatment])
        return self.weights
