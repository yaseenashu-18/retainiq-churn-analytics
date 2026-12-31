# RetainAI Code-Verified Audit — 29 Dec 2026

Method: inspected actual files/routes/tests; ran full suite:
46 tests, 43 passed, 3 skipped (PostgreSQL/Redis integration,
env-gated). 35 API routes in production/app/main.py.

## 1. Architecture
```
CSV upload / POST /events / CRM webhook
        |
        v
semantic.py mapping + data_quality.py validation
        |
        v
feature_events (PostgreSQL, RLS, point-in-time)  <- db.py
        |
        +--> worker_main.py (Valkey queue) --> train (model_service.py
        |    calibrated XGBoost UBJSON + meta.json, SHA-256 manifest,
        |    Garage S3 or local artifacts)
        +--> mlops.py drift PSI / performance triggers / gate
        +--> continuous_training.py locked baseline, CT policy
        |
        v
POST /mlops/predict (predict.py): verified champion -> calibrated
probability -> SHAP drivers -> treatment.py action routing
        |
        +--> dashboard/index.html (Lexend UI, sidebar/mobile tabs)
        +--> /export CSV/JSON, /report/monthly, outreach adapters,
             outbound HMAC webhooks, audit_log (hash-chained)
Auth: Keycloak OIDC PKCE (oidc.py) -> RS256 JWT (auth.py) ->
DB identity/RBAC -> RLS org context. Caddy TLS edge; only
80/443 published in docker-compose.yml.
```
Module map: production/app (26 modules), production/dashboard,
production/db/schema.sql (210 lines), backend/retainiq (local ML
library), src/01-09 analysis/training scripts, tests/ (12 files).

## 2. Implemented inventory
### Data & Onboarding
- Semantic mapping RFM/engagement + INR normalization:
  production/app/semantic.py; POST /mapping/preview. Tested.
- Mapping wizard previews + quality report (blocking vs warnings):
  data_quality.py; POST /onboarding/mapping. Tested.
- CSV/batch ingest + real-time events + anomaly filter:
  events.py, anomaly.py; POST /ingest, /events. Tested.
### ML & MLOps
- Calibrated XGBoost UBJSON, SHAP, SHA-256 manifest, S3/local:
  model_service.py, storage.py; POST /train, /score. Tested.
- Uplift T-Learner + treatment recommender: backend models.py,
  treatment.py; POST /recommendations. Tested.
- Drift PSI, performance triggers, champion-challenger gate:
  mlops.py; POST /mlops/drift|trigger|gate. Tested.
- Locked baseline + CT policy: continuous_training.py,
  src/08_baseline_training.py, reports/baseline-manifest.json
  (206,146 rows, AUC 0.8419, ECE 0.0091). Tested.
- Anomaly/NLP large training: src/09, reports/
  anomaly-nlp-training.json. Executed, not unit-tested end-to-end.
### Inference & Action Routing
- POST /mlops/predict: predict.py — validated payload, verified
  champion, calibrated probability, SHAP, action/priority,
  audit without PII. Tested incl. missing features/no champion.
- Outreach Twilio/Vonage/WAHA-Evolution/SMTP/tel-mailto:
  outreach.py; POST /customers/{id}/contact, mandatory
  root-cause, NLP theme tagging (feedback_cluster.py). Tested
  (adapters not live-tested against providers).
- Orchestration state machine + SLA + CRM callback:
  orchestration.py; POST /crm/callback. Tested in-memory state.
- Conversational SHAP: intelligence.py; POST /ask, PII masking,
  Gemini/Groq presets, template fallback. Tested.
### Auth, Security, Multi-Tenancy
- OIDC PKCE, strict RS256/JWKS, DB identity RBAC, refresh cookie
  + reuse rejection: oidc.py, auth.py, main.py /auth/*. Tested
  with stub IdP; live Keycloak not yet booted.
- PostgreSQL RLS + restricted role + audit triggers:
  db/schema.sql, db.py. Integration-tested earlier vs real
  PostgreSQL 18.6 (3 tests, skipped without env now).
- Encrypted org secrets, SSRF guard, HMAC webhooks + nonce
  replay: secrets_store.py, ssrf.py, outbound.py. Tested.
### Frontend
- production/dashboard/index.html (3,086 lines): approved design,
  all pages, login redirect, session refresh, Phase2 wiring
  (mapping/report/export/delete), 7 fetch calls. PARTIAL: most
  page state is still hardcoded sample data (Acme Telecom/Priya
  Nair/customers/playbooks/team/audit in JS state); only
  auth/me/overview + Phase2 calls hit the API. Pages do not yet
  render live /customers/priority, /segments, /playbooks,
  /team, /audit, /models responses.
- dashboard/retainai-app.html: standalone dynamic CSV demo app
  (browser training) — demo, not production frontend.
### Reporting & Governance
- Monthly report, export CSV/JSON, typed deletion:
  reporting_export.py; GET /report/monthly, /export,
  POST /workspace/delete. Tested.
- Audit endpoints /audit, hash-chained audit_log. Tested.
### Tests
46 total: 43 pass, 3 skipped (test_postgres_redis env-gated).
No CI configuration (.github absent).

## 3. Gap analysis
### Production-complete & tested (code level)
API routes, auth logic, RLS schema, model service, predict,
MLOps gate/drift/triggers, data quality, export/deletion,
webhook security, CT policy.
### Partial / stubbed
- Dashboard live-data rendering (hardcoded state dominates).
- Orchestration Intervention state in-memory only; no DB table.
- Outreach/LLM/CRM adapters: code-complete, zero live provider
  verification; LLM template fallback is the tested path.
- Object storage: Garage config present, never booted; local
  artifact fallback is what tests exercise. A stray
  production/artifacts/org-1/model-v1.pkl exists locally
  (gitignored) despite no-pickle policy for serving.
- Workers/cache_queue: Valkey code present; integration tests
  skipped without live services.
- backend/retainiq/api.py deprecated X-Role prototype remains.
- docs/12 ReBAC/OPA/macaroon/enclave/agent/metering: SPEC ONLY,
  no code.
### Not built yet (sellable enterprise SaaS)
- Live deployment: compose stack never booted (no host/DNS/
  .env), Keycloak realm placeholders, Garage init unverified.
- DB migrations tooling (schema.sql only, no Alembic/versioning).
- CI/CD, image digest pinning, SBOM, dependency pinning.
- Billing/plans, onboarding self-serve signup, email invites.
- Automated alerts (email/Slack) on drift/SLA/high-risk.
- Real CRM connectors (Salesforce/Zendesk OAuth apps).
- Penetration test, load test, backup restore test.
- Power BI .pbix (guide only).

## 4. Top 5 upgrades
1. Boot + verify live stack (BLOCKER): host/DNS/.env, compose up,
   Keycloak/Garage init, LAUNCH.md checklist end-to-end.
   Files: production/docker-compose.yml, LAUNCH.md, realm json.
2. Dashboard live-data binding (BLOCKER): replace hardcoded JS
   state with API responses per page; empty states.
   File: production/dashboard/index.html (+ api-client.ts).
3. Persist orchestration + alerts (BLOCKER for retention loop):
   interventions table + SLA worker + email/WhatsApp alerts.
   Files: orchestration.py, db.py, schema.sql, worker_main.py.
4. CI/CD + migrations (BLOCKER for safe releases): GitHub
   Actions tests, Alembic migrations, pinned deps/digests.
   Files: .github/workflows, production/db/, requirements.txt.
5. Provider verification + pen test (post-launch hardening,
   pre-enterprise): live Twilio/WAHA/SMTP/LLM/CRM sandbox tests,
   auth rate limiting, DNS-rebinding IP pinning, pen test.
   Files: outreach.py, intelligence.py, ssrf.py, main.py.
