# RetainIQ Production Components

## 1. Multi-tenant auth — `app/auth.py`
Org/User/Role models, JWT validation (JWKS RS256 in production,
HS256 only for local dev), org context extraction, RBAC permission
checks, FastAPI dependency wrapper. Org ID is taken only from the
verified token.

## 2. Database — `db/schema.sql`
PostgreSQL DDL: orgs, users, roles, feature store
(`feature_events`, `feature_latest`), model versions + persisted
artifacts, scores, CRM outcomes, jobs, immutable hash-chained
`audit_log` with append function and update/delete-blocking triggers,
Row-Level Security tenant policies on every tenant table, one-champion
partial unique index, restricted app-role grants.

Apply:
```bash
psql "$OWNER_DATABASE_URL" -c "CREATE ROLE retainiq_app LOGIN PASSWORD '...' NOBYPASSRLS;"
psql "$OWNER_DATABASE_URL" -f db/schema.sql
```
Per request/transaction the API sets tenant context:
```sql
SET LOCAL app.org_id = '<org uuid from verified JWT>';
```

## 3. Async processing — `app/cache_queue.py`, `app/workers.py`
Redis org-scoped feature/score cache with TTLs, rate limiting,
idempotent task queues (`ingest`, `train`, `score_batch`,
`webhook_out`, `report`) with retry/backoff and dead-letter queue,
stateless worker entrypoints per queue.

## 4. Dashboard — `dashboard/api-client.ts`
Environment-driven config (`VITE_API_BASE_URL`, auth issuer/client,
`VITE_DEMO_MODE=false`), JWT bearer API client, signed-upload flow,
job polling. Production bundle contains no demo data and performs no
in-browser training; ingestion, scoring and CRM sync route through
the backend.

## Run locally (production-shaped)
```bash
cp .env.example .env   # fill secrets; never commit .env
docker compose up --build
# API :8000, dashboard :5173, workers ingest/train, Postgres, Redis
```

## API wiring — `app/main.py`, `app/db.py`
FastAPI service wiring auth + database + jobs + webhooks:
`GET /health`, `GET /overview`, `POST /ingest`, `POST /score`,
`POST /jobs`, `POST /webhook/crm/{org_id}`. Every authenticated route
validates the JWT, enforces RBAC, scopes all queries by the token's
org_id, sets PostgreSQL `app.org_id` for RLS, and writes audit entries.
SQLite is supported for local dev/tests only.

## Tests
```bash
.venv/bin/python -m unittest tests.test_api tests.test_production tests.test_backend
# 13 tests: API auth/RBAC, ingest/score, tenant isolation between
# orgs, job idempotency, webhook signatures, JWT/cache/queue/schema,
# backend suite
```

## Still required before live clients
Cloud provisioning (managed Postgres/Redis, object storage, gateway,
TLS/domain), IdP tenant setup, API service wiring these components
together, dashboard login UI, CI/CD, observability/alerting,
cross-tenant security tests and penetration test. See
`docs/07-Enterprise-Deployment-Roadmap.md` and
`docs/08-Gap-Analysis.md`.

## Enterprise final build
- OIDC Authorization Code + PKCE: `app/oidc.py`, endpoints
  `/auth/login`, `/auth/callback`, `/auth/refresh`, `/auth/logout`.
  State/verifier/nonce in Redis (10-min TTL); ID token RS256/JWKS,
  iss/aud/exp/nonce validated.
- Strict RS256 mode forbids HS256; DB `identities`/`user_roles`
  tables are the RBAC source of truth (token org/role claims ignored);
  unprovisioned identities rejected when RETAINIQ_STRICT_IDENTITY=1.
  Admin provisioning: `POST /admin/identities`.
- Models export native XGBoost UBJSON (`model.ubj`) + `meta.json`
  (preprocessing schema, sigmoid calibration coefficients, metrics);
  bundle SHA-256 verified on load; no pickle.
- Outbound CRM webhooks (`app/outbound.py`): HMAC-SHA256 signing with
  timestamp+nonce, exponential-backoff retries, dead-letter handoff.
- Full suite: 20 tests (17 unit/API/enterprise + 3 real
  PostgreSQL/Redis integration).
