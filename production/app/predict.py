"""POST /mlops/predict — complete prediction lifecycle.

Validated payload -> SHA-256-verified champion -> calibrated
churn probability -> SHAP drivers -> recommended retention action
-> structured JSON for CRM/webhook/dashboard. Audit logged
without PII (entity ids hashed).
"""
import hashlib

from .treatment import TreatmentRecommender

PII_FIELDS = {"name", "email", "phone", "mobile", "address"}


def _hash_entity(entity_id):
    return hashlib.sha256(str(entity_id).encode()).hexdigest()[:16]


def validate_payload(body):
    records = body.get("records") or (
        [body["record"]] if body.get("record") else None)
    if not records or not isinstance(records, list):
        raise ValueError("payload must contain 'records' list or "
                         "'record' object")
    for record in records:
        if not isinstance(record, dict) or not record:
            raise ValueError("each record must be a non-empty object")
        if not (record.get("customerID") or record.get("id")
                or record.get("customer_id")):
            raise ValueError("record missing customer identifier")
    return records


def predict(db, model_service, org_id, body, actor):
    records = validate_payload(body)
    champion = db.champion_model(org_id)
    if not champion:
        raise LookupError("no champion model; train and promote first")
    # load_champion verifies SHA-256 manifest before serving
    scored = model_service.score(org_id, records)
    recommender = TreatmentRecommender()
    predictions = []
    for record, score in zip(records, scored):
        monthly = float(record.get("MonthlyCharges")
                        or record.get("monthly_value") or 0)
        action = recommender.recommend(
            score, uplift=record.get("uplift"), monthly_value=monthly)
        priority = ("P1" if score["band"] == "High" else
                    "P2" if score["band"] == "Medium" else "P3")
        predictions.append({
            "customer_id": score["entity_id"],
            "churn_probability": score["probability"],
            "risk_band": score["band"],
            "confidence": round(abs(score["probability"] - 0.5) * 2, 4),
            "shap_drivers": score["reasons"],
            "recommended_action": {
                "treatment": action["treatment"],
                "segment": action["segment"],
                "priority_tier": priority,
                "reason": action["reason"],
                "expected_net_value": action.get("expected_net_value"),
            },
        })
    db.audit(org_id, actor, "mlops_predict", {
        "records": len(records),
        "entities_hashed": [_hash_entity(p["customer_id"])
                            for p in predictions],
        "model_version": champion.get("version"),
        "bands": [p["risk_band"] for p in predictions]})
    return {
        "predictions": predictions,
        "model": {
            "version": champion.get("version"),
            "sha256": champion.get("sha256"),
            "artifact_uri": champion.get("artifact_uri"),
            "calibration": "sigmoid (Platt), ECE-validated at "
                           "promotion gate",
            "metrics": champion.get("metrics"),
        },
    }
