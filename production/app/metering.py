"""Valkey usage metering with thresholds + reconciliation.

Meters: events, predictions, messages, llm_tokens, exports,
seats. 80% soft alert, 100% hard deny on billable actions
(reads/exports/deletions always allowed). In-memory fallback
with same semantics when Valkey not configured (tests/local).
"""
import time

BILLABLE = {"events", "predictions", "messages", "llm_tokens"}
ALWAYS_ALLOWED = {"read", "export", "delete"}


class Metering:
    def __init__(self, redis_client=None, limits=None):
        self.redis = redis_client
        self.limits = limits or {
            "events": 100000, "predictions": 50000,
            "messages": 10000, "llm_tokens": 1000000,
            "exports": 1000, "seats": 50}
        self.local = {}
        self.seen = set()

    def _key(self, org_id, meter):
        day = time.strftime("%Y%m%d")
        return f"meter:{org_id}:{meter}:{day}"

    def record(self, org_id, meter, amount=1, idempotency_key=None):
        if idempotency_key:
            if idempotency_key in self.seen:
                return self.usage(org_id, meter)
            self.seen.add(idempotency_key)
        key = self._key(org_id, meter)
        if self.redis:
            value = self.redis.incrby(key, amount)
            self.redis.expire(key, 172800)
        else:
            value = self.local.get(key, 0) + amount
            self.local[key] = value
        return self._status(meter, value)

    def usage(self, org_id, meter):
        key = self._key(org_id, meter)
        value = int(self.redis.get(key) or 0) if self.redis \
            else self.local.get(key, 0)
        return self._status(meter, value)

    def _status(self, meter, value):
        limit = self.limits.get(meter, 0)
        ratio = value / limit if limit else 0
        return {"meter": meter, "used": value, "limit": limit,
                "ratio": round(ratio, 4),
                "soft_alert": ratio >= 0.8,
                "hard_limit": ratio >= 1.0}

    def authorize(self, org_id, action, meter=None):
        if action in ALWAYS_ALLOWED:
            return {"allow": True, "reason": "always_allowed"}
        if meter and self.usage(org_id, meter)["hard_limit"]:
            return {"allow": False, "reason": "usage_hard_limit"}
        return {"allow": True, "reason": "within_limits"}

    def reconcile(self, db, org_id):
        summary = {meter: self.usage(org_id, meter)
                   for meter in self.limits}
        db.audit(org_id, "metering", "usage_reconciled",
                 {k: v["used"] for k, v in summary.items()})
        return summary
