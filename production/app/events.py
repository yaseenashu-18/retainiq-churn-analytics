"""Hybrid ingestion: real-time events into the same point-in-time
feature store as CSV batch, triggering immediate re-scoring.

Event types: payment_failure, dropped_call, visit_gap,
support_escalation, login_drop, order_cancelled, custom.
Kafka-ready: the same handler consumes webhook posts today and a
Kafka consumer can call ingest_event per message unchanged.
"""
import time

ADVERSE_EVENTS = {
    "payment_failure": ("payment_failures_30d", 1),
    "dropped_call": ("dropped_calls_7d", 1),
    "visit_gap": ("days_since_visit", None),
    "support_escalation": ("support_escalations_30d", 1),
    "login_drop": ("login_drop_flag", 1),
    "order_cancelled": ("cancelled_orders_30d", 1),
}


def ingest_event(db, org_id, event, queue=None, actor="event_stream"):
    entity = str(event.get("customer_id") or event.get("entity_id") or "")
    if not entity:
        raise ValueError("event missing customer_id")
    event_type = event.get("type", "custom")
    ts = float(event.get("timestamp") or time.time())
    feature, default = ADVERSE_EVENTS.get(event_type, (event_type, 1))
    value = event.get("value", default)
    record = {"customerID": entity, feature: value,
              "last_event_type": event_type, "last_event_time": ts}
    from .anomaly import check_event
    anomaly = check_event(event)
    record["anomaly_flag"] = 1 if anomaly["anomaly"] else 0
    result = db.ingest_records(org_id, [record], source="event_stream")
    db.audit(org_id, actor, "event_ingested",
             {"entity": entity, "type": event_type})
    if not anomaly["trigger_rescore"]:
        return {"accepted": True, "entity": entity, "type": event_type,
                "feature": feature, "anomaly": anomaly,
                "rescore_job": None, **result}
    job = db.enqueue_job(org_id, "score_batch",
                         {"records": [record], "reason": event_type},
                         idempotency_key=f"event:{entity}:{ts}")
    if queue and not job.get("duplicate"):
        queue.enqueue("score_batch", org_id,
                      {"job_id": job["id"], "records": [record]},
                      idempotency_key=f"event:{entity}:{ts}")
    return {"accepted": True, "entity": entity, "type": event_type,
            "feature": feature, "anomaly": anomaly,
            "rescore_job": job["id"], **result}
