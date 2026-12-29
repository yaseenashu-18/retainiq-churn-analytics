"""Stateful playbook orchestration + bi-directional CRM sync.

Intervention states: sent -> delivered -> opened -> responded |
ignored -> escalated -> resolved. SLA expiry escalates to a human.
CRM callbacks (Salesforce/Zendesk/WhatsApp) sync outcomes back.
"""
import time

STATES = ["sent", "delivered", "opened", "responded", "ignored",
          "escalated", "resolved"]
TRANSITIONS = {
    "sent": {"delivered", "ignored", "escalated"},
    "delivered": {"opened", "ignored", "escalated"},
    "opened": {"responded", "ignored", "escalated"},
    "responded": {"resolved", "escalated"},
    "ignored": {"escalated", "resolved"},
    "escalated": {"resolved"},
    "resolved": set(),
}


class Intervention:
    def __init__(self, org_id, customer_id, playbook, sla_hours=48):
        self.org_id, self.customer_id = org_id, customer_id
        self.playbook = playbook
        self.state = "sent"
        self.created_at = time.time()
        self.sla_seconds = sla_hours * 3600
        self.history = [("sent", self.created_at)]

    def transition(self, new_state):
        if new_state not in TRANSITIONS[self.state]:
            raise ValueError(
                f"invalid transition {self.state} -> {new_state}")
        self.state = new_state
        self.history.append((new_state, time.time()))
        return self.state

    def sla_breached(self, now=None):
        now = now or time.time()
        return (self.state in ("sent", "delivered", "opened", "ignored")
                and now - self.created_at > self.sla_seconds)

    def check_escalation(self, now=None):
        if self.sla_breached(now):
            self.transition("escalated")
            return {"escalated": True,
                    "assign_to": "human_account_manager",
                    "customer": self.customer_id}
        return {"escalated": False, "state": self.state}


def crm_callback(db, org_id, payload, actor="crm_sync"):
    """Inbound outcome sync from Salesforce/Zendesk/WhatsApp."""
    customer = str(payload.get("customer_id") or "")
    outcome = payload.get("outcome") or payload.get("state") or ""
    if not customer or outcome not in STATES + ["retained", "churned"]:
        raise ValueError("invalid CRM callback payload")
    db.ingest_records(org_id, [{
        "customerID": customer, "crm_outcome": outcome,
        "crm_source": payload.get("source", "crm")}],
        source="crm_sync")
    db.audit(org_id, actor, "crm_outcome_synced",
             {"customer": customer, "outcome": outcome})
    return {"synced": True, "customer": customer, "outcome": outcome}
