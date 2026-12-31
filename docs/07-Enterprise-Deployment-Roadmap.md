# RetainAI — Three-Phase Enterprise Deployment Roadmap

**Goal:** transition the local ML retention platform (SQLite feature
store, browser demo dashboard, silent in-browser training) to a live,
cloud-native, multi-tenant architecture without changing product
behaviour for clients.

**Target architecture**

```
Client browser ──HTTPS──> CDN / static dashboard
                              │  (JWT access token)
                              ▼
                        API Gateway (OIDC/JWT validation,
                        injects org_id + role, rate limits)
                              │
              ┌───────────────┼────────────────┐
              ▼               ▼                ▼
        Ingestion API    Scoring API     Webhook API
              │               │                │
              ▼               ▼                ▼
        Job queue (Redis)  Model service   Outcome store
              │           (champion/shadow)   │
              ▼               │                ▼
        Training workers ─────┴──> PostgreSQL (RLS per org)
                              │    Feature store tables
                              ▼    Audit chain table
                        Redis cache (features, scores, sessions)
CRM (HubSpot/Salesforce/Zoho) <── signed webhooks ──> Webhook API
Observability: OpenTelemetry traces, Prometheus metrics, structured
logs, alerting on drift, latency, error rate and audit verification.
```

---

## Phase 1 — Database and Cache

### 1.1 Managed PostgreSQL
- Provision managed PostgreSQL (RDS / Cloud SQL / Azure Flexible
  Server), Multi-AZ, automated backups + point-in-time recovery,
  encryption at rest (KMS) and TLS in transit, private subnet only.
- Separate databases/schemas: `app` (orgs, users, workspaces),
  `features` (feature store), `models` (registry), `audit`.
- Core tables:
  - `orgs(id, name, plan, created_at)`
  - `users(id, org_id, email, role, status)`
  - `feature_events(org_id, entity_id, feature, value JSONB,
    event_time, source, PRIMARY KEY(org_id, entity_id, feature,
    event_time))` with index on `(org_id, entity_id, event_time DESC)`
  - `feature_latest(org_id, entity_id, feature, value JSONB,
    event_time)` materialized view / maintained table for online reads
  - `model_versions(org_id, version, status, metrics JSONB,
    artifact_uri, created_at)` — status: shadow/champion/archived
  - `scores(org_id, entity_id, model_version, probability, band,
    reasons JSONB, scored_at)`
  - `crm_outcomes(org_id, entity_id, event, payload JSONB, received_at)`
  - `audit_log(org_id, seq, ts, actor, action, detail JSONB, prev_hash,
    hash)` — append-only

### 1.2 Audit-chain security in PostgreSQL
- Keep the existing hash-chain rule: `hash = SHA256(prev_hash ||
  canonical_json(entry))`, `seq` strictly increasing per org.
- Enforce append-only at the database level: application role gets
  `INSERT, SELECT` on `audit_log`, never `UPDATE/DELETE`; a trigger
  rejects updates/deletes; nightly job verifies the full chain and
  alerts on mismatch; periodic anchor hash exported to WORM/object
  storage with retention lock.
- Audit every train, promote, score batch, export, webhook and
  permission change with actor, org, IP and request id.

### 1.3 Migration from SQLite
1. Freeze schema changes; export SQLite feature events, registry and
   audit log to CSV/JSONL with checksums.
2. Load into PostgreSQL staging tables; validate row counts, entity
   counts and audit-chain verification before cutover.
3. Dual-write period: pipeline writes to both stores; reads compare
   latest-feature materialization for a sample of entities.
4. Cut over reads, then writes; keep SQLite snapshot read-only for
   rollback for one release cycle.
5. Migration tooling: Alembic/Flyway versioned migrations in CI;
   every migration reviewed, backward-compatible first (expand →
   migrate → contract).

### 1.4 Redis cache and job queue
- Managed Redis (ElastiCache / Memorystore), TLS + AUTH, private
  subnet, persistence enabled for queue durability.
- Cache keys (all org-scoped):
  - `feat:{org_id}:{entity_id}` → latest feature JSON, TTL 15 min,
    invalidated on ingest
  - `score:{org_id}:{entity_id}:{model_version}` → probability/band,
    TTL 1 h
  - `session:{user_id}` → refresh-token family / revocation list
  - `ratelimit:{org_id}:{route}` → token bucket counters
- Job queue (Redis Streams or BullMQ/Celery on Redis):
  queues `ingest`, `train`, `score_batch`, `webhook_out`, `report`;
  each job carries `org_id`, idempotency key, attempt count;
  dead-letter queue after 3 retries with exponential backoff;
  workers are stateless and horizontally scalable.
- Acceptance: p95 online feature read < 20 ms from cache; ingestion
  of 100k rows completes as background job with progress events;
  no job runs twice for the same idempotency key.

---

## Phase 2 — Authentication and Multi-Tenancy

### 2.1 Identity: OIDC + JWT
- Use a managed IdP (Auth0 / Clerk / Cognito / Keycloak): OIDC login,
  MFA, passwordless/social options, email verification.
- Access token: short-lived JWT (15 min) with claims
  `sub` (user id), `org_id`, `role` (admin/analyst/viewer),
  `scope`, `exp`, `iss`, `aud`.
- Refresh tokens rotate on every use; reuse detection revokes the
  token family (stored in Redis).
- Service-to-service calls (workers, CRM webhooks) use separate
  credentials: mTLS or signed service tokens; webhooks keep
  HMAC-SHA256 signatures with per-org secrets and replay window
  (timestamp tolerance 5 min + nonce cache in Redis).

### 2.2 Gateway-level auth
- API Gateway (AWS API Gateway / Kong / NGINX + auth plugin) validates
  JWT signature against IdP JWKS, checks expiry/audience, applies
  per-org rate limits, then injects trusted headers downstream:
  `X-Org-Id`, `X-User-Id`, `X-Role`, `X-Request-Id`.
- Backend services never trust client-supplied org ids; they read
  org context only from gateway-injected headers / verified claims.
- RBAC enforced twice: gateway route scopes (e.g. `train` requires
  analyst+, `promote` requires admin) and service-level checks using
  the existing role matrix.

### 2.3 Strict tenant isolation at the database level
- Every tenant table carries `org_id NOT NULL`.
- PostgreSQL Row-Level Security enabled on all tenant tables:
  `CREATE POLICY tenant_isolation ON feature_events
   USING (org_id = current_setting('app.org_id')::uuid);`
  Application sets `SET LOCAL app.org_id` per transaction from the
  verified token; the DB role cannot bypass RLS (no BYPASSRLS,
  not table owner).
- Composite indexes always lead with `org_id`; unique constraints are
  `(org_id, ...)` scoped.
- Redis keys, object-storage prefixes (`s3://bucket/{org_id}/...`),
  queue jobs and model artifacts are org-scoped; signed URLs expire
  in minutes.
- Isolation tests in CI: create two orgs, attempt cross-org reads/
  writes/exports/webhook replays with valid tokens of the other org;
  all must return 403/404 and write audit entries.
- Data lifecycle per org: export all data, delete workspace
  (crypto-shredding per-org keys where required), retention policies,
  regional pinning for enterprise clients.

### 2.4 Acceptance
- No endpoint reachable without a valid token except health and
  signed webhooks; cross-tenant test suite green; audit log records
  actor + org for every privileged action; token revocation takes
  effect within one access-token lifetime.

---

## Phase 3 — Dashboard Integration

### 3.1 Environment configuration
- Dashboard build reads environment variables at build/deploy time:
  - `VITE_API_BASE_URL=https://api.retainiq.example.com`
    (local was `http://127.0.0.1:8765`)
  - `VITE_AUTH_ISSUER=https://auth.retainiq.example.com`
  - `VITE_AUTH_CLIENT_ID=...`
  - `VITE_DEMO_MODE=false`
  - `VITE_UPLOAD_MAX_MB=50` (server-enforced, client mirrors it)
- Separate environments: `dev`, `staging`, `prod` with separate
  IdP tenants, databases and secrets; production secrets only in
  cloud secret manager, never in the repo or client bundle.
- CI/CD: build dashboard → deploy to CDN with immutable asset hashes;
  API deployed as containers with blue/green or canary releases;
  database migrations run as a gated job before traffic shift.

### 3.2 Disable browser-only demo modes
- Remove/guard demo-data embedding and in-browser training behind
  `VITE_DEMO_MODE`; production bundle contains no sample customer
  data and no client-side model training.
- Upload flow becomes: browser requests signed upload URL → file goes
  to org-scoped object storage → `ingest` job validates, aligns and
  loads the feature store → progress via polling/WebSocket → dashboard
  reads KPIs/segments/scores from API only.
- Scoring: dashboard calls `POST /score` (single/batch) with JWT;
  backend loads champion model, checks drift/shadow status, writes
  scores + audit, returns probabilities, bands and SHAP reasons.
- Reports: `GET /report` returns the agentic natural-language report
  generated server-side from SHAP evidence; PDF export as a job.

### 3.3 CRM webhooks through the backend
- Outbound: playbook actions enqueue `webhook_out` jobs; workers sign
  payloads with the org's CRM secret, retry with backoff, record
  delivery status; dashboard shows sync state per customer.
- Inbound: CRM posts outcomes to `POST /webhook/crm/{org_id}`;
  gateway + service verify HMAC signature, timestamp and nonce;
  outcomes land in `crm_outcomes`, update customer state, and feed
  uplift retraining and closed-loop reporting.
- No CRM credentials or webhook secrets ever reach the browser.

### 3.4 Cutover checklist
1. Staging parity: same migrations, IdP config and env shape as prod.
2. Load test: ingestion 100k rows, scoring p95 < 300 ms single,
   batch 10k < 60 s, dashboard KPI p95 < 500 ms.
3. Security: penetration test, dependency scanning, CSP/HSTS headers,
   WAF rules, secrets rotation drill.
4. Observability: dashboards + alerts for error rate, latency, queue
   depth, drift PSI, shadow disagreement, audit verification,
   webhook failure rate; on-call runbooks.
5. Rollback: previous dashboard build + API image redeployable in
   minutes; database changes backward-compatible; feature flags for
   demo mode, shadow promotion and CRM sync per org.
6. Go-live: DNS + TLS, status page, client onboarding with org
   provisioning, first pilot org migrated with data-export proof.

---

## Indicative timeline

| Phase | Scope | Indicative duration |
|---|---|---|
| 1 | PostgreSQL + audit chain + Redis cache/queue + migration | 2–3 weeks |
| 2 | OIDC/JWT gateway, RBAC, RLS tenant isolation + tests | 2–3 weeks |
| 3 | Dashboard env cutover, demo-mode removal, API routing, CRM webhooks, load/security testing, go-live | 2–4 weeks |

Durations assume one engineer plus review; enterprise extras (SSO/SAML,
regional pinning, SOC 2 evidence) are add-ons after first pilot.
