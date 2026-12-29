"""Role-based governance + immutable, hash-chained audit log."""
import hashlib
import json
import time
from pathlib import Path

ROLES = {
    "admin": {"read", "score", "train", "promote", "webhook", "audit"},
    "analyst": {"read", "score", "train", "webhook"},
    "viewer": {"read"},
    "crm_system": {"webhook"},
}


def authorize(role, action):
    if action not in ROLES.get(role, set()):
        raise PermissionError(f"role '{role}' cannot perform '{action}'")
    return True


class AuditLog:
    """Append-only JSONL where each entry hashes the previous entry,
    so tampering with history breaks verification."""

    def __init__(self, path="backend/audit.log.jsonl"):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.last_hash = "GENESIS"
        if self.path.exists() and self.path.stat().st_size:
            last = self.path.read_text().strip().splitlines()[-1]
            self.last_hash = json.loads(last)["hash"]

    def record(self, actor, action, detail=None):
        entry = {"ts": time.time(), "actor": actor, "action": action,
                 "detail": detail or {}, "prev": self.last_hash}
        payload = json.dumps(entry, sort_keys=True)
        entry["hash"] = hashlib.sha256(payload.encode()).hexdigest()
        with self.path.open("a") as f:
            f.write(json.dumps(entry) + "\n")
        self.last_hash = entry["hash"]
        return entry["hash"]

    def verify(self):
        prev = "GENESIS"
        if not self.path.exists():
            return True
        for line in self.path.read_text().strip().splitlines():
            entry = json.loads(line)
            stored = entry.pop("hash")
            if entry["prev"] != prev:
                return False
            payload = json.dumps(entry, sort_keys=True)
            if hashlib.sha256(payload.encode()).hexdigest() != stored:
                return False
            prev = stored
        return True
