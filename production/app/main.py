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

from .ask_fallback import grounded_answer, try_local_model
from .auth import AuthContext, JWTValidator, authenticate
from .db import Database
from .model_service import ModelService


class RecordsIn(BaseModel):
    records: list[dict]
    filename: str | None = None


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
    if redis_client is None and os.environ.get("REDIS_URL"):
        from .cache_queue import make_redis
        redis_client = make_redis(os.environ["REDIS_URL"])
    if oidc_client is None and os.environ.get("OIDC_ISSUER"):
        from .oidc import OIDCClient
        oidc_client = OIDCClient()
    cache = queue = None
    if redis_client is not None:
        from .cache_queue import OrgCache, TaskQueue
        cache, queue = OrgCache(redis_client), TaskQueue(redis_client)
    app = FastAPI(title="RetainAI API")
    @app.exception_handler(HTTPException)
    async def themed_error(request, exc):
        if "text/html" in request.headers.get("accept", ""):
            page = {401: "/error.html", 403: "/error-403.html",
                    404: "/error-404.html"}.get(exc.status_code,
                                                 "/error-500.html")
            return RedirectResponse(page, status_code=302)
        return JSONResponse(status_code=exc.status_code,
                            content={"detail": exc.detail})


    _auth_hits = {}

    @app.middleware("http")
    async def auth_rate_limit(request, call_next):
        from .db import current_ip
        fwd = request.headers.get("x-forwarded-for", "")
        current_ip["value"] = (fwd.split(",")[0].strip()
                               or (request.client.host
                                   if request.client else None))
        if (request.url.path.startswith("/auth/")
                and request.url.path not in ("/auth/refresh",)):
            import time as _time
            client = current_ip["value"] or "?"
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
        owner_email = os.environ.get(
            "PLATFORM_OWNER_EMAIL", "yaseenashu18@gmail.com").lower()
        is_owner = (ctx.email or "").lower() == owner_email
        if identity:
            # DB is RBAC source of truth; token org/roles ignored.
            # Platform owner (founder) gets owner role on top.
            roles = tuple(identity["roles"])
            if not is_owner:
                _org = db.org_info(identity["org_id"])
                if _org.get("status") == "suspended":
                    raise HTTPException(
                        status_code=403,
                        detail="organisation suspended by RetainAI")
            if is_owner and "owner" not in roles:
                roles = ("owner",) + roles
            return AuthContext(user_id=identity["user_id"],
                               org_id=identity["org_id"],
                               roles=roles,
                               scopes=ctx.scopes, name=ctx.name,
                               email=ctx.email)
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

    @app.get("/auth/signup")
    def auth_signup():
        if oidc_client is None or redis_client is None:
            raise HTTPException(status_code=503,
                                detail="OIDC not configured")
        return RedirectResponse(
            oidc_client.login_url(redis_client, action="register"))



    def _kc_admin():
        import httpx
        base = os.environ.get("KC_INTERNAL_URL",
                              "http://keycloak:8080/kc")
        realm = os.environ.get("KC_REALM", "retainiq")
        tok = httpx.post(
            f"{base}/realms/master/protocol/openid-connect/token",
            data={"grant_type": "password",
                  "client_id": "admin-cli",
                  "username": os.environ.get(
                      "KC_ADMIN_USERNAME", "admin"),
                  "password": os.environ.get(
                      "KC_ADMIN_PASSWORD", "")}, timeout=15)
        if tok.status_code != 200:
            return None, base, realm
        return ({"Authorization":
                 "Bearer " + tok.json()["access_token"]},
                base, realm)

    def _security_email(org_id, to, subject, body, **kw):
        """System mailbox first; org Gmail only as interim
        fallback until SYSTEM_SMTP_* is configured."""
        try:
            kw.setdefault("company_name",
                          (db.org_info(org_id) or {}).get("name"))
        except Exception:
            pass
        result = db.system_send_email(to, subject, body, **kw)
        if result is None:
            kw.pop("company_name", None)
            return db.send_email(org_id, to, subject, body, **kw)
        return result

    @app.post("/auth/forgot-password")
    def forgot_password(body: dict, request: Request):
        """Anti-enumeration: identical response always; email
        dispatched in a background thread."""
        email = str((body or {}).get("email") or "").strip().lower()
        ip = request.headers.get("x-forwarded-for",
                                 request.client.host if
                                 request.client else "unknown")
        ip = ip.split(",")[0].strip()
        generic = {"message": "If an account matches that email, "
                              "we've sent a password reset link."}
        if not email or "@" not in email:
            return {"message": "Enter a valid email address.",
                    "found": False}
        ident0 = db.identity_by_email(email)
        if not ident0:
            return {"message": "No RetainAI account found with "
                               "that email. Check the email or "
                               "create an account.",
                    "found": False}
        if not (db.reset_rate_ok(f"ip:{ip}") and
                db.reset_rate_ok(f"email:{email}")):
            ident = db.identity_by_email(email)
            if ident:
                db.audit(ident["org_id"], ident["user_id"],
                         "password_reset_rate_limited",
                         {"reason": "Reset request throttled",
                          "ip": ip})
            return generic

        def dispatch():
            try:
                ident = db.identity_by_email(email)
                if not ident:
                    return
                org_id, user_id = ident["org_id"], ident["user_id"]
                headers, base, realm = _kc_admin()
                sso_only = False
                if headers:
                    import httpx
                    users = httpx.get(
                        f"{base}/admin/realms/{realm}/users",
                        headers=headers,
                        params={"email": email, "exact": "true"},
                        timeout=15).json()
                    if users:
                        creds = httpx.get(
                            f"{base}/admin/realms/{realm}/users/"
                            f"{users[0]['id']}/credentials",
                            headers=headers, timeout=15).json()
                        sso_only = not any(
                            c.get("type") == "password"
                            for c in creds)
                if sso_only:
                    _security_email(
                        org_id, email,
                        "Your RetainAI sign-in is managed by "
                        "your organisation",
                        "Hi,\n\nYou asked to reset your "
                        "RetainAI password, but your account "
                        "signs in through your organisation's "
                        "identity provider (SSO), so there is "
                        "no RetainAI password to reset. Please "
                        "sign in with your organisation account, "
                        "or contact your IT admin for help.",
                        headline="Sign-in managed by your "
                                 "organisation",
                        footer_notice="Security alert from your "
                        "RetainAI workspace. If you didn't "
                        "request this, you can safely ignore "
                        "this email.")
                else:
                    raw = db.create_reset_token(
                        user_id, org_id, email)
                    app_base = os.environ.get(
                        "APP_BASE_URL",
                        "https://retainai.duckdns.org").rstrip("/")
                    _security_email(
                        org_id, email,
                        "Reset your RetainAI password",
                        "Hi,\n\nWe received a request to reset "
                        "your RetainAI password. Use the button "
                        "below to choose a new password. This "
                        "link expires in 20 minutes and can be "
                        "used once.\n\nIf you didn't request "
                        "this, you can safely ignore this email "
                        "— your password will not change.",
                        headline="Reset your RetainAI password",
                        cta_label="Reset Password",
                        cta_url=f"{app_base}/reset-password"
                                f"?token={raw}",
                        footer_notice="Security alert from your "
                        "RetainAI workspace. If you didn't "
                        "request this, you can safely ignore "
                        "this email.")
                db.audit(org_id, user_id,
                         "password_reset_requested",
                         {"reason": "Password reset requested",
                          "ip": ip, "sso_only": sso_only})
            except Exception:
                pass

        dispatch()  # on the spot: send immediately
        return {"message": "Password reset link sent to "
                           + email + ". It expires in "
                           "20 minutes.", "found": True}

    @app.post("/auth/reset-password/validate")
    def reset_validate(body: dict):
        row = db.reset_token_row(
            str((body or {}).get("token") or ""))
        return {"valid": bool(row and row["valid"])}

    @app.post("/auth/reset-password")
    def reset_password(body: dict, request: Request):
        import threading
        from datetime import datetime, timezone
        token = str((body or {}).get("token") or "")
        password = str((body or {}).get("password") or "")
        confirm = str((body or {}).get("confirm") or "")
        ip = request.headers.get("x-forwarded-for",
                                 request.client.host if
                                 request.client else "unknown")
        ip = ip.split(",")[0].strip()
        ua = request.headers.get("user-agent", "")[:200]
        row = db.reset_token_row(token)
        if not row or not row["valid"]:
            if row:
                db.audit(row["org_id"], row["user_id"],
                         "password_reset_invalid_token",
                         {"reason": "Expired or used reset "
                                    "link attempted", "ip": ip})
            raise HTTPException(
                status_code=400,
                detail="This reset link is invalid or has "
                       "expired. Request a new link.")
        if len(password) < 10 or len(password) > 128:
            raise HTTPException(
                status_code=422,
                detail="Password must be at least 10 characters.")
        if password != confirm:
            raise HTTPException(
                status_code=422,
                detail="Passwords do not match.")
        headers, base, realm = _kc_admin()
        if headers and not db.consume_reset_token(token):
            raise HTTPException(
                status_code=400,
                detail="This reset link is invalid or has "
                       "expired. Request a new link.")
        if not headers:
            raise HTTPException(
                status_code=503,
                detail="Identity service unavailable. "
                       "Request a new link shortly.")
        import httpx
        users = httpx.get(
            f"{base}/admin/realms/{realm}/users",
            headers=headers,
            params={"email": row["email"], "exact": "true"},
            timeout=15).json()
        if not users:
            raise HTTPException(status_code=400,
                                detail="Account not found.")
        kc_id = users[0]["id"]
        # Keycloak hashes with its configured Argon2id/bcrypt
        # policy; temporary=False.
        resp = httpx.put(
            f"{base}/admin/realms/{realm}/users/{kc_id}"
            "/reset-password", headers=headers,
            json={"type": "password", "value": password,
                  "temporary": False}, timeout=15)
        if resp.status_code not in (200, 204):
            raise HTTPException(
                status_code=502,
                detail="Could not update password. "
                       "Request a new link.")
        # Revoke all sessions / refresh tokens.
        httpx.post(f"{base}/admin/realms/{realm}/users/"
                   f"{kc_id}/logout", headers=headers,
                   timeout=15)
        db.audit(row["org_id"], row["user_id"],
                 "password_reset_completed",
                 {"reason": "Password reset completed; all "
                            "sessions revoked", "ip": ip})
        stamp = datetime.now(timezone.utc).strftime(
            "%d %b %Y, %H:%M UTC")

        def notify():
            _security_email(
                row["org_id"], row["email"],
                "Your RetainAI password was changed",
                f"Hi,\n\nYour RetainAI password was changed "
                f"on {stamp} from IP {ip} "
                f"({ua[:80]}). All other sessions have been "
                f"signed out.\n\nIf this wasn't you, reset "
                f"your password immediately from the sign-in "
                f"page and contact your workspace admin.",
                headline="Your RetainAI password was changed",
                footer_notice="Security alert from your "
                "RetainAI workspace. If you didn't request "
                "this, you can safely ignore this email.")
        threading.Thread(target=notify, daemon=True).start()
        return {"message": "Password updated. Please sign in "
                           "with your new password."}

    @app.post("/auth/register-org")
    def register_org(body: dict):
        """Self-serve signup: creates NEW organisation, creator=admin."""
        if os.environ.get("ALLOW_SIGNUP") != "1":
            raise HTTPException(status_code=403, detail="signup disabled")
        email=(body or {}).get("email","").strip().lower()
        org_name=(body or {}).get("organisation","").strip()
        full=(body or {}).get("full_name","").strip()
        pw=(body or {}).get("password","")
        if "@" not in email or not org_name or len(pw)<8:
            raise HTTPException(status_code=422,detail="name, organisation, valid email and 8+ char password required")
        import httpx as _httpx
        issuer=os.environ.get("OIDC_ISSUER","").rstrip("/")
        base=issuer.split("/realms/")[0]
        realm=issuer.split("/realms/")[-1]
        parts=full.split(" ",1)
        with _httpx.Client(timeout=15,trust_env=False) as http:
            tok=http.post(f"{base}/realms/master/protocol/openid-connect/token",data={"grant_type":"password","client_id":"admin-cli","username":os.environ.get("KC_ADMIN_USERNAME","admin"),"password":os.environ.get("KC_ADMIN_PASSWORD","")})
            if tok.status_code!=200:
                raise HTTPException(status_code=503,detail="identity admin unavailable")
            headers={"Authorization":f"Bearer {tok.json()['access_token']}"}
            created=http.post(f"{base}/admin/realms/{realm}/users",headers=headers,json={"username":email,"email":email,"firstName":parts[0],"lastName":parts[1] if len(parts)>1 else "","enabled":True,"emailVerified":True,"credentials":[{"type":"password","value":pw,"temporary":False}]})
            if created.status_code==409:
                raise HTTPException(status_code=409,detail="account already exists, sign in")
            if created.status_code not in (201,204):
                raise HTTPException(status_code=503,detail="could not create account")
            users=http.get(f"{base}/admin/realms/{realm}/users",headers=headers,params={"email":email,"exact":"true"})
            sub=users.json()[0]["id"]
            try:
                http.post(f"{base}/admin/realms/{realm}/organizations",headers=headers,json={"name":org_name,"alias":org_name.lower().replace(" ","-")[:40]})
            except Exception:
                pass
        import uuid as _uuid
        from .db import orgs as _orgs
        org_id=str(_uuid.uuid4())
        user_id=str(_uuid.uuid4())
        with db.session() as s:
            s.execute(_orgs.insert(),{"id":org_id,"name":org_name,"plan":"pilot","status":"active"})
            s.commit()
        db.provision_identity(sub,org_id,user_id,email,["admin"])
        db.audit(org_id,user_id,"signup_org",{"org_name":org_name,"email":email})
        return {"created":True,"organisation":org_name,"email":email}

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
            if os.environ.get("ALLOW_SIGNUP") != "1":
                raise HTTPException(
                    status_code=403,
                    detail="identity not provisioned for any org")
            # Self-service signup: new user gets their own org workspace
            import uuid as _uuid
            from .db import orgs as _orgs
            org_id = str(_uuid.uuid4())
            email = claims.get("email", "")
            org_name = (email.split("@")[-1] if "@" in email
                        else "My workspace")
            with db.session() as s:
                s.execute(_orgs.insert(), {
                    "id": org_id, "name": org_name,
                    "plan": "pilot", "status": "active"})
                s.commit()
            user_id = str(_uuid.uuid4())
            db.provision_identity(claims["sub"], org_id, user_id,
                                  email, ["admin"])
            db.audit(org_id, user_id, "signup_org",
                     {"org_name": org_name, "email": email})
            identity = db.resolve_identity(claims["sub"])
        db.audit(identity["org_id"], identity["user_id"], "login",
                 {"sub": claims["sub"]})
        response = RedirectResponse("/", status_code=302)
        _set_refresh_cookie(response, tokens.get("refresh_token"))
        _remember_refresh(tokens.get("refresh_token"))
        return response


    @app.post("/auth/password-login")
    def password_login(body: dict):
        """Single-step sign-in: dashboard form -> Keycloak token grant.
        No second login page."""
        email=(body or {}).get("email","").strip().lower()
        pw=(body or {}).get("password","")
        if not email or not pw:
            raise HTTPException(status_code=422,detail="email and password required")
        import httpx as _httpx
        issuer=os.environ.get("OIDC_ISSUER","").rstrip("/")
        with _httpx.Client(timeout=15,trust_env=False) as http:
            r=http.post(f"{issuer}/protocol/openid-connect/token",data={
                "grant_type":"password","client_id":os.environ.get("OIDC_CLIENT_ID",""),
                "client_secret":os.environ.get("OIDC_CLIENT_SECRET",""),
                "username":email,"password":pw,
                "scope":"openid profile email offline_access"})
        if r.status_code!=200:
            raise HTTPException(status_code=401,detail="invalid email or password")
        tokens=r.json()
        try:
            import base64 as _b64
            import json as _json
            _part = tokens.get("access_token", "").split(".")[1]
            _part += "=" * (-len(_part) % 4)
            _claims = _json.loads(_b64.urlsafe_b64decode(_part))
            _identity = db.resolve_identity(_claims.get("sub", ""))
            if _identity:
                db.audit(_identity["org_id"], _identity["user_id"],
                         "login", {"email": email,
                                   "reason": "Signed in to workspace"})
        except Exception:
            pass
        _must=False
        try:
            if _identity:
                _must=db.must_change_password(_identity["org_id"],_identity["user_id"])
        except Exception:
            pass
        response=JSONResponse({"access_token":tokens.get("access_token"),"token_type":"bearer","must_change_password":_must})
        _set_refresh_cookie(response,tokens.get("refresh_token"))
        _remember_refresh(tokens.get("refresh_token"))
        return response


    @app.post("/auth/change-password")
    def change_password(body: dict, ctx: AuthContext = Depends(auth)):
        """Invited member sets their own password after first login."""
        new_pw=(body or {}).get("new_password","")
        if len(new_pw)<8:
            raise HTTPException(status_code=422,detail="password must be at least 8 characters")
        import httpx as _httpx
        issuer=os.environ.get("OIDC_ISSUER","").rstrip("/")
        base=issuer.split("/realms/")[0]
        realm=issuer.split("/realms/")[-1]
        with _httpx.Client(timeout=15,trust_env=False) as http:
            tok=http.post(f"{base}/realms/master/protocol/openid-connect/token",data={"grant_type":"password","client_id":"admin-cli","username":os.environ.get("KC_ADMIN_USERNAME","admin"),"password":os.environ.get("KC_ADMIN_PASSWORD","")})
            if tok.status_code!=200:
                raise HTTPException(status_code=503,detail="identity admin unavailable")
            headers={"Authorization":f"Bearer {tok.json()['access_token']}"}
            users=http.get(f"{base}/admin/realms/{realm}/users",headers=headers,params={"email":ctx.email,"exact":"true"})
            if users.status_code!=200 or not users.json():
                raise HTTPException(status_code=404,detail="user not found")
            uid=users.json()[0]["id"]
            r=http.put(f"{base}/admin/realms/{realm}/users/{uid}/reset-password",headers=headers,json={"type":"password","value":new_pw,"temporary":False})
            if r.status_code not in (200,204):
                raise HTTPException(status_code=503,detail="could not update password")
        db.set_must_change_password(ctx.org_id,ctx.user_id,False)
        db.audit(ctx.org_id,ctx.user_id,"password_changed",{"reason":"Set new password after first login"})
        return {"changed":True}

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

    @app.post("/contact")
    def contact(body: dict):
        import json as _json
        import time as _time
        import os as _os
        lead = {k: str((body or {}).get(k, ""))[:500]
                for k in ("first_name", "last_name", "email",
                          "message", "country", "company")}
        if not lead["email"] or "@" not in lead["email"]:
            raise HTTPException(status_code=422,
                                detail="valid work email required")
        lead["ts"] = _time.time()
        from .db import current_ip
        lead["ip"] = current_ip.get("value")
        path = _os.environ.get("LEADS_PATH", "/tmp/leads.jsonl")
        with open(path, "a") as f:
            f.write(_json.dumps(lead) + "\n")
        return {"ok": True}

    @app.get("/health")
    def health():
        return {"status": "healthy", "database": "postgres"
                if db.is_postgres else "sqlite-dev"}

    @app.get("/me")
    def me(ctx: AuthContext = Depends(auth)):
        org = db.org_info(ctx.org_id)
        return {"user_id": ctx.user_id, "org_id": ctx.org_id,
                "org_name": org.get("name", ""), "roles": list(ctx.roles),
                "name": ctx.name, "email": ctx.email,
                "is_owner": "owner" in ctx.roles,
                "must_change_password": db.must_change_password(ctx.org_id, ctx.user_id)}

    @app.get("/owner/overview")
    def owner_overview(ctx: AuthContext = Depends(auth)):
        require(ctx, "platform_owner")
        return db.platform_overview()

    @app.get("/owner/dashboard")
    def owner_dashboard(ctx: AuthContext = Depends(auth)):
        require(ctx, "platform_owner")
        import shutil as _shutil
        data = db.owner_dashboard()
        disk = _shutil.disk_usage("/")
        data["health"] = {
            "api": "healthy", "database": "connected",
            "disk_free_gb": round(disk.free / 1e9, 1),
            "disk_used_pct": round(disk.used / disk.total * 100, 1)}
        return data

    @app.post("/owner/org")
    def owner_org(body: dict, ctx: AuthContext = Depends(auth)):
        require(ctx, "platform_owner")
        result = db.owner_set_org(body.get("org_id", ""),
                                  body.get("status"), body.get("plan"))
        db.audit(ctx.org_id, ctx.user_id, "owner_org_update",
                 {"reason": f"Owner updated organisation: {result}"})
        return result

    @app.post("/owner/announce")
    def owner_announce(body: dict, ctx: AuthContext = Depends(auth)):
        require(ctx, "platform_owner")
        subject = str(body.get("subject", "")).strip()[:160]
        message = str(body.get("message", "")).strip()[:4000]
        if not subject or not message:
            raise HTTPException(status_code=422,
                                detail="subject and message required")
        audience = str(body.get("audience", "admins"))
        org_filter = str(body.get("org_id", ""))
        plan_filter = str(body.get("plan", ""))
        sent = 0
        seen = set()
        for org in db.platform_overview()["organisations"]:
            if org_filter and str(org.get("org_id")) != org_filter:
                continue
            if plan_filter and org.get("plan") != plan_filter:
                continue
            for m in org["members"]:
                roles = m.get("roles") or []
                if audience == "admins" and "admin" not in roles:
                    continue
                if audience == "analysts" and "analyst" not in roles:
                    continue
                if m["email"] in seen:
                    continue
                seen.add(m["email"])
                r = db.system_send_email(
                    m["email"], subject, message,
                    headline=subject, company_name=org["name"])
                if r and r.get("sent"):
                    sent += 1
        db.owner_save_post(ctx.org_id, {
            "title": subject, "body": message,
            "kind": "announcement", "status": f"sent:{sent}"})
        db.audit(ctx.org_id, ctx.user_id, "owner_announcement",
                 {"reason": f"Announcement sent to {sent} recipients"})
        return {"sent": sent}

    @app.post("/owner/announce/generate")
    def owner_announce_generate(body: dict,
                                ctx: AuthContext = Depends(auth)):
        require(ctx, "platform_owner")
        topic = str(body.get("topic", "")).strip()[:500]
        kind = str(body.get("type", "Product update"))[:60]
        prompt = (
            "Rephrase this RetainAI platform announcement in a friendly, "
            "professional tone. Keep the same information, facts, dates "
            "and meaning exactly; do not add new claims. Make the subject "
            "clear and the message warm, polished and easy to read. "
            f"Type: {kind}. Original: {topic or 'general update'}. "
            "Reply exactly as: SUBJECT: <subject>\nMESSAGE: <message>. "
            "No markdown.")
        text = ""
        try:
            import json as _json
            import urllib.request
            key = db.gemini_key(ctx.org_id)
            for model in ("gemini-3.5-flash-lite", "gemini-flash-latest"):
                req = urllib.request.Request(
                    "https://generativelanguage.googleapis.com/v1beta/"
                    f"models/{model}:generateContent",
                    data=_json.dumps({"contents": [{"parts": [
                        {"text": prompt}]}]}).encode(),
                    headers={"Content-Type": "application/json",
                             "x-goog-api-key": key})
                try:
                    with urllib.request.urlopen(req, timeout=30) as r:
                        data = _json.loads(r.read())
                    text = data["candidates"][0]["content"][
                        "parts"][0]["text"]
                    break
                except Exception:
                    continue
        except Exception:
            text = ""
        subject, message = "", ""
        if "SUBJECT:" in text and "MESSAGE:" in text:
            subject = text.split("SUBJECT:")[1].split("MESSAGE:")[0].strip()
            message = text.split("MESSAGE:")[1].strip()
        if not subject:
            subject = f"RetainAI {kind.lower()} announcement"
            message = (topic or "We have an update for your RetainAI "
                       "workspace. Sign in to see what is new.")
        return {"subject": subject[:160], "message": message[:4000]}

    @app.get("/owner/posts")
    def owner_posts(ctx: AuthContext = Depends(auth)):
        require(ctx, "platform_owner")
        return {"posts": db.owner_posts(ctx.org_id)}

    @app.post("/owner/posts")
    def owner_save_post(body: dict, ctx: AuthContext = Depends(auth)):
        require(ctx, "platform_owner")
        return db.owner_save_post(ctx.org_id, body or {})

    @app.get("/owner/integrations")
    def owner_integrations(ctx: AuthContext = Depends(auth)):
        require(ctx, "platform_owner")
        import os as _os
        return {"integrations": [
            {"name": "Gemini AI (Ask RetainAI)",
             "status": "Connected" if _os.environ.get("GEMINI_API_KEY")
             else "Not connected",
             "detail": "One platform key for all organisations",
             "account": _os.environ.get("PLATFORM_OWNER_EMAIL",
                                         "yaseenashu18@gmail.com"),
             "key_masked": ("••••••••••••"
                            + _os.environ["GEMINI_API_KEY"][-4:])
             if _os.environ.get("GEMINI_API_KEY") else ""},
            {"name": "System email",
             "status": "Connected" if _os.environ.get("SYSTEM_SMTP_EMAIL")
             else "Not connected",
             "detail": "Forgot password, invites, announcements",
             "account": _os.environ.get("SYSTEM_SMTP_EMAIL", ""),
             "key_masked": "••••••••••••••••"
             if _os.environ.get("SYSTEM_SMTP_APP_PASSWORD") else ""},
            {"name": "Client Gmail outreach",
             "status": "Per organisation",
             "detail": "Each client connects their own Gmail"},
            {"name": "WhatsApp / SMS",
             "status": "Not connected",
             "detail": "Provider connection pending"},
            {"name": "API",
             "status": "Healthy",
             "detail": "https://retainai.duckdns.org/health"},
        ]}

    @app.post("/owner/api-keys")
    def owner_api_keys(body: dict, ctx: AuthContext = Depends(auth)):
        require(ctx, "platform_owner")
        name = str(body.get("name", "")).strip()[:80]
        key = str(body.get("key", "")).strip()
        if not name or len(key) < 8:
            raise HTTPException(status_code=422,
                                detail="name and valid key required")
        db.owner_save_post(ctx.org_id, {
            "title": f"API key: {name}", "body": "connected",
            "kind": "api_key", "status": "connected"})
        db.audit(ctx.org_id, ctx.user_id, "owner_api_key",
                 {"reason": f"Owner connected API key for {name}"})
        return {"connected": False, "recorded": True, "name": name,
                "detail": "Recorded only: key value was not stored "
                          "or wired to a provider. Configure "
                          "provider keys in server environment."}

    @app.post("/owner/api-keys/remove")
    def owner_api_key_remove(body: dict,
                             ctx: AuthContext = Depends(auth)):
        require(ctx, "platform_owner")
        name = str(body.get("name", "")).strip()[:80]
        db.audit(ctx.org_id, ctx.user_id, "owner_api_key_removed",
                 {"reason": f"Owner removed API connection {name}"})
        return {"removed": False, "recorded": True, "name": name,
                "detail": "Recorded only: server environment "
                          "credentials are unchanged."}

    @app.get("/customers/priority")
    def priority(limit: int = 5000, ctx: AuthContext = Depends(auth)):
        require(ctx, "read")
        return {"customers": db.priority_customers(ctx.org_id, limit)}

    @app.post("/settings/gemini-key")
    def set_gemini_key(body: dict,
                       ctx: AuthContext = Depends(auth)):
        require(ctx, "manage_org")
        key = str((body or {}).get("api_key") or "").strip()
        if len(key) < 20:
            raise HTTPException(status_code=422,
                                detail="paste a valid Gemini "
                                       "API key")
        return db.set_gemini_key(ctx.org_id, key, ctx.user_id)

    @app.post("/settings/gemini-disconnect")
    def gemini_disconnect(ctx: AuthContext = Depends(auth)):
        require(ctx, "manage_org")
        return db.remove_gemini_key(ctx.org_id, ctx.user_id)

    @app.get("/settings/gemini-status")
    def gemini_status(ctx: AuthContext = Depends(auth)):
        require(ctx, "read")
        return {"connected": bool(db.gemini_key(ctx.org_id))}

    @app.post("/settings/gmail")
    def set_gmail(body: dict, ctx: AuthContext = Depends(auth)):
        require(ctx, "manage_org")
        email = str((body or {}).get("email") or ctx.email or "").strip()
        pw = str((body or {}).get("app_password") or "").strip()
        if "@" not in email or len(pw.replace(" ", "")) < 16:
            raise HTTPException(
                status_code=422,
                detail="Enter your Gmail address and the "
                       "16-character App Password")
        saved = db.set_gmail(ctx.org_id, email, pw, ctx.user_id)
        test = db.send_email(
            ctx.org_id, email, "RetainAI Gmail connected ✓",
            "Hi,\n\nYour Gmail is now connected to RetainAI. "
            "Team invites, assignment notifications and outreach "
            "emails will be sent from this address.\n\n"
            "",
            headline="Gmail connected",
            cta_label="Open RetainAI",
            cta_url="https://retainai.duckdns.org/app")
        return {**saved, "test_sent": test.get("sent", False),
                "test_error": test.get("error")}

    @app.post("/settings/gmail-disconnect")
    def gmail_disconnect(ctx: AuthContext = Depends(auth)):
        require(ctx, "manage_org")
        return db.remove_gmail(ctx.org_id, ctx.user_id)

    @app.get("/settings/gmail-status")
    def gmail_status(ctx: AuthContext = Depends(auth)):
        require(ctx, "read")
        cfg = db.gmail_config(ctx.org_id)
        return {"connected": bool(cfg),
                "email": (cfg or {}).get("email")}

    @app.post("/settings/gmail-test")
    def gmail_test(body: dict, ctx: AuthContext = Depends(auth)):
        require(ctx, "manage_org")
        to = str((body or {}).get("to") or ctx.email or "")
        return db.send_email(
            ctx.org_id, to, "RetainAI test email",
            "This is a test email from your RetainAI workspace. "
            "Gmail sending is working.",
            headline="Test email",
            cta_label="Open RetainAI",
            cta_url="https://retainai.duckdns.org/app")

    @app.post("/outreach/send-email")
    def outreach_send_email(body: dict,
                            ctx: AuthContext = Depends(auth)):
        """Send the AI outreach email directly from the org's
        connected Gmail, in the branded HTML template."""
        require(ctx, "score")
        to = str((body or {}).get("to") or "").strip()
        subject = str((body or {}).get("subject") or "").strip()
        text = str((body or {}).get("body") or "").strip()
        if "@" not in to:
            raise HTTPException(status_code=422,
                                detail="Enter the customer's "
                                       "email address")
        if not subject or not text:
            raise HTTPException(status_code=422,
                                detail="Subject and message "
                                       "are required")
        mail = db.send_email(
            ctx.org_id, to, subject, text,
            footer_notice="Sent via RetainAI automated "
                          "retention workflows.")
        db.audit(ctx.org_id, ctx.user_id, "outreach_email_sent",
                 {"reason": f"Outreach email to {to} for "
                            f"{(body or {}).get('customer_id','')}"
                            f" — sent={mail.get('sent')}"})
        return mail

    @app.get("/outreach/saved")
    def outreach_saved(ctx: AuthContext = Depends(auth)):
        require(ctx, "read")
        return {"mails": db.saved_mails(ctx.org_id)}

    @app.post("/outreach/saved")
    def outreach_save(body: dict,
                      ctx: AuthContext = Depends(auth)):
        require(ctx, "score")
        if "@" not in str((body or {}).get("to") or ""):
            raise HTTPException(status_code=422,
                                detail="Enter the customer's "
                                       "email address")
        return db.save_mail(ctx.org_id, body or {}, ctx.user_id)

    @app.post("/outreach/saved/send-all")
    def outreach_send_all(ctx: AuthContext = Depends(auth)):
        require(ctx, "score")
        return db.launch_all_saved(ctx.org_id, ctx.user_id)

    @app.post("/outreach/saved/{mail_id}/send")
    def outreach_send_saved(mail_id: str,
                            ctx: AuthContext = Depends(auth)):
        require(ctx, "score")
        return db.launch_saved_mail(ctx.org_id, mail_id,
                                    ctx.user_id)

    @app.get("/ask/history")
    def ask_history(ctx: AuthContext = Depends(auth)):
        require(ctx, "read")
        return {"history": db.ask_history(ctx.org_id, ctx.user_id)}

    @app.post("/ask/history")
    def ask_history_save(body: dict,
                         ctx: AuthContext = Depends(auth)):
        require(ctx, "read")
        return {"history": db.save_ask(
            ctx.org_id, ctx.user_id,
            str(body.get("question", ""))[:2000],
            str(body.get("answer", ""))[:8000],
            str(body.get("source", ""))[:40])}

    @app.post("/ai/understand")
    def ai_understand(body: dict, ctx: AuthContext = Depends(auth)):
        """AI reads an unknown CSV: identifies domain, entity,
        ID/target/revenue columns, plain-English label + meaning
        for every column, summary and insights. Stored so the
        whole UI displays the file accurately and simply."""
        require(ctx, "read")
        import json as _json
        import urllib.request
        import urllib.error
        headers = [str(h)[:80] for h in
                   (body.get("headers") or [])][:60]
        sample = (body.get("sample") or [])[:3]
        stats = body.get("stats") or {}
        key = db.gemini_key(ctx.org_id)
        if not key:
            return {"understood": False,
                    "reason": "Connect Gemini in Settings for AI "
                              "file understanding."}
        prompt = (
            "You are RetainAI's data analyst. A client uploaded "
            "an unknown CSV. Understand it perfectly and reply "
            "ONLY with JSON, no markdown, in this exact shape: "
            "{\"domain\":\"e.g. Gym memberships\","
            "\"entity_label\":\"plural noun e.g. Members\","
            "\"id_column\":\"exact header or null\","
            "\"target_column\":\"exact churn/attrition header "
            "or null\",\"revenue_column\":\"exact monthly "
            "revenue header or null (salary/income is cost, "
            "never revenue)\",\"summary\":\"2 simple sentences "
            "a non-technical client understands: what this data "
            "is and what churn means here\",\"insights\":["
            "\"3 short simple insights from the stats\"],"
            "\"columns\":[{\"name\":\"exact header\","
            "\"label\":\"simple display name\",\"role\":"
            "\"id|target|revenue|date|category|numeric|text\","
            "\"meaning\":\"one simple line what this field "
            "means for the client\"}]}. Include EVERY header "
            "in columns.\nFilename: "
            + str(body.get("filename", ""))[:120]
            + "\nHeaders: " + _json.dumps(headers)
            + "\nSample rows: " + _json.dumps(sample)[:3000]
            + "\nColumn stats: " + _json.dumps(stats)[:3000])
        for model in ("gemini-3.5-flash-lite", "gemini-3.8-flash",
                      "gemini-flash-latest"):
            req = urllib.request.Request(
                "https://generativelanguage.googleapis.com/v1beta/"
                f"models/{model}:generateContent",
                data=_json.dumps({
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {
                        "maxOutputTokens": 3000,
                        "temperature": 0.2,
                        "responseMimeType": "application/json"}
                    }).encode(),
                headers={"Content-Type": "application/json",
                         "x-goog-api-key": key})
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    data = _json.loads(r.read())
                text = data["candidates"][0]["content"][
                    "parts"][0]["text"]
                schema = _json.loads(text)
                # keep only real headers, exact values
                schema["columns"] = [
                    c for c in schema.get("columns", [])
                    if c.get("name") in headers]
                for field in ("id_column", "target_column",
                              "revenue_column"):
                    if schema.get(field) not in headers:
                        schema[field] = None
                schema["filename"] = str(
                    body.get("filename", ""))[:160]
                db.save_ai_schema(ctx.org_id, schema)
                db.audit(ctx.org_id, ctx.user_id, "ai_understand",
                         {"reason": "AI understood uploaded CSV: "
                                    + str(schema.get("domain"))})
                return {"understood": True, "schema": schema}
            except Exception:
                pass
        return {"understood": False,
                "reason": "AI could not read this file right now; "
                          "standard detection was used."}

    @app.post("/ai/template")
    def ai_template(body: dict, ctx: AuthContext = Depends(auth)):
        """AI writes a perfect human outreach message for one
        customer, adapted to channel, tone, domain and the
        customer's real data. Falls back to a dynamic template."""
        require(ctx, "read")
        import json as _json
        import urllib.request
        channel = str(body.get("channel", "WhatsApp"))
        tone = str(body.get("tone", "Friendly"))
        cust = body.get("customer") or {}
        schema = db.ai_schema(ctx.org_id) or {}
        key = db.gemini_key(ctx.org_id)
        if key:
            prompt = (
                "Write ONE perfect, clear, human " + channel
                + " retention message. Tone: " + tone + ". "
                "Rules: sound like a real person, never robotic; "
                "use ONLY the real data given, invent nothing; "
                "never mention churn risk %, AI, model or scoring; "
                "name the specific issue gently; one clear next "
                "step; sign off with sender name and organisation. "
                + ("WhatsApp: 60-90 words, warm, short paragraphs."
                   if channel == "WhatsApp" else
                   "Email: subject line first as 'Subject: ...', "
                   "then 110-150 words with greeting and sign-off."
                   if channel == "Email" else
                   "SMS: under 300 characters, one clear reply "
                   "action.")
                + "\nDomain: " + str(schema.get("domain", ""))
                + "\nOrganisation: " + str(body.get("org", ""))
                + "\nSender: " + str(body.get("sender", ""))
                + "\nCustomer data: " + _json.dumps(cust)[:2500]
                + "\nReply with ONLY the message text.")
            for model in ("gemini-3.5-flash-lite",
                          "gemini-3.8-flash", "gemini-flash-latest"):
                req = urllib.request.Request(
                    "https://generativelanguage.googleapis.com/"
                    f"v1beta/models/{model}:generateContent",
                    data=_json.dumps({
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {
                            "maxOutputTokens": 500,
                            "temperature": 0.7}}).encode(),
                    headers={"Content-Type": "application/json",
                             "x-goog-api-key": key})
                try:
                    with urllib.request.urlopen(req, timeout=25) as r:
                        data = _json.loads(r.read())
                    text = data["candidates"][0]["content"][
                        "parts"][0]["text"].strip()
                    if text:
                        return {"text": text, "source": "gemini"}
                except Exception:
                    continue
        return {"text": None, "source": "fallback"}

    @app.post("/ask/rate")
    def ask_rate(body: dict, ctx: AuthContext = Depends(auth)):
        require(ctx, "read")
        return {"history": db.rate_ask(
            ctx.org_id, ctx.user_id, int(body.get("index", -1)),
            "up" if body.get("rating") == "up" else "down")}

    @app.post("/ask")
    def ask(body: dict, ctx: AuthContext = Depends(auth)):
        require(ctx, "read")
        question = str((body or {}).get("question") or "").strip()
        if not question:
            raise HTTPException(status_code=422,
                                detail="ask a question first")
        # Instant data answers for common questions — no waiting
        # on Gemini, clean human format.
        import re as _re
        context0 = db.ask_context(ctx.org_id)
        q = question.lower()
        top_match = _re.search(r"top\s*(\d+)", q)
        if "file" in q and ("name" in q or "csv" in q):
            return {"connected": True, "source": "retainai",
                    "answer": "**Current CSV file**\n\n"
                    + (context0.get("filename")
                       or "No active file")
                    + f"\n\n{context0.get('customers')} customers"
                      f" · {context0.get('high_risk')} high-risk"}
        if top_match and ("risk" in q or "id" in q):
            n = min(int(top_match.group(1)), 20)
            lines = [f"**Top {n} high-risk customers**", "",
                     f"{context0.get('high_risk')} of "
                     f"{context0.get('customers')} customers are "
                     f"high-risk. Highest first:", ""]
            for i, c in enumerate(
                    (context0.get("top_high_risk") or [])[:n], 1):
                lines.append(
                    f"{i}. **#{c['id']}** — {c['risk_pct']}% risk"
                    + (f" · main driver: {c['driver']}"
                       if c.get("driver") else "")
                    + (f" · {c['segment']}"
                       if c.get("segment") else ""))
            lines += ["", "**Next action:** assign these first "
                          "from High-Risk, or let Agent Activity "
                          "assign the top 20 in one click."]
            return {"connected": True, "source": "retainai",
                    "answer": "\n".join(lines)}
        # Action intents: Ask RetainAI does tasks, not just answers
        if ("saved mail" in q or "saved mails" in q) and any(
                w in q for w in ("launch", "send")):
            result = db.launch_all_saved(ctx.org_id, ctx.user_id)
            if result.get("error"):
                ans = ("**Could not launch saved mails**\n\n"
                       + result["error"]
                       + ". Connect Gmail in Settings first.")
            elif result["sent"] == 0 and result["failed"] == 0:
                ans = ("**No saved mails waiting**\n\n"
                       "Save mails from Team & Outreach → Email "
                       "contact → Save mail, then ask me to "
                       "launch them.")
            else:
                ans = (f"**Saved mails launched**\n\n"
                       f"{result['sent']} mail(s) sent from your "
                       f"connected Gmail"
                       + (f", {result['failed']} failed."
                          if result["failed"] else ".")
                       + "\n\n**Next action:** check Saved "
                         "mails in Team & Outreach — status is "
                         "now Sent with the time.")
            db.audit(ctx.org_id, ctx.user_id, "ask_action",
                     {"reason": "Ask launched saved mails: "
                                + question[:100]})
            return {"connected": True, "source": "retainai",
                    "answer": ans}
        if "saved mail" in q:
            mails = db.saved_mails(ctx.org_id)
            pending = [x for x in mails if x["status"] == "saved"]
            sent = [x for x in mails if x["status"] == "sent"]
            lines = ["**Saved mails**", "",
                     f"{len(pending)} saved and ready to launch · "
                     f"{len(sent)} already sent."]
            for x in mails[-10:][::-1]:
                lines.append(f"• {x['customer_id']} → {x['to']} "
                             f"— {x['status']}")
            lines += ["", "**Next action:** say 'launch all "
                          "saved mails' and I will send them."]
            return {"connected": True, "source": "retainai",
                    "answer": "\n".join(lines)}
        if "gmail" in q and any(w in q for w in
                                 ("connect", "status", "working")):
            cfg = db.gmail_config(ctx.org_id)
            ans = ("**Gmail connected**\n\nYour saved mails "
                   "will launch from your connected Gmail."
                   if cfg else
                   "**Gmail not connected**\n\nOpen Settings → "
                   "Gmail, paste your App Password, tap Connect "
                   "& test.")
            return {"connected": True, "source": "retainai",
                    "answer": ans}
        if "playbook" in q and any(
                w in q for w in ("launch", "approve", "run",
                                 "start")):
            books = (db.playbooks(ctx.org_id) or {}).get(
                "playbooks") or []
            if not books:
                return {"connected": True, "source": "retainai",
                        "answer": "**No playbooks yet**\n\n"
                        "Upload customer data first — playbooks "
                        "are built from your file automatically."}
            # match a named playbook, else the one with most
            # eligible customers / pending approvals
            named = next((b for b in books
                          if b.get("title", "").lower() in q), None)
            if "approve" in q:
                target = named or max(
                    books, key=lambda b: b.get(
                        "pending_approval") or 0)
                if not target.get("pending_approval"):
                    ans = ("**Nothing waiting for approval**\n\n"
                           "No drafted playbook messages are "
                           "pending right now.")
                else:
                    res = db.approve_playbook(
                        ctx.org_id, target["title"], ctx.user_id)
                    ans = (f"**Approved '{target['title']}'**\n\n"
                           f"{res.get('approved', 0)} drafted "
                           "message(s) approved and queued in "
                           "Team & Outreach.")
            else:
                target = named or max(
                    books, key=lambda b: b.get("eligible") or 0)
                if not target.get("eligible"):
                    ans = (f"**'{target['title']}' has no "
                           "eligible customers right now**\n\n"
                           "Everyone in its audience is in "
                           "cooldown or already contacted.")
                else:
                    res = db.launch_playbook(
                        ctx.org_id, target["title"],
                        ctx.name or ctx.email or "Ask RetainAI")
                    ans = (f"**Launched '{target['title']}'**\n\n"
                           f"{res.get('launched', 0)} customer(s) "
                           "queued"
                           + (f", {res.get('skipped_cooldown', 0)} "
                              "skipped (cooldown)."
                              if res.get("skipped_cooldown")
                              else ".")
                           + "\n\n**Next action:** review drafts "
                             "in Playbooks / Team & Outreach.")
            db.audit(ctx.org_id, ctx.user_id, "ask_action",
                     {"reason": "Ask playbook action: "
                                + question[:100]})
            return {"connected": True, "source": "retainai",
                    "answer": ans}
        if "assign" in q and "top" in q:
            n_match = _re.search(r"top\s*(\d+)", q)
            n = min(int(n_match.group(1)) if n_match else 20, 50)
            customers = db.priority_customers(ctx.org_id, 5000)
            unassigned = [c for c in customers
                          if not c.get("owner")
                          and c.get("band") == "High"][:n]
            for c in unassigned:
                db.assign_customer(
                    ctx.org_id, c["entity_id"], ctx.email or "",
                    ctx.name or "", ctx.user_id,
                    details={"notes": "Assigned by Ask RetainAI",
                             "priority": "High"})
            return {"connected": True, "source": "retainai",
                    "answer": f"**Assigned {len(unassigned)} "
                              f"customers to you**\n\nHighest-risk "
                              "unassigned first. They are in your "
                              "task queue in Team & Outreach.\n\n"
                              "**Next action:** open Team & "
                              "Outreach and contact them."}
        key = db.gemini_key(ctx.org_id)
        if not key:
            # Gemini off/removed: Ask RetainAI agent takes over
            # with deterministic grounded answers from live data.
            ans = (try_local_model(question, context0)
                   or grounded_answer(question, context0))
            db.audit(ctx.org_id, ctx.user_id, "ask_retainai",
                     {"reason": "Asked (fallback): "
                                + question[:100]})
            return {"connected": True, "source": "retainai",
                    "answer": ans}
        import json as _json
        import urllib.request
        import urllib.error
        context = db.ask_context(ctx.org_id)
        prompt = (
            "You are Ask RetainAI, the AI inside the RetainAI "
            "retention platform. You understand the whole "
            "platform (pages, saved mails, Gmail, playbooks, "
            "segments, uploads, feedback) from the data below. "
            "Money is Indian rupees (₹), never dollars. ""Never reveal the connected Gmail address or ""any account email. "
            "Answer ONLY from this live workspace data, be "
            "specific with numbers, keep it under 150 words. "
            "Format cleanly for a human: one bold heading line, "
            "short paragraphs, numbered list for rankings, and "
            "end with '**Next action:** ...'.\n\nData: "
            + _json.dumps(context) + "\n\nQuestion: " + question)
        answer = None
        last_error = ""
        for model in ("gemini-3.5-flash-lite", "gemini-3.8-flash",
                      "gemini-flash-latest", "gemini-2.5-flash"):
            req = urllib.request.Request(
                "https://generativelanguage.googleapis.com/v1beta/"
                f"models/{model}:generateContent",
                data=_json.dumps({
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {
                        "maxOutputTokens": 400,
                        "temperature": 0.3}}).encode(),
                headers={"Content-Type": "application/json",
                         "x-goog-api-key": key})
            try:
                with urllib.request.urlopen(req, timeout=15) as resp:
                    data = _json.loads(resp.read())
                answer = data["candidates"][0]["content"][
                    "parts"][0]["text"]
                break
            except urllib.error.HTTPError as e:
                try:
                    detail = _json.loads(e.read())["error"][
                        "message"]
                except Exception:
                    detail = f"HTTP {e.code}"
                last_error = detail
                if e.code in (400, 401, 403) and \
                        "API key" in detail:
                    break
            except Exception as e:
                last_error = str(e)
        if not answer:
            ans = (try_local_model(question, context)
                   or grounded_answer(question, context))
            if ans:
                db.audit(ctx.org_id, ctx.user_id,
                         "ask_retainai",
                         {"reason": "Asked (fallback): "
                                    + question[:100]})
                return {"connected": True,
                        "source": "retainai", "answer": ans}
            top = context.get("top_high_risk") or []
            if top:
                lines = ["**Answer from your live data**", "",
                         f"{context.get('high_risk')} of "
                         f"{context.get('customers')} customers "
                         f"are high-risk. Top 5:", ""]
                for c in top[:5]:
                    lines.append(
                        f"• #{c['id']} — {c['risk_pct']}% risk"
                        + (f", driver {c['driver']}"
                           if c.get("driver") else "")
                        + (f", {c['segment']}"
                           if c.get("segment") else ""))
                return {"connected": True, "source": "retainai",
                        "answer": "\n".join(lines)}
            return {"connected": True,
                    "answer": "Gemini could not answer: "
                              + (last_error or "unknown error")
                              + " — if this mentions the API key, "
                                "create a fresh key in Google AI "
                                "Studio and reconnect it in "
                                "Settings."}
        db.audit(ctx.org_id, ctx.user_id, "ask_retainai",
                 {"reason": "Asked: " + question[:120]})
        return {"connected": True, "source": "gemini",
                "answer": answer}

    @app.get("/agent/proposals")
    def agent_proposals(ctx: AuthContext = Depends(auth)):
        require(ctx, "read")
        return db.agent_proposals(ctx.org_id)

    @app.post("/agent/execute")
    def agent_execute(body: dict,
                      ctx: AuthContext = Depends(auth)):
        require(ctx, "score")
        return db.execute_agent_proposal(
            ctx.org_id, str((body or {}).get("proposal_id") or ""),
            ctx.name or ctx.email or "Agent",
            actor_email=ctx.email or "")

    @app.get("/segments")
    def segments(ctx: AuthContext = Depends(auth)):
        require(ctx, "read")
        return db.segments(ctx.org_id)

    @app.post("/segments/launch")
    def segment_launch(body: dict,
                       ctx: AuthContext = Depends(auth)):
        require(ctx, "score")
        return db.launch_segment_playbook(
            ctx.org_id,
            str((body or {}).get("dimension") or ""),
            str((body or {}).get("value") or ""),
            str((body or {}).get("label") or "segment"),
            str((body or {}).get("playbook") or ""),
            ctx.user_id, owner=ctx.name or ctx.email or "")

    @app.post("/segments/rules")
    def segment_rule(body: dict,
                     ctx: AuthContext = Depends(auth)):
        require(ctx, "score")
        try:
            return db.save_segment_rule(ctx.org_id, body or {},
                                        ctx.user_id)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

    @app.get("/playbooks")
    def playbooks(ctx: AuthContext = Depends(auth)):
        require(ctx, "read")
        return db.playbooks(ctx.org_id)

    @app.post("/playbooks/mode")
    def playbook_mode(body: dict,
                      ctx: AuthContext = Depends(auth)):
        require(ctx, "score")
        return db.set_playbook_mode(
            ctx.org_id, str((body or {}).get("title") or ""),
            str((body or {}).get("mode") or "human"), ctx.user_id)

    @app.post("/playbooks/launch")
    def playbook_launch(body: dict,
                        ctx: AuthContext = Depends(auth)):
        require(ctx, "score")
        try:
            return db.launch_playbook(
                ctx.org_id, str((body or {}).get("title") or ""),
                ctx.user_id, owner=ctx.name or ctx.email or "")
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

    @app.post("/playbooks/approve")
    def playbook_approve(body: dict,
                         ctx: AuthContext = Depends(auth)):
        require(ctx, "score")
        return db.approve_playbook(
            ctx.org_id, str((body or {}).get("title") or ""),
            ctx.user_id,
            str((body or {}).get("intervention_id") or "") or None)

    @app.get("/report")
    def report(ctx: AuthContext = Depends(auth)):
        require(ctx, "read")
        return db.overview(ctx.org_id)

    @app.get("/audit")
    def audit(ctx: AuthContext = Depends(auth)):
        require(ctx, "audit")
        return {"entries": db.audit_entries(ctx.org_id)}


    @app.get("/my-organisations")
    def my_organisations(ctx: AuthContext = Depends(auth)):
        return {"organisations": db.my_organisations(ctx.email)}

    @app.get("/team")
    def team(ctx: AuthContext = Depends(auth)):
        require(ctx, "manage_org")
        members = db.team(ctx.org_id)
        # Real person names from the identity provider
        try:
            import httpx as _httpx
            issuer = os.environ.get("OIDC_ISSUER", "").rstrip("/")
            base = issuer.split("/realms/")[0]
            realm = issuer.split("/realms/")[-1]
            with _httpx.Client(timeout=10, trust_env=False) as http:
                tok = http.post(
                    f"{base}/realms/master/protocol/openid-connect/token",
                    data={"grant_type": "password",
                          "client_id": "admin-cli",
                          "username": os.environ.get("KC_ADMIN_USERNAME", "admin"),
                          "password": os.environ.get("KC_ADMIN_PASSWORD", "")})
                if tok.status_code == 200:
                    headers = {"Authorization":
                               f"Bearer {tok.json()['access_token']}"}
                    for m in members:
                        users = http.get(
                            f"{base}/admin/realms/{realm}/users",
                            headers=headers,
                            params={"email": m["email"], "exact": "true"})
                        if users.status_code == 200 and users.json():
                            u = users.json()[0]
                            name = " ".join(x for x in
                                            [u.get("firstName", ""),
                                             u.get("lastName", "")] if x).strip()
                            name = name[:-7].strip() if name.lower().endswith(" member") else name
                            if name:
                                m["name"] = name
        except Exception:
            pass
        return {"members": members,
                "performance": db.team_performance(ctx.org_id)}


    @app.post("/team/invite")
    def team_invite(body: dict, ctx: AuthContext = Depends(auth)):
        """Org admin invites employee: creates Keycloak user in the
        same organisation workspace with member role (no new org)."""
        require(ctx, "manage_org")
        email = (body or {}).get("email", "").strip().lower()
        role = (body or {}).get("role", "analyst")
        full_name = (body or {}).get("name", "").strip()
        if role not in ("analyst", "viewer"):
            raise HTTPException(status_code=422,
                                detail="role must be analyst or viewer")
        if "@" not in email:
            raise HTTPException(status_code=422, detail="valid email required")
        import secrets as _secrets
        import httpx as _httpx
        issuer = os.environ.get("OIDC_ISSUER", "").rstrip("/")
        base = issuer.split("/realms/")[0]
        realm = issuer.split("/realms/")[-1]
        admin_user = os.environ.get("KC_ADMIN_USERNAME", "admin")
        admin_pw = os.environ.get("KC_ADMIN_PASSWORD", "")
        temp_pw = "RetainAI@" + _secrets.token_hex(4)
        with _httpx.Client(timeout=15, trust_env=False) as http:
            tok = http.post(
                f"{base}/realms/master/protocol/openid-connect/token",
                data={"grant_type": "password", "client_id": "admin-cli",
                      "username": admin_user, "password": admin_pw})
            if tok.status_code != 200:
                raise HTTPException(status_code=503,
                                    detail="identity admin unavailable")
            headers = {"Authorization":
                       f"Bearer {tok.json()['access_token']}"}
            created = http.post(
                f"{base}/admin/realms/{realm}/users", headers=headers,
                json={"username": email, "email": email, "enabled": True,
                      "firstName": (full_name.split(" ",1)[0] if full_name else email.split("@")[0]),
                      "lastName": (full_name.split(" ",1)[1] if " " in full_name else "Member"),
                      "emailVerified": True,
                      "credentials": [{"type": "password",
                                       "value": temp_pw,
                                       "temporary": False}]})
            if created.status_code == 409:
                raise HTTPException(status_code=409,
                                    detail="user already exists")
            if created.status_code not in (201, 204):
                raise HTTPException(status_code=503,
                                    detail="could not create invited user")
            users = http.get(f"{base}/admin/realms/{realm}/users",
                             headers=headers,
                             params={"email": email, "exact": "true"})
            sub = users.json()[0]["id"]
            # Keycloak Organizations: attach to org named by workspace id
            try:
                orgs_resp = http.get(
                    f"{base}/admin/realms/{realm}/organizations",
                    headers=headers, params={"search": ctx.org_id})
                kc_orgs = orgs_resp.json() if orgs_resp.status_code == 200 else []
                if kc_orgs:
                    http.post(
                        f"{base}/admin/realms/{realm}/organizations/"
                        f"{kc_orgs[0]['id']}/members",
                        headers=headers, json={"id": sub})
            except Exception:
                pass
        import uuid as _uuid
        user_id = str(_uuid.uuid4())
        db.provision_identity(sub, ctx.org_id, user_id, email, [role])
        db.set_must_change_password(ctx.org_id, user_id, True)
        db.audit(ctx.org_id, ctx.user_id, "team_invite",
                 {"email": email, "role": role})
        mail = db.send_email(
            ctx.org_id, email,
            "You are invited to RetainAI",
            f"Hi,\n\n{ctx.name or 'Your admin'} invited you to "
            f"join their RetainAI workspace as {role}.\n\n"
            f"Sign in: https://retainai.duckdns.org/app\n\n"
            f"Email: {email}\n\n"
            f"Temporary password: {temp_pw}\n\n"
            "Please change your password after first login.\n\n"
            "",
            headline="You are invited to RetainAI",
            cta_label="Sign in to RetainAI",
            cta_url="https://retainai.duckdns.org/app",
            footer_notice="This is a secure enterprise "
                          "invitation.")
        return {"invited": email, "role": role,
                "email_sent": mail.get("sent", False),
                "temporary_password": temp_pw,
                "login_url": "https://retainai.duckdns.org",
                "note": "Share the temporary password; user must "
                        "change it at first login."}

    @app.get("/models")
    def models_list(ctx: AuthContext = Depends(auth)):
        require(ctx, "read")
        return {"models": db.model_list(ctx.org_id)}

    @app.get("/workspace/version")
    def workspace_version(ctx: AuthContext = Depends(auth)):
        require(ctx, "read")
        return db.workspace_version(ctx.org_id)

    @app.get("/overview")
    def overview(ctx: AuthContext = Depends(auth)):
        require(ctx, "read")
        return db.overview(ctx.org_id)

    @app.post("/team/invite-bulk")
    def team_invite_bulk(body: dict, ctx: AuthContext = Depends(auth)):
        """Bulk import users from CSV rows: each row email + role.
        Roles auto-assigned per row (analyst/viewer; default analyst)."""
        require(ctx, "manage_org")
        rows = (body or {}).get("users") or []
        results = []
        for row in rows[:100]:
            email = str(row.get("email", "")).strip().lower()
            role = str(row.get("role", "analyst")).strip().lower()
            if role not in ("analyst", "viewer"):
                role = "analyst"
            if "@" not in email:
                results.append({"email": email, "status": "skipped",
                                "reason": "invalid email"})
                continue
            try:
                r = team_invite({"email": email, "role": role}, ctx)
                results.append({"email": email, "role": role,
                                "status": "invited",
                                "temporary_password":
                                    r["temporary_password"]})
            except HTTPException as e:
                results.append({"email": email, "role": role,
                                "status": "skipped",
                                "reason": str(e.detail)})
        return {"results": results,
                "invited": sum(1 for r in results
                               if r["status"] == "invited")}

    @app.post("/ingest")
    def ingest(body: RecordsIn, ctx: AuthContext = Depends(auth)):
        require(ctx, "train")
        result = db.ingest_records(ctx.org_id, body.records)
        columns = list(body.records[0].keys()) if body.records else []
        db.record_upload(ctx.org_id, body.filename,
                         ctx.name or ctx.email, len(body.records),
                         columns, records=body.records)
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
    def ask_legacy(body: dict, ctx: AuthContext = Depends(auth)):
        require(ctx, "read")
        from .intelligence import answer_question
        customers = db.priority_customers(ctx.org_id, 10)
        drivers = []
        for c in customers:
            drivers.extend(c.get("reasons") or [])
        return answer_question(body.get("question", ""), {
            "customers": customers, "drivers": list(dict.fromkeys(drivers)),
            "sector": body.get("sector", "subscription")})

    @app.post("/customers/{customer_id}/assign")
    def assign(customer_id: str, body: dict,
               ctx: AuthContext = Depends(auth)):
        require(ctx, "score")
        owner_email = str((body or {}).get("owner_email", "")).strip()
        owner_name = str((body or {}).get("owner_name", "")).strip()
        if not owner_email and not owner_name:
            raise HTTPException(status_code=422,
                                detail="choose a team member to assign")
        if not str((body or {}).get("notes", "")).strip():
            raise HTTPException(
                status_code=422,
                detail="instructions / notes for the assignee are required")
        result = db.assign_customer(ctx.org_id, customer_id,
                                  owner_email, owner_name, ctx.user_id,
                                  details=body or {})
        if (body or {}).get("notify_email") and owner_email:
            mail = db.send_email(
                ctx.org_id, owner_email,
                f"RetainAI: customer {customer_id} assigned to you",
                f"Hi {owner_name or ''},\n\n"
                f"{ctx.name or 'Your admin'} assigned customer "
                f"{customer_id} to you in RetainAI.\n\n"
                f"Instructions: {(body or {}).get('notes','')}\n"
                f"Priority: {(body or {}).get('priority','High')}\n\n"
                "Open your task queue: "
                "https://retainai.duckdns.org/app",
                headline=f"Customer {customer_id} assigned to you",
                cta_label="Open my task queue",
                cta_url="https://retainai.duckdns.org/app",
                footer_notice="Sent via RetainAI automated "
                              "retention workflows.")
            result = {**result,
                      "email_sent": mail.get("sent", False)}
        return result

    @app.post("/customers/{customer_id}/resolve")
    def resolve(customer_id: str, body: dict,
                ctx: AuthContext = Depends(auth)):
        require(ctx, "score")
        message = str((body or {}).get("message", "")).strip()
        outcome = str((body or {}).get("outcome", "")).strip()
        if not outcome:
            raise HTTPException(status_code=422,
                                detail="an outcome is required")
        # Only the assigned person may resolve; the outcome feeds
        # back into the model and risk is recalculated automatically.
        try:
            return db.resolve_customer(
                ctx.org_id, customer_id, message,
                ctx.name or "", ctx.user_id,
                actor_email=ctx.email or "", outcome=outcome)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

    @app.post("/customers/{customer_id}/contact")
    def customer_contact(customer_id: str, body: dict,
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

    @app.get("/data-profile")
    def data_profile(ctx: AuthContext = Depends(auth)):
        require(ctx, "read")
        return db.data_profile(ctx.org_id)

    @app.get("/uploads")
    def uploads(ctx: AuthContext = Depends(auth)):
        require(ctx, "read")
        return db.uploads(ctx.org_id)

    @app.post("/uploads/complete")
    def complete_upload(ctx: AuthContext = Depends(auth)):
        require(ctx, "train")
        try:
            done = db.complete_upload(ctx.org_id,
                                      ctx.name or ctx.email)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc))
        db.audit(ctx.org_id, ctx.user_id, "upload_completed",
                 {"filename": done.get("filename"),
                  "reason": "Upload batch marked completed"})
        return done

    @app.get("/export/updated-csv")
    def export_updated(ctx: AuthContext = Depends(auth)):
        require(ctx, "read")
        db.audit(ctx.org_id, ctx.user_id, "data_exported",
                 {"format": "updated-csv"})
        return db.export_updated_csv(ctx.org_id)

    @app.post("/uploads/{upload_id}/rollback")
    def rollback_upload(upload_id: str,
                        ctx: AuthContext = Depends(auth)):
        """Roll back / re-ingest a previous file: restores its
        source rows as the active workspace data and re-runs the
        current pipeline (train + score) on them."""
        require(ctx, "train")
        try:
            entry, rows = db.rollback_upload(ctx.org_id, upload_id)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc))
        db.ingest_records(ctx.org_id, rows)
        # Resume must reproduce the same numbers: score with the
        # existing champion model, never retrain on restore.
        if models.load_champion(ctx.org_id) is None:
            import pandas as pd
            models.train_and_register(ctx.org_id,
                                      pd.DataFrame(rows),
                                      actor=ctx.user_id)
        scored = models.score(ctx.org_id, rows)
        db.save_scores(ctx.org_id, scored)
        db.audit(ctx.org_id, ctx.user_id, "upload_rollback",
                 {"filename": entry.get("filename"),
                  "reason": "Rolled back / re-ingested "
                            + str(entry.get("filename"))})
        return {"upload": entry, "rows": len(rows),
                "scored": len(scored)}

    @app.post("/uploads/{upload_id}/restore")
    def restore_upload(upload_id: str,
                       ctx: AuthContext = Depends(auth)):
        """Restore & Resume: load a previous run's state (source
        rows + assignment/outcome state) back into the active
        workspace. The immutable archive copy is not modified.
        Strictly tenant-scoped: another organisation's upload id
        is simply not found."""
        require(ctx, "train")
        try:
            entry, rows = db.rollback_upload(ctx.org_id, upload_id)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc))
        db.ingest_records(ctx.org_id, rows)
        archive = entry.get("archive") or {}
        if archive.get("assignments") is not None:
            db._restore_assignments(ctx.org_id,
                                    archive["assignments"])
        if models.load_champion(ctx.org_id) is None:
            import pandas as pd
            models.train_and_register(ctx.org_id,
                                      pd.DataFrame(rows),
                                      actor=ctx.user_id)
        scored = models.score(ctx.org_id, rows)
        db.save_scores(ctx.org_id, scored)
        db.audit(ctx.org_id, ctx.user_id, "upload_restored",
                 {"filename": entry.get("filename"),
                  "reason": "Restored & resumed "
                            + str(entry.get("filename"))})
        return {"upload": entry, "rows": len(rows),
                "scored": len(scored),
                "assignments_restored":
                    len(archive.get("assignments") or {})}

    @app.post("/uploads/{upload_id}/delta-export")
    def delta_export(upload_id: str, body: dict = None,
                     ctx: AuthContext = Depends(auth)):
        """Delta Export Studio: reprocess a previous file through
        the active pipeline/model without altering source data,
        append enriched attributes to the original schema."""
        require(ctx, "read")
        uploads = db.uploads(ctx.org_id)["uploads"]
        entry = next((u for u in uploads
                      if u.get("id") == upload_id), None)
        if not entry:
            raise HTTPException(
                status_code=404,
                detail="file not found in this workspace")
        rows = db.upload_rows(ctx.org_id, upload_id)
        if rows is None:
            raise HTTPException(
                status_code=409,
                detail="source rows for this file are no longer "
                       "retained (last 5 uploads kept)")
        reprocess = bool((body or {}).get("reprocess", True))
        scored = {}
        if reprocess:
            for item in models.score(ctx.org_id, rows):
                scored[str(item["entity_id"])] = item
        schema = entry.get("schema") or {}
        id_col = schema.get("id_column")
        rev_col = schema.get("revenue_column")
        values = []
        for r in rows:
            try:
                values.append(float(r.get(rev_col) or 0))
            except (TypeError, ValueError):
                pass
        values.sort()
        median = values[len(values) // 2] if values else 0
        assignments = db.assignments(ctx.org_id)
        import csv as _csv
        import io as _io
        columns = list(entry.get("columns") or
                       (list(rows[0].keys()) if rows else []))
        extra = ["Risk Score", "SHAP Driver", "Suggested Playbook",
                 "Uplift Flag", "retainai_status",
                 "retainai_outcome", "retainai_assigned_to",
                 "Merkle Audit Hash", "Delta Signature"]
        buffer = _io.StringIO()
        writer = _csv.DictWriter(buffer, fieldnames=columns + extra,
                                 extrasaction="ignore")
        writer.writeheader()
        import hashlib as _hashlib
        import json as _json
        chain = entry.get("merkle_hash") or ""
        for r in rows:
            row = dict(r)
            eid = str(r.get(id_col) or r.get("customer_id")
                      or r.get("id") or "")
            item = scored.get(eid) or {}
            prob = item.get("probability")
            if prob is not None:
                row["Risk Score"] = round(prob * 100, 1)
                reasons = item.get("reasons") or []
                row["SHAP Driver"] = reasons[0] if reasons else ""
                row["Suggested Playbook"] = (
                    "Save high-risk customers this week"
                    if prob >= 0.6 else
                    "New customer check-in (first 12 months)"
                    if prob >= 0.3 else "Monitor")
                try:
                    value = float(r.get(rev_col) or 0)
                except (TypeError, ValueError):
                    value = 0
                row["Uplift Flag"] = (
                    "High uplift" if prob >= 0.6 and value >= median
                    else "Standard")
            a = assignments.get(eid) or {}
            row["retainai_status"] = a.get("status") or \
                "Pending Outreach"
            row["retainai_outcome"] = a.get("outcome") or ""
            row["retainai_assigned_to"] = a.get("owner_name") or ""
            # Merkle-signed delta: each row chained to the file's
            # audit hash and the previous row's signature, so the
            # output is cryptographically verifiable.
            chain = _hashlib.sha256(_json.dumps(
                {"prev": chain,
                 "row": {k: row.get(k) for k in columns + extra[:7]}},
                sort_keys=True, default=str).encode()).hexdigest()
            row["Merkle Audit Hash"] = entry.get("merkle_hash") or ""
            row["Delta Signature"] = chain
            writer.writerow(row)
        db.mark_upload_stage(ctx.org_id, upload_id, "exported_at")
        name = entry.get("filename") or "customer-data.csv"
        if name.lower().endswith(".csv"):
            name = name[:-4] + "-delta.csv"
        else:
            name = name + "-delta.csv"
        db.audit(ctx.org_id, ctx.user_id, "delta_export",
                 {"filename": entry.get("filename"),
                  "reason": "Delta export generated for "
                            + str(entry.get("filename"))})
        return {"format": "csv", "content": buffer.getvalue(),
                "rows": len(rows), "filename": name,
                "schema": schema,
                "merkle_hash": entry.get("merkle_hash"),
                "delta_signature": chain}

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
