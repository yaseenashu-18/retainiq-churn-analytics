import base64
import hashlib
import json
import sys
import time
import unittest
from pathlib import Path

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent / "production"))

from app.auth import JWTValidator
from app.main import create_app
from app.oidc import OIDCClient, pkce_pair
from app.outbound import OutboundWebhooks, verify


def b64u(n):
    raw = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


class FakeRedis:
    def __init__(self):
        self.kv = {}

    def set(self, k, v, ex=None, nx=False):
        self.kv[k] = v
        return True

    def get(self, k):
        return self.kv.get(k)

    def delete(self, k):
        self.kv.pop(k, None)


class EnterpriseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = rsa.generate_private_key(65537, 2048)
        pub = cls.key.public_key().public_numbers()
        cls.jwks = {"keys": [{"kty": "RSA", "kid": "test-1", "use": "sig",
                              "alg": "RS256", "n": b64u(pub.n),
                              "e": b64u(pub.e)}]}

    def rs_token(self, **over):
        claims = {"sub": "idp-user-1", "org_id": "attacker-org",
                  "roles": ["admin"], "iss": "https://idp.example.com",
                  "aud": "retainiq-api", "iat": int(time.time()),
                  "exp": int(time.time()) + 600}
        claims.update(over)
        return jwt.encode(claims, self.key, algorithm="RS256",
                          headers={"kid": "test-1"})

    def test_strict_rs256_and_db_identity_rbac(self):
        import app.auth as auth_mod

        class FakeJWKS:
            def __init__(self, url):
                pass

            def get_signing_key_from_jwt(self, token):
                class K:
                    key = EnterpriseTests.key.public_key()
                return K()

        original = auth_mod.PyJWKClient
        auth_mod.PyJWKClient = FakeJWKS
        try:
            validator = JWTValidator(
                issuer="https://idp.example.com", audience="retainiq-api",
                jwks_url="https://idp.example.com/jwks", strict_rs256=True)
            client = TestClient(create_app(
                database_url="sqlite://", validator=validator,
                webhook_secret="x", strict_identity=True))
            headers = {"Authorization": f"Bearer {self.rs_token()}"}
            # Unprovisioned identity rejected despite admin claim
            self.assertEqual(client.get("/overview", headers=headers)
                             .status_code, 403)
            # HS256 token rejected in strict mode
            hs = jwt.encode({"sub": "idp-user-1", "org_id": "o",
                             "iss": "https://idp.example.com",
                             "aud": "retainiq-api",
                             "exp": int(time.time()) + 600},
                            "secret-secret-secret-secret-secret",
                            algorithm="HS256")
            self.assertEqual(client.get(
                "/overview",
                headers={"Authorization": f"Bearer {hs}"}).status_code, 401)
        finally:
            auth_mod.PyJWKClient = original

    def test_pkce_pair_and_oidc_login_url(self):
        verifier, challenge = pkce_pair()
        expected = base64.urlsafe_b64encode(
            hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        self.assertEqual(challenge, expected)
        oidc = OIDCClient(
            issuer="https://idp.example.com", client_id="dash",
            redirect_uri="https://app.example.com/auth/callback",
            discovery={"issuer": "https://idp.example.com",
                       "authorization_endpoint": "https://idp.example.com/authorize",
                       "token_endpoint": "https://idp.example.com/token",
                       "jwks_uri": "https://idp.example.com/jwks"})
        store = FakeRedis()
        url = oidc.login_url(store)
        self.assertIn("code_challenge_method=S256", url)
        self.assertIn("response_type=code", url)
        self.assertEqual(len(store.kv), 1)

    def test_outbound_webhook_retry_and_signature(self):
        calls = []

        class Resp:
            def __init__(self, code):
                self.status_code = code

        class Http:
            def post(self, url, content, headers, follow_redirects=True):
                calls.append((content, headers))
                return Resp(500 if len(calls) < 3 else 200)

        import socket as _socket
        sender = OutboundWebhooks(
            lambda org: "org-secret", http_client=Http(), base_delay=0,
            sleep=lambda s: None,
            resolver=lambda host, port, proto=0: [
                (_socket.AF_INET, _socket.SOCK_STREAM, 6, "",
                 ("93.184.216.34", port))])
        result = sender.send("org-1", "https://crm.example.com/hook",
                             "customer.retained", {"id": "C1"})
        self.assertTrue(result["delivered"])
        self.assertEqual(result["attempts"], 3)
        body, headers = calls[-1]
        self.assertTrue(verify("org-secret", body,
                               headers["X-RetainIQ-Timestamp"],
                               headers["X-RetainIQ-Nonce"],
                               headers["X-RetainIQ-Signature"]))

    def test_ubjson_artifact_no_pickle(self):
        root = Path(__file__).parent.parent
        service = (root / "production/app/model_service.py").read_text()
        self.assertIn('raw_format="ubj"', service)
        self.assertNotIn("import pickle", service)


if __name__ == "__main__":
    unittest.main()
