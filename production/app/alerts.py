"""SLA/alert evaluator: high-value High-risk transitions and
SLA breaches -> email/WhatsApp alerts with duplicate suppression.
"""
import os
import time


def evaluate_alerts(db, org_id, notify=None):
    """notify(channel, message) injectable; default SMTP/WhatsApp
    OSS via outreach adapters when configured."""
    sent = []
    now = time.time()
    for item in db.list_interventions(org_id):
        if item["status"] in ("sent", "delivered", "opened",
                              "ignored") and item["sla_due_at"] < now:
            key = f"sla:{item['id']}"
            if db.record_alert(org_id, key, "email",
                               {"customer": item["customer_id"],
                                "playbook": item["playbook"]}):
                db.update_intervention(org_id, item["id"], "escalated")
                message = (f"SLA breached: {item['customer_id']} "
                           f"({item['playbook']}) escalated to "
                           "account manager")
                _dispatch(notify, message)
                sent.append({"type": "sla_breach",
                             "customer": item["customer_id"]})
    for customer in db.priority_customers(org_id, limit=100):
        if customer["band"] == "High" and customer["probability"] >= 0.85:
            key = f"highrisk:{customer['entity_id']}:v{customer.get('model_version')}"
            if db.record_alert(org_id, key, "whatsapp",
                               {"probability": customer["probability"]}):
                message = (f"High-risk alert: {customer['entity_id']} "
                           f"at {round(customer['probability'] * 100)}% "
                           "churn risk")
                _dispatch(notify, message)
                sent.append({"type": "high_risk",
                             "customer": customer["entity_id"]})
    if sent:
        db.audit(org_id, "alert_evaluator", "alerts_sent",
                 {"count": len(sent)})
    return {"alerts_sent": sent, "count": len(sent)}


def _dispatch(notify, message):
    if notify:
        notify("email", message)
        return
    from .outreach import WhatsAppOSSAdapter, send_email_smtp
    alert_email = os.environ.get("ALERT_EMAIL")
    if alert_email:
        send_email_smtp(alert_email, "RetainIQ alert", message)
    alert_whatsapp = os.environ.get("ALERT_WHATSAPP_TO")
    if alert_whatsapp:
        WhatsAppOSSAdapter().send(alert_whatsapp, message)
