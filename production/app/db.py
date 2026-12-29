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

from sqlalchemy import (Column, Float, Integer, JSON, MetaData, String,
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
            entity = str(record.get("customerID") or record.get("id")
                         or uuid.uuid4().hex)
            for key, value in record.items():
                rows.append({"org_id": str(org_id), "entity_id": entity,
                             "feature": key, "value": value,
                             "event_time": now, "source": source})
        with self.session(org_id) as s:
            s.execute(feature_events.insert(), rows)
            s.commit()
        return {"entities": len(records), "feature_events": len(rows)}

    def overview(self, org_id):
        with self.session(org_id) as s:
            entities = s.execute(
                select(feature_events.c.entity_id)
                .where(feature_events.c.org_id == str(org_id))
                .distinct()).scalars().all()
            score_rows = s.execute(
                select(scores).where(scores.c.org_id == str(org_id))
            ).mappings().all()
        bands = {}
        for row in score_rows:
            bands[row["band"]] = bands.get(row["band"], 0) + 1
        return {"org_id": str(org_id), "customers": len(entities),
                "scores": len(score_rows), "risk_bands": bands}

    def save_scores(self, org_id, scored):
        now = time.time()
        rows = [{"id": uuid.uuid4().hex, "org_id": str(org_id),
                 "entity_id": str(item["entity_id"]),
                 "model_version": item.get("model_version", 1),
                 "probability": item["probability"],
                 "band": item["band"], "reasons": item["reasons"],
                 "scored_at": now} for item in scored]
        with self.session(org_id) as s:
            s.execute(scores.insert(), rows)
            s.commit()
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
            payload = json.dumps(
                {"org": str(org_id), "seq": seq, "actor": actor,
                 "action": action, "detail": detail or {}, "prev": prev},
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


    def priority_customers(self, org_id, limit=50):
        with self.session(org_id) as s:
            rows = s.execute(
                select(scores).where(scores.c.org_id == str(org_id))
                .order_by(scores.c.probability.desc())
                .limit(limit)).mappings().all()
        return [dict(r) for r in rows]

    def audit_entries(self, org_id, limit=100):
        with self.session(org_id) as s:
            rows = s.execute(
                select(audit_log).where(
                    audit_log.c.org_id == str(org_id))
                .order_by(audit_log.c.seq.desc())
                .limit(limit)).mappings().all()
        return [{k: r[k] for k in ("seq", "ts", "actor", "action",
                                   "detail")} for r in rows]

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
