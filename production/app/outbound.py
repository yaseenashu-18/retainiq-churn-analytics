"""Outbound CRM webhooks: constant-time-verifiable HMAC signing,
timestamp+nonce replay headers, exponential-backoff retries and
dead-letter handoff."""
import hashlib
import hmac
import json
import secrets
import time

import httpx

from .ssrf import validate_outbound_url


def sign(secret: str, body: bytes, timestamp: str, nonce: str) -> str:
    signed = timestamp.encode() + b"." + nonce.encode() + b"." + body
    return hmac.new(secret.encode(), signed, hashlib.sha256).hexdigest()


def verify(secret: str, body: bytes, timestamp: str, nonce: str,
           signature: str) -> bool:
    return hmac.compare_digest(sign(secret, body, timestamp, nonce),
                               signature or "")


class OutboundWebhooks:
    def __init__(self, secret_provider, http_client=None,
                 max_attempts=5, base_delay=1.0, dead_letter=None,
                 sleep=time.sleep, resolver=None):
        """secret_provider(org_id) -> per-org secret from DB/secret mgr."""
        self.secret_provider = secret_provider
        self.http = http_client or httpx.Client(timeout=10, trust_env=False)
        self.max_attempts = max_attempts
        self.base_delay = base_delay
        self.dead_letter = dead_letter
        self.sleep = sleep
        self.resolver = resolver

    def send(self, org_id, url, event, data):
        if self.resolver:
            validate_outbound_url(url, resolver=self.resolver)
        else:
            validate_outbound_url(url)  # SSRF guard
        body = json.dumps({"event": event, "data": data},
                          sort_keys=True).encode()
        secret = self.secret_provider(org_id)
        last_error = None
        for attempt in range(1, self.max_attempts + 1):
            timestamp, nonce = str(time.time()), secrets.token_hex(16)
            headers = {
                "Content-Type": "application/json",
                "X-RetainIQ-Signature": sign(secret, body, timestamp, nonce),
                "X-RetainIQ-Timestamp": timestamp,
                "X-RetainIQ-Nonce": nonce,
                "X-RetainIQ-Attempt": str(attempt),
            }
            try:
                resp = self.http.post(url, content=body, headers=headers,
                                  follow_redirects=False)
                if 200 <= resp.status_code < 300:
                    return {"delivered": True, "attempts": attempt,
                            "status": resp.status_code}
                last_error = f"HTTP {resp.status_code}"
                if resp.status_code < 500 and resp.status_code != 429:
                    break  # permanent client error, do not retry
            except Exception as exc:
                last_error = str(exc)
            if attempt < self.max_attempts:
                self.sleep(min(self.base_delay * (2 ** (attempt - 1)), 60))
        result = {"delivered": False, "attempts": attempt,
                  "error": last_error}
        if self.dead_letter:
            self.dead_letter(org_id, url, event, data, result)
        return result
