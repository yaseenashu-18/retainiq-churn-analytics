"""Continuous observability: counters, latency, health."""
import time
from collections import Counter, defaultdict


class Metrics:
    def __init__(self):
        self.counters = Counter()
        self.latencies = defaultdict(list)
        self.started = time.time()

    def inc(self, name, n=1):
        self.counters[name] += n

    def observe(self, name, seconds):
        self.latencies[name].append(seconds)
        if len(self.latencies[name]) > 1000:
            self.latencies[name] = self.latencies[name][-1000:]

    def snapshot(self):
        latency = {}
        for name, values in self.latencies.items():
            ordered = sorted(values)
            latency[name] = {
                "count": len(values),
                "p50_ms": round(1000 * ordered[len(ordered) // 2], 2),
                "p95_ms": round(1000 * ordered[int(len(ordered) * 0.95)], 2),
            }
        return {"uptime_s": round(time.time() - self.started, 1),
                "counters": dict(self.counters), "latency": latency}

    def health(self, checks: dict):
        ok = all(checks.values())
        return {"status": "healthy" if ok else "degraded", "checks": checks}
