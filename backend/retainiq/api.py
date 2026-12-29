"""DEPRECATED prototype API — NOT part of the production stack.
Production entrypoint is production/app/main.py (OIDC RS256/JWKS,
DB identity RBAC). Do not deploy this module.
"""
"""HTTP API (stdlib only): health, metrics, score, CRM webhook.

Auth model for this layer: X-Role header checked against RBAC rules;
every action is written to the immutable audit log. Production adds
OAuth/JWT in front of the same checks.
"""
import json
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import pandas as pd

from .governance import authorize
from .webhooks import OutcomeStore


def make_handler(pipeline, webhook_secret):
    outcomes = OutcomeStore()

    class Handler(BaseHTTPRequestHandler):
        def _send(self, code, payload):
            body = json.dumps(payload).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            role = self.headers.get("X-Role", "viewer")
            try:
                authorize(role, "read")
                if self.path == "/health":
                    self._send(200, pipeline.metrics.health({
                        "feature_store": True,
                        "champion_model": pipeline.champion_model is not None,
                        "audit_chain": pipeline.audit.verify(),
                    }))
                elif self.path == "/metrics":
                    self._send(200, pipeline.metrics.snapshot())
                else:
                    self._send(404, {"error": "not found"})
            except PermissionError as exc:
                self._send(403, {"error": str(exc)})

        def do_POST(self):
            role = self.headers.get("X-Role", "viewer")
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length)
            started = time.time()
            try:
                if self.path == "/score":
                    authorize(role, "score")
                    records = json.loads(body)["records"]
                    prob = pipeline.score(pd.DataFrame(records), actor=role)
                    pipeline.metrics.observe("score", time.time() - started)
                    self._send(200, {"probabilities":
                                     [round(float(p), 4) for p in prob]})
                elif self.path == "/webhook/crm":
                    authorize(role, "webhook")
                    result = outcomes.handle(
                        webhook_secret, body,
                        self.headers.get("X-RetainIQ-Signature", ""))
                    pipeline.audit.record(role, "crm_outcome", result)
                    pipeline.metrics.inc("crm_outcomes")
                    self._send(200, result)
                else:
                    self._send(404, {"error": "not found"})
            except PermissionError as exc:
                self._send(403, {"error": str(exc)})
            except Exception as exc:
                self._send(400, {"error": str(exc)})

        def log_message(self, *args):
            pass

    return Handler


def serve(pipeline, webhook_secret, host="127.0.0.1", port=8765):
    server = HTTPServer((host, port), make_handler(pipeline, webhook_secret))
    print(f"RetainIQ API on http://{host}:{port}")
    server.serve_forever()
