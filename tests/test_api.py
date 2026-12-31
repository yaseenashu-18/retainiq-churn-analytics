import hashlib
import hmac
import json
import sys
import time
import unittest
from pathlib import Path

import jwt
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent / "production"))

from app.auth import JWTValidator
from app.main import create_app

SECRET = "dev-secret-at-least-32-characters-long"


def token(org="org-1", roles=("analyst",)):
    return jwt.encode(
        {"sub": "user-1", "org_id": org, "roles": list(roles),
         "iss": "https://auth.example.com/", "aud": "retainiq-api",
         "exp": int(time.time()) + 600}, SECRET, algorithm="HS256")


class ApiTests(unittest.TestCase):
    def setUp(self):
        validator = JWTValidator(
            issuer="https://auth.example.com/", audience="retainiq-api",
            hs256_secret=SECRET)
        self.client = TestClient(create_app(
            database_url="sqlite://", validator=validator,
            webhook_secret="crm-secret"))

    def headers(self, org="org-1", roles=("analyst",)):
        return {"Authorization": f"Bearer {token(org, roles)}"}

    def test_auth_required_and_rbac(self):
        self.assertEqual(self.client.get("/overview").status_code, 401)
        viewer = self.headers(roles=("viewer",))
        self.assertEqual(self.client.get(
            "/overview", headers=viewer).status_code, 200)
        self.assertEqual(self.client.post(
            "/ingest", headers=viewer,
            json={"records": []}).status_code, 403)

    def test_ingest_score_and_tenant_isolation(self):
        records = [{"customerID": "C1", "Contract": "Month-to-month",
                    "tenure": 2, "MonthlyCharges": 90,
                    "TechSupport": "No",
                    "PaymentMethod": "Electronic check"}]
        r = self.client.post("/ingest", headers=self.headers(),
                             json={"records": records})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["entities"], 1)
        # train real calibrated model first (synthetic labelled set)
        import random
        rng = random.Random(1)
        train_records = []
        for i in range(400):
            contract = rng.choice(["Month-to-month", "Two year"])
            tenure = rng.randint(0, 60)
            churn = rng.random() < (0.75 if contract == "Month-to-month"
                                    and tenure < 12 else 0.12)
            train_records.append({
                "customerID": f"T{i}", "Contract": contract,
                "tenure": tenure, "MonthlyCharges": rng.randint(25, 110),
                "TechSupport": rng.choice(["Yes", "No"]),
                "PaymentMethod": rng.choice(
                    ["Electronic check", "Credit card (automatic)"]),
                "Churn": "Yes" if churn else "No"})
        r = self.client.post("/train", headers=self.headers(),
                             json={"records": train_records})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIn("roc_auc", r.json()["metrics"])
        r = self.client.post("/score", headers=self.headers(),
                             json={"records": records})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIn(r.json()["results"][0]["band"],
                      ["High", "Medium", "Low"])
        self.assertTrue(r.json()["results"][0]["reasons"])
        mine = self.client.get("/overview",
                               headers=self.headers()).json()
        other = self.client.get(
            "/overview", headers=self.headers(org="org-2")).json()
        self.assertGreaterEqual(mine["customers"], 1)
        self.assertEqual(other["customers"], 0)
        self.assertEqual(other["scores"], 0)

    def test_job_idempotency_and_webhook_signature(self):
        body = {"kind": "train", "payload": {}, "idempotency_key": "k1"}
        first = self.client.post("/jobs", headers=self.headers(),
                                 json=body).json()
        second = self.client.post("/jobs", headers=self.headers(),
                                  json=body).json()
        self.assertEqual(first["id"], second["id"])
        self.assertTrue(second["duplicate"])
        payload = json.dumps({"event": "customer.retained"}).encode()
        ts, nonce = str(time.time()), "nonce-1"
        signed = ts.encode() + b"." + nonce.encode() + b"." + payload
        sig = hmac.new(b"crm-secret", signed, hashlib.sha256).hexdigest()
        headers = {"x-retainiq-signature": sig,
                   "x-retainiq-timestamp": ts, "x-retainiq-nonce": nonce}
        ok = self.client.post("/webhook/crm/org-1", content=payload,
                              headers=headers)
        self.assertEqual(ok.status_code, 200)
        replay = self.client.post("/webhook/crm/org-1", content=payload,
                                  headers=headers)
        self.assertEqual(replay.status_code, 409)
        bad = self.client.post(
            "/webhook/crm/org-1", content=payload,
            headers={**headers, "x-retainiq-signature": "bad",
                     "x-retainiq-nonce": "nonce-2"})
        self.assertEqual(bad.status_code, 403)


if __name__ == "__main__":
    unittest.main()
