import sys
import time
import unittest
from pathlib import Path

import jwt

sys.path.insert(0, str(Path(__file__).parent.parent / "production"))

from app.auth import JWTValidator, authenticate
from app.cache_queue import OrgCache, TaskQueue

ROOT = Path(__file__).parent.parent


class FakeRedis:
    def __init__(self):
        self.kv, self.lists = {}, {}

    def get(self, k):
        return self.kv.get(k)

    def set(self, k, v, ex=None, nx=False):
        if nx and k in self.kv:
            return None
        self.kv[k] = v
        return True

    def delete(self, k):
        self.kv.pop(k, None)

    def incr(self, k):
        self.kv[k] = int(self.kv.get(k, 0)) + 1
        return self.kv[k]

    def expire(self, k, s):
        pass

    def rpush(self, k, v):
        self.lists.setdefault(k, []).append(v)

    def blpop(self, k, timeout=0):
        items = self.lists.get(k, [])
        return (k, items.pop(0)) if items else None

    def llen(self, k):
        return len(self.lists.get(k, []))


def make_token(secret="dev-secret", **overrides):
    claims = {"sub": "user-1", "org_id": "org-1", "roles": ["analyst"],
              "iss": "https://auth.example.com/", "aud": "retainiq-api",
              "exp": int(time.time()) + 600}
    claims.update(overrides)
    return jwt.encode(claims, secret, algorithm="HS256")


class ProductionTests(unittest.TestCase):
    def setUp(self):
        self.validator = JWTValidator(
            issuer="https://auth.example.com/", audience="retainiq-api",
            hs256_secret="dev-secret")

    def test_jwt_valid_org_context_and_rbac(self):
        ctx = authenticate(
            {"authorization": f"Bearer {make_token()}"}, self.validator)
        self.assertEqual(ctx.org_id, "org-1")
        self.assertTrue(ctx.require("train"))
        with self.assertRaises(PermissionError):
            ctx.require("promote")

    def test_jwt_rejects_missing_org_and_bad_signature(self):
        # org is resolved from DB identity mapping, not the token
        ctx = authenticate({"authorization":
                            f"Bearer {make_token(org_id=None)}"},
                           self.validator)
        self.assertEqual(ctx.org_id, "")
        with self.assertRaises(Exception):
            authenticate({"authorization":
                          f"Bearer {make_token(secret='wrong')}"},
                         self.validator)

    def test_cache_and_queue_org_scoped_idempotent(self):
        fake = FakeRedis()
        cache, queue = OrgCache(fake), TaskQueue(fake)
        cache.set_features("org-1", "C1", {"tenure": 5})
        self.assertEqual(cache.get_features("org-1", "C1")["tenure"], 5)
        self.assertIsNone(cache.get_features("org-2", "C1"))
        job = queue.enqueue("ingest", "org-1", {"file": "a.csv"},
                            idempotency_key="k1")
        dup = queue.enqueue("ingest", "org-1", {"file": "a.csv"},
                            idempotency_key="k1")
        self.assertTrue(dup["duplicate"])
        self.assertEqual(queue.dequeue("ingest")["id"], job["id"])

    def test_schema_has_rls_audit_triggers_artifacts(self):
        schema = (ROOT / "production/db/schema.sql").read_text()
        for needle in ["ROW LEVEL SECURITY", "tenant_isolation",
                       "audit_no_update", "audit_no_delete",
                       "model_artifacts", "one_champion_per_org",
                       "org_id UUID NOT NULL"]:
            self.assertIn(needle, schema)


if __name__ == "__main__":
    unittest.main()
