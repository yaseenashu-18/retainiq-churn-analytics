"""OIDC Authorization Code + PKCE (production, no mocks).

Flow:
  GET /auth/login    -> redirect to IdP authorize endpoint with
                        state, nonce, PKCE S256 challenge. Verifier,
                        state and nonce are stored server-side in
                        Redis (10 min TTL), never in the browser.
  GET /auth/callback -> validate state, exchange code + verifier at
                        IdP token endpoint, validate ID token
                        (RS256/JWKS, iss/aud/exp/nonce), map identity
                        to DB org/user/roles, return tokens.
  POST /auth/refresh -> refresh-token grant at IdP, re-validate.
  POST /auth/logout  -> revoke refresh token at IdP if supported.

Config (env): OIDC_ISSUER, OIDC_CLIENT_ID, OIDC_CLIENT_SECRET
(confidential client; omit for public client), OIDC_REDIRECT_URI,
OIDC_AUDIENCE. Discovery via {issuer}/.well-known/openid-configuration.
"""
import base64
import hashlib
import os
import secrets
import time
from urllib.parse import urlencode

import httpx
import jwt
from jwt import PyJWKClient


def pkce_pair():
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


class OIDCClient:
    def __init__(self, issuer=None, client_id=None, client_secret=None,
                 redirect_uri=None, audience=None, http_client=None,
                 discovery=None):
        self.issuer = (issuer or os.environ["OIDC_ISSUER"]).rstrip("/")
        self.client_id = client_id or os.environ["OIDC_CLIENT_ID"]
        self.client_secret = client_secret or os.environ.get(
            "OIDC_CLIENT_SECRET")
        self.redirect_uri = redirect_uri or os.environ["OIDC_REDIRECT_URI"]
        self.audience = audience or os.environ.get(
            "OIDC_AUDIENCE", self.client_id)
        self.http = http_client or httpx.Client(timeout=10, trust_env=False)
        self._discovery = discovery
        self._jwks = None

    @property
    def discovery(self):
        if self._discovery is None:
            resp = self.http.get(
                f"{self.issuer}/.well-known/openid-configuration")
            resp.raise_for_status()
            self._discovery = resp.json()
            if self._discovery.get("issuer", "").rstrip("/") != self.issuer:
                raise ValueError("OIDC discovery issuer mismatch")
        return self._discovery

    @property
    def jwks(self):
        if self._jwks is None:
            self._jwks = PyJWKClient(self.discovery["jwks_uri"])
        return self._jwks

    def login_url(self, store, action=None):
        """store: Redis-like client for state/verifier/nonce."""
        verifier, challenge = pkce_pair()
        state, nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        store.set(f"oidc:state:{state}",
                  f"{verifier}|{nonce}", ex=600)
        params = {
            "response_type": "code", "client_id": self.client_id,
            "redirect_uri": self.redirect_uri, "scope": "openid profile email offline_access",
            "state": state, "nonce": nonce,
            "code_challenge": challenge, "code_challenge_method": "S256",
        }
        if action:
            params["kc_action"] = action
        return f"{self.discovery['authorization_endpoint']}?{urlencode(params)}"

    def _token_request(self, data):
        if self.client_secret:
            data["client_secret"] = self.client_secret
        resp = self.http.post(self.discovery["token_endpoint"], data=data)
        resp.raise_for_status()
        return resp.json()

    def validate_id_token(self, id_token, expected_nonce=None):
        key = self.jwks.get_signing_key_from_jwt(id_token).key
        claims = jwt.decode(
            id_token, key, algorithms=["RS256"],
            audience=self.audience, issuer=self.issuer,
            options={"require": ["exp", "iss", "aud", "sub", "iat"]})
        if expected_nonce and claims.get("nonce") != expected_nonce:
            raise ValueError("OIDC nonce mismatch")
        return claims

    def handle_callback(self, code, state, store):
        saved = store.get(f"oidc:state:{state}")
        if not saved:
            raise ValueError("invalid or expired OIDC state")
        store.delete(f"oidc:state:{state}")
        verifier, nonce = saved.split("|", 1)
        tokens = self._token_request({
            "grant_type": "authorization_code", "code": code,
            "redirect_uri": self.redirect_uri, "client_id": self.client_id,
            "code_verifier": verifier})
        claims = self.validate_id_token(tokens["id_token"],
                                        expected_nonce=nonce)
        return tokens, claims

    def refresh(self, refresh_token):
        tokens = self._token_request({
            "grant_type": "refresh_token", "refresh_token": refresh_token,
            "client_id": self.client_id})
        claims = None
        if tokens.get("id_token"):
            claims = self.validate_id_token(tokens["id_token"])
        return tokens, claims

    def logout(self, refresh_token):
        endpoint = self.discovery.get("revocation_endpoint")
        if not endpoint:
            return {"revoked": False, "reason": "no revocation endpoint"}
        data = {"token": refresh_token, "client_id": self.client_id}
        if self.client_secret:
            data["client_secret"] = self.client_secret
        resp = self.http.post(endpoint, data=data)
        return {"revoked": resp.status_code in (200, 204)}
