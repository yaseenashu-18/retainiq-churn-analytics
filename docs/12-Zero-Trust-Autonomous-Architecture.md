# RetainAI Zero-Trust Autonomous Platform — Technical Specification

Scope: structural patterns and specifications. Existing controls
(Keycloak OIDC PKCE RS256, PostgreSQL RLS, hash-chained audit,
SHA-256 artifacts, SSRF/HMAC) remain the foundation; this layer
extends them. No control below replaces RLS or audit.

## 1. Authorization: ReBAC (Zanzibar-style) + OPA sidecar + Macaroons

### 1.1 Relationship model
Tuple format: `object#relation@subject`
```
org:acme#admin@user:priya
org:acme#analyst@user:arjun
org:acme#viewer@group:finance#member
workspace:acme-prod#parent@org:acme
customer:acme/C123#parent@workspace:acme-prod
playbook:rescue#executor@service:agent-negotiator
report:2026-12#reader@org:acme#analyst
```
Relations: owner > admin > analyst > viewer (computed usersets:
admin includes owner; analyst includes admin; viewer includes
analyst). Check API: `Check(subject, relation, object) -> bool`
with consistency token (zookie) = audit seq / snapshot timestamp;
read-your-writes for permission changes, bounded staleness
(<=5s) for reads.

Storage: PostgreSQL table `relation_tuples(subject, relation,
object, org_id, created_at, deleted_at)` with RLS, append-only
tombstones, index (object, relation), (subject, relation).
Graph traversal in app layer with depth cap 10, cycle detection,
memoization per request. OpenFGA/SpiceDB are drop-in replacements
behind the same Check interface.

### 1.2 OPA sidecar (policy decision point)
- Deployment: OPA container sidecar per API replica, localhost
  only, bundles pulled from signed OCI/S3 bundle server, bundle
  signature verified, decision logs shipped to audit pipeline.
- Input document: `{subject, action, resource, org_id, context:
  {ip, device, time, risk_band, data_classification}}`.
- Rego policies: default deny; allow only if ReBAC check passes
  AND contextual rules pass (e.g. export requires admin + MFA
  claim + business hours or break-glass approval; deletion
  requires admin + typed confirmation + 24h cooling-off for
  workspaces >10k customers).
- API is policy enforcement point: every route declares
  `action` + `resource`; no route bypasses OPA; OPA unavailable
  = fail closed (503), never fail open.

### 1.3 Macaroon edge tokens
- First-party macaroons for service-to-service and webhook edge
  auth: identifier = key id + org + scope; caveats attenuate:
  `org = acme`, `action in [events:write]`, `exp < ts`,
  `ip in cidr`, `max_records <= 1000`.
- Third-party caveats for discharge via IdP step-up (MFA) on
  destructive actions.
- Verification: HMAC chain with per-org keys in OpenBao/KMS;
  caveat checkers registered per caveat type; unknown caveat =
  reject. Macaroons never carry PII; short TTL (<=15 min edge,
  <=24h integration), revocation by key rotation + denylist of
  token ids in Valkey.

## 2. Confidential compute + semantic fabric

### 2.1 Confidential Computing enclaves for inference
- Target: AMD SEV-SNP / Intel TDX confidential VMs (cloud) or
  Nitro Enclaves pattern; inference service runs inside enclave,
  API gateway outside terminates TLS and forwards ciphertext
  payloads (HPKE to enclave public key).
- Remote attestation: enclave measurement (MRENCLAVE/launch
  digest) verified against signed allowlist before key release;
  KMS/OpenBao releases model decryption key + org data key only
  to attested measurement + org claim.
- PII isolation: customer features decrypted only inside
  enclave; outputs are scores/SHAP/action only; no PII in logs,
  metrics labels, or traces; enclave has no outbound network
  except attested channels to feature store and audit sink.
- Model artifact: UBJSON bundle encrypted at rest in Garage,
  SHA-256 manifest verified inside enclave before load;
  champion promotion gate unchanged.
- Fallback: non-enclave deployment keeps current controls;
  enclave mode is per-org opt-in flag `confidential_inference`.

### 2.2 Local graph embeddings — self-healing semantic fabric
- Schema graph nodes: source columns, canonical primitives
  (recency/frequency/monetary/engagement/tenure/churn), value
  patterns, units, industries. Edges: mapped_to, similar_name,
  same_unit, co_occurs, confirmed_by_user, rejected_by_user.
- Embeddings computed locally (no external API): column name +
  sample-value statistics embedded with a small local model
  (e.g. MiniLM ONNX) or TF-IDF/character n-gram vectors;
  stored in PostgreSQL pgvector or Valkey vector index,
  org-scoped with global prior graph shared only as anonymized
  structure (no client values).
- Self-healing mapping: on upload, candidate mappings scored by
  embedding similarity + value-pattern match + prior confirmations;
  high confidence auto-map, medium -> wizard confirmation,
  low -> blocking quality error. User confirmations/rejections
  write graph edges; drift in column semantics (distribution
  shift) decays edge weight and re-triggers confirmation.
- Privacy: embeddings of column names/statistics only; raw PII
  values never embedded or shared across orgs.

## 3. Autonomous agent layer + usage metering

### 3.1 Multi-turn negotiation/retention agents
- Agent runtime: stateful workflow per customer case
  (opened -> diagnosed -> offer_proposed -> negotiating ->
  accepted/declined/escalated -> resolved), persisted in
  PostgreSQL with optimistic locking; every transition audit
  logged with agent id, policy version, model version/SHA.
- Guardrails: agent acts only within playbook policy envelope
  (max discount %, allowed channels, contact windows, frequency
  caps, opt-out respect); OPA check per action; human approval
  required above envelope; kill switch per org/playbook.
- Tools (typed, least-privilege macaroons): get_customer_context
  (minimized), propose_offer, send_message (OSS/Twilio adapters),
  schedule_callback, escalate_human, log_outcome. No raw SQL,
  no arbitrary HTTP.
- Negotiation policy: uplift segment + expected net value bounds
  offer ladder; sure-things get no offer, lost causes get
  low-cost touch only; every outcome feeds treatment re-weighting
  and root-cause clustering (closed loop), never per-event model
  retraining (CT policy unchanged).
- Conversation memory: per-case summary + last N turns stored
  org-scoped, PII-masked before any LLM call, retention TTL,
  export/delete covered by FR-21 flows.

### 3.2 Valkey usage metering + automated thresholds
- Meters (org-scoped counters, atomic INCR with TTL windows):
  `meter:{org}:events:{yyyymmdd}`, `predictions`, `messages`,
  `llm_tokens`, `exports`, `seats`. Events emitted by API
  middleware + workers; idempotency key per billable action.
- Thresholds: soft limit 80% -> dashboard banner + email;
  hard limit 100% -> OPA policy denies new billable actions
  (reads/exports/deletion always allowed); burst allowance and
  per-plan quotas in `plan_limits` table.
- Reconciliation: nightly job aggregates Valkey counters into
  PostgreSQL `usage_daily` (source of truth for billing),
  hash-chained audit entry per org/day; discrepancy alert if
  counter vs audit count diverges >0.1%.
- Anti-abuse: per-org rate limits, anomaly alert on metering
  spikes, metering writes fail-open for reads but fail-closed
  for billable sends above hard limit.

## 4. Cross-cutting patterns
- Identity: humans OIDC, services SPIFFE/mTLS + macaroons,
  agents distinct service identities with playbook-scoped tuples.
- Secrets: OpenBao dynamic secrets, short TTL, rotation;
  enclave keys attestation-bound.
- Observability: OpenTelemetry traces with org id (no PII),
  decision logs, drift/PSI monitors, SLO alerts; audit chain
  verification nightly with WORM anchor.
- Rollout order: ReBAC tuples + Check behind existing RBAC ->
  OPA sidecar default-deny on new routes -> macaroons for
  webhooks/events -> metering -> agent envelope in shadow mode
  (propose-only) -> enclave inference pilot for one org ->
  semantic fabric embeddings replacing synonym table gradually.
