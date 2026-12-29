"""Macaroon edge tokens: attenuating caveats, per-org HMAC keys,
<=15-min TTL, MFA discharge for destructive actions.
"""
import base64
import hashlib
import hmac
import json
import os
import time


def _key(org_id):
    master = os.environ.get("MACAROON_MASTER_KEY", "dev-only-change-me")
    return hmac.new(master.encode(), str(org_id).encode(),
                    hashlib.sha256).digest()


def mint(org_id, action, ttl_seconds=900, caveats=None):
    ttl_seconds = min(ttl_seconds, 900)
    identifier = {"org": str(org_id), "action": action,
                  "exp": int(time.time()) + ttl_seconds,
                  "caveats": caveats or []}
    payload = base64.urlsafe_b64encode(
        json.dumps(identifier).encode()).decode()
    signature = hmac.new(_key(org_id), payload.encode(),
                         hashlib.sha256).hexdigest()
    return f"{payload}.{signature}"


def verify(token, org_id, action, context=None):
    context = context or {}
    try:
        payload, signature = token.rsplit(".", 1)
        expected = hmac.new(_key(org_id), payload.encode(),
                            hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            return {"valid": False, "reason": "bad_signature"}
        identifier = json.loads(
            base64.urlsafe_b64decode(payload.encode()))
    except Exception:
        return {"valid": False, "reason": "malformed"}
    if identifier["org"] != str(org_id):
        return {"valid": False, "reason": "org_mismatch"}
    if identifier["action"] != action:
        return {"valid": False, "reason": "action_mismatch"}
    if identifier["exp"] < time.time():
        return {"valid": False, "reason": "expired"}
    for caveat in identifier.get("caveats", []):
        key, _, value = caveat.partition("=")
        if key == "max_records" and \
                context.get("records", 0) > int(value):
            return {"valid": False, "reason": "caveat_max_records"}
        if key == "mfa" and value == "required" \
                and not context.get("mfa"):
            return {"valid": False, "reason": "mfa_discharge_required"}
        if key not in ("max_records", "mfa", "ip_cidr"):
            return {"valid": False, "reason": "unknown_caveat"}
    return {"valid": True, "identifier": identifier}
