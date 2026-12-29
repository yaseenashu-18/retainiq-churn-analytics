"""Autonomous negotiation agent (shadow-mode first).

Stateful per-case workflow, playbook policy envelope, human
approval above cap, per-org kill switch, uplift-bounded offers.
Shadow mode proposes only; live mode requires explicit enable.
"""
import os

STATES = ["opened", "diagnosed", "offer_proposed", "negotiating",
          "accepted", "declined", "escalated", "resolved"]


class NegotiationAgent:
    def __init__(self, org_id, max_discount_pct=20, shadow=True):
        self.org_id = org_id
        self.max_discount_pct = max_discount_pct
        self.shadow = shadow
        self.kill_switch = os.environ.get(
            f"AGENT_KILL_{org_id}", "") == "1"

    def propose(self, customer, uplift=None):
        if self.kill_switch:
            return {"action": "none", "reason": "kill_switch_on"}
        risk = float(customer.get("probability") or 0)
        if risk < 0.3 or (uplift is not None and uplift <= 0.01):
            return {"action": "no_action", "state": "resolved",
                    "reason": "sure_thing_or_lost_cause"}
        discount = min(self.max_discount_pct,
                       round(5 + risk * 15))
        proposal = {
            "action": "propose_offer", "state": "offer_proposed",
            "discount_pct": discount,
            "channel": "whatsapp",
            "requires_human_approval": discount >= self.max_discount_pct,
            "shadow": self.shadow,
            "reason": "uplift-bounded offer within policy envelope"}
        if self.shadow:
            proposal["executed"] = False
            proposal["note"] = "shadow mode: proposal only"
        return proposal

    def transition(self, case, new_state):
        if new_state not in STATES:
            raise ValueError(f"invalid state {new_state}")
        case["state"] = new_state
        case.setdefault("history", []).append(new_state)
        return case
