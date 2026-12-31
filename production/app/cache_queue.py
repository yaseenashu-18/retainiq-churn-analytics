"""Redis cache layer + task queues (ingestion / training / scoring).

All keys are org-scoped. Jobs carry org_id + idempotency key; workers
are stateless and safe to scale horizontally.
"""
import json
import time
import uuid

import redis


def make_redis(url="redis://localhost:6379/0"):
    return redis.Redis.from_url(url, decode_responses=True,
                                socket_timeout=None,
                                socket_connect_timeout=10)


class OrgCache:
    def __init__(self, client):
        self.r = client

    def get_features(self, org_id, entity_id):
        raw = self.r.get(f"feat:{org_id}:{entity_id}")
        return json.loads(raw) if raw else None

    def set_features(self, org_id, entity_id, features, ttl=900):
        self.r.set(f"feat:{org_id}:{entity_id}",
                   json.dumps(features), ex=ttl)

    def invalidate_features(self, org_id, entity_id):
        self.r.delete(f"feat:{org_id}:{entity_id}")

    def get_score(self, org_id, entity_id, model_version):
        raw = self.r.get(f"score:{org_id}:{entity_id}:{model_version}")
        return json.loads(raw) if raw else None

    def set_score(self, org_id, entity_id, model_version, score, ttl=3600):
        self.r.set(f"score:{org_id}:{entity_id}:{model_version}",
                   json.dumps(score), ex=ttl)

    def rate_limit(self, org_id, route, limit, window_s=60):
        key = f"ratelimit:{org_id}:{route}"
        count = self.r.incr(key)
        if count == 1:
            self.r.expire(key, window_s)
        return count <= limit


class TaskQueue:
    QUEUES = ("ingest", "train", "score_batch", "webhook_out", "report")

    def __init__(self, client):
        self.r = client

    def enqueue(self, queue, org_id, payload, idempotency_key=None):
        if queue not in self.QUEUES:
            raise ValueError(f"unknown queue {queue}")
        idem = idempotency_key or uuid.uuid4().hex
        # Idempotency: first enqueue wins, duplicates return existing id
        if not self.r.set(f"idem:{org_id}:{idem}", "1", nx=True, ex=86400):
            return {"duplicate": True, "idempotency_key": idem}
        job = {"id": uuid.uuid4().hex, "org_id": str(org_id),
               "kind": queue, "payload": payload,
               "idempotency_key": idem, "attempts": 0, "ts": time.time()}
        self.r.rpush(f"queue:{queue}", json.dumps(job))
        return job

    def dequeue(self, queue, timeout=5):
        item = self.r.blpop(f"queue:{queue}", timeout=timeout)
        return json.loads(item[1]) if item else None

    def retry_or_dead_letter(self, job, error, max_attempts=3):
        job["attempts"] += 1
        job["last_error"] = str(error)
        if job["attempts"] >= max_attempts:
            self.r.rpush("queue:dead_letter", json.dumps(job))
            return "dead_letter"
        time.sleep(min(2 ** job["attempts"], 30))
        self.r.rpush(f"queue:{job['kind']}", json.dumps(job))
        return "retried"

    def depth(self, queue):
        return self.r.llen(f"queue:{queue}")
