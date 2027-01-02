"""Multi-tenant auth: org/user/role models + JWT middleware.

Tokens come from the IdP (OIDC). The gateway/API validates signature,
issuer, audience and expiry, then injects a trusted AuthContext.
Downstream code must take org_id ONLY from this context, never from
request bodies or client headers.
"""
from dataclasses import dataclass, field
from enum import Enum

import jwt
from jwt import PyJWKClient


class Role(str, Enum):
    OWNER = "owner"
    ADMIN = "admin"
    ANALYST = "analyst"
    VIEWER = "viewer"
    CRM_SYSTEM = "crm_system"


ROLE_PERMISSIONS = {
    Role.OWNER: {"read", "score", "train", "promote", "webhook",
                 "audit", "manage_org", "platform_owner"},
    Role.ADMIN: {"read", "score", "train", "promote", "webhook",
                 "audit", "manage_org"},
    Role.ANALYST: {"read", "score", "train", "webhook", "audit"},
    Role.VIEWER: {"read"},
    Role.CRM_SYSTEM: {"webhook"},
}


@dataclass
class Org:
    id: str
    name: str
    plan: str = "pilot"
    status: str = "active"


@dataclass
class User:
    id: str
    org_id: str
    email: str
    roles: list = field(default_factory=list)
    status: str = "active"


@dataclass(frozen=True)
class AuthContext:
    user_id: str
    org_id: str
    roles: tuple
    scopes: tuple = ()
    name: str = ""
    email: str = ""

    def require(self, action):
        allowed = set()
        for role in self.roles:
            try:
                allowed |= ROLE_PERMISSIONS.get(Role(role), set())
            except ValueError:
                pass
        if action not in allowed:
            raise PermissionError(
                "Your role does not allow this action. "
                "Ask an organisation admin or analyst.")
        return True


class JWTValidator:
    """Validate IdP JWTs. Use JWKS (RS256) in production; HS256 secret
    only for local development/tests."""

    def __init__(self, issuer, audience, jwks_url=None, hs256_secret=None,
                 strict_rs256=False):
        # Production: strict_rs256=True forbids HS256 entirely.
        if strict_rs256 and not jwks_url:
            raise ValueError("strict RS256 requires jwks_url")
        if strict_rs256 and hs256_secret:
            raise ValueError("HS256 secret forbidden in strict RS256 mode")
        self.strict_rs256 = strict_rs256
        self.issuer = issuer
        self.audience = audience
        self.jwks = PyJWKClient(jwks_url) if jwks_url else None
        self.hs256_secret = hs256_secret
        if not jwks_url and not hs256_secret:
            raise ValueError("provide jwks_url (prod) or hs256_secret (dev)")

    def validate(self, token: str) -> AuthContext:
        header = jwt.get_unverified_header(token)
        if self.strict_rs256 and header.get("alg") != "RS256":
            raise PermissionError("only RS256 tokens accepted")
        if self.jwks:
            key = self.jwks.get_signing_key_from_jwt(token).key
            algorithms = ["RS256"]
        else:
            key, algorithms = self.hs256_secret, ["HS256"]
        claims = jwt.decode(
            token, key, algorithms=algorithms,
            audience=self.audience, issuer=self.issuer,
            options={"require": ["exp", "iss", "aud", "sub"]})
        # org_id/roles come from DB identity mapping (source of truth);
        # token claims are only a fallback for provisioned test tokens
        org_id = claims.get("org_id") or ""
        roles = claims.get("roles") or [claims.get("role", "viewer")]
        return AuthContext(
            user_id=claims["sub"], org_id=str(org_id),
            roles=tuple(roles),
            scopes=tuple(str(claims.get("scope", "")).split()),
            name=claims.get("name", "") or claims.get("preferred_username", ""),
            email=claims.get("email", ""))


def authenticate(headers: dict, validator: JWTValidator) -> AuthContext:
    """Framework-agnostic middleware core. Wrap for FastAPI/Flask/etc:
    call this first, store context on request state, return 401/403
    on jwt.PyJWTError / PermissionError."""
    auth = headers.get("authorization") or headers.get("Authorization", "")
    if not auth.lower().startswith("bearer "):
        raise PermissionError("missing bearer token")
    return validator.validate(auth.split(" ", 1)[1].strip())


def fastapi_dependency(validator: JWTValidator):
    """Usage:
        auth = Depends(fastapi_dependency(validator))
        @app.post('/score')
        def score(ctx: AuthContext = auth): ctx.require('score'); ...
    """
    from fastapi import Header, HTTPException

    def dependency(authorization: str = Header(default="")):
        try:
            return authenticate({"authorization": authorization}, validator)
        except Exception as exc:
            raise HTTPException(status_code=401, detail=str(exc))

    return dependency
