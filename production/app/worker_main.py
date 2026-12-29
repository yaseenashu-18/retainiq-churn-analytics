"""Background worker: consumes Redis queues created by POST /jobs.

Job kinds: ingest, train, score_batch, webhook_out, report, alerts.
Progress/status/result are written back to the jobs table so
GET /jobs/{id} reflects execution. Failures retry with backoff and
dead-letter after 3 attempts (see cache_queue.TaskQueue).
"""
import os
import sys

import pandas as pd

from .cache_queue import OrgCache, TaskQueue, make_redis
from .db import Database
from .model_service import ModelService


class Worker:
    def __init__(self, db, queue, cache=None, artifact_root="production/artifacts"):
        self.db, self.queue, self.cache = db, queue, cache
        self.models = ModelService(db, artifact_root=artifact_root)

    def run_once(self, queue_name, timeout=1):
        job = self.queue.dequeue(queue_name, timeout=timeout)
        if not job:
            return None
        org_id, payload = job["org_id"], job["payload"]
        job_id = payload.get("job_id")
        try:
            if job_id:
                self.db.update_job(org_id, job_id, status="running",
                                   progress=10)
            result = self.dispatch(queue_name, org_id, payload)
            if job_id:
                self.db.update_job(org_id, job_id, status="completed",
                                   progress=100, result=result)
            self.db.audit(org_id, "worker", f"job_{queue_name}",
                          {"job_id": job_id, "result": result})
            return {"job": job, "result": result}
        except Exception as exc:
            outcome = self.queue.retry_or_dead_letter(job, exc)
            if job_id:
                self.db.update_job(
                    org_id, job_id,
                    status="dead_letter" if outcome == "dead_letter"
                    else "queued",
                    result={"error": str(exc)})
            return {"job": job, "error": str(exc), "outcome": outcome}

    def dispatch(self, kind, org_id, payload):
        records = payload.get("records", [])
        if kind == "ingest":
            return self.db.ingest_records(org_id, records,
                                          source="worker")
        if kind == "train":
            return self.models.train_and_register(
                org_id, pd.DataFrame(records), actor="worker")
        if kind == "score_batch":
            scored = self.models.score(org_id, records)
            self.db.save_scores(org_id, scored)
            return {"scored": len(scored)}
        if kind == "webhook_out":
            return {"queued_for_crm": payload.get("event")}
        if kind == "report":
            return self.db.overview(org_id)
        if kind == "alerts":
            from .alerts import evaluate_alerts
            return evaluate_alerts(self.db, org_id)
        raise ValueError(f"unknown job kind {kind}")

    def run_forever(self, queue_name):
        print(f"worker listening on queue:{queue_name}")
        while True:
            self.run_once(queue_name, timeout=5)


def main():
    db = Database(os.environ.get("DATABASE_URL",
                                 "sqlite:///./retainiq.db"))
    db.create_all()
    client = make_redis(os.environ.get("REDIS_URL",
                                       "redis://localhost:6379/0"))
    worker = Worker(db, TaskQueue(client), OrgCache(client))
    worker.run_forever(sys.argv[1] if len(sys.argv) > 1 else "ingest")


if __name__ == "__main__":
    main()
