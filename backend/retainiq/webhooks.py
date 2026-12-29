"""Bi-directional CRM webhooks with HMAC signatures.

Outbound: RetainIQ pushes scored customers / playbook tasks to the CRM.
Inbound: CRM pushes outcomes (contacted, offer accepted, retained,
churned) back, closing the loop for uplift training and reporting.
"""
import hashlib
import hmac
import json
import time
import urllib.request


def sign(secret: str, body: bytes) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def verify(secret: str, body: bytes, signature: str) -> bool:
    return hmac.compare_digest(sign(secret, body), signature or "")


class CRMWebhookClient:
    def __init__(self, url, secret, retries=3, timeout=10):
        self.url, self.secret = url, secret
        self.retries, self.timeout = retries, timeout

    def send(self, event, payload):
        body = json.dumps({"event": event, "ts": time.time(),
                           "data": payload}).encode()
        last_error = None
        for attempt in range(self.retries):
            request = urllib.request.Request(
                self.url, data=body, method="POST",
                headers={"Content-Type": "application/json",
                         "X-RetainIQ-Signature": sign(self.secret, body)})
            try:
                with urllib.request.urlopen(request,
                                            timeout=self.timeout) as resp:
                    return {"status": resp.status, "attempts": attempt + 1}
            except Exception as exc:  # retry with backoff
                last_error = exc
                time.sleep(0.5 * (attempt + 1))
        raise RuntimeError(f"CRM webhook failed after retries: {last_error}")


class OutcomeStore:
    """Closed-loop outcomes received from the CRM."""

    def __init__(self):
        self.events = []

    def handle(self, secret, body: bytes, signature: str):
        if not verify(secret, body, signature):
            raise PermissionError("invalid webhook signature")
        event = json.loads(body)
        if event.get("event") not in {
                "customer.contacted", "offer.accepted",
                "customer.retained", "customer.churned"}:
            raise ValueError(f"unknown CRM event: {event.get('event')}")
        self.events.append(event)
        return {"accepted": True, "event": event["event"],
                "total_outcomes": len(self.events)}
