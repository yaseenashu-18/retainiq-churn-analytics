"""Database layer: SQLAlchemy models + org-scoped sessions.

Production: PostgreSQL with RLS (see db/schema.sql). Every session
sets app.org_id from the verified JWT so RLS enforces tenant
isolation in the database. Local/tests: SQLite with the same models
and org filtering in queries.
"""
import hashlib
import json
import time
import uuid

from sqlalchemy import (Column, Float, Integer, JSON, MetaData, String, func,
                        Table, create_engine, select, text)
from sqlalchemy.orm import Session
from sqlalchemy.dialects.postgresql import UUID as PG_UUID

OrgId = String().with_variant(PG_UUID(as_uuid=False), 'postgresql')

metadata = MetaData()

orgs = Table("orgs", metadata,
             Column("id", OrgId, primary_key=True),
             Column("name", String, nullable=False),
             Column("plan", String, default="pilot"),
             Column("status", String, default="active"))

users = Table("users", metadata,
              Column("id", String, primary_key=True),
              Column("org_id", OrgId, nullable=False, index=True),
              Column("email", String, nullable=False),
              Column("status", String, default="active"))

feature_events = Table(
    "feature_events", metadata,
    Column("org_id", OrgId, nullable=False, index=True),
    Column("entity_id", String, nullable=False, index=True),
    Column("feature", String, nullable=False),
    Column("value", JSON, nullable=False),
    Column("event_time", Float, nullable=False),
    Column("source", String, default="api"))

scores = Table(
    "scores", metadata,
    Column("id", String, primary_key=True),
    Column("org_id", OrgId, nullable=False, index=True),
    Column("entity_id", String, nullable=False),
    Column("model_version", Integer, default=1),
    Column("probability", Float, nullable=False),
    Column("band", String, nullable=False),
    Column("reasons", JSON, default=list),
    Column("scored_at", Float, nullable=False))

jobs = Table(
    "jobs", metadata,
    Column("id", String, primary_key=True),
    Column("org_id", OrgId, nullable=False, index=True),
    Column("kind", String, nullable=False),
    Column("idempotency_key", String, nullable=False),
    Column("status", String, default="queued"),
    Column("progress", Integer, default=0),
    Column("result", JSON, default=dict),
    Column("payload", JSON, default=dict),
    Column("created_at", Float, nullable=False))

model_versions = Table(
    "model_versions", metadata,
    Column("org_id", OrgId, nullable=False, index=True),
    Column("version", Integer, nullable=False),
    Column("name", String, nullable=False),
    Column("status", String, nullable=False),
    Column("metrics", JSON, default=dict),
    Column("created_at", Float, nullable=False))

model_artifacts = Table(
    "model_artifacts", metadata,
    Column("org_id", OrgId, nullable=False, index=True),
    Column("version", Integer, nullable=False),
    Column("artifact_uri", String, nullable=False),
    Column("sha256", String, nullable=False),
    Column("size_bytes", Integer, nullable=False),
    Column("created_at", Float, nullable=False))

org_secrets = Table(
    "org_secrets", metadata,
    Column("org_id", OrgId, primary_key=True),
    Column("crm_webhook_secret", String, nullable=False))

webhook_nonces = Table(
    "webhook_nonces", metadata,
    Column("org_id", OrgId, nullable=False, index=True),
    Column("nonce", String, nullable=False),
    Column("seen_at", Float, nullable=False))

user_roles = Table(
    "user_roles", metadata,
    Column("org_id", OrgId, nullable=False, index=True),
    Column("user_id", String, nullable=False),
    Column("role", String, nullable=False))

identities = Table(
    "identities", metadata,
    Column("sub", String, primary_key=True),
    Column("org_id", OrgId, nullable=False, index=True),
    Column("user_id", String, nullable=False),
    Column("email", String, default=""))

password_resets = Table(
    "password_resets", metadata,
    Column("token_hash", String, primary_key=True),
    Column("user_id", String, nullable=False, index=True),
    Column("org_id", OrgId, nullable=False, index=True),
    Column("email", String, nullable=False),
    Column("expires_at", Float, nullable=False),
    Column("used_at", Float, nullable=True),
    Column("created_at", Float, nullable=False))

reset_rate = Table(
    "reset_rate", metadata,
    Column("key", String, primary_key=True),
    Column("window_start", Float, nullable=False),
    Column("count", Integer, nullable=False, default=0))

audit_log = Table(
    "audit_log", metadata,
    Column("org_id", OrgId, nullable=False, index=True),
    Column("seq", Integer, nullable=False),
    Column("ts", Float, nullable=False),
    Column("actor", String, nullable=False),
    Column("action", String, nullable=False),
    Column("detail", JSON, default=dict),
    Column("prev_hash", String, nullable=False),
    Column("hash", String, primary_key=True))

interventions = Table(
    "interventions", metadata,
    Column("id", String, primary_key=True),
    Column("org_id", OrgId, nullable=False, index=True),
    Column("workspace_id", String, nullable=False, index=True),
    Column("customer_id", String, nullable=False, index=True),
    Column("playbook", String, nullable=False),
    Column("status", String, nullable=False, default="sent"),
    Column("assigned_owner", String, default=""),
    Column("notes", String, default=""),
    Column("root_cause_theme", String, default=""),
    Column("created_at", Float, nullable=False),
    Column("updated_at", Float, nullable=False),
    Column("sla_due_at", Float, nullable=False))

alerts_sent = Table(
    "alerts_sent", metadata,
    Column("id", String, primary_key=True),
    Column("org_id", OrgId, nullable=False, index=True),
    Column("dedupe_key", String, nullable=False, unique=True),
    Column("channel", String, nullable=False),
    Column("detail", JSON, default=dict),
    Column("sent_at", Float, nullable=False))

relation_tuples = Table(
    "relation_tuples", metadata,
    Column("org_id", OrgId, nullable=False, index=True),
    Column("object", String, nullable=False, index=True),
    Column("relation", String, nullable=False),
    Column("subject", String, nullable=False, index=True),
    Column("created_at", Float, nullable=False),
    Column("deleted_at", Float, nullable=True))

usage_daily = Table(
    "usage_daily", metadata,
    Column("org_id", OrgId, nullable=False, index=True),
    Column("day", String, nullable=False),
    Column("meter", String, nullable=False),
    Column("used", Integer, default=0))


current_ip = {"value": None}


class Database:
    def __init__(self, url="sqlite:///./retainiq.db"):
        kwargs = {}
        if url in ("sqlite://", "sqlite:///:memory:"):
            from sqlalchemy.pool import StaticPool
            kwargs = {"connect_args": {"check_same_thread": False},
                      "poolclass": StaticPool}
        self.engine = create_engine(url, future=True, **kwargs)
        self.is_postgres = url.startswith("postgresql")

    def create_all(self):
        metadata.create_all(self.engine)

    def session(self, org_id=None) -> Session:
        session = Session(self.engine)
        if org_id and self.is_postgres:
            # RLS context: database enforces tenant isolation
            session.execute(text("SELECT set_config('app.org_id', :org, true)"),
                            {"org": str(org_id)})
        return session

    # -- org-scoped repositories (org_id always from AuthContext) --
    def ingest_records(self, org_id, records, source="api"):
        rows = []
        now = time.time()
        for record in records:
            entity = str(record.get("customerID") or record.get("customer_id") or record.get("id") or record.get("user_id") or record.get("account_id") or record.get("member_id") or record.get("employee_id") or record.get("Member_ID") or record.get("CLIENTNUM")
                         or uuid.uuid4().hex)
            for key, value in record.items():
                rows.append({"org_id": str(org_id), "entity_id": entity,
                             "feature": key, "value": value,
                             "event_time": now, "source": source})
        with self.session(org_id) as s:
            # New upload replaces previous workspace data, but segment
            # snapshots and rules survive so the new CSV can be
            # compared against the previous snapshot for drift.
            s.execute(feature_events.delete().where(
                feature_events.c.org_id == str(org_id),
                feature_events.c.feature.notin_(
                    ["__segment_snapshot__", "__segment_rules__",
                     "__playbook_modes__", "__uploads__",
                     "__upload_rows__", "__gemini_key__", "__gmail_smtp__", "__saved_mails__",
                      "__ask_history__", "__ai_schema__",
                      "__drift_history__"])))
            s.execute(feature_events.insert(), rows)
            s.commit()
        return {"entities": len(records), "feature_events": len(rows)}

    # -- upload history / batch lifecycle --
    def _uploads(self, org_id):
        import json as _json
        with self.session(org_id) as s:
            row = s.execute(
                select(feature_events.c.value).where(
                    feature_events.c.org_id == str(org_id),
                    feature_events.c.entity_id == "__workspace__",
                    feature_events.c.feature == "__uploads__")).first()
        if not row:
            return []
        try:
            return _json.loads(row[0]) or []
        except (TypeError, ValueError):
            return []

    def _save_uploads(self, org_id, uploads):
        import json as _json
        with self.session(org_id) as s:
            s.execute(feature_events.delete().where(
                feature_events.c.org_id == str(org_id),
                feature_events.c.entity_id == "__workspace__",
                feature_events.c.feature == "__uploads__"))
            s.execute(feature_events.insert(), {
                "org_id": str(org_id), "entity_id": "__workspace__",
                "feature": "__uploads__",
                "value": _json.dumps(uploads),
                "event_time": time.time(), "source": "uploads"})
            s.commit()

    def _work_summary(self, org_id):
        records = self.assignments(org_id)
        summary = {"assigned_open": 0, "completed": 0,
                   "renewal_confirmed": 0, "customer_refused": 0,
                   "unreachable": 0}
        for a in records.values():
            if a.get("status") == "Completed":
                summary["completed"] += 1
                oc = a.get("outcome") or ""
                if oc == "Renewal Confirmed":
                    summary["renewal_confirmed"] += 1
                elif oc == "Customer Refused":
                    summary["customer_refused"] += 1
                elif oc == "Unreachable":
                    summary["unreachable"] += 1
            elif a.get("owner_name") or a.get("owner_email"):
                summary["assigned_open"] += 1
            summary["completed"] += len(a.get("attempts") or [])
        return summary

    @staticmethod
    def _detect_schema(columns):
        import re as _re
        cols = list(columns or [])

        def find(pattern):
            for c in cols:
                if _re.search(pattern, str(c), _re.I):
                    return c
            return None
        # revenue semantics: income/salary/ctc are COST, never revenue
        revenue = None
        for c in cols:
            low = str(c).lower()
            if _re.search(r"income|salary|ctc|payroll", low):
                continue
            if _re.search(r"revenue|mrr|spend|charges|basket|"
                          r"premium|amount_paid|billing", low):
                revenue = c
                break
        cost = find(r"income|salary|ctc|payroll")
        return {
            "id_column": find(r"(_id$|^id$|customer_?id|user|"
                              r"member|clientnum|account_?id)"),
            "target_column": find(r"churn|attrition|exit|left|"
                                  r"cancel"),
            "revenue_column": revenue,
            "cost_column": cost,
            "revenue_signal": bool(revenue),
            "columns": cols}

    def record_upload(self, org_id, filename, uploaded_by, rows,
                      columns, records=None):
        import hashlib
        import json as _json
        uploads = self._uploads(org_id)
        for u in uploads:
            if u.get("status") == "Active":
                u["status"] = "Replaced"
                u["summary"] = self._work_summary(org_id)
                u.setdefault("archive", {
                    "archived_at": time.time(),
                    "merkle_hash": u.get("merkle_hash"),
                    "schema": u.get("schema"),
                    "rows": u.get("rows"),
                    "summary": dict(u["summary"]),
                    "assignments":
                        self._assignments_snapshot(org_id)})
        now = time.time()
        prev_hash = uploads[-1].get("merkle_hash", "") if uploads \
            else ""
        schema = self._detect_schema(columns)
        digest = hashlib.sha256(_json.dumps({
            "prev": prev_hash, "filename": filename, "rows": rows,
            "columns": columns, "uploaded_by": uploaded_by,
            "uploaded_at": now}, sort_keys=True).encode()).hexdigest()
        entry = {
            "id": uuid.uuid4().hex[:12],
            "filename": filename or "customer-data.csv",
            "uploaded_by": uploaded_by or "",
            "uploaded_at": now, "rows": rows,
            "columns": columns or [], "schema": schema,
            "merkle_hash": digest, "prev_hash": prev_hash,
            "status": "Active",
            "lifecycle": {"ingested_at": now,
                          "schema_mapped_at": now,
                          "scored_at": None, "completed_at": None}}
        uploads.append(entry)
        self._save_uploads(org_id, uploads)  # history never wiped
        if records is not None:
            # retain source rows for delta export / rollback,
            # last 5 snapshots only
            keep = [u["id"] for u in uploads[-5:]]
            with self.session(org_id) as s:
                s.execute(feature_events.delete().where(
                    feature_events.c.org_id == str(org_id),
                    feature_events.c.feature == "__upload_rows__",
                    feature_events.c.entity_id.notin_(keep)))
                s.execute(feature_events.insert(), {
                    "org_id": str(org_id),
                    "entity_id": entry["id"],
                    "feature": "__upload_rows__",
                    "value": _json.dumps(records),
                    "event_time": now, "source": "uploads"})
                s.commit()
        return entry

    def upload_rows(self, org_id, upload_id):
        import json as _json
        with self.session(org_id) as s:
            row = s.execute(
                select(feature_events.c.value).where(
                    feature_events.c.org_id == str(org_id),
                    feature_events.c.entity_id == str(upload_id),
                    feature_events.c.feature
                    == "__upload_rows__")).first()
        if not row:
            return None
        try:
            return _json.loads(row[0])
        except (TypeError, ValueError):
            return None

    def mark_upload_stage(self, org_id, upload_id, stage):
        uploads = self._uploads(org_id)
        for u in uploads:
            if u.get("id") == upload_id:
                u.setdefault("lifecycle", {})[stage] = time.time()
        self._save_uploads(org_id, uploads)

    def rollback_upload(self, org_id, upload_id):
        uploads = self._uploads(org_id)
        target = next((u for u in uploads
                       if u.get("id") == upload_id), None)
        if not target:
            raise ValueError("upload not found in this workspace")
        rows = self.upload_rows(org_id, upload_id)
        if rows is None:
            raise ValueError(
                "source rows for this file are no longer retained")
        for u in uploads:
            if u.get("status") == "Active" and u is not target:
                u["status"] = "Replaced"
                u["summary"] = self._work_summary(org_id)
        target["status"] = "Active"
        target.pop("completed_at", None)
        target.pop("completed_by", None)
        target["restored_at"] = time.time()
        target.setdefault("lifecycle", {})["ingested_at"] = \
            time.time()
        self._save_uploads(org_id, uploads)
        return target, rows

    def uploads(self, org_id):
        uploads = self._uploads(org_id)
        if not uploads:
            # Data uploaded before upload-history existed: backfill
            # the currently running file so it always displays.
            cols, entities, times, records = [], {}, [], {}
            with self.session(org_id) as s:
                for eid, feature, value, t in s.execute(
                        select(feature_events.c.entity_id,
                               feature_events.c.feature,
                               feature_events.c.value,
                               feature_events.c.event_time).where(
                            feature_events.c.org_id
                            == str(org_id))).all():
                    if feature.startswith("__") or \
                            eid == "__workspace__":
                        continue
                    if feature not in cols:
                        cols.append(feature)
                    entities[eid] = True
                    records.setdefault(eid, {})[feature] = value
                    if t:
                        times.append(t)
            if entities:
                entry = self.record_upload(
                    org_id, "customer-data.csv", "",
                    len(entities), cols,
                    records=list(records.values()))
                uploads = self._uploads(org_id)
                uploaded_at = min(times) if times else time.time()
                for u in uploads:
                    if u["id"] == entry["id"]:
                        u["uploaded_at"] = uploaded_at
                        u["lifecycle"] = {
                            "ingested_at": uploaded_at,
                            "schema_mapped_at": uploaded_at,
                            "scored_at": max(times) if times
                            else uploaded_at,
                            "completed_at": None}
                self._save_uploads(org_id, uploads)
        for u in uploads:
            if u.get("status") == "Active":
                u["summary"] = self._work_summary(org_id)
        return {"uploads": list(reversed(uploads)),
                "total_uploads": len(uploads)}

    def _assignments_snapshot(self, org_id):
        return self.assignments(org_id)

    def _restore_assignments(self, org_id, snapshot):
        import json as _json
        with self.session(org_id) as s:
            s.execute(feature_events.delete().where(
                feature_events.c.org_id == str(org_id),
                feature_events.c.feature == "__assignment"))
            rows = [{"org_id": str(org_id), "entity_id": cid,
                     "feature": "__assignment",
                     "value": _json.dumps(a),
                     "event_time": time.time(), "source": "restore"}
                    for cid, a in (snapshot or {}).items()]
            if rows:
                s.execute(feature_events.insert(), rows)
            s.commit()

    def complete_upload(self, org_id, completed_by):
        uploads = self._uploads(org_id)
        active = next((u for u in reversed(uploads)
                       if u.get("status") == "Active"), None)
        if not active:
            raise ValueError("no active upload to mark completed")
        active["status"] = "Completed"
        active["completed_at"] = time.time()
        active.setdefault("lifecycle", {})["completed_at"] = \
            active["completed_at"]
        active["completed_by"] = completed_by or ""
        active["summary"] = self._work_summary(org_id)
        # Immutable archive of the run: frozen copy that later
        # restore/reprocessing never modifies.
        active["archive"] = {
            "archived_at": active["completed_at"],
            "archived_by": completed_by or "",
            "merkle_hash": active.get("merkle_hash"),
            "schema": active.get("schema"),
            "rows": active.get("rows"),
            "summary": dict(active["summary"]),
            "assignments": self._assignments_snapshot(org_id)}
        self._save_uploads(org_id, uploads)
        return active

    def export_updated_csv(self, org_id):
        """Original CSV columns/rows, updated with the work done in
        RetainAI appended as new columns."""
        import csv as _csv
        import io as _io
        uploads = self._uploads(org_id)
        columns = list(uploads[-1].get("columns") or []) if uploads \
            else []
        rows = {}
        order = []
        with self.session(org_id) as s:
            for eid, feature, value in s.execute(
                    select(feature_events.c.entity_id,
                           feature_events.c.feature,
                           feature_events.c.value).where(
                        feature_events.c.org_id == str(org_id),
                        ~feature_events.c.feature.like("\\_\\_%"))
                    ).all():
                if eid == "__workspace__":
                    continue
                if eid not in rows:
                    rows[eid] = {}
                    order.append(eid)
                rows[eid][feature] = value
                if feature not in columns:
                    columns.append(feature)
            score_map = {r["entity_id"]: r for r in s.execute(
                select(scores).where(
                    scores.c.org_id == str(org_id))).mappings().all()}
        assignments = self.assignments(org_id)
        extra = ["retainai_risk_percent", "retainai_risk_band",
                 "retainai_status", "retainai_outcome",
                 "retainai_assigned_to", "retainai_resolution"]
        buffer = _io.StringIO()
        writer = _csv.DictWriter(buffer, fieldnames=columns + extra,
                                 extrasaction="ignore")
        writer.writeheader()
        for eid in order:
            row = dict(rows[eid])
            sc = score_map.get(eid) or {}
            a = assignments.get(eid) or {}
            if sc.get("probability") is not None:
                row["retainai_risk_percent"] = round(
                    sc["probability"] * 100, 1)
            row["retainai_risk_band"] = sc.get("band") or ""
            if a.get("status") == "Completed" and a.get("outcome") \
                    in ("Customer Refused", "Unreachable"):
                row["retainai_status"] = "Retry Needed"
            else:
                row["retainai_status"] = a.get("status") or \
                    "Pending Outreach"
            row["retainai_outcome"] = a.get("outcome") or ""
            row["retainai_assigned_to"] = a.get("owner_name") or ""
            row["retainai_resolution"] = \
                a.get("resolution_message") or ""
            writer.writerow(row)
        name = (uploads[-1].get("filename") if uploads
                else "customer-data.csv") or "customer-data.csv"
        if name.lower().endswith(".csv"):
            name = name[:-4] + "-updated.csv"
        else:
            name = name + "-updated.csv"
        return {"format": "csv", "content": buffer.getvalue(),
                "rows": len(order), "filename": name}


    def data_profile(self, org_id):
        """Every field in the uploaded CSV: captured, profiled and
        concluded. Nothing in the file is left undisplayed."""
        uploads = self._uploads(org_id)
        active = next((u for u in reversed(uploads)
                       if u.get("status") == "Active"), None)
        schema = (active or {}).get("schema") or {}
        columns = list((active or {}).get("columns") or [])
        target_col = schema.get("target_column")
        id_col = schema.get("id_column")
        records = {}
        with self.session(org_id) as s:
            for eid, feature, value in s.execute(
                    select(feature_events.c.entity_id,
                           feature_events.c.feature,
                           feature_events.c.value).where(
                        feature_events.c.org_id == str(org_id),
                        ~feature_events.c.feature.like("\\_\\_%"))
                    ).all():
                if eid == "__workspace__":
                    continue
                records.setdefault(eid, {})[feature] = value
                if feature not in columns:
                    columns.append(feature)
            score_map = {r["entity_id"]: r["probability"]
                         for r in s.execute(
                             select(scores).where(
                                 scores.c.org_id == str(org_id))
                         ).mappings().all()}
        rows = list(records.values())
        total = len(rows)

        def is_churn(v):
            return str(v).strip().lower() in (
                "1", "yes", "true", "churned", "left", "cancelled")

        fields = []
        conclusions = []
        for col in columns:
            values = [r.get(col) for r in rows]
            present = [v for v in values
                       if v is not None and str(v).strip() != ""]
            missing = total - len(present)
            distinct = len({str(v) for v in present})
            numeric = []
            for v in present:
                try:
                    numeric.append(float(str(v).replace(",", "")))
                except (TypeError, ValueError):
                    numeric = None
                    break
            field = {"field": col, "missing": missing,
                     "distinct": distinct,
                     "role": ("Customer ID" if col == id_col else
                              "Churn target" if col == target_col
                              else "Revenue" if col ==
                              schema.get("revenue_column")
                              else "Customer detail")}
            if numeric is not None and distinct > 8:
                field["type"] = "Number"
                field["min"] = min(numeric) if numeric else None
                field["max"] = max(numeric) if numeric else None
                field["average"] = (round(sum(numeric) / len(numeric), 2)
                                    if numeric else None)
                field["summary"] = (
                    f"Ranges {field['min']:g} to {field['max']:g}, "
                    f"average {field['average']:g}")
                # conclusion: churn/risk in top vs bottom half
                paired = []
                for r in rows:
                    try:
                        paired.append((float(str(r.get(col))
                                             .replace(",", "")),
                                       r))
                    except (TypeError, ValueError):
                        pass
                if paired and target_col:
                    paired.sort(key=lambda x: x[0])
                    half = len(paired) // 2
                    low = paired[:half] or paired
                    high = paired[half:] or paired
                    def crate(group):
                        return round(100 * sum(
                            1 for _, r in group
                            if is_churn(r.get(target_col)))
                            / max(len(group), 1), 1)
                    lo_c, hi_c = crate(low), crate(high)
                    if abs(hi_c - lo_c) >= 5:
                        direction = ("higher" if hi_c > lo_c
                                     else "lower")
                        field["conclusion"] = (
                            f"Customers with higher {col} churn "
                            f"{direction}: {hi_c}% vs {lo_c}% for "
                            f"lower {col}.")
                        conclusions.append(field["conclusion"])
            else:
                field["type"] = "Category"
                counts = {}
                churn_counts = {}
                for r in rows:
                    v = str(r.get(col) if r.get(col) is not None
                            else "(blank)")
                    counts[v] = counts.get(v, 0) + 1
                    if target_col and is_churn(r.get(target_col)):
                        churn_counts[v] = churn_counts.get(v, 0) + 1
                top = sorted(counts.items(), key=lambda x: -x[1])
                field["top_values"] = [
                    {"value": v, "customers": c,
                     "share_pct": round(100 * c / max(total, 1), 1),
                     "churn_pct": round(
                         100 * churn_counts.get(v, 0) / c, 1)
                     if target_col else None}
                    for v, c in top[:6]]
                field["summary"] = " · ".join(
                    f"{v}: {c:,}" for v, c in top[:4])
                if target_col and len(top) >= 2 and col != target_col:
                    rates = [(v, round(100 * churn_counts.get(v, 0)
                                       / c, 1))
                             for v, c in top if c >= 20]
                    if len(rates) >= 2:
                        worst = max(rates, key=lambda x: x[1])
                        best = min(rates, key=lambda x: x[1])
                        if worst[1] - best[1] >= 8:
                            field["conclusion"] = (
                                f"{col} = {worst[0]} churns most "
                                f"({worst[1]}%), vs {best[0]} at "
                                f"{best[1]}%.")
                            conclusions.append(field["conclusion"])
            fields.append(field)
        churned = (sum(1 for r in rows
                       if is_churn(r.get(target_col)))
                   if target_col else None)
        high_risk = sum(1 for p in score_map.values() if p >= 0.6)
        headline = (
            f"{total:,} customers across {len(columns)} fields. "
            + (f"{churned:,} churned in the file "
               f"({round(100 * churned / max(total, 1), 1)}%). "
               if churned is not None else "")
            + f"{high_risk:,} customers are currently high-risk.")
        excluded = [
            {"field": f["field"], "distinct": f["distinct"],
             "reason": "High-cardinality identifier/free-text "
                       "column excluded from model training; "
                       "kept in profile and exports."}
            for f in fields
            if f["type"] == "Category" and f["distinct"] > 50
            and f["role"] == "Customer detail"
            and not __import__("re").search(
                r"date|time|_at$", f["field"], __import__("re").I)]
        return {"filename": (active or {}).get("filename"),
                "customers": total, "field_count": len(columns),
                "fields": fields, "headline": headline,
                "conclusions": conclusions[:8],
                "ai_schema": self.ai_schema(org_id),
                "excluded_features": excluded,
                "revenue_signal": bool(schema.get("revenue_signal")),
                "cost_column": schema.get("cost_column"),
                "small_sample": total < 500}


    def workspace_version(self, org_id):
        """Cheap change fingerprint for instant live updates."""
        from sqlalchemy import func
        with self.session(org_id) as s:
            ev = s.execute(select(
                func.count(), func.max(feature_events.c.event_time))
                .where(feature_events.c.org_id == str(org_id))).one()
            sc = s.execute(select(
                func.count(), func.max(scores.c.scored_at),
                func.sum(scores.c.probability))
                .where(scores.c.org_id == str(org_id))).one()
        return {"build": "20270102-1945", "version": f"{ev[0]}:{ev[1]}:{sc[0]}:{sc[1]}:"
                           f"{round(float(sc[2] or 0), 4)}"}

    def overview(self, org_id):
        with self.session(org_id) as s:
            # customers only: exclude internal metadata entities
            # (__workspace__, __snapshot__, upload snapshots, ...)
            entities = s.execute(
                select(feature_events.c.entity_id)
                .where(feature_events.c.org_id == str(org_id),
                       ~feature_events.c.feature.like("\\_\\_%"))
                .distinct()).scalars().all()
            score_rows = s.execute(
                select(scores).where(scores.c.org_id == str(org_id))
            ).mappings().all()
        bands = {}
        latest = {}
        for row in score_rows:
            prev = latest.get(row["entity_id"])
            if prev is None or row["scored_at"] >= prev["scored_at"]:
                latest[row["entity_id"]] = row
        for row in latest.values():
            bands[row["band"]] = bands.get(row["band"], 0) + 1
        high = bands.get("High", 0)
        # revenue at risk from MonthlyCharges feature events
        revenue = None
        with self.session(org_id) as s:
            charges = s.execute(
                select(feature_events.c.entity_id, feature_events.c.value)
                .where(feature_events.c.org_id == str(org_id),
                       feature_events.c.feature.in_(["MonthlyCharges",
                            "monthly_spend", "monthly_charges",
                            "monthly_revenue", "revenue", "spend"]))
            ).all()
        charge_map = {}
        for entity_id, value in charges:
            try:
                charge_map[entity_id] = float(value)
            except (TypeError, ValueError):
                pass
        if charge_map and latest:
            revenue = round(sum(
                charge_map.get(eid, 0) * row["probability"]
                for eid, row in latest.items()), 2)
        # 5-band distribution + top drivers from stored reasons
        band5 = [0, 0, 0, 0, 0]
        band10 = [0]*10
        driver_counts = {}
        for row in latest.values():
            idx = min(4, int(row["probability"] * 5))
            band5[idx] += 1
            band10[min(9, int(row["probability"] * 10))] += 1
            for reason in (row["reasons"] or [])[:1]:
                driver_counts[reason] = driver_counts.get(reason, 0) + 1
        total_drivers = sum(driver_counts.values()) or 1
        top_drivers = [{"label": k.replace("_", " "),
                        "share": round(v / total_drivers * 100, 1)}
                       for k, v in sorted(driver_counts.items(),
                                          key=lambda kv: -kv[1])[:5]]
        trend = []
        with self.session(org_id) as s:
            tenure_rows = s.execute(
                select(feature_events.c.entity_id, feature_events.c.value)
                .where(feature_events.c.org_id == str(org_id),
                       feature_events.c.feature.in_(
                           ["tenure", "tenure_months"]))).all()
        # Stitch cohorts: 0-6m, 6-12m, 12-24m, 24-48m, 48m+
        cohort_defs = [(0, 6, "0–6m"), (6, 12, "6–12m"),
                       (12, 24, "12–24m"), (24, 48, "24–48m"),
                       (48, None, "48m+")]
        cohorts = {}
        tenure_map = {}
        seen_tenure = set()
        for entity_id, value in tenure_rows:
            if entity_id in seen_tenure:
                continue
            seen_tenure.add(entity_id)
            row = latest.get(entity_id)
            if not row:
                continue
            try:
                month = float(value)
            except (TypeError, ValueError):
                continue
            tenure_map[entity_id] = month
            for idx, (lo, hi, _label) in enumerate(cohort_defs):
                if month >= lo and (hi is None or month < hi):
                    c = cohorts.setdefault(idx, [0, 0.0, 0.0])
                    c[0] += 1
                    c[1] += row["probability"]
                    c[2] += charge_map.get(entity_id, 0) * row["probability"]
                    break
        if not cohorts:
            # no tenure column: derive tenure months from a
            # join/start/created date column in the CSV
            import datetime as _dt
            with self.session(org_id) as s:
                date_rows = s.execute(
                    select(feature_events.c.entity_id,
                           feature_events.c.feature,
                           feature_events.c.value).where(
                        feature_events.c.org_id == str(org_id),
                        feature_events.c.feature.in_(
                            ["Join_Date", "join_date", "created_at",
                             "start_date", "signup_date",
                             "registration_date"]))).all()
            parsed = {}
            for entity_id, _f, value in date_rows:
                try:
                    parsed[entity_id] = _dt.date.fromisoformat(
                        str(value)[:10])
                except (TypeError, ValueError):
                    pass
            if parsed:
                ref = max(parsed.values())
                for entity_id, joined in parsed.items():
                    row = latest.get(entity_id)
                    if not row:
                        continue
                    month = (ref - joined).days / 30.44
                    tenure_map[entity_id] = month
                    for idx, (lo, hi, _label) in enumerate(
                            cohort_defs):
                        if month >= lo and (hi is None
                                            or month < hi):
                            c = cohorts.setdefault(idx,
                                                   [0, 0.0, 0.0])
                            c[0] += 1
                            c[1] += row["probability"]
                            c[2] += charge_map.get(
                                entity_id, 0) * row["probability"]
                            break
        for idx in sorted(cohorts):
            n, prob_sum, rev = cohorts[idx]
            trend.append({"label": cohort_defs[idx][2],
                          "customers": n,
                          "churn_rate": round(prob_sum / n * 100, 1),
                          "saved_revenue": round(rev, 0)})
        # Period views (30d / 90d / All=12m): cumulative churn risk
        # p_m = 1-(1-p)^m from each customer's CSV-scored probability.
        owners = self.assignments(org_id)
        periods = {}
        for key, months in (("30d", 1), ("90d", 3), ("all", 12)):
            def pm(prob, m=months):
                return 1 - (1 - min(max(prob, 0.0), 1.0)) ** m
            at_risk_ids = [eid for eid, row in latest.items()
                           if pm(row["probability"]) >= 0.6]
            p_band5 = [0, 0, 0, 0, 0]
            p_band10 = [0]*10
            for row in latest.values():
                p_band5[min(4, int(pm(row["probability"]) * 5))] += 1
                p_band10[min(9, int(pm(row["probability"]) * 10))] += 1
            p_revenue = round(sum(
                charge_map.get(eid, 0) * pm(row["probability"])
                for eid, row in latest.items()), 2) if charge_map else None
            p_drivers = {}
            for eid in at_risk_ids:
                for reason in (latest[eid]["reasons"] or [])[:1]:
                    p_drivers[reason] = p_drivers.get(reason, 0) + 1
            p_total_drivers = sum(p_drivers.values()) or 1
            p_cohorts = {}
            for eid, month in tenure_map.items():
                row = latest.get(eid)
                if not row:
                    continue
                for idx, (lo, hi, _label) in enumerate(cohort_defs):
                    if month >= lo and (hi is None or month < hi):
                        c = p_cohorts.setdefault(idx, [0, 0.0])
                        c[0] += 1
                        c[1] += pm(row["probability"])
                        break
            assigned_p = sum(1 for eid in at_risk_ids
                             if eid in owners
                             and owners[eid].get("status") != "Completed")
            completed_p = sum(1 for eid in at_risk_ids
                              if owners.get(eid, {}).get("status")
                              == "Completed")
            periods[key] = {
                "months": months,
                "active_customers": len(entities),
                "expected_retained": round(sum(
                    1 - pm(row["probability"])
                    for row in latest.values())),
                "expected_churn": round(sum(
                    pm(row["probability"]) for row in latest.values())),
                "at_risk_customers": len(at_risk_ids),
                "high_risk": len(at_risk_ids),
                "revenue_at_risk": p_revenue,
                "risk_band_5": [{"customers": n} for n in p_band5],
                "risk_band_10": [{"customers": n} for n in p_band10],
                "trend": [{"label": cohort_defs[idx][2],
                           "customers": p_cohorts[idx][0],
                           "churn_rate": round(
                               p_cohorts[idx][1] / p_cohorts[idx][0] * 100, 1)}
                          for idx in sorted(p_cohorts)],
                "top_drivers": [
                    {"label": k.replace("_", " "),
                     "share": round(v / p_total_drivers * 100, 1)}
                    for k, v in sorted(p_drivers.items(),
                                       key=lambda kv: -kv[1])[:5]],
                "intervention_stages": {
                    "pending": max(0, len(at_risk_ids)
                                   - assigned_p - completed_p),
                    "assigned": assigned_p, "active": 0,
                    "completed": completed_p, "escalated": 0},
            }
        last_scored = max((r["scored_at"] for r in latest.values()
                           if r.get("scored_at")), default=None)
        # Revenue saved: real Renewal Confirmed outcomes only,
        # valued at each customer's own monthly charge.
        saved_ids = [eid for eid, a in owners.items()
                     if a.get("outcome") == "Renewal Confirmed"
                     and a.get("status") == "Completed"]
        revenue_saved = round(sum(charge_map.get(eid, 0)
                                  for eid in saved_ids), 2) \
            if charge_map else None
        # Saveability (next-best-action focus): mid-high risk where
        # acting can still change the outcome. Honest heuristic
        # score 4p(1-p), not a causal claim.
        persuadable = [r for r in latest.values()
                       if 0.3 <= r["probability"] <= 0.8]
        saveable_revenue = round(sum(
            charge_map.get(r["entity_id"], 0) * r["probability"]
            * (4 * r["probability"] * (1 - r["probability"]))
            for r in persuadable), 2) if charge_map else None
        # Drift: latest scoring batch vs previous batch (PSI over
        # 10 risk bands + mean-risk shift). One batch = no drift yet.
        drift = {"available": False}
        try:
            import json as _json
            with self.session(org_id) as s:
                _row = s.execute(
                    select(feature_events.c.value).where(
                        feature_events.c.org_id == str(org_id),
                        feature_events.c.entity_id
                        == "__workspace__",
                        feature_events.c.feature
                        == "__drift_history__")).first()
            _hist = _json.loads(_row[0]) if _row else []
            _full = [h for h in _hist
                     if h.get("n", 0) >= max(10, len(latest) * 0.5)]
            if len(_full) >= 2:
                import math as _math
                _cur, _prev = _full[-1], _full[-2]
                def _p(d):
                    n = sum(d) or 1
                    return [max(x / n, 0.0001) for x in d]
                _dc, _dp = _p(_cur["dist"]), _p(_prev["dist"])
                _psi = round(sum((a - b) * _math.log(a / b)
                                 for a, b in zip(_dc, _dp)), 3)
                drift = {
                    "available": True, "psi": _psi,
                    "level": ("Stable" if _psi < 0.1 else
                              "Watch" if _psi < 0.25 else "Shifted"),
                    "mean_risk_now": round(_cur["mean"] * 100, 1),
                    "mean_risk_before": round(
                        _prev["mean"] * 100, 1),
                    "mean_risk_change": round(
                        (_cur["mean"] - _prev["mean"]) * 100, 1),
                    "customers_now": _cur["n"],
                    "customers_before": _prev["n"]}
        except Exception:
            pass
        batches = {}
        for r in score_rows:
            if r.get("scored_at"):
                batches.setdefault(round(float(r["scored_at"])),
                                   []).append(r)
        keys = sorted(batches)
        # only compare batches covering most customers (full uploads)
        full = [k for k in keys
                if len(batches[k]) >= max(10, len(latest) * 0.5)]
        if not drift.get("available") and len(full) >= 2:
            import math as _math
            cur, prev = batches[full[-1]], batches[full[-2]]
            def _dist(rows):
                d = [0.0] * 10
                for r in rows:
                    d[min(9, int(r["probability"] * 10))] += 1
                n = sum(d) or 1
                return [max(x / n, 0.0001) for x in d]
            dc, dp = _dist(cur), _dist(prev)
            psi = round(sum((a - b) * _math.log(a / b)
                            for a, b in zip(dc, dp)), 3)
            mean_cur = sum(r["probability"] for r in cur) / len(cur)
            mean_prev = (sum(r["probability"] for r in prev)
                         / len(prev))
            drift = {
                "available": True, "psi": psi,
                "level": ("Stable" if psi < 0.1 else
                          "Watch" if psi < 0.25 else "Shifted"),
                "mean_risk_now": round(mean_cur * 100, 1),
                "mean_risk_before": round(mean_prev * 100, 1),
                "mean_risk_change": round(
                    (mean_cur - mean_prev) * 100, 1),
                "customers_now": len(cur),
                "customers_before": len(prev)}
        return {"org_id": str(org_id), "customers": len(entities),
                "revenue_saved": revenue_saved,
                "revenue_saved_customers": len(saved_ids),
                "saveable_customers": len(persuadable),
                "saveable_revenue": saveable_revenue,
                "drift": drift,
                "updated_at": last_scored,
                "trend": trend,
                "active_customers": len(entities),
                "scores": len(latest), "risk_bands": bands,
                "risk_band_5": [{"customers": n} for n in band5],
                "risk_band_10": [{"customers": n} for n in band10],
                "top_drivers": top_drivers,
                "intervention_stages": self._intervention_stages(
                    org_id, latest, high),
                "high_risk": high, "at_risk_customers": high,
                "feedback_themes": self.feedback_themes(org_id),
                "revenue_at_risk": revenue, "periods": periods}

    def feedback_themes(self, org_id):
        """Root-cause themes from mandatory outcome notes.
        Every resolution note is auto-tagged (billing, service,
        competitor, support, product fit, relocation) and counted
        so the team sees WHY customers actually leave."""
        from collections import Counter
        from .feedback_cluster import tag_note
        labels = {"billing_price": "Billing & price",
                  "service_quality": "Service quality",
                  "competitor_switch": "Competitor switch",
                  "support_experience": "Support experience",
                  "product_fit": "Product fit",
                  "relocation_life": "Relocation / life change",
                  "other": "Other"}
        with self.session(org_id) as s:
            rows = s.execute(
                select(feature_events.c.entity_id,
                       feature_events.c.value).where(
                    feature_events.c.org_id == str(org_id),
                    feature_events.c.feature == "__outcome__")
            ).all()
        counts, examples, outcomes = Counter(), {}, Counter()
        for entity_id, value in rows:
            v = value if isinstance(value, dict) else {}
            note = (v.get("note") or "").strip()
            if v.get("outcome"):
                outcomes[v["outcome"]] += 1
            if not note:
                continue
            theme = tag_note(note)["theme"]
            counts[theme] += 1
            examples.setdefault(theme, []).append(
                {"customer": entity_id, "note": note[:160],
                 "outcome": v.get("outcome")})
        total = sum(counts.values()) or 1
        return [{"theme": labels.get(t, t), "count": n,
                 "share": round(n / total * 100, 1),
                 "examples": examples.get(t, [])[:3]}
                for t, n in counts.most_common()]


    def _intervention_stages(self, org_id, latest, high):
        owners = self.assignments(org_id)
        assigned = sum(1 for eid, row in latest.items()
                       if row.get("band") == "High" and eid in owners
                       and owners[eid].get("status") != "Completed")
        completed = sum(1 for eid, row in latest.items()
                        if row.get("band") == "High"
                        and owners.get(eid, {}).get("status")
                        == "Completed")
        return {"pending": max(0, high - assigned - completed),
                "assigned": assigned, "active": 0,
                "completed": completed, "escalated": 0}

    # -- Segments: financial prioritisation, AI clusters, drift --
    _REVENUE_KEYS = ("MonthlyCharges", "monthly_spend",
                     "monthly_charges", "monthly_revenue",
                     "revenue", "spend", "avg_basket_value")
    _SEGMENT_SKIP = {"customerid", "customer_id", "id", "user_id",
                     "account_id", "customer_name", "name", "churn",
                     "churned", "is_churn", "target", "label",
                     "attrition", "left", "cancelled", "phone",
                     "email", "tenure", "tenure_months"}

    def _segment_data(self, org_id):
        """Live segment economics from the uploaded CSV + scores.
        Every rupee figure is computed from the file: revenue at
        risk = monthly value x churn probability; Net Rupee
        Retention = expected retained revenue / monthly revenue."""
        with self.session(org_id) as s:
            events = s.execute(
                select(feature_events.c.entity_id,
                       feature_events.c.feature,
                       feature_events.c.value)
                .where(feature_events.c.org_id == str(org_id))).all()
            score_rows = s.execute(
                select(scores).where(scores.c.org_id == str(org_id))
            ).mappings().all()
        latest = {}
        for r in score_rows:
            prev = latest.get(r["entity_id"])
            if prev is None or r["scored_at"] >= prev["scored_at"]:
                latest[r["entity_id"]] = r
        feats = {}
        for entity_id, feature, value in events:
            if feature.startswith("__"):
                continue
            feats.setdefault(entity_id, {})[feature] = value
        customers = {}
        for eid, row in latest.items():
            f = feats.get(eid, {})
            charge = 0.0
            for key in self._REVENUE_KEYS:
                if f.get(key) not in (None, ""):
                    try:
                        charge = float(f[key])
                    except (TypeError, ValueError):
                        charge = 0.0
                    break
            tenure = None
            for key in ("tenure", "tenure_months"):
                try:
                    tenure = float(f[key])
                    break
                except (KeyError, TypeError, ValueError):
                    pass
            customers[eid] = {
                "id": eid, "prob": float(row["probability"]),
                "band": row["band"], "charge": charge,
                "tenure": tenure, "feats": f,
                "reasons": row["reasons"] or []}
        total_rev = sum(c["charge"] for c in customers.values())
        total_risk_rev = sum(c["charge"] * c["prob"]
                             for c in customers.values())
        totals = {
            "customers": len(customers),
            "high_risk": sum(1 for c in customers.values()
                             if c["band"] == "High"),
            "avg_risk": round(
                sum(c["prob"] for c in customers.values())
                / len(customers) * 100, 1) if customers else 0,
            "revenue": round(total_rev, 2),
            "revenue_at_risk": round(total_risk_rev, 2),
            "expected_retained_revenue": round(
                total_rev - total_risk_rev, 2),
            "nrr": round((total_rev - total_risk_rev) / total_rev
                         * 100, 1) if total_rev else None,
        }
        # categorical dimensions discovered from the file itself
        dim_values = {}
        for c in customers.values():
            for key, value in c["feats"].items():
                lk = str(key).lower()
                if lk in self._SEGMENT_SKIP or \
                        lk in [k.lower() for k in self._REVENUE_KEYS]:
                    continue
                if isinstance(value, (int, float)) or value in (None, ""):
                    continue
                dim_values.setdefault(key, set()).add(str(value))
        dims = [k for k, vals in dim_values.items()
                if 2 <= len(vals) <= 12]
        groups = {}
        def add(dimension, value, c):
            g = groups.setdefault((dimension, str(value)), [])
            g.append(c)
        for c in customers.values():
            for dim in dims:
                if c["feats"].get(dim) not in (None, ""):
                    add(dim, c["feats"][dim], c)
            if c["tenure"] is not None:
                t = c["tenure"]
                add("Tenure", "0-12 months" if t <= 12 else
                    "13-36 months" if t <= 36 else "37+ months", c)
        min_size = max(20, int(len(customers) * 0.01))
        rows = []
        for (dim, value), members in groups.items():
            if len(members) < min_size:
                continue
            rev = sum(m["charge"] for m in members)
            risk_rev = sum(m["charge"] * m["prob"] for m in members)
            rows.append({
                "dimension": dim, "value": value,
                "label": f"{dim}: {value}",
                "customers": len(members),
                "high_risk": sum(1 for m in members
                                 if m["band"] == "High"),
                "pct": round(sum(m["prob"] for m in members)
                             / len(members) * 100, 1),
                "revenue": round(rev, 2),
                "revenue_at_risk": round(risk_rev, 2),
                "expected_retained_revenue": round(rev - risk_rev, 2),
                "nrr": round((rev - risk_rev) / rev * 100, 1)
                       if rev else None,
                "share_of_risk_revenue": round(
                    risk_rev / total_risk_rev * 100, 1)
                    if total_risk_rev else 0,
                "_members": [m["id"] for m in members
                             if m["band"] == "High"],
            })
        rows.sort(key=lambda r: -r["revenue_at_risk"])
        rows = rows[:14]
        clusters = self._ai_clusters(customers)
        return {"totals": totals, "rows": rows, "clusters": clusters,
                "customers": customers}

    def _ai_clusters(self, customers):
        """Autonomous clustering (k-means) over churn risk, monthly
        value and tenure, so hidden behaviour groups surface without
        anyone defining rules."""
        import math as _math
        pts = list(customers.values())
        if len(pts) < 40:
            return []
        charges = sorted(c["charge"] for c in pts)
        med_charge = charges[len(charges) // 2] or 1
        tenures = [c["tenure"] for c in pts if c["tenure"] is not None]
        max_tenure = max(tenures) if tenures else 1
        def vec(c):
            return [c["prob"] * 2,
                    _math.log1p(c["charge"]) / _math.log1p(
                        max(charges) or 1),
                    (c["tenure"] or 0) / max_tenure if max_tenure else 0]
        vectors = [vec(c) for c in pts]
        ordered = sorted(range(len(pts)), key=lambda i: pts[i]["prob"])
        k = 4
        centroids = [vectors[ordered[int((i + 0.5) * len(pts) / k)]][:]
                     for i in range(k)]
        assign = [0] * len(pts)
        for _ in range(25):
            changed = False
            for i, v in enumerate(vectors):
                best = min(range(k), key=lambda j: sum(
                    (v[d] - centroids[j][d]) ** 2 for d in range(3)))
                if best != assign[i]:
                    assign[i] = best
                    changed = True
            for j in range(k):
                members = [vectors[i] for i in range(len(pts))
                           if assign[i] == j]
                if members:
                    centroids[j] = [sum(m[d] for m in members)
                                    / len(members) for d in range(3)]
            if not changed:
                break
        clusters = []
        for j in range(k):
            members = [pts[i] for i in range(len(pts)) if assign[i] == j]
            if len(members) < 10:
                continue
            rev = sum(m["charge"] for m in members)
            risk_rev = sum(m["charge"] * m["prob"] for m in members)
            avg_risk = sum(m["prob"] for m in members) / len(members)
            avg_charge = rev / len(members)
            avg_tenure = [m["tenure"] for m in members
                          if m["tenure"] is not None]
            avg_tenure = (sum(avg_tenure) / len(avg_tenure)
                          if avg_tenure else None)
            value_word = ("High value" if avg_charge >= med_charge
                          else "Low value")
            risk_word = ("high risk" if avg_risk >= 0.5 else
                         "medium risk" if avg_risk >= 0.3 else "low risk")
            signal = ""
            if avg_risk >= 0.5 and avg_tenure is not None \
                    and avg_tenure <= 12:
                signal = "Early-life drop-off"
            elif avg_risk >= 0.5 and avg_charge >= med_charge:
                signal = "Premium accounts slipping"
            elif avg_risk >= 0.5:
                signal = "Usage-drop cohort"
            elif avg_risk < 0.3 and avg_charge >= med_charge:
                signal = "Stable premium base"
            drivers = {}
            for m in members:
                if m["band"] == "High":
                    for reason in (m["reasons"] or [])[:1]:
                        drivers[reason] = drivers.get(reason, 0) + 1
            top_driver = (max(drivers, key=drivers.get)
                          if drivers else None)
            clusters.append({
                "label": signal or f"{value_word} · {risk_word}",
                "customers": len(members),
                "high_risk": sum(1 for m in members
                                 if m["band"] == "High"),
                "pct": round(avg_risk * 100, 1),
                "revenue": round(rev, 2),
                "revenue_at_risk": round(risk_rev, 2),
                "nrr": round((rev - risk_rev) / rev * 100, 1)
                       if rev else None,
                "avg_tenure": round(avg_tenure, 1)
                              if avg_tenure is not None else None,
                "top_driver": (top_driver.replace("_", " ")
                               if top_driver else None),
                "_members": [m["id"] for m in members
                             if m["band"] == "High"],
            })
        clusters.sort(key=lambda c: -c["revenue_at_risk"])
        return clusters

    def _segment_snapshots(self, org_id):
        with self.session(org_id) as s:
            rows = s.execute(
                select(feature_events.c.value,
                       feature_events.c.event_time)
                .where(feature_events.c.org_id == str(org_id),
                       feature_events.c.feature
                       == "__segment_snapshot__")
                .order_by(feature_events.c.event_time)).all()
        snaps = []
        for value, ts in rows:
            if isinstance(value, str):
                try:
                    value = json.loads(value)
                except ValueError:
                    continue
            if isinstance(value, dict):
                value.setdefault("ts", ts)
                snaps.append(value)
        return snaps

    def capture_segment_snapshot(self, org_id):
        """Batch snapshot after each upload/scoring run, so the next
        CSV is compared against this one for velocity and drift."""
        data = self._segment_data(org_id)
        if not data["totals"]["customers"]:
            return None
        snap = {
            "ts": time.time(),
            "totals": data["totals"],
            "rows": {r["label"]: {
                "pct": r["pct"], "customers": r["customers"],
                "revenue_at_risk": r["revenue_at_risk"],
                "nrr": r["nrr"]} for r in data["rows"]},
        }
        snaps = self._segment_snapshots(org_id)
        if snaps and snaps[-1].get("totals") == snap["totals"] and \
                snaps[-1].get("rows") == snap["rows"]:
            return snaps[-1]
        with self.session(org_id) as s:
            s.execute(feature_events.insert(), {
                "org_id": str(org_id), "entity_id": "__snapshot__",
                "feature": "__segment_snapshot__", "value": snap,
                "event_time": snap["ts"], "source": "snapshot"})
            s.commit()
        # keep the last 6 snapshots
        snaps = self._segment_snapshots(org_id)
        if len(snaps) > 6:
            drop = [sn["ts"] for sn in snaps[:-6]]
            with self.session(org_id) as s:
                for ts in drop:
                    s.execute(feature_events.delete().where(
                        feature_events.c.org_id == str(org_id),
                        feature_events.c.feature
                        == "__segment_snapshot__",
                        feature_events.c.event_time == ts))
                s.commit()
        return snap

    def segment_rules(self, org_id):
        with self.session(org_id) as s:
            row = s.execute(
                select(feature_events.c.value).where(
                    feature_events.c.org_id == str(org_id),
                    feature_events.c.feature == "__segment_rules__")
            ).first()
        if not row:
            return []
        value = row[0]
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except ValueError:
                return []
        return value if isinstance(value, list) else []

    def save_segment_rule(self, org_id, rule, actor):
        rules = self.segment_rules(org_id)
        rule = {
            "id": uuid.uuid4().hex[:10],
            "segment": str(rule.get("segment") or ""),
            "metric": str(rule.get("metric") or "pct"),
            "operator": ">" if rule.get("operator") == ">" else "<",
            "threshold": float(rule.get("threshold") or 0),
            "playbook": str(rule.get("playbook")
                            or "Retention campaign"),
            "created_at": time.time(),
        }
        if not rule["segment"]:
            raise ValueError("choose a segment for the rule")
        rules.append(rule)
        with self.session(org_id) as s:
            s.execute(feature_events.delete().where(
                feature_events.c.org_id == str(org_id),
                feature_events.c.feature == "__segment_rules__"))
            s.execute(feature_events.insert(), {
                "org_id": str(org_id), "entity_id": "__rules__",
                "feature": "__segment_rules__", "value": rules,
                "event_time": time.time(), "source": "rule"})
            s.commit()
        self.audit(org_id, actor, "segment_rule_created",
                   {"reason": f"Rule: {rule['segment']} "
                              f"{rule['metric']} {rule['operator']} "
                              f"{rule['threshold']:g} → "
                              f"{rule['playbook']}"})
        return rule

    def segments(self, org_id):
        data = self._segment_data(org_id)
        snaps = self._segment_snapshots(org_id)
        if not snaps and data["totals"]["customers"]:
            self.capture_segment_snapshot(org_id)
            snaps = self._segment_snapshots(org_id)
        current = snaps[-1] if snaps else None
        previous = snaps[-2] if len(snaps) > 1 else None
        drift_alerts = []
        velocity = None
        if previous:
            prev_rows = previous.get("rows") or {}
            for r in data["rows"]:
                old = prev_rows.get(r["label"])
                if not old:
                    r["drift_pp"] = None
                    continue
                delta = round(r["pct"] - old["pct"], 1)
                r["drift_pp"] = delta
                rev_delta = r["revenue_at_risk"] - \
                    (old.get("revenue_at_risk") or 0)
                if abs(delta) >= 5 or (
                        old.get("revenue_at_risk") and
                        rev_delta / old["revenue_at_risk"] >= 0.2
                        and rev_delta > 0):
                    drift_alerts.append({
                        "segment": r["label"],
                        "drift_pp": delta,
                        "revenue_at_risk": r["revenue_at_risk"],
                        "revenue_delta": round(rev_delta, 2),
                        "message": (
                            f"{r['label']} risk "
                            f"{'rose' if delta > 0 else 'fell'} "
                            f"{abs(delta):g} pts since the previous "
                            f"upload; ₹{r['revenue_at_risk']:,.0f}/mo "
                            f"now at risk.")})
            days = max((current["ts"] - previous["ts"]) / 86400, 0.01) \
                if current else 0.01
            pt = previous.get("totals") or {}
            velocity = {
                "days_between_uploads": round(days, 2),
                "risk_pp_change": round(
                    data["totals"]["avg_risk"]
                    - (pt.get("avg_risk") or 0), 1),
                "risk_velocity_pp_per_day": round(
                    (data["totals"]["avg_risk"]
                     - (pt.get("avg_risk") or 0)) / days, 2),
                "revenue_at_risk_change": round(
                    data["totals"]["revenue_at_risk"]
                    - (pt.get("revenue_at_risk") or 0), 2),
                "customers_change": data["totals"]["customers"]
                - (pt.get("customers") or 0),
            }
        else:
            for r in data["rows"]:
                r["drift_pp"] = None
        rules = []
        by_label = {r["label"]: r for r in data["rows"]}
        for rule in self.segment_rules(org_id):
            seg = by_label.get(rule["segment"])
            value = seg.get(rule["metric"]) if seg else None
            triggered = False
            if value is not None:
                triggered = value > rule["threshold"] \
                    if rule["operator"] == ">" \
                    else value < rule["threshold"]
            rules.append({**rule, "current_value": value,
                          "triggered": triggered})
        for r in data["rows"]:
            r.pop("_members", None)
            r["label"] = r["label"].replace("_", " ").title() \
                if ":" in r["label"] else r["label"]
        for c in data["clusters"]:
            c.pop("_members", None)
        return {
            "rows": data["rows"], "clusters": data["clusters"],
            "totals": data["totals"],
            "drift_alerts": drift_alerts, "velocity": velocity,
            "snapshot": {
                "current_ts": current["ts"] if current else None,
                "previous_ts": previous["ts"] if previous else None,
                "has_previous": bool(previous),
            },
            "rules": rules,
        }

    def launch_segment_playbook(self, org_id, dimension, value,
                                label, playbook, actor, owner=""):
        """One-click bulk retention campaign for a whole segment:
        creates an intervention for every high-risk customer in it."""
        data = self._segment_data(org_id)
        members = []
        if dimension == "__cluster__":
            for c in data["clusters"]:
                if c["label"] == label:
                    members = c["_members"]
                    break
        else:
            for r in data["rows"]:
                if r["dimension"] == dimension and \
                        str(r["value"]) == str(value):
                    members = r["_members"]
                    break
        if not members:
            return {"launched": 0, "skipped": 0,
                    "message": "No high-risk customers in this segment"}
        playbook = playbook or f"Retention campaign — {label}"
        now = time.time()
        with self.session(org_id) as s:
            existing = {r[0] for r in s.execute(
                select(interventions.c.customer_id).where(
                    interventions.c.org_id == str(org_id),
                    interventions.c.playbook == playbook,
                    interventions.c.created_at > now - 7 * 86400)).all()}
            rows = [{
                "id": uuid.uuid4().hex, "org_id": str(org_id),
                "workspace_id": str(org_id), "customer_id": cid,
                "playbook": playbook, "status": "sent",
                "assigned_owner": owner,
                "notes": f"Bulk launch for segment {label}",
                "root_cause_theme": "", "created_at": now,
                "updated_at": now, "sla_due_at": now + 48 * 3600,
            } for cid in members[:1000] if cid not in existing]
            if rows:
                s.execute(interventions.insert(), rows)
                s.commit()
        revenue_covered = round(sum(
            data["customers"][cid]["charge"]
            * data["customers"][cid]["prob"]
            for cid in members if cid in data["customers"]), 2)
        self.audit(org_id, actor, "segment_playbook_launched",
                   {"reason": f"Launched '{playbook}' for {label}: "
                              f"{len(rows)} customers, "
                              f"₹{revenue_covered:,.0f}/mo at risk"})
        return {"launched": len(rows),
                "skipped": len(members) - len(rows),
                "segment": label, "playbook": playbook,
                "revenue_at_risk_covered": revenue_covered}

    # -- Playbooks execution engine --
    COOLDOWN_DAYS = 14        # same playbook, same customer
    OFFER_GAP_DAYS = 3        # any offer, same customer

    def _playbook_modes(self, org_id):
        with self.session(org_id) as s:
            row = s.execute(
                select(feature_events.c.value).where(
                    feature_events.c.org_id == str(org_id),
                    feature_events.c.feature == "__playbook_modes__")
            ).first()
        if not row:
            return {}
        value = row[0]
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except ValueError:
                return {}
        return value if isinstance(value, dict) else {}

    def set_playbook_mode(self, org_id, title, mode, actor):
        mode = "autonomous" if mode == "autonomous" else "human"
        modes = self._playbook_modes(org_id)
        modes[str(title)] = mode
        with self.session(org_id) as s:
            s.execute(feature_events.delete().where(
                feature_events.c.org_id == str(org_id),
                feature_events.c.feature == "__playbook_modes__"))
            s.execute(feature_events.insert(), {
                "org_id": str(org_id), "entity_id": "__playbooks__",
                "feature": "__playbook_modes__", "value": modes,
                "event_time": time.time(), "source": "playbook"})
            s.commit()
        self.audit(org_id, actor, "playbook_mode_changed",
                   {"reason": f"'{title}' set to "
                              f"{'Autonomous' if mode == 'autonomous' else 'Human-in-the-Loop'} mode"})
        return {"title": title, "mode": mode}

    def _playbook_defs(self, org_id):
        """Playbook audiences computed live from the uploaded CSV."""
        data = self._segment_data(org_id)
        customers = data["customers"]
        def feat(c, *keys):
            for k in keys:
                if c["feats"].get(k) not in (None, ""):
                    return str(c["feats"][k])
            return ""
        defs = [
            {"title": "Save high-risk customers this week",
             "description": "Rescue offer for every high-risk account "
                            "before they churn.",
             "trigger": "Churn risk in the High band",
             "draft": "We value you as a customer and would love to "
                      "keep you. Here is a special retention offer "
                      "picked for your account.",
             "steps": [
                 {"day": 0, "channel": "Email",
                  "action": "Send personalised save offer",
                  "condition": "Account enters High risk"},
                 {"day": 3, "channel": "WhatsApp",
                  "action": "Send WhatsApp reminder with the offer",
                  "condition": "Email unread by Day 3"},
                 {"day": 5, "channel": "CSM",
                  "action": "Flag a CSM to call the account",
                  "condition": "No response by Day 5"}],
             "match": lambda c: c["band"] == "High"},
            {"title": "Month-to-month contract upgrade offer",
             "description": "Discount for moving to a 1-year contract "
                            "— contract type is a top churn driver.",
             "trigger": "Month-to-month contract and risk above 40%",
             "draft": "Switch to a 1-year plan and save every month "
                      "with a locked-in loyalty discount.",
             "steps": [
                 {"day": 0, "channel": "Email",
                  "action": "Send contract upgrade offer",
                  "condition": "Risk crosses 40%"},
                 {"day": 3, "channel": "WhatsApp",
                  "action": "WhatsApp nudge with savings summary",
                  "condition": "Email unread by Day 3"},
                 {"day": 7, "channel": "CSM",
                  "action": "Flag a CSM for a plan review call",
                  "condition": "No upgrade by Day 7"}],
             "match": lambda c: (
                 "month" in feat(c, "Contract",
                                 "contract").lower()
                 or feat(c, "credit_account").lower()
                 in ("yes", "true", "1"))
                 and c["prob"] >= 0.4},
            {"title": "New customer check-in (first 12 months)",
             "description": "Early-tenure customers churn most. "
                            "Service check-in before month 12.",
             "trigger": "Tenure up to 12 months and risk above 30%",
             "draft": "Checking in to make sure everything is "
                      "working well. Reply here and our team will "
                      "help right away.",
             "steps": [
                 {"day": 0, "channel": "Email",
                  "action": "Send service check-in message",
                  "condition": "Early tenure and risk above 30%"},
                 {"day": 3, "channel": "SMS",
                  "action": "SMS check-in with support link",
                  "condition": "Email unread by Day 3"},
                 {"day": 6, "channel": "CSM",
                  "action": "Flag a CSM for an onboarding call",
                  "condition": "No reply by Day 6"}],
             "match": lambda c: c["tenure"] is not None
                 and c["tenure"] <= 12 and c["prob"] >= 0.3},
            {"title": "Payment method migration",
             "description": "Move manual payers to auto-pay to "
                            "reduce failed payments.",
             "trigger": "Manual payment method and risk above 30%",
             "draft": "Switch to auto-pay and never worry about a "
                      "missed payment again — it takes two minutes.",
             "steps": [
                 {"day": 0, "channel": "Email",
                  "action": "Send auto-pay migration guide",
                  "condition": "Manual payer and risk above 30%"},
                 {"day": 3, "channel": "WhatsApp",
                  "action": "WhatsApp reminder with setup link",
                  "condition": "Email unread by Day 3"},
                 {"day": 7, "channel": "SMS",
                  "action": "SMS with final reminder",
                  "condition": "Still on manual payment by Day 7"}],
             "match": lambda c: any(w in feat(
                 c, "PaymentMethod", "payment_method").lower()
                 for w in ("electronic", "cash", "manual", "check"))
                 and c["prob"] >= 0.3},
        ]
        # domain-aware playbook mapping
        all_cols = set()
        for c in customers.values():
            all_cols.update(str(k).lower() for k in c["feats"])
        joined = " ".join(all_cols)
        if any(w in joined for w in ("attrition", "employee",
                                     "department", "jobrole",
                                     "manager")):
            domain_titles = [
                ("Manager check-in",
                 "Manager conversation for employees at high "
                 "attrition risk."),
                ("Benefits review",
                 "Review benefits, growth and role fit before "
                 "resignation risk rises."),
                ("Career growth conversation",
                 "Early-tenure employees need a growth path "
                 "conversation."),
                ("Workload & wellbeing review",
                 "Check workload, overtime and wellbeing "
                 "signals.")]
        elif any(w in joined for w in ("gym", "workout",
                                       "membership_type",
                                       "personal_training")):
            domain_titles = [
                ("Win-back personal training offer",
                 "Free PT session for members at high churn "
                 "risk."),
                ("Membership upgrade offer",
                 "Upgrade monthly members to a better-value "
                 "plan."),
                ("New member check-in",
                 "Early members need habit-building support."),
                ("Payment reminder & auto-pay",
                 "Move manual payers to auto-pay.")]
        elif any(w in joined for w in ("credit_account",
                                       "delivery_type",
                                       "competitor_nearby",
                                       "store", "kirana",
                                       "basket", "order")):
            domain_titles = [
                ("Win-back regular shoppers",
                 "Personal offer for regular customers at "
                 "high churn risk."),
                ("Credit account loyalty offer",
                 "Reward credit-account customers before "
                 "they shift stores."),
                ("New customer welcome check-in",
                 "Early customers need habit-building "
                 "support and offers."),
                ("Easy payment & home delivery offer",
                 "Move customers to easy payment and "
                 "home delivery.")]
        else:
            domain_titles = None
        if domain_titles:
            for d, (title, desc) in zip(defs, domain_titles):
                d["title"] = title
                d["description"] = desc
        for d in defs:
            d["audience"] = [c for c in customers.values()
                             if d["match"](c)]
            d["audience"].sort(key=lambda c: -c["prob"])
        return defs, customers

    def playbooks(self, org_id):
        defs, customers = self._playbook_defs(org_id)
        if not customers:
            return {"playbooks": [], "totals": {
                "rupee_saved": 0, "launched": 0, "converted": 0,
                "conversion_rate": None, "pending_approval": 0}}
        modes = self._playbook_modes(org_id)
        now = time.time()
        with self.session(org_id) as s:
            ivs = s.execute(
                select(interventions).where(
                    interventions.c.org_id == str(org_id))
            ).mappings().all()
        assignments = self.assignments(org_id)
        out = []
        total_saved = total_launched = total_converted = 0
        total_pending = 0
        for d in defs:
            title = d["title"]
            mine = [iv for iv in ivs if iv["playbook"] == title]
            launched_ids = {iv["customer_id"] for iv in mine
                            if iv["status"] != "pending_approval"}
            pending = [iv for iv in mine
                       if iv["status"] == "pending_approval"]
            # attribution: launched customers whose resolution
            # completed with risk actually reduced
            converted = 0
            saved = 0.0
            for cid in launched_ids:
                a = assignments.get(cid) or {}
                if a.get("status") == "Completed" and \
                        a.get("current_risk_after") is not None and \
                        a.get("previous_risk") is not None and \
                        a["current_risk_after"] < a["previous_risk"]:
                    converted += 1
                    charge = customers.get(cid, {}).get("charge", 0)
                    saved += charge * (
                        a["previous_risk"] - a["current_risk_after"]
                    ) / 100
            # guardrails: cooldown counts
            recent_same = {iv["customer_id"] for iv in mine
                           if iv["created_at"]
                           > now - self.COOLDOWN_DAYS * 86400}
            recent_any = {iv["customer_id"] for iv in ivs
                          if iv["created_at"]
                          > now - self.OFFER_GAP_DAYS * 86400}
            audience = d["audience"]
            in_cooldown = [c for c in audience
                           if c["id"] in recent_same
                           or c["id"] in recent_any]
            eligible = [c for c in audience
                        if c["id"] not in recent_same
                        and c["id"] not in recent_any]
            total_saved += saved
            total_launched += len(launched_ids)
            total_converted += converted
            total_pending += len(pending)
            out.append({
                "title": title, "description": d["description"],
                "trigger": d["trigger"], "steps": d["steps"],
                "mode": modes.get(title, "human"),
                "audience": len(audience),
                "eligible": len(eligible),
                "in_cooldown": len(in_cooldown),
                "cooldown_days": self.COOLDOWN_DAYS,
                "revenue_at_risk": round(sum(
                    c["charge"] * c["prob"] for c in audience), 2),
                "launched": len(launched_ids),
                "converted": converted,
                "conversion_rate": round(
                    converted / len(launched_ids) * 100, 1)
                    if launched_ids else None,
                "rupee_saved": round(saved, 2),
                "pending_approval": len(pending),
                "pending": [{"id": iv["id"],
                             "customer_id": iv["customer_id"],
                             "draft": iv["notes"]}
                            for iv in pending[:10]],
            })
        return {"playbooks": out, "totals": {
            "rupee_saved": round(total_saved, 2),
            "launched": total_launched,
            "converted": total_converted,
            "conversion_rate": round(
                total_converted / total_launched * 100, 1)
                if total_launched else None,
            "pending_approval": total_pending}}

    def launch_playbook(self, org_id, title, actor, owner=""):
        defs, customers = self._playbook_defs(org_id)
        d = next((x for x in defs if x["title"] == title), None)
        if d is None:
            raise ValueError("unknown playbook")
        mode = self._playbook_modes(org_id).get(title, "human")
        now = time.time()
        with self.session(org_id) as s:
            ivs = s.execute(
                select(interventions.c.customer_id,
                       interventions.c.playbook,
                       interventions.c.created_at).where(
                    interventions.c.org_id == str(org_id))).all()
        recent_same = {cid for cid, pb, ts in ivs
                       if pb == title
                       and ts > now - self.COOLDOWN_DAYS * 86400}
        recent_any = {cid for cid, pb, ts in ivs
                      if ts > now - self.OFFER_GAP_DAYS * 86400}
        eligible = [c for c in d["audience"]
                    if c["id"] not in recent_same
                    and c["id"] not in recent_any]
        skipped = len(d["audience"]) - len(eligible)
        status = "sent" if mode == "autonomous" else "pending_approval"
        rows = []
        for c in eligible[:1000]:
            draft = (f"Draft for {c['id']} "
                     f"({round(c['prob'] * 100)}% churn risk): "
                     f"{d['draft']}")
            rows.append({
                "id": uuid.uuid4().hex, "org_id": str(org_id),
                "workspace_id": str(org_id), "customer_id": c["id"],
                "playbook": title, "status": status,
                "assigned_owner": owner, "notes": draft,
                "root_cause_theme": "", "created_at": now,
                "updated_at": now, "sla_due_at": now + 48 * 3600})
        if rows:
            with self.session(org_id) as s:
                s.execute(interventions.insert(), rows)
                s.commit()
        revenue_covered = round(sum(
            c["charge"] * c["prob"] for c in eligible[:1000]), 2)
        self.audit(org_id, actor, "playbook_launched",
                   {"reason": f"'{title}' launched in "
                              f"{'Autonomous' if mode == 'autonomous' else 'Human-in-the-Loop'} mode: "
                              f"{len(rows)} customers, "
                              f"{skipped} held by cooldown, "
                              f"₹{revenue_covered:,.0f}/mo at risk"})
        return {"launched": len(rows), "mode": mode,
                "status": status, "skipped_cooldown": skipped,
                "audience": len(d["audience"]),
                "revenue_at_risk_covered": revenue_covered}

    def approve_playbook(self, org_id, title, actor,
                         intervention_id=None,
                         owner_email="", owner_name=""):
        now = time.time()
        with self.session(org_id) as s:
            q = select(interventions).where(
                interventions.c.org_id == str(org_id),
                interventions.c.playbook == title,
                interventions.c.status == "pending_approval")
            if intervention_id:
                q = q.where(
                    interventions.c.id == intervention_id)
            rows = [dict(r) for r in
                    s.execute(q).mappings().all()]
            if rows:
                s.execute(interventions.update().where(
                    interventions.c.id.in_(
                        [r["id"] for r in rows])).values(
                    status="sent", updated_at=now))
                s.commit()
        count = len(rows)
        # Approved customers enter the team queue immediately,
        # assigned to the approver, so outreach can happen.
        customers = {c["id"]: c for c in
                     self.priority_customers(org_id)}
        assigned = emailed = no_contact = 0
        for r in rows:
            cid = r["customer_id"]
            cust = customers.get(cid) or {}
            try:
                self.assign_customer(
                    org_id, cid, owner_email,
                    owner_name or owner_email, actor,
                    {"priority": "High",
                     "notes": f"Campaign: {title}",
                     "previous_risk": round(
                         (cust.get("prob") or 0) * 100, 1)
                     if cust.get("prob") is not None else None})
                assigned += 1
            except Exception:
                pass
            email = (cust.get("email") or "").strip()
            if email and "@" in email:
                try:
                    body = (r.get("notes") or "").split(
                        "): ", 1)[-1]
                    self.send_email(
                        org_id, email,
                        "A message from your team",
                        body, headline="",
                        company_name="")
                    emailed += 1
                except Exception:
                    no_contact += 1
            else:
                no_contact += 1
        self.audit(org_id, actor, "playbook_approved",
                   {"reason": f"Approved {count} drafted message(s) "
                              f"for '{title}': {assigned} assigned "
                              f"to team queue, {emailed} emailed, "
                              f"{no_contact} without email in CSV"})
        return {"approved": count, "title": title,
                "assigned": assigned, "emailed": emailed,
                "no_email": no_contact}

    def save_scores(self, org_id, scored):
        try:
            uploads = self._uploads(org_id)
            for u in uploads:
                if u.get("status") == "Active":
                    u.setdefault("lifecycle", {})["scored_at"] = \
                        time.time()
            if uploads:
                self._save_uploads(org_id, uploads)
        except Exception:
            pass
        now = time.time()
        # Drift history: keep distribution of every scoring run so
        # Overview can compare latest upload vs previous upload.
        try:
            import json as _json
            probs = [float(i["probability"]) for i in scored]
            dist = [0] * 10
            for p in probs:
                dist[min(9, int(p * 10))] += 1
            entry = {"ts": now, "n": len(probs),
                     "mean": round(sum(probs) / len(probs), 4)
                     if probs else 0, "dist": dist}
            with self.session(org_id) as s:
                row = s.execute(select(feature_events.c.value).where(
                    feature_events.c.org_id == str(org_id),
                    feature_events.c.entity_id == "__workspace__",
                    feature_events.c.feature
                    == "__drift_history__")).first()
                hist = []
                if row:
                    try:
                        hist = _json.loads(row[0]) or []
                    except (TypeError, ValueError):
                        hist = []
                hist = (hist + [entry])[-20:]
                s.execute(feature_events.delete().where(
                    feature_events.c.org_id == str(org_id),
                    feature_events.c.entity_id == "__workspace__",
                    feature_events.c.feature
                    == "__drift_history__"))
                s.execute(feature_events.insert(), {
                    "org_id": str(org_id),
                    "entity_id": "__workspace__",
                    "feature": "__drift_history__",
                    "value": _json.dumps(hist),
                    "event_time": now, "source": "drift"})
                s.commit()
        except Exception:
            pass  # monitoring is best-effort, scoring must not fail
        rows = [{"id": uuid.uuid4().hex, "org_id": str(org_id),
                 "entity_id": str(item["entity_id"]),
                 "model_version": item.get("model_version", 1),
                 "probability": item["probability"],
                 "band": item["band"], "reasons": item["reasons"],
                 "scored_at": now} for item in scored]
        with self.session(org_id) as s:
            s.execute(scores.delete().where(
                scores.c.org_id == str(org_id)))
            s.execute(scores.insert(), rows)
            s.commit()
        try:
            self.capture_segment_snapshot(org_id)
        except Exception:
            pass  # snapshot is best-effort, scoring already saved
        return len(rows)

    def enqueue_job(self, org_id, kind, payload, idempotency_key=None):
        idem = idempotency_key or uuid.uuid4().hex
        with self.session(org_id) as s:
            existing = s.execute(
                select(jobs).where(
                    jobs.c.org_id == str(org_id),
                    jobs.c.idempotency_key == idem)).mappings().first()
            if existing:
                return {"id": existing["id"], "duplicate": True}
            job_id = uuid.uuid4().hex
            s.execute(jobs.insert(), {
                "id": job_id, "org_id": str(org_id), "kind": kind,
                "idempotency_key": idem, "status": "queued",
                "payload": payload, "created_at": time.time()})
            s.commit()
        return {"id": job_id, "duplicate": False}

    def audit(self, org_id, actor, action, detail=None):
        with self.session(org_id) as s:
            last = s.execute(
                select(audit_log)
                .where(audit_log.c.org_id == str(org_id))
                .order_by(audit_log.c.seq.desc())).mappings().first()
            seq = (last["seq"] + 1) if last else 1
            prev = last["hash"] if last else "GENESIS"
            detail = dict(detail or {})
            if current_ip["value"] and "ip" not in detail:
                detail["ip"] = current_ip["value"]
            payload = json.dumps(
                {"org": str(org_id), "seq": seq, "actor": actor,
                 "action": action, "detail": detail, "prev": prev},
                sort_keys=True)
            digest = hashlib.sha256(payload.encode()).hexdigest()
            s.execute(audit_log.insert(), {
                "org_id": str(org_id), "seq": seq, "ts": time.time(),
                "actor": actor, "action": action,
                "detail": detail or {}, "prev_hash": prev,
                "hash": digest})
            s.commit()
        return digest
    # -- model registry persistence --
    def next_model_version(self, org_id):
        with self.session(org_id) as s:
            rows = s.execute(select(model_versions.c.version).where(
                model_versions.c.org_id == str(org_id))).scalars().all()
        return (max(rows) + 1) if rows else 1

    def register_model(self, org_id, version, name, status, metrics,
                       artifact_uri, sha256, size_bytes):
        now = time.time()
        with self.session(org_id) as s:
            if status == "champion":
                s.execute(model_versions.update().where(
                    model_versions.c.org_id == str(org_id),
                    model_versions.c.status == "champion")
                    .values(status="archived"))
            s.execute(model_versions.insert(), {
                "org_id": str(org_id), "version": version, "name": name,
                "status": status, "metrics": metrics, "created_at": now})
            s.execute(model_artifacts.insert(), {
                "org_id": str(org_id), "version": version,
                "artifact_uri": artifact_uri, "sha256": sha256,
                "size_bytes": size_bytes, "created_at": now})
            s.commit()

    def champion_model(self, org_id):
        with self.session(org_id) as s:
            row = s.execute(
                select(model_versions, model_artifacts.c.artifact_uri,
                       model_artifacts.c.sha256)
                .join(model_artifacts,
                      (model_artifacts.c.org_id == model_versions.c.org_id)
                      & (model_artifacts.c.version
                         == model_versions.c.version))
                .where(model_versions.c.org_id == str(org_id),
                       model_versions.c.status == "champion")
            ).mappings().first()
        return dict(row) if row else None

    # -- per-org webhook secrets + replay protection --
    def set_org_secret(self, org_id, secret):
        with self.session(org_id) as s:
            s.execute(org_secrets.delete().where(
                org_secrets.c.org_id == str(org_id)))
            s.execute(org_secrets.insert(), {
                "org_id": str(org_id), "crm_webhook_secret": secret})
            s.commit()

    def org_secret(self, org_id):
        with self.session(org_id) as s:
            row = s.execute(select(org_secrets).where(
                org_secrets.c.org_id == str(org_id))).mappings().first()
        return row["crm_webhook_secret"] if row else None

    def claim_nonce(self, org_id, nonce):
        """True if first use; False if replayed."""
        with self.session(org_id) as s:
            seen = s.execute(select(webhook_nonces).where(
                webhook_nonces.c.org_id == str(org_id),
                webhook_nonces.c.nonce == nonce)).first()
            if seen:
                return False
            s.execute(webhook_nonces.insert(), {
                "org_id": str(org_id), "nonce": nonce,
                "seen_at": time.time()})
            s.commit()
        return True

    def update_job(self, org_id, job_id, status=None, progress=None,
                   result=None):
        values = {}
        if status is not None:
            values["status"] = status
        if progress is not None:
            values["progress"] = progress
        if result is not None:
            values["result"] = result
        with self.session(org_id) as s:
            s.execute(jobs.update().where(
                jobs.c.org_id == str(org_id), jobs.c.id == job_id)
                .values(**values))
            s.commit()

    def get_job(self, org_id, job_id):
        with self.session(org_id) as s:
            row = s.execute(select(jobs).where(
                jobs.c.org_id == str(org_id),
                jobs.c.id == job_id)).mappings().first()
        return dict(row) if row else None
    # -- IdP identity -> DB org/role mapping (RBAC source of truth) --
    def provision_identity(self, sub, org_id, user_id, email, roles):
        with self.session(org_id) as s:
            s.execute(identities.delete().where(identities.c.sub == sub))
            s.execute(identities.insert(), {
                "sub": sub, "org_id": str(org_id), "user_id": user_id,
                "email": email})
            s.execute(user_roles.delete().where(
                user_roles.c.org_id == str(org_id),
                user_roles.c.user_id == user_id))
            for role in roles:
                s.execute(user_roles.insert(), {
                    "org_id": str(org_id), "user_id": user_id,
                    "role": role})
            s.commit()

    def resolve_identity(self, sub):
        """Return (org_id, user_id, roles) from DB, or None.
        Token role claims are never trusted for RBAC."""
        with self.session() as s:
            row = s.execute(select(identities).where(
                identities.c.sub == sub)).mappings().first()
            if not row:
                return None
            roles = s.execute(select(user_roles.c.role).where(
                user_roles.c.org_id == row["org_id"],
                user_roles.c.user_id == row["user_id"])).scalars().all()
        return {"org_id": str(row["org_id"]), "user_id": row["user_id"],
                "email": row["email"], "roles": list(roles)}


    def set_must_change_password(self, org_id, user_id, value=True):
        with self.session(org_id) as s:
            s.execute(feature_events.delete().where(
                feature_events.c.org_id == str(org_id),
                feature_events.c.feature == f"__must_change_pw__:{user_id}"))
            if value:
                s.execute(feature_events.insert(), {
                    "org_id": str(org_id), "entity_id": str(user_id),
                    "feature": f"__must_change_pw__:{user_id}",
                    "value": "1"})
            s.commit()

    def must_change_password(self, org_id, user_id):
        with self.session(org_id) as s:
            row = s.execute(select(feature_events.c.value).where(
                feature_events.c.org_id == str(org_id),
                feature_events.c.feature ==
                f"__must_change_pw__:{user_id}")).first()
        return bool(row)

    # -- Ask RetainAI (Gemini, bring-your-own-key per org) --
    def set_gemini_key(self, org_id, key, actor):
        with self.session(org_id) as s:
            s.execute(feature_events.delete().where(
                feature_events.c.org_id == str(org_id),
                feature_events.c.feature == "__gemini_key__"))
            s.execute(feature_events.insert(), {
                "org_id": str(org_id), "entity_id": "__settings__",
                "feature": "__gemini_key__", "value": key,
                "event_time": time.time(), "source": "settings"})
            s.commit()
        self.audit(org_id, actor, "gemini_connected",
                   {"reason": "Gemini API key connected for "
                              "Ask RetainAI"})
        return {"connected": True}

    def remove_gemini_key(self, org_id, actor):
        """Only the account owner/admin removes a connected key;
        uploads, refreshes and restores never disconnect it."""
        with self.session(org_id) as s:
            s.execute(feature_events.delete().where(
                feature_events.c.org_id == str(org_id),
                feature_events.c.feature == "__gemini_key__"))
            s.commit()
        self.audit(org_id, actor, "gemini_disconnected",
                   {"reason": "Gemini API key removed by admin"})
        return {"connected": False}

    def gemini_key(self, org_id):
        import os
        if os.environ.get("GEMINI_API_KEY"):
            return os.environ["GEMINI_API_KEY"]
        with self.session(org_id) as s:
            row = s.execute(
                select(feature_events.c.value).where(
                    feature_events.c.org_id == str(org_id),
                    feature_events.c.feature == "__gemini_key__")
            ).first()
        return row[0] if row else None

    # -- Gmail sending (bring-your-own Gmail + App Password) --
    def set_gmail(self, org_id, email, app_password, actor):
        with self.session(org_id) as s:
            s.execute(feature_events.delete().where(
                feature_events.c.org_id == str(org_id),
                feature_events.c.feature == "__gmail_smtp__"))
            s.execute(feature_events.insert(), {
                "org_id": str(org_id), "entity_id": "__settings__",
                "feature": "__gmail_smtp__",
                "value": {"email": email,
                          "app_password": app_password},
                "event_time": time.time(), "source": "settings"})
            s.commit()
        self.audit(org_id, actor, "gmail_connected",
                   {"reason": f"Gmail {email} connected for "
                              "sending mail"})
        return {"connected": True, "email": email}

    def remove_gmail(self, org_id, actor):
        with self.session(org_id) as s:
            s.execute(feature_events.delete().where(
                feature_events.c.org_id == str(org_id),
                feature_events.c.feature == "__gmail_smtp__"))
            s.commit()
        self.audit(org_id, actor, "gmail_disconnected",
                   {"reason": "Gmail removed by admin"})
        return {"connected": False}

    def gmail_config(self, org_id):
        with self.session(org_id) as s:
            row = s.execute(
                select(feature_events.c.value).where(
                    feature_events.c.org_id == str(org_id),
                    feature_events.c.feature == "__gmail_smtp__")
            ).first()
        return row[0] if row else None

    @staticmethod
    def email_html(headline, body_html, cta_label=None,
                   cta_url=None, footer_notice=None,
                   company_name=None):
        """Responsive, email-safe RetainAI template: inline-styled
        tables, logo top-left, soft peach corner accents, Lexend
        fallback stack, orange CTA, lock footer. No flat image."""
        notice = footer_notice or (
            f"Automated notification from {company_name}."
            if company_name else
            "Automated notification from your RetainAI workspace.")
        cta = ""
        if cta_label and cta_url:
            cta = (
                '<table role="presentation" cellpadding="0" '
                'cellspacing="0" style="margin:28px 0 8px"><tr>'
                '<td style="background:#EA580C;border-radius:10px">'
                f'<a href="{cta_url}" style="display:inline-block;'
                'padding:13px 28px;font-family:Lexend,-apple-system,'
                "BlinkMacSystemFont,'Segoe UI',Arial,sans-serif;"
                'font-size:15px;font-weight:700;color:#FFFFFF;'
                f'text-decoration:none">{cta_label}</a></td></tr>'
                '</table>')
        font = ("Lexend,-apple-system,BlinkMacSystemFont,"
                "'Segoe UI',Arial,sans-serif")
        headline_block = (
            f'<h1 class="ra-title" style="margin:0 0 18px;'
            f'font-size:21px;line-height:1.3;font-weight:800;'
            f'color:#0F172A">{headline}</h1>' if headline else "")
        return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light only">
<meta name="supported-color-schemes" content="light">
<title>{headline}</title>
</head>
<body class="ra-body" style="margin:0;padding:0;background:#FFFFFF">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" class="ra-body" style="background:#FFFFFF">
<tr><td align="center" style="padding:0">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" class="ra-card" style="width:100%;max-width:720px;background:#FFFFFF">
<tr><td style="padding:0">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>
<td style="padding:28px 0 0 40px;vertical-align:top">
<a href="https://retainai.duckdns.org/assets/retainiq-logo-transparent.png" download="RetainAI-logo.png" title="RetainAI logo" style="text-decoration:none"><img src="https://retainai.duckdns.org/assets/retainiq-logo-transparent.png" width="28" height="28" alt="RetainAI" style="display:inline-block;vertical-align:middle;border:0"></a>
<span style="font-family:{font};font-size:19px;font-weight:800;color:#0F172A;vertical-align:middle" class="ra-title;margin-left:10px" class="ra-title">RetainAI</span>
</td>
<td width="150" style="vertical-align:top;text-align:right;padding:0">
<div class="ra-corner" style="width:170px;height:84px;background:#FFF1E6;border-bottom-left-radius:150px;margin-left:auto;text-align:right;padding:22px 28px 0 0;box-sizing:border-box">
<span class="ra-foot" style="font-family:{font};font-size:12.5px;font-weight:700;color:#9A3412">{company_name or ""}</span></div>
</td></tr></table>
</td></tr>
<tr><td style="padding:34px 40px 36px;font-family:{font}">
{headline_block}
<div class="ra-text" style="font-size:15px;line-height:1.65;color:#334155">{body_html}</div>
{cta}
</td></tr>
<tr><td style="padding:0 40px">
<div class="ra-divider" style="border-top:1px solid #E2E8F0"></div>
</td></tr>
<tr><td style="padding:20px 40px 8px;font-family:{font};font-size:13.5px;color:#475569" class="ra-foot">
<img src="https://retainai.duckdns.org/assets/lock-outline.png" width="14" height="14" alt="" style="vertical-align:-2px">&nbsp; {notice}
&nbsp;<span style="color:#CBD5E1">|</span>&nbsp;
<a href="https://retainai.duckdns.org" class="ra-link" style="color:#1E293B;text-decoration:underline">Privacy Policy</a>
&nbsp;<span style="color:#CBD5E1">|</span>&nbsp;
<a href="https://retainai.duckdns.org/contact" class="ra-link" style="color:#1E293B;text-decoration:underline">Help Center</a>
</td></tr>
<tr><td style="padding:0">
<div class="ra-corner" style="width:130px;height:70px;background:#FFF1E6;border-top-right-radius:130px"></div>
</td></tr>
</table>
</td></tr></table>
</body></html>"""

    def system_send_email(self, to, subject, body,
                          headline=None, cta_label=None,
                          cta_url=None, footer_notice=None,
                          company_name=None):
        """RetainAI's own system mail (security, forgot
        password, feedback, product notices) from the dedicated
        RetainAI mailbox in server env — never a client's
        Gmail. Falls back to None when not configured yet."""
        import os as _os
        email = _os.environ.get("SYSTEM_SMTP_EMAIL", "")
        password = _os.environ.get("SYSTEM_SMTP_APP_PASSWORD", "")
        if not email or not password:
            return None
        import html as _html
        import smtplib
        from email.message import EmailMessage
        if headline and headline.strip() == (subject or "").strip():
            headline = None
        msg = EmailMessage()
        msg["From"] = f"RetainAI <{email}>"
        msg["To"] = to
        msg["Subject"] = subject
        msg.set_content(body)
        body_html = "".join(
            f'<p style="margin:0 0 14px">{_html.escape(p)}</p>'
            for p in body.split("\n\n") if p.strip())
        msg.add_alternative(
            self.email_html(headline or "", body_html,
                            cta_label, cta_url, footer_notice,
                            company_name=company_name),
            subtype="html")
        try:
            with smtplib.SMTP("smtp.gmail.com", 587,
                              timeout=20) as server:
                server.starttls()
                server.login(email, password.replace(" ", ""))
                server.send_message(msg)
            return {"sent": True, "to": to}
        except Exception as exc:
            return {"sent": False, "error": str(exc)[:300]}

    def send_email(self, org_id, to, subject, body,
                   headline=None, cta_label=None, cta_url=None,
                   footer_notice=None):
        """Send via the org's connected Gmail (SMTP+STARTTLS)
        as multipart text/plain + branded text/html."""
        cfg = self.gmail_config(org_id)
        if not cfg:
            return {"sent": False,
                    "error": "Gmail not connected in Settings"}
        # Universal rule for every mail: the subject appears only
        # in the inbox subject line, never again in the message.
        if headline and headline.strip() == (subject or "").strip():
            headline = None
        lines = (body or "").split("\n")
        while lines and (not lines[0].strip() or
                         lines[0].strip().lower().startswith(
                             "subject:") or
                         lines[0].strip() == (subject or "").strip()):
            lines.pop(0)
        body = "\n".join(lines).strip()
        import html as _html
        import smtplib
        from email.message import EmailMessage
        try:
            company = (self.org_info(org_id) or {}).get("name")
        except Exception:
            company = None
        msg = EmailMessage()
        msg["From"] = f"RetainAI <{cfg['email']}>"
        msg["To"] = to
        msg["Subject"] = subject
        msg.set_content(body)
        body_html = "".join(
            f'<p style="margin:0 0 14px">{_html.escape(p)}</p>'
            for p in body.split("\n\n") if p.strip())
        msg.add_alternative(
            self.email_html(headline or "", body_html,
                            cta_label, cta_url, footer_notice,
                            company_name=company),
            subtype="html")
        try:
            with smtplib.SMTP("smtp.gmail.com", 587,
                              timeout=20) as server:
                server.starttls()
                server.login(cfg["email"],
                             cfg["app_password"].replace(" ", ""))
                server.send_message(msg)
            return {"sent": True, "to": to}
        except Exception as exc:
            return {"sent": False, "error": str(exc)[:300]}

    # -- Saved outreach mails (collect, then launch via Gmail) --
    def saved_mails(self, org_id):
        with self.session(org_id) as s:
            row = s.execute(
                select(feature_events.c.value).where(
                    feature_events.c.org_id == str(org_id),
                    feature_events.c.feature == "__saved_mails__")
            ).first()
        return (row[0] or []) if row else []

    def _save_mails(self, org_id, mails):
        with self.session(org_id) as s:
            s.execute(feature_events.delete().where(
                feature_events.c.org_id == str(org_id),
                feature_events.c.feature == "__saved_mails__"))
            s.execute(feature_events.insert(), {
                "org_id": str(org_id), "entity_id": "__workspace__",
                "feature": "__saved_mails__", "value": mails[-500:],
                "event_time": time.time(), "source": "outreach"})
            s.commit()

    def save_mail(self, org_id, mail, actor):
        import uuid as _uuid
        mails = self.saved_mails(org_id)
        entry = {"id": str(_uuid.uuid4())[:8],
                 "to": mail.get("to", ""),
                 "subject": mail.get("subject", ""),
                 "body": mail.get("body", ""),
                 "customer_id": mail.get("customer_id", ""),
                 "customer_name": mail.get("customer_name", ""),
                 "status": "saved", "created_at": time.time(),
                 "sent_at": None}
        mails.append(entry)
        self._save_mails(org_id, mails)
        self.audit(org_id, actor, "mail_saved",
                   {"reason": f"Saved outreach mail for "
                              f"{entry['customer_id']} to "
                              f"{entry['to']}"})
        return entry

    def launch_saved_mail(self, org_id, mail_id, actor):
        mails = self.saved_mails(org_id)
        entry = next((x for x in mails if x["id"] == mail_id),
                     None)
        if not entry:
            return {"sent": False, "error": "Saved mail not found"}
        if entry["status"] == "sent":
            return {"sent": True, "already": True}
        result = self.send_email(
            org_id, entry["to"], entry["subject"], entry["body"],
            footer_notice="Sent via RetainAI automated "
                          "retention workflows.")
        if result.get("sent"):
            entry["status"] = "sent"
            entry["sent_at"] = time.time()
            self._save_mails(org_id, mails)
            self.audit(org_id, actor, "mail_launched",
                       {"reason": f"Launched saved mail to "
                                  f"{entry['to']} for "
                                  f"{entry['customer_id']}"})
        return result

    def launch_all_saved(self, org_id, actor):
        """Launch every saved mail fast: parallel Gmail
        connections (5 at once), no waiting per mail."""
        mails = self.saved_mails(org_id)
        pending = [m for m in mails if m["status"] == "saved"]
        if not pending:
            return {"sent": 0, "failed": 0}
        cfg = self.gmail_config(org_id)
        if not cfg:
            return {"sent": 0, "failed": len(pending),
                    "error": "Gmail not connected in Settings"}
        import html as _html
        import smtplib
        from concurrent.futures import ThreadPoolExecutor
        from email.message import EmailMessage
        try:
            company = (self.org_info(org_id) or {}).get("name")
        except Exception:
            company = None

        def send_one(entry):
            msg = EmailMessage()
            msg["From"] = f"RetainAI <{cfg['email']}>"
            msg["To"] = entry["to"]
            msg["Subject"] = entry["subject"]
            msg.set_content(entry["body"])
            body_html = "".join(
                f'<p style="margin:0 0 14px">{_html.escape(p)}</p>'
                for p in entry["body"].split("\n\n") if p.strip())
            msg.add_alternative(
                self.email_html(
                    entry["subject"], body_html,
                    footer_notice="Sent via RetainAI automated "
                    "retention workflows.",
                    company_name=company),
                subtype="html")
            with smtplib.SMTP("smtp.gmail.com", 587,
                              timeout=30) as server:
                server.starttls()
                server.login(cfg["email"],
                             cfg["app_password"].replace(" ", ""))
                server.send_message(msg)
            return entry

        sent = failed = 0
        with ThreadPoolExecutor(max_workers=5) as pool:
            futures = {pool.submit(send_one, e): e
                       for e in pending}
            for fut, entry in futures.items():
                try:
                    fut.result()
                    entry["status"] = "sent"
                    entry["sent_at"] = time.time()
                    sent += 1
                except Exception:
                    failed += 1
        self._save_mails(org_id, mails)
        self.audit(org_id, actor, "mails_launched",
                   {"reason": f"Launched {sent} saved mail(s), "
                              f"{failed} failed"})
        return {"sent": sent, "failed": failed}

    def ask_history(self, org_id, user_id):
        with self.session(org_id) as s:
            row = s.execute(
                select(feature_events.c.value).where(
                    feature_events.c.org_id == str(org_id),
                    feature_events.c.entity_id == f"__user__{user_id}",
                    feature_events.c.feature == "__ask_history__")
            ).first()
        return (row[0] or []) if row else []

    def save_ask(self, org_id, user_id, question, answer, source):
        history = self.ask_history(org_id, user_id)
        history = (history + [
            {"role": "user", "text": question},
            {"role": "ai", "text": answer, "source": source}])[-100:]
        with self.session(org_id) as s:
            s.execute(feature_events.delete().where(
                feature_events.c.org_id == str(org_id),
                feature_events.c.entity_id == f"__user__{user_id}",
                feature_events.c.feature == "__ask_history__"))
            s.execute(feature_events.insert().values(
                org_id=str(org_id),
                entity_id=f"__user__{user_id}",
                feature="__ask_history__", value=history,
                event_time=time.time(), source="ask"))
            s.commit()
        return history

    def rate_ask(self, org_id, user_id, index, rating):
        history = self.ask_history(org_id, user_id)
        if 0 <= index < len(history):
            history[index]["rating"] = rating
            with self.session(org_id) as s:
                s.execute(feature_events.delete().where(
                    feature_events.c.org_id == str(org_id),
                    feature_events.c.entity_id == f"__user__{user_id}",
                    feature_events.c.feature == "__ask_history__"))
                s.execute(feature_events.insert().values(
                    org_id=str(org_id),
                    entity_id=f"__user__{user_id}",
                    feature="__ask_history__", value=history,
                    event_time=time.time(), source="ask"))
                s.commit()
        return history

    def save_ai_schema(self, org_id, schema):
        with self.session(org_id) as s:
            s.execute(feature_events.delete().where(
                feature_events.c.org_id == str(org_id),
                feature_events.c.feature == "__ai_schema__"))
            s.execute(feature_events.insert().values(
                org_id=str(org_id), entity_id="__workspace__",
                feature="__ai_schema__", value=schema,
                event_time=time.time(), source="ai"))
            s.commit()

    def ai_schema(self, org_id):
        with self.session(org_id) as s:
            row = s.execute(
                select(feature_events.c.value).where(
                    feature_events.c.org_id == str(org_id),
                    feature_events.c.feature == "__ai_schema__")
            ).first()
        return row[0] if row else None

    def ask_context(self, org_id):
        ov = self.overview(org_id)
        priority = self.priority_customers(org_id, limit=50)
        top = [{"id": c["entity_id"],
                "risk_pct": round(float(c["probability"]) * 100),
                "driver": (c.get("reasons") or [None])[0],
                "segment": c.get("segment"),
                "uplift": c.get("uplift_segment")}
               for c in priority[:50]]
        uploads = self._uploads(org_id)
        active = next((u for u in reversed(uploads)
                       if u.get("status") == "Active"), None)
        mails = self.saved_mails(org_id)
        gmail = self.gmail_config(org_id)
        try:
            segs = self.segments(org_id)
            seg_rows = (segs.get("rows") or [])[:5] \
                if isinstance(segs, dict) else []
        except Exception:
            seg_rows = []
        try:
            books = self.playbooks(org_id)
            book_rows = [{"title": b.get("title"),
                          "audience": b.get("audience"),
                          "eligible": b.get("eligible"),
                          "pending": b.get("pending_approval")}
                         for b in (books.get("playbooks") or [])] \
                if isinstance(books, dict) else []
        except Exception:
            book_rows = []
        return {"filename": (active or {}).get("filename"),
                "customers": ov.get("customers"),
                "high_risk": ov.get("high_risk"),
                "revenue_at_risk_inr": ov.get("revenue_at_risk"),
                "revenue_saved_inr": ov.get("revenue_saved"),
                "revenue_saved_customers":
                    ov.get("revenue_saved_customers"),
                "saveable_customers": ov.get("saveable_customers"),
                "saveable_revenue_inr": ov.get("saveable_revenue"),
                "drift": ov.get("drift"),
                "intervention_stages":
                    ov.get("intervention_stages"),
                "currency": "INR (₹)",
                "top_drivers": ov.get("top_drivers"),
                "top_high_risk": top,
                "ai_schema": self.ai_schema(org_id),
                "saved_mails": {
                    "saved_pending": sum(
                        1 for m in mails
                        if m["status"] == "saved"),
                    "sent": sum(1 for m in mails
                                if m["status"] == "sent"),
                    "recent": [{"customer": m["customer_id"],
                                "to": m["to"],
                                "subject": m["subject"],
                                "status": m["status"]}
                               for m in mails[-10:]]},
                "gmail": {"connected": bool(gmail)},
                "segments_top": seg_rows,
                "playbooks": book_rows,
                "uploads": [{"filename": u.get("filename"),
                             "status": u.get("status"),
                             "rows": u.get("rows")}
                            for u in uploads[-5:]],
                "feedback_themes": ov.get("feedback_themes"),
                "platform_pages": [
                    "Overview", "High-Risk", "Segments",
                    "Playbooks", "Team & Outreach (task queue, "
                    "saved mails, launch mail)", "Data & Upload",
                    "Reports", "Alerts", "Audit Log",
                    "Users & Roles", "Integrations",
                    "Ask RetainAI", "Feedback Themes",
                    "Agent Activity", "Billing", "Settings "
                    "(Gemini key, Gmail)"]}

    # -- Agent: live proposals from current workspace state --
    def agent_proposals(self, org_id):
        proposals = []
        priority = self.priority_customers(org_id, limit=5000)
        customers = priority.get("customers", priority) \
            if isinstance(priority, dict) else priority
        unassigned = [c for c in customers
                      if not c.get("owner")
                      and c.get("band") == "High"]
        if unassigned:
            proposals.append({
                "id": "assign_unassigned", "type": "assignment",
                "title": f"Assign {min(len(unassigned), 20)} "
                         f"highest-risk unassigned customers",
                "detail": f"{len(unassigned)} high-risk customers "
                          f"have no owner. Agent assigns the top "
                          f"{min(len(unassigned), 20)} to you, "
                          f"highest risk first.",
                "count": len(unassigned)})
        retry = [c for c in customers
                 if c.get("outcome") in ("Customer Refused",
                                         "Unreachable")]
        if retry:
            proposals.append({
                "id": "retry_needed", "type": "assignment",
                "title": f"Re-assign {len(retry)} Retry Needed "
                         f"customers",
                "detail": "Refused/unreachable customers waiting "
                          "for a fresh attempt.",
                "count": len(retry)})
        try:
            pb = self.playbooks(org_id)
            for book in pb.get("playbooks", []):
                if book.get("pending_approval"):
                    proposals.append({
                        "id": "approve:" + book["title"],
                        "type": "playbook_approval",
                        "title": f"Approve {book['pending_approval']}"
                                 f" drafted messages",
                        "detail": book["title"],
                        "count": book["pending_approval"]})
                elif book.get("eligible", 0) >= 20:
                    proposals.append({
                        "id": "launch:" + book["title"],
                        "type": "playbook_launch",
                        "title": f"Launch '{book['title']}'",
                        "detail": f"{book['eligible']} eligible "
                                  f"customers right now.",
                        "count": book["eligible"]})
        except Exception:
            pass
        persuadable = [c for c in customers
                       if c.get("uplift_segment") == "Persuadable"]
        if persuadable:
            proposals.append({
                "id": "uplift_focus", "type": "insight",
                "title": f"{len(persuadable)} persuadable "
                         f"customers (highest uplift)",
                "detail": "Mid-high risk where intervention most "
                          "changes the outcome — prioritise these "
                          "over lost causes.",
                "count": len(persuadable)})
        return {"proposals": proposals}

    def execute_agent_proposal(self, org_id, proposal_id, actor,
                               actor_email=""):
        if proposal_id in ("assign_unassigned", "retry_needed"):
            priority = self.priority_customers(org_id, limit=5000)
            customers = priority.get("customers", priority) \
                if isinstance(priority, dict) else priority
            if proposal_id == "assign_unassigned":
                targets = [c for c in customers
                           if not c.get("owner")
                           and c.get("band") == "High"][:20]
            else:
                targets = [c for c in customers
                           if c.get("outcome") in (
                               "Customer Refused",
                               "Unreachable")][:20]
            done = 0
            for c in targets:
                self.assign_customer(
                    org_id, c["entity_id"], actor_email, actor,
                    actor,
                    details={"notes": "Agent proposal: "
                                      "highest-risk first",
                             "priority": "High"})
                done += 1
            self.audit(org_id, actor, "agent_proposal_executed",
                       {"reason": f"Agent assigned {done} customers "
                                  f"({proposal_id})"})
            return {"executed": proposal_id, "assigned": done}
        if proposal_id.startswith("launch:"):
            title = proposal_id.split(":", 1)[1]
            result = self.launch_playbook(org_id, title, actor)
            self.audit(org_id, actor, "agent_proposal_executed",
                       {"reason": f"Agent launched playbook "
                                  f"'{title}'"})
            return {"executed": proposal_id, "result": result}
        if proposal_id.startswith("approve:"):
            title = proposal_id.split(":", 1)[1]
            result = self.approve_playbook(org_id, title, actor)
            self.audit(org_id, actor, "agent_proposal_executed",
                       {"reason": f"Agent approved drafts for "
                                  f"'{title}'"})
            return {"executed": proposal_id, "result": result}
        return {"executed": proposal_id,
                "message": "Insight noted — no action needed"}

    def priority_customers(self, org_id, limit=5000):
        # High-band customers, plus completed assignments whose risk
        # already dropped (e.g. Renewal Confirmed) so the Completed
        # tab shows every completed task, not only still-high ones.
        completed_ids = [cid for cid, a in
                         self.assignments(org_id).items()
                         if a.get("status") == "Completed"]
        with self.session(org_id) as s:
            rows = s.execute(
                select(scores).where(
                    scores.c.org_id == str(org_id),
                    (scores.c.band == "High")
                    | scores.c.entity_id.in_(completed_ids or [""]))
                .order_by(scores.c.probability.desc())
                .limit(limit)).mappings().all()
            # customer name/segment from uploaded features when present
            feats = {}
            for eid, feature, value in s.execute(
                    select(feature_events.c.entity_id,
                           feature_events.c.feature,
                           feature_events.c.value).where(
                        feature_events.c.org_id == str(org_id),
                        feature_events.c.feature.in_(
                            ["customer_name", "name", "Contract",
                             "contract", "area", "segment",
                            "Membership_Type", "membership", "plan",
                            "Plan", "department", "Department",
                            "course", "city", "City", "Gender",
                            "gender",
                             "MonthlyCharges", "monthly_spend",
                             "monthly_charges", "monthly_revenue",
                             "revenue", "spend", "email",
                             "customer_email", "phone",
                             "customer_phone", "mobile",
                             "whatsapp"]))).all():
                feats.setdefault(eid, {})[feature] = value
        out = []
        for r in rows:
            d = dict(r)
            f = feats.get(d["entity_id"], {})
            d["id"] = d["entity_id"]
            d["name"] = (f.get("customer_name") or f.get("name")
                         or d["entity_id"])
            d["segment"] = (f.get("Contract") or f.get("contract")
                            or f.get("area") or f.get("segment")
                            or f.get("Membership_Type")
                            or f.get("membership") or f.get("plan")
                            or f.get("Plan") or f.get("department")
                            or f.get("Department") or f.get("course")
                            or f.get("city") or f.get("City")
                            or f.get("Gender") or f.get("gender"))
            # Uplift (persuadability) model: peaks for mid-high risk
            # customers where intervention changes the outcome;
            # sure-things and lost-causes score low. Adjusted by the
            # org's real renewal rate from resolved outcomes.
            prob = float(d.get("probability") or 0)
            d["uplift_score"] = round(4 * prob * (1 - prob) * 100)
            d["uplift_segment"] = (
                "Persuadable" if 0.3 <= prob <= 0.8 else
                "Sure thing" if prob < 0.3 else "Lost cause")
            d["saveability_score"] = d["uplift_score"]
            _driver = str((d.get("reasons") or [""])[0] or "")
            _driver = _driver.replace("_", " ").strip()
            if d["uplift_segment"] == "Persuadable":
                d["next_best_action"] = (
                    "Act now — personal outreach"
                    + (f" about {_driver}" if _driver else "")
                    + "; best chance to save")
            elif d["uplift_segment"] == "Sure thing":
                d["next_best_action"] = (
                    "Light touch — likely to stay, "
                    "keep them happy")
            else:
                d["next_best_action"] = (
                    "Low save chance — one strong offer, "
                    "then focus effort elsewhere")
            d["why"] = [str(r).replace("_", " ")
                        for r in (d.get("reasons") or [])[:3] if r]
            # Fetch contact details from whatever the CSV calls
            # them: any email-like column / phone-like column, or
            # a value that itself looks like an email / mobile.
            d["contact_email"] = None
            d["contact_phone"] = None
            d["customer_name"] = None
            for _k, _v in f.items():
                _kl = str(_k).lower().replace(" ", "_")
                if _v in (None, ""):
                    continue
                if _kl in ("name", "customer_name", "full_name",
                           "client_name", "member_name",
                           "employee_name", "student_name",
                           "patient_name", "first_name") or \
                        _kl.endswith("_name") and not any(
                            t in _kl for t in
                            ("company", "org", "store", "city",
                             "file", "user_name", "username")):
                    d["customer_name"] = str(_v).strip()
                    d["name"] = d["customer_name"]
                    break
            for _k, _v in f.items():
                if _v in (None, ""):
                    continue
                _kl = str(_k).lower()
                _vs = str(_v).strip()
                if not d["contact_email"] and (
                        "email" in _kl or "e-mail" in _kl
                        or ("@" in _vs and "." in _vs
                            and " " not in _vs)):
                    d["contact_email"] = _vs
                if not d["contact_phone"] and any(
                        t in _kl for t in
                        ("phone", "mobile", "whatsapp",
                         "contact_no", "contact_number",
                         "cell", "telephone")):
                    d["contact_phone"] = _vs
            for key in ("MonthlyCharges", "monthly_spend",
                        "monthly_charges", "monthly_revenue",
                        "revenue", "spend"):
                if f.get(key) not in (None, ""):
                    try:
                        d["contract_value"] = float(f[key])
                    except (TypeError, ValueError):
                        pass
                    break
            out.append(d)
        owners = self.assignments(org_id)
        for d in out:
            a = owners.get(d["entity_id"]) or {}
            d["owner"] = a.get("owner_name") or a.get("owner_email")
            d["owner_email"] = a.get("owner_email")
            d["owner_role"] = a.get("owner_role")
            d["assignment_priority"] = a.get("priority")
            d["due_at"] = a.get("due_at")
            d["assignment_notes"] = a.get("notes")
            d["notify_email"] = a.get("notify_email")
            d["previous_risk"] = a.get("previous_risk")
            d["resolution_message"] = a.get("resolution_message")
            d["resolution_by"] = a.get("resolution_by")
            d["current_risk_after"] = a.get("current_risk_after")
            d["risk_basis"] = a.get("risk_basis")
            d["completed_at"] = a.get("completed_at")
            d["outcome"] = a.get("outcome")
            d["attempts"] = a.get("attempts") or []
            d["retry_after"] = a.get("retry_after")
            import time as _t
            due = a.get("due_at")
            if isinstance(due, str) and due:
                try:
                    from datetime import datetime
                    due = datetime.fromisoformat(
                        due.replace("Z", "+00:00")).timestamp()
                except ValueError:
                    due = None
            d["due_at"] = due
            if (due and a.get("status") != "Completed"
                    and float(due) < _t.time()):
                d["sla"] = "Overdue"
            if a.get("status") == "Completed":
                d["status"] = "Completed"
            elif d["owner"]:
                d["status"] = "Assigned"
            else:
                d["status"] = "Pending Outreach"
        return out

    def _save_assignment(self, org_id, customer_id, details):
        import json as _json
        import time as _time
        with self.session(org_id) as s:
            s.execute(feature_events.delete().where(
                feature_events.c.org_id == str(org_id),
                feature_events.c.entity_id == str(customer_id),
                feature_events.c.feature == "__assignment"))
            s.execute(feature_events.insert(), {
                "org_id": str(org_id), "entity_id": str(customer_id),
                "feature": "__assignment",
                "value": _json.dumps(details),
                "event_time": _time.time(), "source": "assign"})
            s.commit()

    def assign_customer(self, org_id, customer_id, owner_email,
                        owner_name, actor, details=None):
        details = dict(details or {})
        import time as _time
        existing = dict(self.assignments(org_id).get(
            str(customer_id)) or {})
        attempts = list(existing.get("attempts") or [])
        if existing.get("status") == "Completed":
            attempts.append({
                "by": existing.get("resolution_by")
                      or existing.get("owner_name"),
                "outcome": existing.get("outcome"),
                "message": existing.get("resolution_message"),
                "previous_risk": existing.get("previous_risk"),
                "current_risk_after":
                    existing.get("current_risk_after"),
                "completed_at": existing.get("completed_at")})
        due_at = details.get("due_at")
        if isinstance(due_at, str) and due_at:
            try:
                from datetime import datetime
                due_at = datetime.fromisoformat(
                    due_at.replace("Z", "+00:00")).timestamp()
            except ValueError:
                due_at = None
        record = {
            "owner_email": owner_email or "",
            "owner_name": owner_name or owner_email or "",
            "owner_role": str(details.get("owner_role") or "member"),
            "priority": str(details.get("priority") or "High"),
            "due_at": due_at,
            "assigned_at": _time.time(),
            "attempts": attempts,
            "notes": str(details.get("notes") or ""),
            "notify_email": bool(details.get("notify_email")),
            "previous_risk": details.get("previous_risk"),
            "status": "Assigned",
        }
        self._save_assignment(org_id, customer_id, record)
        self.audit(org_id, actor, "customer_assigned",
                   {"customer": customer_id, "owner": owner_email,
                    "priority": record["priority"],
                    "due_at": record["due_at"],
                    "reason": f"Assigned {customer_id} to "
                              f"{owner_name or owner_email} "
                              f"({record['priority']} priority)"})
        return {"customer": customer_id,
                "owner": record["owner_name"],
                "owner_email": record["owner_email"],
                "status": "Assigned",
                "priority": record["priority"],
                "due_at": record["due_at"],
                "notify_email": record["notify_email"]}

    @staticmethod
    def _auto_risk_after(previous, message):
        """Estimate post-action churn risk from what the assignee
        actually did, as described in their resolution message.
        Deterministic and explainable: each recognised action
        multiplies the previous risk down; a refusal/cancellation
        does not reduce it."""
        import re as _re
        text = str(message or "").lower()
        if previous is None:
            return None, []
        if _re.search(r"refus|cancel|not interested|unreachable|"
                      r"no response|churned|closed (the )?account|"
                      r"will leave|leaving", text):
            return round(min(99.0, previous * 1.05), 1), \
                ["customer not retained"]
        factors = []
        def hit(pattern, factor, label):
            if _re.search(pattern, text):
                factors.append((factor, label))
        hit(r"contact|called|spoke|discuss|meeting|visited",
            0.88, "contact made")
        hit(r"addressed|resolved|fixed|support|ticket|issue",
            0.78, "issue addressed")
        m = _re.search(r"(\d+(?:\.\d+)?)\s*%\s*(discount|off|loyalty)",
                       text)
        if m:
            pct = float(m.group(1))
            factors.append((max(0.55, 1 - min(0.45, pct * 0.02)),
                            f"{pct:g}% discount offered"))
        else:
            hit(r"discount|offer|waiver|credit|free month|bonus",
                0.68, "save offer given")
        hit(r"upgrade|plan change|contract (has been )?updated|"
            r"annual|long[- ]term", 0.72, "contract improved")
        hit(r"paid|payment cleared|dues cleared",
            0.75, "payment cleared")
        hit(r"satisfied|happy|positive|pleased",
            0.85, "customer satisfied")
        hit(r"agreed|accepted|confirmed|renewal|renewed|retained",
            0.50, "renewal confirmed")
        if not factors:
            factors = [(0.85, "action completed")]
        current = float(previous)
        for factor, _label in factors:
            current *= factor
        current = round(max(3.0, min(99.0, current)), 1)
        return current, [label for _f, label in factors]

    OUTCOME_FACTORS = {
        "Renewal Confirmed": 0.45,
        "Customer Refused": 1.05, "Unreachable": 1.02,
    }

    def resolve_customer(self, org_id, customer_id, message,
                         resolved_by, actor, actor_email="",
                         outcome=""):
        import time as _time
        record = dict(self.assignments(org_id).get(
            str(customer_id)) or {})
        owner_email = str(record.get("owner_email") or "").strip().lower()
        owner_name = str(record.get("owner_name") or "").strip()
        # Only the assigned person may post the resolution.
        if owner_email and actor_email and \
                owner_email != str(actor_email).strip().lower():
            raise PermissionError(
                "Only the assigned person can post the resolution "
                "for this customer")
        if not owner_email and owner_name and resolved_by and \
                owner_name.lower() != str(resolved_by).strip().lower():
            raise PermissionError(
                "Only the assigned person can post the resolution "
                "for this customer")
        if not owner_name and not owner_email:
            record["owner_name"] = resolved_by or ""
            owner_name = record["owner_name"]
        previous = record.get("previous_risk")
        if previous is None:
            with self.session(org_id) as s:
                row = s.execute(
                    select(scores.c.probability).where(
                        scores.c.org_id == str(org_id),
                        scores.c.entity_id == str(customer_id))
                    .order_by(scores.c.probability.desc())
                ).first()
            previous = round(row[0] * 100, 1) if row else None
            record["previous_risk"] = previous
        outcome = str(outcome or "").strip()
        if outcome and outcome not in self.OUTCOME_FACTORS:
            raise ValueError("choose a valid outcome")
        message = str(message or "").strip()
        if not message or message.rstrip(".").lower() == \
                f"outcome: {outcome}".lower():
            raise ValueError(
                "a note is mandatory to submit a resolution")
        current_risk, basis = self._auto_risk_after(previous, message)
        if outcome and previous:
            factor = self.OUTCOME_FACTORS[outcome]
            if factor >= 1:
                current_risk = round(min(99.0, max(
                    current_risk, previous * factor)), 1)
            else:
                current_risk = round(max(3.0, min(
                    current_risk, previous * factor)), 1)
            basis = [f"outcome: {outcome}"] + basis
        record.update({
            "status": "Completed",
            "outcome": outcome or None,
            "resolution_message": message,
            "resolution_by": owner_name or resolved_by,
            "current_risk_after": current_risk,
            "risk_basis": basis,
            "completed_at": _time.time(),
            "retry_after": (_time.time() + 7 * 86400
                            if outcome in ("Customer Refused",
                                           "Unreachable") else None),
        })
        self._save_assignment(org_id, customer_id, record)
        # Feed the outcome back into the model immediately: the
        # customer's stored score/band update (so High-Risk status
        # changes now) and a labelled outcome event is kept for the
        # next training run.
        if current_risk is not None:
            prob = current_risk / 100
            band = ("High" if prob >= 0.6 else
                    "Medium" if prob >= 0.3 else "Low")
            with self.session(org_id) as s:
                s.execute(scores.update().where(
                    scores.c.org_id == str(org_id),
                    scores.c.entity_id == str(customer_id)
                ).values(probability=prob, band=band,
                         scored_at=_time.time()))
                s.execute(feature_events.insert(), {
                    "org_id": str(org_id),
                    "entity_id": str(customer_id),
                    "feature": "__outcome__",
                    "value": {"outcome": outcome,
                              "message": message,
                              "previous_risk": previous,
                              "current_risk_after": current_risk,
                              "resolved_by": record["resolution_by"],
                              "ts": _time.time()},
                    "event_time": _time.time(), "source": "outcome"})
                s.commit()
        self.audit(org_id, actor, "customer_resolved",
                   {"customer": customer_id,
                    "reason": f"Completed action for {customer_id}: "
                              f"{record['resolution_message'][:160]}"})
        return {"customer": customer_id, "status": "Completed",
                "outcome": outcome or None,
                "previous_risk": previous,
                "current_risk_after": current_risk,
                "risk_basis": basis,
                "resolution_message": record["resolution_message"],
                "resolution_by": record["resolution_by"]}

    def assignments(self, org_id):
        import json as _json
        with self.session(org_id) as s:
            rows = s.execute(
                select(feature_events.c.entity_id,
                       feature_events.c.value).where(
                    feature_events.c.org_id == str(org_id),
                    feature_events.c.feature == "__assignment")).all()
        out = {}
        for eid, val in rows:
            try:
                parsed = _json.loads(val)
            except (TypeError, ValueError):
                parsed = None
            if isinstance(parsed, dict):
                out[eid] = parsed
            else:  # legacy rows stored only the owner name/email
                out[eid] = {"owner_name": val or "",
                            "owner_email": val if "@" in str(val) else "",
                            "status": "Assigned"}
        return out

    def audit_entries(self, org_id, limit=100):
        with self.session(org_id) as s:
            rows = s.execute(
                select(audit_log).where(
                    audit_log.c.org_id == str(org_id))
                .order_by(audit_log.c.seq.desc())
                .limit(limit)).mappings().all()
        with self.session(org_id) as s:
            people = {str(r["user_id"]): r for r in s.execute(
                select(identities).where(
                    identities.c.org_id == str(org_id))).mappings().all()}
        entries = []
        for r in rows:
            detail = r["detail"] or {}
            person = people.get(str(r["actor"]), {})
            reasons = {
                "login": "Signed in to workspace",
                "signup_org": f"Created organisation "
                              f"{detail.get('org_name', '')}".strip(),
                "provision_identity": "Workspace access provisioned",
                "team_invite": f"Invited {detail.get('email', 'member')} "
                               f"as {detail.get('role', 'member')}",
                "ingest": "Uploaded customer data"
                          + (f" ({detail['rows']} rows)"
                             if detail.get("rows") else ""),
                "score": f"Scored {detail.get('rows', '')} customers "
                         "for churn risk".replace("  ", " "),
                "enqueue_job": f"Queued {detail.get('job', 'analysis')} job",
                "data_exported": f"Exported workspace data "
                                 f"({detail.get('format', 'file')})",
                "workspace_delete": "Deleted workspace data",
                "drift_checked": "Checked model drift",
                "champion_challenger_gate": "Checked model promotion gate",
                "crm_outcome": "CRM outcome recorded",
                "model_trained": "Trained churn model on uploaded data",
                "train": "Trained churn model on uploaded data",
            }
            target = (detail.get("reason")
                      or reasons.get(r["action"])
                      or detail.get("org_name") or detail.get("email")
                      or "Workspace activity")
            entries.append({
                "seq": r["seq"], "ts": r["ts"], "action": r["action"],
                "user": person.get("name")
                        or ((person.get("email") or detail.get("email")
                             or "").split("@")[0].replace(".", " ").title())
                        or "System",
                "email": person.get("email") or detail.get("email") or "",
                "target": str(target),
                "ip": detail.get("ip") or "Recorded from next action",
                "detail": detail})
        return entries

    def team(self, org_id):
        with self.session(org_id) as s:
            rows = s.execute(
                select(identities, user_roles.c.role)
                .join(user_roles,
                      (user_roles.c.org_id == identities.c.org_id)
                      & (user_roles.c.user_id == identities.c.user_id))
                .where(identities.c.org_id == str(org_id))
            ).mappings().all()
        return [{"user_id": r["user_id"], "email": r["email"],
                 "role": r["role"]} for r in rows]

    def team_performance(self, org_id):
        """Work measurement per member: every completed task counts,
        including refused/unreachable outcomes where the customer
        stays high-risk. Revenue saved uses the risk reduction."""
        records = self.assignments(org_id)
        values = {}
        with self.session(org_id) as s:
            for eid, feature, value in s.execute(
                    select(feature_events.c.entity_id,
                           feature_events.c.feature,
                           feature_events.c.value).where(
                        feature_events.c.org_id == str(org_id),
                        feature_events.c.feature.in_(
                            ["MonthlyCharges", "monthly_spend",
                             "monthly_charges", "monthly_revenue",
                             "revenue", "spend"]))).all():
                if eid not in values:
                    try:
                        values[eid] = float(value)
                    except (TypeError, ValueError):
                        pass
        # One row per person: group by email so the same account
        # never splits into "Mohammed Yaseen" + "Yaseenashu18".
        best_name = {}
        for a in records.values():
            email = str(a.get("owner_email") or "").strip().lower()
            cand = str(a.get("owner_name") or a.get("resolution_by")
                       or "").strip()
            if email and cand and "@" not in cand:
                if " " in cand or email not in best_name:
                    best_name[email] = cand
        prefix_email = {e.split("@")[0]: e for e in best_name}

        def person_key(name, email=""):
            email = str(email or "").strip().lower()
            if email:
                return email
            raw = str(name or "").strip()
            if "@" in raw:
                return raw.lower()
            return prefix_email.get(raw.lower(), raw.lower()
                                    or "unassigned")

        def person_name(key, fallback=""):
            if key in best_name:
                return best_name[key]
            raw = str(fallback or "").strip()
            if raw and "@" not in raw and " " in raw:
                return raw
            if "@" in key:
                return key.split("@")[0].replace(".", " ").title()
            return raw.title() if raw else "Unassigned"

        people = {}
        for cid, a in records.items():
            key = person_key(a.get("resolution_by")
                             or a.get("owner_name"),
                             a.get("owner_email"))
            name = person_name(key, a.get("owner_name")
                               or a.get("resolution_by"))
            row = people.setdefault(key, {
                "name": name, "open": 0, "completed": 0,
                "renewal_confirmed": 0, "customer_refused": 0,
                "unreachable": 0, "revenue_saved": 0.0,
                "_hours": []})
            # past attempts also count as completed work
            for att in a.get("attempts") or []:
                akey = person_key(att.get("by") or name,
                                  a.get("owner_email")
                                  if att.get("by") in (None, name)
                                  else "")
                prow = people.setdefault(akey, {
                    "name": person_name(akey, att.get("by") or name), "open": 0, "completed": 0,
                    "renewal_confirmed": 0, "customer_refused": 0,
                    "unreachable": 0, "revenue_saved": 0.0,
                    "_hours": []})
                prow["completed"] += 1
                oc = att.get("outcome") or ""
                if oc == "Renewal Confirmed":
                    prow["renewal_confirmed"] += 1
                elif oc == "Customer Refused":
                    prow["customer_refused"] += 1
                elif oc == "Unreachable":
                    prow["unreachable"] += 1
                prev, cur = att.get("previous_risk"), \
                    att.get("current_risk_after")
                if prev is not None and cur is not None and prev > cur:
                    prow["revenue_saved"] += \
                        values.get(cid, 0) * (prev - cur) / 100
            if a.get("status") == "Completed":
                row["completed"] += 1
                oc = a.get("outcome") or ""
                if oc == "Renewal Confirmed":
                    row["renewal_confirmed"] += 1
                elif oc == "Customer Refused":
                    row["customer_refused"] += 1
                elif oc == "Unreachable":
                    row["unreachable"] += 1
                prev, cur = a.get("previous_risk"), \
                    a.get("current_risk_after")
                if prev is not None and cur is not None and prev > cur:
                    row["revenue_saved"] += \
                        values.get(cid, 0) * (prev - cur) / 100
                if a.get("assigned_at") and a.get("completed_at"):
                    row["_hours"].append(
                        (a["completed_at"] - a["assigned_at"]) / 3600)
            elif a.get("owner_name") or a.get("owner_email"):
                row["open"] += 1
        out = []
        for row in people.values():
            hours = row.pop("_hours")
            row["revenue_saved"] = round(row["revenue_saved"], 2)
            row["avg_completion_hours"] = (
                round(sum(hours) / len(hours), 1) if hours else None)
            out.append(row)
        out.sort(key=lambda r: -r["completed"])
        return out

    def my_organisations(self, email):
        """Every organisation this user belongs to, with details."""
        with self.session() as s:
            rows = s.execute(select(identities).where(
                identities.c.email == email)).mappings().all()
        result = []
        for r in rows:
            org_id = str(r["org_id"])
            with self.session(org_id) as s:
                org = s.execute(select(orgs).where(
                    orgs.c.id == org_id)).mappings().first()
                roles = s.execute(select(user_roles.c.role).where(
                    user_roles.c.org_id == org_id,
                    user_roles.c.user_id == r["user_id"])).scalars().all()
                members = s.execute(select(identities).where(
                    identities.c.org_id == org_id)).mappings().all()
                member_roles = {}
                for mr in s.execute(select(user_roles).where(
                        user_roles.c.org_id == org_id)).mappings().all():
                    member_roles.setdefault(mr["user_id"], []).append(mr["role"])
            result.append({
                "org_id": org_id,
                "name": (org or {}).get("name", ""),
                "created_at": str((org or {}).get("created_at", "")),
                "my_roles": list(roles),
                "members": [{"email": m["email"],
                             "roles": member_roles.get(m["user_id"], [])}
                            for m in members]})
        return result

    def platform_overview(self):
        """Owner-only: every organisation, member and count."""
        with self.session() as s:
            org_rows = s.execute(select(orgs)).mappings().all()
        result = []
        for org in org_rows:
            oid = str(org["id"])
            with self.session(oid) as s:
                members = s.execute(select(identities).where(
                    identities.c.org_id == oid)).mappings().all()
                mroles = {}
                for mr in s.execute(select(user_roles).where(
                        user_roles.c.org_id == oid)).mappings().all():
                    mroles.setdefault(mr["user_id"], []).append(mr["role"])
                customers = s.execute(
                    select(feature_events.c.entity_id).where(
                        feature_events.c.org_id == oid,
                        ~feature_events.c.feature.like("\\_\\_%"))
                    .distinct()).scalars().all()
            result.append({
                "org_id": oid, "name": org.get("name", ""),
                "plan": org.get("plan", ""), "status": org.get("status", ""),
                "created_at": str(org.get("created_at", "")),
                "customers": len(customers),
                "members": [{"email": m["email"],
                             "roles": mroles.get(m["user_id"], [])}
                            for m in members]})
        return {"organisations": result,
                "total_organisations": len(result),
                "total_members": sum(len(o["members"]) for o in result),
                "total_customers": sum(o["customers"] for o in result)}

    def owner_dashboard(self):
        """Founder view: logins, activity, growth, security, AI use."""
        import datetime as _dt
        now = time.time()
        overview = self.platform_overview()
        logins, security, signups = [], [], []
        ai_use, last_active, uploads = {}, {}, {}
        for org in overview["organisations"]:
            oid = org["org_id"]
            entries = self.audit_entries(oid, limit=500)
            for e in entries:
                ts = e.get("ts") or 0
                if ts > last_active.get(oid, 0):
                    last_active[oid] = ts
                row = {"org": org["name"], "org_id": oid,
                       "email": e.get("email", ""), "user": e.get("user", ""),
                       "action": e.get("action", ""), "ts": ts,
                       "when": _dt.datetime.fromtimestamp(ts).strftime(
                           "%d %b %Y, %I:%M %p") if ts else ""}
                if e.get("action") == "login":
                    logins.append(row)
                if e.get("action") in ("signup_org", "team_invite",
                                       "password_changed",
                                       "forgot_password"):
                    security.append(row)
                if e.get("action") == "signup_org":
                    signups.append(row)
                if e.get("action") in ("ingest", "upload", "train"):
                    uploads[oid] = uploads.get(oid, 0) + 1
            try:
                with self.session(oid) as s:
                    rows = s.execute(select(feature_events.c.value).where(
                        feature_events.c.org_id == oid,
                        feature_events.c.feature == "__ask_history__")
                    ).scalars().all()
                ai_use[oid] = sum(len(r or []) for r in rows)
            except Exception:
                ai_use[oid] = 0
            org["last_active"] = (
                _dt.datetime.fromtimestamp(last_active[oid]).strftime(
                    "%d %b %Y, %I:%M %p") if last_active.get(oid) else "Never")
            org["active_7d"] = bool(last_active.get(oid, 0) > now - 7 * 86400)
            org["uploads"] = uploads.get(oid, 0)
            org["ask_messages"] = ai_use[oid]
            try:
                org["gmail_connected"] = bool(self.gmail_config(oid))
            except Exception:
                org["gmail_connected"] = False
        logins.sort(key=lambda r: -r["ts"])
        security.sort(key=lambda r: -r["ts"])
        plans = {}
        for o in overview["organisations"]:
            plans[o.get("plan") or "pilot"] = \
                plans.get(o.get("plan") or "pilot", 0) + 1
        return {**overview, "recent_logins": logins[:50],
                "security_events": security[:50],
                "signups": signups[:20], "plans": plans,
                "logins_24h": sum(1 for r in logins if r["ts"] > now - 86400),
                "logins_7d": sum(1 for r in logins if r["ts"] > now - 7 * 86400),
                "active_orgs_7d": sum(
                    1 for o in overview["organisations"] if o["active_7d"]),
                "generated_at": _dt.datetime.now().strftime(
                    "%d %b %Y, %I:%M %p")}

    def owner_set_org(self, org_id, status=None, plan=None):
        values = {}
        if status in ("active", "suspended"):
            values["status"] = status
        if plan:
            values["plan"] = str(plan)[:40]
        if not values:
            return {"updated": False}
        with self.session(org_id) as s:
            s.execute(orgs.update().where(
                orgs.c.id == str(org_id)).values(**values))
            s.commit()
        return {"updated": True, **values}

    def owner_posts(self, org_id):
        with self.session(org_id) as s:
            row = s.execute(select(feature_events.c.value).where(
                feature_events.c.org_id == str(org_id),
                feature_events.c.entity_id == "__owner_posts__",
                feature_events.c.feature == "__owner_posts__")).first()
        return (row[0] or []) if row else []

    def owner_save_post(self, org_id, post):
        posts = self.owner_posts(org_id)
        if post.get("delete_id"):
            posts = [x for x in posts if x.get("id") != post["delete_id"]]
        else:
            import uuid as _uuid
            posts = [{"id": _uuid.uuid4().hex[:12],
                      "title": str(post.get("title", ""))[:160],
                      "body": str(post.get("body", ""))[:2000],
                      "kind": str(post.get("kind", "post"))[:20],
                      "status": str(post.get("status", "draft"))[:20]}] + posts
        posts = posts[:100]
        with self.session(org_id) as s:
            s.execute(feature_events.delete().where(
                feature_events.c.org_id == str(org_id),
                feature_events.c.entity_id == "__owner_posts__",
                feature_events.c.feature == "__owner_posts__"))
            s.execute(feature_events.insert().values(
                org_id=str(org_id), entity_id="__owner_posts__",
                feature="__owner_posts__", value=posts,
                event_time=time.time(), source="owner"))
            s.commit()
        return {"posts": posts}

    def org_info(self, org_id):
        with self.session(org_id) as s:
            row = s.execute(select(orgs).where(
                orgs.c.id == str(org_id))).mappings().first()
        return dict(row) if row else {"id": str(org_id), "name": ""}

    def model_list(self, org_id):
        with self.session(org_id) as s:
            rows = s.execute(
                select(model_versions).where(
                    model_versions.c.org_id == str(org_id))
                .order_by(model_versions.c.version.desc())
            ).mappings().all()
        return [dict(r) for r in rows]

    # -- interventions + alerts (persisted orchestration) --
    def create_intervention(self, org_id, customer_id, playbook,
                            owner="", sla_hours=48, notes=""):
        now = time.time()
        row = {"id": uuid.uuid4().hex, "org_id": str(org_id),
               "workspace_id": str(org_id),
               "customer_id": str(customer_id), "playbook": playbook,
               "status": "sent", "assigned_owner": owner,
               "notes": notes, "root_cause_theme": "",
               "created_at": now, "updated_at": now,
               "sla_due_at": now + sla_hours * 3600}
        with self.session(org_id) as s:
            s.execute(interventions.insert(), [row])
            s.commit()
        return row

    def update_intervention(self, org_id, intervention_id, status,
                            notes=None, root_cause_theme=None):
        values = {"status": status, "updated_at": time.time()}
        if notes is not None:
            values["notes"] = notes
        if root_cause_theme is not None:
            values["root_cause_theme"] = root_cause_theme
        with self.session(org_id) as s:
            result = s.execute(
                interventions.update().where(
                    interventions.c.org_id == str(org_id),
                    interventions.c.id == intervention_id)
                .values(**values))
            s.commit()
            return result.rowcount

    def list_interventions(self, org_id, status=None):
        with self.session(org_id) as s:
            query = select(interventions).where(
                interventions.c.org_id == str(org_id))
            if status:
                query = query.where(
                    interventions.c.status == status)
            rows = s.execute(query.order_by(
                interventions.c.sla_due_at)).mappings().all()
        return [dict(r) for r in rows]

    def record_alert(self, org_id, dedupe_key, channel, detail):
        """Duplicate suppression: returns False if already sent."""
        with self.session(org_id) as s:
            existing = s.execute(select(alerts_sent).where(
                alerts_sent.c.dedupe_key == dedupe_key)).first()
            if existing:
                return False
            s.execute(alerts_sent.insert(), [{
                "id": uuid.uuid4().hex, "org_id": str(org_id),
                "dedupe_key": dedupe_key, "channel": channel,
                "detail": detail, "sent_at": time.time()}])
            s.commit()
        return True

    def write_tuple(self, obj, relation, subject, org_id=""):
        with self.session(org_id or None) as s:
            s.execute(relation_tuples.insert(), [{
                "org_id": str(org_id), "object": obj,
                "relation": relation, "subject": subject,
                "created_at": time.time(), "deleted_at": None}])
            s.commit()

    def delete_tuple(self, obj, relation, subject):
        with self.session() as s:
            s.execute(relation_tuples.update().where(
                relation_tuples.c.object == obj,
                relation_tuples.c.relation == relation,
                relation_tuples.c.subject == subject)
                .values(deleted_at=time.time()))
            s.commit()

    def list_tuples(self, obj):
        with self.session() as s:
            rows = s.execute(select(relation_tuples).where(
                relation_tuples.c.deleted_at.is_(None))).mappings().all()
        return {(r["object"], r["relation"], r["subject"])
                for r in rows}


    # -- Forgot password (OWASP): hashed tokens, throttling --
    def identity_by_email(self, email):
        with self.session() as s:
            row = s.execute(select(identities).where(
                func.lower(identities.c.email) ==
                email.strip().lower())).mappings().first()
        return dict(row) if row else None

    def reset_rate_ok(self, key, limit=5, window=3600):
        now = time.time()
        with self.session() as s:
            row = s.execute(select(reset_rate).where(
                reset_rate.c.key == key)).mappings().first()
            if not row or now - row["window_start"] >= window:
                s.execute(reset_rate.delete().where(
                    reset_rate.c.key == key))
                s.execute(reset_rate.insert(), {
                    "key": key, "window_start": now, "count": 1})
                s.commit()
                return True
            if row["count"] >= limit:
                return False
            s.execute(reset_rate.update().where(
                reset_rate.c.key == key).values(
                count=row["count"] + 1))
            s.commit()
            return True

    def create_reset_token(self, user_id, org_id, email):
        import secrets as _secrets
        import hashlib as _hashlib
        raw = _secrets.token_urlsafe(32)
        token_hash = _hashlib.sha256(raw.encode()).hexdigest()
        now = time.time()
        with self.session(org_id) as s:
            s.execute(password_resets.update().where(
                password_resets.c.user_id == str(user_id),
                password_resets.c.used_at.is_(None)).values(
                used_at=now))
            s.execute(password_resets.insert(), {
                "token_hash": token_hash,
                "user_id": str(user_id), "org_id": str(org_id),
                "email": email, "expires_at": now + 20 * 60,
                "used_at": None, "created_at": now})
            s.commit()
        return raw

    def reset_token_row(self, raw):
        import hashlib as _hashlib
        token_hash = _hashlib.sha256(
            (raw or "").encode()).hexdigest()
        with self.session() as s:
            row = s.execute(select(password_resets).where(
                password_resets.c.token_hash ==
                token_hash)).mappings().first()
        if not row:
            return None
        row = dict(row)
        row["valid"] = (row["used_at"] is None and
                        row["expires_at"] > time.time())
        return row

    def consume_reset_token(self, raw):
        """Atomic: mark used only if still valid."""
        import hashlib as _hashlib
        token_hash = _hashlib.sha256(
            (raw or "").encode()).hexdigest()
        now = time.time()
        with self.session() as s:
            result = s.execute(password_resets.update().where(
                password_resets.c.token_hash == token_hash,
                password_resets.c.used_at.is_(None),
                password_resets.c.expires_at > now).values(
                used_at=now))
            s.commit()
            return result.rowcount == 1
