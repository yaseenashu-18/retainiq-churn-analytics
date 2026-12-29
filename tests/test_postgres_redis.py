"""Integration tests against REAL PostgreSQL + Redis.

Run with:
  TEST_DATABASE_URL=postgresql://retainiq_app:...@localhost/retainiq \
  TEST_OWNER_URL=postgresql://owner:...@localhost/retainiq \
  TEST_REDIS_URL=redis://localhost:6379/15 \
  .venv/bin/python -m unittest tests.test_postgres_redis -v
Skipped when env vars are absent (unit suite stays SQLite-based).
"""
import os
import sys
import unittest
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "production"))

APP_URL = os.environ.get("TEST_DATABASE_URL")
OWNER_URL = os.environ.get("TEST_OWNER_URL")
REDIS_URL = os.environ.get("TEST_REDIS_URL")


@unittest.skipUnless(APP_URL and OWNER_URL and REDIS_URL,
                     "set TEST_DATABASE_URL/TEST_OWNER_URL/TEST_REDIS_URL")
class PostgresRedisTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import redis as redis_lib
        from sqlalchemy import create_engine, text
        cls.owner = create_engine(OWNER_URL)
        cls.app = create_engine(APP_URL)
        cls.redis = redis_lib.Redis.from_url(REDIS_URL,
                                             decode_responses=True)
        cls.org1, cls.org2 = str(uuid.uuid4()), str(uuid.uuid4())
        with cls.owner.begin() as c:
            for org in (cls.org1, cls.org2):
                c.execute(text(
                    "INSERT INTO orgs(id,name) VALUES (:id,'test') "
                    "ON CONFLICT DO NOTHING"), {"id": org})

    def _as_org(self, org, sql, params=None):
        from sqlalchemy import text
        with self.app.begin() as c:
            c.execute(text("SELECT set_config('app.org_id', :org, true)"), {"org": org})
            return c.execute(text(sql), params or {})

    def test_rls_cross_org_isolation(self):
        self._as_org(self.org1,
                     "INSERT INTO feature_events(org_id,entity_id,feature,"
                     "value) VALUES (:o,'C1','tenure','5'::jsonb)",
                     {"o": self.org1})
        seen_own = self._as_org(
            self.org1, "SELECT count(*) FROM feature_events").scalar()
        seen_other = self._as_org(
            self.org2, "SELECT count(*) FROM feature_events").scalar()
        self.assertGreaterEqual(seen_own, 1)
        self.assertEqual(seen_other, 0)

    def test_audit_append_only_and_chain(self):
        from sqlalchemy import text
        with self.app.begin() as c:
            c.execute(text("SELECT set_config('app.org_id', :org, true)"),
                      {"org": self.org1})
            c.execute(text(
                "SELECT audit_append(:o,'tester','check','{}'::jsonb)"),
                {"o": self.org1})
        with self.assertRaises(Exception):
            self._as_org(self.org1,
                         "UPDATE audit_log SET action='tamper'")
        with self.assertRaises(Exception):
            self._as_org(self.org1, "DELETE FROM audit_log")

    def test_redis_cache_queue_and_worker(self):
        from app.cache_queue import OrgCache, TaskQueue
        from app.db import Database
        from app.worker_main import Worker
        cache, queue = OrgCache(self.redis), TaskQueue(self.redis)
        cache.set_features(self.org1, "C1", {"tenure": 5})
        self.assertEqual(cache.get_features(self.org1, "C1")["tenure"], 5)
        self.assertIsNone(cache.get_features(self.org2, "C1"))
        db = Database(APP_URL)
        job = db.enqueue_job(self.org1, "ingest", {}, "itest-1")
        queue.enqueue("ingest", self.org1,
                      {"job_id": job["id"], "records": [
                          {"customerID": "W1", "tenure": 3}]},
                      idempotency_key="itest-1")
        result = Worker(db, queue, cache).run_once("ingest", timeout=2)
        self.assertIsNotNone(result)
        status = db.get_job(self.org1, job["id"])
        self.assertEqual(status["status"], "completed")
        self.assertEqual(status["progress"], 100)


if __name__ == "__main__":
    unittest.main()
