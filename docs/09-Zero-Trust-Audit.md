# RetainIQ Zero-Trust Audit — 29 Dec 2026

Scope: production/ stack (API, auth, DB schema, workers, storage,
webhooks, compose). Prototype code (backend/retainiq/api.py,
dashboard/*.html demo) is explicitly out of the production surface
and must not be deployed.

## 1. OIDC/JWKS, DB RBAC truth, RLS isolation — CONFIRMED
- Authorization Code + PKCE S256; state/verifier/nonce in Valkey,
  10-min TTL, single-use state.
- Strict RS256: non-RS256 alg rejected before key lookup; HS256
  secret forbidden in strict mode and removed from the production
  entrypoint env path. iss/aud/exp/sub/iat required; ID-token nonce
  checked.
- DB identities/user_roles are the sole RBAC source: token org/role
  claims ignored after identity resolution; unprovisioned identity
  rejected (403) in strict mode and at callback.
- RLS: FORCE ROW LEVEL SECURITY + tenant policies on all tenant
  tables; org context via set_config('app.org_id', ..., true) per
  transaction. Integration-verified cross-org read = 0 rows.

## 2. PostgreSQL roles, audit locks, triggers — CONFIRMED
- retainiq_app: NOSUPERUSER, NOCREATEDB, NOCREATEROLE, NOBYPASSRLS,
  non-owner; audit_log grants SELECT/INSERT only.
- audit_append: pg_advisory_xact_lock per org serializes chain
  appends inside the transaction; hash chain over prev hash.
- BEFORE UPDATE/DELETE triggers raise; integration-verified both
  blocked as the app role.

## 3. Model artifacts UBJSON/S3/SHA-256 — CONFIRMED WITH NOTE
- Native XGBoost UBJSON (model.ubj) + meta.json (preprocessing
  schema, sigmoid calibration, metrics). No pickle in production.
- Stored via S3 interface (Garage/R2/AWS by env), org/version keys.
- SHA-256 manifest over both files stored in DB, verified on load;
  mismatch raises and refuses to serve.
- Versioning integrity: each train creates a new version number and
  new object keys; champion pointer moves in DB, old versions remain.
- Immutability: storage layer refuses overwrite of an existing
  artifact key (write-once); bucket versioning enable attempted
  where backend supports it. NOTE: Garage object-lock/versioning
  guarantees depend on deployed version/config — verify on host and
  restrict bucket credentials to put/get without delete in Garage
  key policy for full immutability.

## 4. Webhooks SSRF/HMAC/nonce/timestamp — CONFIRMED
- Outbound: SSRF validation of every resolved address (RFC1918,
  loopback, link-local incl. metadata IP, CGNAT, multicast,
  reserved, IPv6 equivalents, mapped IPv4), credential-in-URL and
  .local blocked, redirects not followed, HMAC-SHA256 over
  timestamp.nonce.body, backoff retries, dead-letter handoff.
- Inbound: per-org secret decrypted from encrypted-at-rest store
  (Fernet/OpenBao interface), constant-time hmac.compare_digest,
  5-minute timestamp window, single-use nonce (replay = 409).

## 5. Workers idempotency + dead-letter — CONFIRMED
- Jobs table idempotency key unique per org; queue enqueue
  idempotent in Valkey; duplicate submission returns existing job.
- Worker writes status/progress/result; failures retry with
  backoff, dead-letter after max attempts, job marked dead_letter.

## Findings fixed during this audit
1. Inbound webhook read org secret directly from DB, bypassing
   decryption — now routed through SecretsStore.
2. HS256 env path existed in production entrypoint — removed;
   production requires AUTH_JWKS_URL (RS256).
3. S3 artifact overwrite was possible — write-once guard added.
4. Prototype backend/retainiq/api.py (X-Role header) marked
   DEPRECATED, not in compose; dashboard demo HTML not in stack.

## Residual risks / host verification required
- Live Keycloak JWKS, Garage versioning/object-lock, Caddy TLS and
  compose boot not yet executed (no Docker in audit environment);
  follow production/LAUNCH.md verification checklist on host.
- DNS-rebinding TOCTOU: validation resolves then HTTP client
  re-resolves; pin resolved IP or egress proxy for strict closure.
- Secrets in .env on host: restrict file permissions, rotate.
- No rate limiting on /auth endpoints yet (add Caddy rate limit or
  Valkey limiter); no WAF; penetration test still required.
- Dependency pinning/SBOM and image digest pinning recommended
  before internet exposure.

## Verdict
The described production surface is locked down in code and tests
(20 unit/API/enterprise/self-hosted tests pass; PostgreSQL/Valkey
integration previously verified RLS, audit triggers, worker).
"100% production-ready" additionally requires the host-side items
above: live stack boot, Garage immutability policy, auth rate
limiting, and a penetration test. Do not expose to real client
data until LAUNCH.md verification passes on the deployment host.
