"""FR-19 monthly executive report + FR-21 export/deletion."""
import csv
import io
import json


def monthly_report(db, org_id, month):
    overview = db.overview(org_id)
    priority = db.priority_customers(org_id, limit=20)
    audit = db.audit_entries(org_id, limit=200)
    actions = [a for a in audit if a["action"] in (
        "customer_contacted", "crm_outcome_synced", "mlops_predict",
        "event_ingested")]
    bands = overview.get("risk_bands", {})
    lines = [
        f"# RetainIQ Monthly Executive Summary — {month}",
        "",
        f"- Customers analysed: {overview['customers']}",
        f"- Customers scored: {overview['scores']}",
        f"- High risk: {bands.get('High', 0)}",
        f"- Medium risk: {bands.get('Medium', 0)}",
        f"- Low risk: {bands.get('Low', 0)}",
        f"- Retention actions logged: {len(actions)}",
        "",
        "## Priority customers",
    ]
    for customer in priority[:10]:
        lines.append(
            f"- {customer['entity_id']}: "
            f"{round(customer['probability'] * 100)}% risk "
            f"({customer['band']}) — "
            f"{', '.join(customer.get('reasons') or [])}")
    lines += ["", "## Retention action audit"]
    for action in actions[:20]:
        lines.append(f"- {action['action']} by {action['actor']}")
    return {"month": month, "kpis": overview,
            "risk_bands": bands, "actions": len(actions),
            "markdown": "\n".join(lines)}


def export_workspace(db, org_id, fmt="json"):
    overview = db.overview(org_id)
    priority = db.priority_customers(org_id, limit=10000)
    audit = db.audit_entries(org_id, limit=10000)
    if fmt == "csv":
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(["entity_id", "probability", "band",
                         "reasons", "model_version"])
        for row in priority:
            writer.writerow([row["entity_id"], row["probability"],
                             row["band"],
                             ";".join(row.get("reasons") or []),
                             row.get("model_version")])
        return {"format": "csv", "content": buffer.getvalue(),
                "rows": len(priority)}
    return {"format": "json",
            "content": json.dumps(
                {"overview": overview, "scores": priority,
                 "audit": audit}, default=str),
            "rows": len(priority)}


def delete_workspace(db, org_id, confirmation, actor):
    """Destructive purge; typed confirmation required."""
    if confirmation != "DELETE MY DATA":
        raise PermissionError(
            "typed confirmation 'DELETE MY DATA' required")
    from sqlalchemy import text
    tables = ["scores", "feature_events", "jobs",
              "webhook_nonces"]
    deleted = {}
    with db.session(org_id) as session:
        for table in tables:
            try:
                result = session.execute(
                    text(f"DELETE FROM {table} WHERE org_id = :org"),
                    {"org": str(org_id)})
                deleted[table] = result.rowcount
            except Exception:
                session.rollback()
                deleted[table] = 0
        session.commit()
    db.audit(org_id, actor, "workspace_data_deleted", deleted)
    return {"deleted": deleted, "org_id": str(org_id)}
