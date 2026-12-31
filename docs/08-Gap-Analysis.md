# RetainAI — Gap Analysis: Active Code vs Target Architecture

**Date:** 29 Dec 2026 · **Method:** direct inspection of
`backend/retainiq/`, `dashboard/`, `src/`, `tests/` against
`docs/07-Enterprise-Deployment-Roadmap.md`. Backend tests: 6 passing.

## Summary verdict
The ML/product logic layer is real and tested. The cloud
infrastructure layer does not exist yet: no PostgreSQL, no Redis,
no JWT/OIDC, no org_id anywhere in code, no deployment configuration.
Nothing in the current code can serve two clients safely. The gaps
below are structural, not cosmetic.

---

## 1. Managed PostgreSQL with RLS and audit triggers

### Fully implemented (local equivalents)
- Feature store event model with point-in-time retrieval
  (`feature_store.py`, SQLite) — schema concept transfers directly.
- Hash-chained immutable audit log with verification
  (`governance.py`, JSONL file).
- Model registry with champion/shadow/promotion rules
  (`registry.py`, JSON file).
- Calibrated model, uplift, drift PSI, SHAP reporting, CRM webhook
  HMAC logic — storage-agnostic, reusable as-is.

### Missing structural components
- No PostgreSQL anywhere: no driver (psycopg/SQLAlchemy), no
  connection pooling, no migrations (Alembic/Flyway), no schema DDL.
- No `org_id` column in any table or code path; feature store,
  registry and audit log are single-tenant by construction.
- No Row-Level Security policies, no `SET LOCAL app.org_id`
  transaction context, no restricted DB roles.
- Audit log is a local file: no DB append-only enforcement, no
  update/delete trigger, no per-org sequence, no WORM anchoring,
  concurrent writers can corrupt/race the chain.
- Registry is a JSON file: no concurrent-write safety, no model
  artifact storage (models live only in process memory; restart
  loses the champion model).
- No backups, PITR, encryption-at-rest config, or private networking
  (no cloud account/resources provisioned at all).

### Exact blockers
1. Choose cloud + provision managed PostgreSQL; create schemas,
   roles (app role without BYPASSRLS), RLS policies.
2. Add `org_id` to every table, key, index and code path; thread org
   context from auth through pipeline, store, registry, audit.
3. Replace file-based registry/audit with DB tables + triggers;
   serialize audit appends per org (advisory lock or sequence).
4. Persist model artifacts to object storage with versioned URIs;
   load champion on service start.
5. Migration tooling + SQLite→Postgres data migration with
   checksum/audit-chain validation.

## 2. Redis caching and job queues

### Fully implemented
- Nothing Redis-specific. In-process metrics counters and synchronous
  pipeline execution only.

### Missing structural components
- No Redis client, cache layer, TTL/invalidation logic, or
  org-scoped key scheme.
- No job queue: ingestion/training/scoring/webhooks run synchronously
  in the request/process; no workers, retries at queue level,
  dead-letter handling, idempotency keys, or progress reporting.
- No session/revocation store, no rate limiting.
- API is stdlib `http.server`, single process, no TLS, no
  concurrency model suitable for production traffic.

### Exact blockers
1. Provision managed Redis (TLS/AUTH, persistence); add client +
   cache-aside layer for features/scores with org-scoped keys.
2. Introduce queue + worker processes (Celery/RQ/BullMQ pattern):
   ingest, train, score_batch, webhook_out, report jobs with
   idempotency and DLQ.
3. Replace/augment API server with production ASGI/WSGI behind a
   gateway; add request ids, structured logging, timeouts.
4. Rate limiting and session revocation backed by Redis.

## 3. Multi-tenant auth (JWT/OIDC)

### Fully implemented
- RBAC role matrix and `authorize()` checks (`governance.py`).
- API checks an `X-Role` header per route; webhook HMAC verification.

### Missing structural components
- **Critical:** `X-Role` is client-supplied and unauthenticated —
  anyone can send `X-Role: admin`. This is a placeholder, not auth.
- No IdP, no OIDC flow, no JWT validation (signature/iss/aud/exp),
  no JWKS handling, no refresh-token rotation/revocation.
- No users/orgs/workspaces model, no org provisioning, no invites,
  no MFA, no gateway injecting trusted org context.
- Dashboard has no login, no token handling, embeds demo data and
  trains in-browser; no environment-variable configuration
  (`VITE_API_BASE_URL` etc. do not exist in code).
- No cross-tenant isolation tests (nothing to test yet).
- Secrets handling: webhook secret passed as a function argument;
  no secret manager, rotation, or per-org webhook secrets.

### Exact blockers
1. Choose IdP; implement OIDC login, JWT validation at gateway,
   claims (`sub`, `org_id`, `role`), refresh rotation + revocation.
2. Build org/user/workspace model and provisioning flow.
3. Thread verified org context into every service, query, cache key,
   queue job, storage prefix and audit entry.
4. Dashboard: login flow, token storage/refresh, env-based API URL,
   demo mode removed from production build, all ingestion/scoring/
   webhooks routed through backend APIs.
5. Cross-tenant security test suite in CI; penetration test before
   first external client.

## 4. Cross-cutting gaps
- No deployment artifacts: no Dockerfile, IaC (Terraform), CI/CD,
  environments (dev/staging/prod), TLS/domain, CDN.
- No object storage for uploads/artifacts/exports.
- Observability is in-process counters only: no OpenTelemetry,
  Prometheus, log aggregation, alerting, or dashboards.
- No data-retention/deletion/export jobs per org; no compliance
  evidence (SOC 2/GDPR) — required before enterprise sales.
- GitHub repo not yet created (connector cannot create repos);
  code currently exists only in this workspace.

## Priority order to unblock
1. **Auth + org model first** — every other layer depends on org_id.
2. **PostgreSQL + RLS + audit triggers** with org-scoped schema.
3. **Redis cache + queue + workers**; move training/ingestion async.
4. **Dashboard cutover** to production API, demo mode off.
5. **Deployment/observability/security testing**, then pilot org.

Estimated effort remains the roadmap's 6–10 weeks for one engineer;
the ML logic reuse saves model work, but infrastructure is greenfield.
