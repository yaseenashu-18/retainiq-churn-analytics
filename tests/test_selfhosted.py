import socket
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "production"))

from cryptography.fernet import Fernet

from app.db import Database
from app.secrets_store import SecretsStore
from app.ssrf import validate_outbound_url


def resolver_for(ip):
    def resolve(host, port, proto=0):
        family = socket.AF_INET6 if ":" in ip else socket.AF_INET
        return [(family, socket.SOCK_STREAM, 6, "", (ip, port))]
    return resolve


class SelfHostedTests(unittest.TestCase):
    def test_ssrf_blocks_private_and_metadata(self):
        for ip in ["10.0.0.5", "172.16.1.1", "192.168.1.1", "127.0.0.1",
                   "169.254.169.254", "100.64.0.1", "::1", "fe80::1",
                   "fd00::1", "::ffff:10.0.0.1"]:
            with self.assertRaises(ValueError, msg=ip):
                validate_outbound_url(
                    "https://hooks.example.com/x",
                    resolver=resolver_for(ip))
        self.assertEqual(
            validate_outbound_url("https://hooks.example.com/x",
                                  resolver=resolver_for("93.184.216.34")),
            "https://hooks.example.com/x")
        with self.assertRaises(ValueError):
            validate_outbound_url("https://localhost/x")
        with self.assertRaises(ValueError):
            validate_outbound_url("file:///etc/passwd")

    def test_org_secret_encrypted_at_rest(self):
        db = Database("sqlite://")
        db.create_all()
        store = SecretsStore(db, key=Fernet.generate_key().decode())
        store.set_org_secret("org-1", "super-secret-value")
        raw = db.org_secret("org-1")
        self.assertTrue(raw.startswith("fernet:"))
        self.assertNotIn("super-secret-value", raw)
        self.assertEqual(store.get_org_secret("org-1"),
                         "super-secret-value")

    def test_refresh_cookie_flags_and_reuse_rejection(self):

        from fastapi.testclient import TestClient

        from app.auth import JWTValidator
        from app.main import create_app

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

            def incr(self, k):
                self.kv[k] = int(self.kv.get(k, 0)) + 1
                return self.kv[k]

            def expire(self, k, s):
                pass

            def rpush(self, k, v):
                self.kv.setdefault(k, []).append(v)

            def blpop(self, k, timeout=0):
                return None

            def llen(self, k):
                return 0

        class FakeOIDC:
            def __init__(self):
                self.counter = 0

            def login_url(self, store):
                return "https://idp.example.com/authorize"

            def handle_callback(self, code, state, store):
                return ({"access_token": "at-1",
                         "refresh_token": "rt-1"},
                        {"sub": "user-1"})

            def refresh(self, token):
                self.counter += 1
                return ({"access_token": f"at-{self.counter + 1}",
                         "refresh_token": f"rt-{self.counter + 1}"},
                        None)

            def logout(self, token):
                return {"revoked": True}

        secret = "dev-secret-at-least-32-characters-long"
        validator = JWTValidator(issuer="https://idp.example.com",
                                 audience="retainiq-api",
                                 hs256_secret=secret)
        redis_client = FakeRedis()
        app = create_app(database_url="sqlite://", validator=validator,
                         webhook_secret="x", redis_client=redis_client,
                         oidc_client=FakeOIDC(), strict_identity=False)
        client = TestClient(app, base_url="https://testserver")
        r = client.get("/auth/callback?code=c&state=s")
        self.assertEqual(r.status_code, 403)  # unprovisioned identity
        app.state.db.provision_identity("user-1", "org-1", "u-1",
                                        "a@example.com", ["admin"])
        r = client.get("/auth/callback?code=c&state=s",
                       follow_redirects=False)
        self.assertEqual(r.status_code, 302)
        cookie = r.headers.get("set-cookie", "")
        self.assertIn("httponly", cookie.lower())
        self.assertIn("secure", cookie.lower())
        self.assertIn("samesite=lax", cookie.lower())
        # refresh rotates; replaying old token rejected
        r = client.post("/auth/refresh", json={"refresh_token": "rt-1"})
        self.assertEqual(r.status_code, 200)
        r = client.post("/auth/refresh", json={"refresh_token": "rt-1"})
        self.assertEqual(r.status_code, 401)


if __name__ == "__main__":
    unittest.main()
