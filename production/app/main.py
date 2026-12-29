"""RetainIQ production API: auth + database + queue wired together.

Run: uvicorn app.main:app --host 0.0.0.0 --port 8000
Env: DATABASE_URL, REDIS_URL, AUTH_ISSUER, AUTH_AUDIENCE,
     AUTH_JWKS_URL (prod) or AUTH_HS256_SECRET (local dev only),
     CRM_WEBHOOK_SECRET.
"""
import hashlib
import hmac
import json
import math
import os

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel

from .auth import AuthContext, JWTValidator, authenticate
from .db import Database
from .model_service import ModelService


class RecordsIn(BaseModel):
    records: list[dict]


class JobIn(BaseModel):
    kind: str = "train"
    payload: dict = {}
    idempotency_key: str | None = None


def risk_score(record):
    """Backend scoring placeholder contract: calibrated model service
    replaces this function; response shape stays identical."""
    s = -2.6
    reasons = []
    contract = record.get("Contract") or record.get("plan") or ""
    if contract == "Month-to-month":
        s += 1.15
        reasons.append("Month-to-month contract")
    tenure = float(record.get("tenure") or 0)
    if tenure <= 6:
        s += 0.9
        reasons.append("Early tenure")
    charges = float(record.get("MonthlyCharges") or
                    record.get("monthly_charges") or 0)
    if charges >= 76:
        s += 0.45
        reasons.append("High monthly charges")
    if record.get("TechSupport") == "No":
        s += 0.35
        reasons.append("No tech support")
    if record.get("PaymentMethod") == "Electronic check":
        s += 0.4
        reasons.append("Electronic check payment")
    prob = 1 / (1 + math.exp(-s))
    band = "High" if prob >= 0.6 else "Medium" if prob >= 0.3 else "Low"
    return prob, band, reasons[:3]


def create_app(database_url=None, validator=None, webhook_secret=None, redis_client=None, artifact_root="production/artifacts", oidc_client=None, strict_identity=None):
    db = Database(database_url or os.environ.get(
        "DATABASE_URL", "sqlite:///./retainiq.db"))
    db.create_all()
    validator = validator or JWTValidator(
        issuer=os.environ.get("AUTH_ISSUER", "https://auth.example.com/"),
        audience=os.environ.get("AUTH_AUDIENCE", "retainiq-api"),
        jwks_url=os.environ.get("AUTH_JWKS_URL") or None,
        hs256_secret=None,
        strict_rs256=bool(os.environ.get("AUTH_JWKS_URL")))
    secret = webhook_secret or os.environ.get("CRM_WEBHOOK_SECRET", "")
    models = ModelService(db, artifact_root=artifact_root)
    cache = queue = None
    if redis_client is not None:
        from .cache_queue import OrgCache, TaskQueue
        cache, queue = OrgCache(redis_client), TaskQueue(redis_client)
    app = FastAPI(title="RetainIQ API")

    _auth_hits = {}

    @app.middleware("http")
    async def auth_rate_limit(request, call_next):
        if request.url.path.startswith("/auth/"):
            import time as _time
            client = request.client.host if request.client else "?"
            now = _time.time()
            hits = [t for t in _auth_hits.get(client, [])
                    if now - t < 60]
            if len(hits) >= 20:
                return JSONResponse(
                    {"detail": "too many auth attempts"}, status_code=429)
            hits.append(now)
            _auth_hits[client] = hits
        return await call_next(request)
    app.state.db = db
    app.state.models = models

    def auth(authorization: str = Header(default="")) -> AuthContext:
        try:
            ctx = authenticate({"authorization": authorization}, validator)
        except Exception as exc:
            raise HTTPException(status_code=401, detail=str(exc))
        identity = db.resolve_identity(ctx.user_id)
        if identity:
            # DB is RBAC source of truth; token org/roles ignored
            return AuthContext(user_id=identity["user_id"],
                               org_id=identity["org_id"],
                               roles=tuple(identity["roles"]))
        strict = strict_identity if strict_identity is not None else \
            os.environ.get("RETAINIQ_STRICT_IDENTITY") == "1"
        if strict:
            raise HTTPException(
                status_code=403,
                detail="identity not provisioned for any org")
        return ctx

    def require(ctx, action):
        try:
            ctx.require(action)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc))

    def _token_hash(token):
        return hashlib.sha256((token or "").encode()).hexdigest()

    def _remember_refresh(token):
        if redis_client is not None and token:
            redis_client.set(f"refresh:{_token_hash(token)}", "active",
                             ex=30 * 24 * 3600)

    def _set_refresh_cookie(response, token):
        if token:
            response.set_cookie(
                "retainiq_refresh", token, httponly=True, secure=True,
                samesite="lax", path="/auth", max_age=30 * 24 * 3600)

    @app.get("/auth/login")
    def auth_login():
        if oidc_client is None or redis_client is None:
            raise HTTPException(status_code=503,
                                detail="OIDC not configured")
        return RedirectResponse(oidc_client.login_url(redis_client))

    @app.get("/auth/callback")
    def auth_callback(code: str, state: str):
        if oidc_client is None or redis_client is None:
            raise HTTPException(status_code=503,
                                detail="OIDC not configured")
        try:
            tokens, claims = oidc_client.handle_callback(
                code, state, redis_client)
        except Exception as exc:
            raise HTTPException(status_code=401, detail=str(exc))
        identity = db.resolve_identity(claims["sub"])
        if not identity:
            raise HTTPException(
                status_code=403,
                detail="identity not provisioned for any org")
        db.audit(identity["org_id"], identity["user_id"], "login",
                 {"sub": claims["sub"]})
        response = JSONResponse({
            "access_token": tokens.get("access_token"),
            "token_type": "bearer", "org_id": identity["org_id"],
            "roles": identity["roles"]})
        _set_refresh_cookie(response, tokens.get("refresh_token"))
        _remember_refresh(tokens.get("refresh_token"))
        return response

    @app.post("/auth/refresh")
    def auth_refresh(request: Request, body: dict = None):
        if oidc_client is None:
            raise HTTPException(status_code=503,
                                detail="OIDC not configured")
        presented = (body or {}).get("refresh_token") or \
            request.cookies.get("retainiq_refresh")
        if not presented:
            raise HTTPException(status_code=401,
                                detail="missing refresh token")
        if redis_client is not None:
            # Rotation + reuse rejection: each refresh token single-use
            key = f"refresh:{_token_hash(presented)}"
            if not redis_client.get(key):
                raise HTTPException(
                    status_code=401,
                    detail="refresh token reuse or revocation detected")
            redis_client.delete(key)
        try:
            tokens, claims = oidc_client.refresh(presented)
        except Exception as exc:
            raise HTTPException(status_code=401, detail=str(exc))
        response = JSONResponse({
            "access_token": tokens.get("access_token"),
            "token_type": "bearer"})
        _set_refresh_cookie(response, tokens.get("refresh_token"))
        _remember_refresh(tokens.get("refresh_token"))
        return response

    @app.post("/auth/logout")
    def auth_logout(body: dict):
        if oidc_client is None:
            raise HTTPException(status_code=503,
                                detail="OIDC not configured")
        token = body.get("refresh_token", "")
        if redis_client is not None and token:
            redis_client.delete(f"refresh:{_token_hash(token)}")
        response = JSONResponse(oidc_client.logout(token))
        response.delete_cookie("retainiq_refresh", path="/auth",
                               httponly=True, secure=True, samesite="lax")
        return response

    @app.post("/admin/identities")
    def provision(body: dict, ctx: AuthContext = Depends(auth)):
        require(ctx, "manage_org")
        db.provision_identity(body["sub"], ctx.org_id, body["user_id"],
                              body.get("email", ""), body["roles"])
        db.audit(ctx.org_id, ctx.user_id, "provision_identity",
                 {"sub": body["sub"], "roles": body["roles"]})
        return {"provisioned": True, "org_id": ctx.org_id}

    @app.get("/health")
    def health():
        return {"status": "healthy", "database": "postgres"
                if db.is_postgres else "sqlite-dev"}

    @app.get("/me")
    def me(ctx: AuthContext = Depends(auth)):
        org = db.org_info(ctx.org_id)
        return {"user_id": ctx.user_id, "org_id": ctx.org_id,
                "org_name": org.get("name", ""), "roles": list(ctx.roles)}

    @app.get("/customers/priority")
    def priority(limit: int = 50, ctx: AuthContext = Depends(auth)):
        require(ctx, "read")
        return {"customers": db.priority_customers(ctx.org_id, limit)}

    @app.get("/segments")
    def segments(ctx: AuthContext = Depends(auth)):
        require(ctx, "read")
        return db.overview(ctx.org_id)

    @app.get("/playbooks")
    def playbooks(ctx: AuthContext = Depends(auth)):
        require(ctx, "read")
        overview = db.overview(ctx.org_id)
        return {"risk_bands": overview["risk_bands"],
                "customers": overview["customers"]}

    @app.get("/report")
    def report(ctx: AuthContext = Depends(auth)):
        require(ctx, "read")
        return db.overview(ctx.org_id)

    @app.get("/audit")
    def audit(ctx: AuthContext = Depends(auth)):
        require(ctx, "audit")
        return {"entries": db.audit_entries(ctx.org_id)}

    @app.get("/team")
    def team(ctx: AuthContext = Depends(auth)):
        require(ctx, "manage_org")
        return {"members": db.team(ctx.org_id)}

    @app.get("/models")
    def models_list(ctx: AuthContext = Depends(auth)):
        require(ctx, "read")
        return {"models": db.model_list(ctx.org_id)}

    @app.get("/overview")
    def overview(ctx: AuthContext = Depends(auth)):
        require(ctx, "read")
        return db.overview(ctx.org_id)

    @app.post("/ingest")
    def ingest(body: RecordsIn, ctx: AuthContext = Depends(auth)):
        require(ctx, "train")
        result = db.ingest_records(ctx.org_id, body.records)
        db.audit(ctx.org_id, ctx.user_id, "ingest", result)
        return result

    @app.post("/train")
    def train(body: RecordsIn, ctx: AuthContext = Depends(auth)):
        require(ctx, "train")
        import pandas as pd
        result = models.train_and_register(
            ctx.org_id, pd.DataFrame(body.records), actor=ctx.user_id)
        return result

    @app.post("/score")
    def score(body: RecordsIn, ctx: AuthContext = Depends(auth)):
        require(ctx, "score")
        if cache and not cache.rate_limit(ctx.org_id, "score", 600):
            raise HTTPException(status_code=429, detail="rate limit")
        try:
            scored = models.score(ctx.org_id, body.records)
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc))
        db.save_scores(ctx.org_id, scored)
        db.audit(ctx.org_id, ctx.user_id, "score", {"rows": len(scored)})
        return {"results": scored}

    @app.post("/jobs")
    def enqueue(body: JobIn, ctx: AuthContext = Depends(auth)):
        require(ctx, "train")
        job = db.enqueue_job(ctx.org_id, body.kind, body.payload,
                             body.idempotency_key)
        if queue and not job.get("duplicate"):
            queue.enqueue(body.kind, ctx.org_id,
                          {**body.payload, "job_id": job["id"]},
                          idempotency_key=body.idempotency_key)
        db.audit(ctx.org_id, ctx.user_id, "enqueue_job",
                 {"kind": body.kind, **job})
        return job

    @app.get("/jobs/{job_id}")
    def job_status(job_id: str, ctx: AuthContext = Depends(auth)):
        require(ctx, "read")
        job = db.get_job(ctx.org_id, job_id)
        if not job:
            raise HTTPException(status_code=404, detail="job not found")
        return job

    @app.post("/events")
    def events(body: dict, ctx: AuthContext = Depends(auth)):
        require(ctx, "score")
        from .events import ingest_event
        try:
            return ingest_event(db, ctx.org_id, body, queue=queue,
                                actor=ctx.user_id)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

    @app.post("/mapping/preview")
    def mapping_preview(body: dict, ctx: AuthContext = Depends(auth)):
        require(ctx, "read")
        from .semantic import validate_schema
        return validate_schema(body.get("headers", []),
                               body.get("expected"))

    @app.post("/ask")
    def ask(body: dict, ctx: AuthContext = Depends(auth)):
        require(ctx, "read")
        from .intelligence import answer_question
        customers = db.priority_customers(ctx.org_id, 10)
        drivers = []
        for c in customers:
            drivers.extend(c.get("reasons") or [])
        return answer_question(body.get("question", ""), {
            "customers": customers, "drivers": list(dict.fromkeys(drivers)),
            "sector": body.get("sector", "subscription")})

    @app.post("/customers/{customer_id}/contact")
    def contact(customer_id: str, body: dict,
                ctx: AuthContext = Depends(auth)):
        require(ctx, "score")
        from .outreach import OutreachProvider, log_contact
        sent = None
        if body.get("to") and body.get("message"):
            sent = OutreachProvider().send_message(
                body.get("channel", "sms"), body["to"], body["message"])
        try:
            logged = log_contact(
                db, ctx.org_id, customer_id, body.get("channel", "call"),
                body.get("outcome"), body.get("root_cause"), ctx.user_id)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        return {"sent": sent, **logged}

    @app.post("/crm/callback")
    def crm_sync(body: dict, ctx: AuthContext = Depends(auth)):
        require(ctx, "webhook")
        from .orchestration import crm_callback
        try:
            return crm_callback(db, ctx.org_id, body)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

    @app.post("/recommendations")
    def recommendations(body: dict, ctx: AuthContext = Depends(auth)):
        require(ctx, "read")
        from .treatment import TreatmentRecommender
        recommender = TreatmentRecommender()
        return {"recommendations": [
            {"customer": c.get("entity_id") or c.get("customer_id"),
             **recommender.recommend(
                 c, uplift=c.get("uplift"),
                 monthly_value=float(c.get("monthly_value") or 0))}
            for c in body.get("customers", [])]}

    @app.post("/mlops/drift")
    def mlops_drift(body: dict, ctx: AuthContext = Depends(auth)):
        require(ctx, "read")
        from .mlops import drift_report
        report = drift_report(body.get("reference", {}),
                              body.get("current", {}))
        db.audit(ctx.org_id, ctx.user_id, "drift_checked",
                 {"overall": report["overall"]})
        return report

    @app.post("/mlops/trigger")
    def mlops_trigger(body: dict, ctx: AuthContext = Depends(auth)):
        require(ctx, "read")
        from .mlops import performance_trigger
        return performance_trigger(body["baseline"], body["current"])

    @app.post("/mlops/gate")
    def mlops_gate(body: dict, ctx: AuthContext = Depends(auth)):
        require(ctx, "manage_org")
        from .mlops import evaluate_and_gate
        result = evaluate_and_gate(body["champion"], body["challenger"])
        db.audit(ctx.org_id, ctx.user_id, "champion_challenger_gate",
                 {"promote": result["promote"],
                  "auc_gain": result["auc_gain"]})
        return result

    @app.post("/mlops/predict")
    def mlops_predict(body: dict, ctx: AuthContext = Depends(auth)):
        require(ctx, "score")
        from .predict import predict
        try:
            return predict(db, models, ctx.org_id, body, ctx.user_id)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        except LookupError as exc:
            raise HTTPException(status_code=409, detail=str(exc))
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc))

    @app.post("/onboarding/mapping")
    def onboarding_mapping(body: dict, ctx: AuthContext = Depends(auth)):
        require(ctx, "read")
        from .data_quality import mapping_wizard, quality_report
        headers = body.get("headers", [])
        rows = body.get("rows", [])
        return {"wizard": mapping_wizard(headers, rows),
                "quality": quality_report(headers, rows)}

    @app.get("/report/monthly")
    def report_monthly(month: str = "current",
                       ctx: AuthContext = Depends(auth)):
        require(ctx, "read")
        from .reporting_export import monthly_report
        return monthly_report(db, ctx.org_id, month)

    @app.get("/export")
    def export_data(format: str = "json",
                    ctx: AuthContext = Depends(auth)):
        require(ctx, "read")
        from .reporting_export import export_workspace
        db.audit(ctx.org_id, ctx.user_id, "data_exported",
                 {"format": format})
        return export_workspace(db, ctx.org_id, format)

    @app.post("/workspace/delete")
    def workspace_delete(body: dict, ctx: AuthContext = Depends(auth)):
        require(ctx, "manage_org")
        from .reporting_export import delete_workspace
        try:
            return delete_workspace(db, ctx.org_id,
                                    body.get("confirmation", ""),
                                    ctx.user_id)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc))

    @app.post("/webhook/crm/{org_id}")
    async def crm_webhook(org_id: str, request: Request):
        body = await request.body()
        # Per-org secret: DB (secret-manager backed in prod), env fallback
        try:
            from .secrets_store import make_secrets_store
            org_secret = make_secrets_store(db).get_org_secret(org_id)
        except Exception:
            org_secret = None
        org_secret = org_secret or secret
        signature = request.headers.get("x-retainiq-signature", "")
        timestamp = request.headers.get("x-retainiq-timestamp", "")
        nonce = request.headers.get("x-retainiq-nonce", "")
        import time as _time
        try:
            ts = float(timestamp)
        except ValueError:
            raise HTTPException(status_code=403, detail="missing timestamp")
        if abs(_time.time() - ts) > 300:
            raise HTTPException(status_code=403,
                                detail="stale webhook timestamp")
        if not nonce:
            raise HTTPException(status_code=403, detail="missing nonce")
        signed = timestamp.encode() + b"." + nonce.encode() + b"." + body
        expected = hmac.new(org_secret.encode(), signed,
                            hashlib.sha256).hexdigest()
        if not org_secret or not hmac.compare_digest(expected, signature):
            raise HTTPException(status_code=403,
                                detail="invalid webhook signature")
        if not db.claim_nonce(org_id, nonce):
            raise HTTPException(status_code=409,
                                detail="replayed webhook nonce")
        event = json.loads(body)
        db.audit(org_id, "crm_system", "crm_outcome",
                 {"event": event.get("event")})
        return {"accepted": True, "event": event.get("event")}

    return app


app = None
if os.environ.get("AUTH_JWKS_URL"):
    app = create_app()
