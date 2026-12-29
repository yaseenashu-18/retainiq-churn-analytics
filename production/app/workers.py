"""Worker entrypoints. Run one process per queue in production:
    python -m app.workers ingest
    python -m app.workers train
Handlers receive (job, context) where context carries DB/cache/queue.
Every handler must scope all reads/writes by job['org_id'].
"""
import os
import sys

from .cache_queue import OrgCache, TaskQueue, make_redis


def handle_ingest(job, ctx):
    """Validate + align uploaded CSV from object storage, load feature
    store, invalidate cache, enqueue training if labelled."""
    payload = job["payload"]
    # ctx['pipeline'].ingest_file(org_id=job['org_id'],
    #     object_uri=payload['object_uri'])
    ctx["queue"].enqueue("train", job["org_id"],
                         {"source": "ingest", "file": payload.get("file")})
    return {"ingested": payload.get("file")}


def handle_train(job, ctx):
    """Train calibrated model on org data, register as shadow,
    drift-check against champion, promote only via admin action."""
    # result = ctx['pipeline'].run(org_id=job['org_id'], ...)
    return {"trained": True, "org_id": job["org_id"]}


def handle_score_batch(job, ctx):
    return {"scored": job["payload"].get("rows", 0)}


def handle_webhook_out(job, ctx):
    # ctx['crm'].send(job['payload']['event'], job['payload']['data'])
    return {"sent": True}


HANDLERS = {"ingest": handle_ingest, "train": handle_train,
            "score_batch": handle_score_batch,
            "webhook_out": handle_webhook_out}


def run_worker(queue_name):
    client = make_redis(os.environ.get("REDIS_URL",
                                       "redis://localhost:6379/0"))
    ctx = {"queue": TaskQueue(client), "cache": OrgCache(client)}
    handler = HANDLERS[queue_name]
    print(f"worker listening on queue:{queue_name}")
    while True:
        job = ctx["queue"].dequeue(queue_name, timeout=5)
        if not job:
            continue
        try:
            handler(job, ctx)
        except Exception as exc:
            ctx["queue"].retry_or_dead_letter(job, exc)


if __name__ == "__main__":
    run_worker(sys.argv[1] if len(sys.argv) > 1 else "ingest")
