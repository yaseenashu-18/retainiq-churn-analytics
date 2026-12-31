-- RetainIQ production schema: PostgreSQL + RLS + audit triggers.
-- Run as migration owner. Application connects as retainiq_app
-- (no BYPASSRLS, not table owner) and sets app.org_id per transaction
-- from the verified JWT:  SET LOCAL app.org_id = '<uuid>';

CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS citext;

-- ============ Identity / tenancy ============
CREATE TABLE orgs (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  name TEXT NOT NULL,
  plan TEXT NOT NULL DEFAULT 'pilot',
  status TEXT NOT NULL DEFAULT 'active',
  created_at DOUBLE PRECISION NOT NULL DEFAULT extract(epoch from now())
);

CREATE TABLE users (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id UUID NOT NULL REFERENCES orgs(id),
  email CITEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'active',
  created_at DOUBLE PRECISION NOT NULL DEFAULT extract(epoch from now()),
  UNIQUE (org_id, email)
);
CREATE TABLE roles (
  name TEXT PRIMARY KEY
);
INSERT INTO roles VALUES ('admin'), ('analyst'), ('viewer'), ('crm_system')
ON CONFLICT DO NOTHING;

CREATE TABLE user_roles (
  org_id UUID NOT NULL REFERENCES orgs(id),
  user_id TEXT NOT NULL,
  role TEXT NOT NULL REFERENCES roles(name),
  PRIMARY KEY (org_id, user_id, role)
);

CREATE TABLE identities (
  sub TEXT PRIMARY KEY,
  org_id UUID NOT NULL REFERENCES orgs(id),
  user_id TEXT NOT NULL,
  email TEXT NOT NULL DEFAULT ''
);
CREATE INDEX idx_identities_org ON identities (org_id);

-- ============ Feature store ============
CREATE TABLE feature_events (
  org_id UUID NOT NULL REFERENCES orgs(id),
  entity_id TEXT NOT NULL,
  feature TEXT NOT NULL,
  value JSONB NOT NULL,
  event_time DOUBLE PRECISION NOT NULL DEFAULT extract(epoch from now()),
  source TEXT NOT NULL DEFAULT 'pipeline',
  PRIMARY KEY (org_id, entity_id, feature, event_time)
);
CREATE INDEX idx_feature_events_latest
  ON feature_events (org_id, entity_id, event_time DESC);

CREATE TABLE feature_latest (
  org_id UUID NOT NULL REFERENCES orgs(id),
  entity_id TEXT NOT NULL,
  feature TEXT NOT NULL,
  value JSONB NOT NULL,
  event_time DOUBLE PRECISION NOT NULL,
  PRIMARY KEY (org_id, entity_id, feature)
);

-- ============ Models / artifacts / scores ============
CREATE TABLE model_versions (
  org_id UUID NOT NULL REFERENCES orgs(id),
  version INT NOT NULL,
  name TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('shadow','champion','archived')),
  metrics JSONB NOT NULL DEFAULT '{}',
  created_at DOUBLE PRECISION NOT NULL DEFAULT extract(epoch from now()),
  PRIMARY KEY (org_id, version)
);
-- At most one champion per org
CREATE UNIQUE INDEX one_champion_per_org
  ON model_versions (org_id) WHERE status = 'champion';

CREATE TABLE model_artifacts (
  org_id UUID NOT NULL REFERENCES orgs(id),
  version INT NOT NULL,
  artifact_uri TEXT NOT NULL,          -- s3://bucket/{org_id}/models/v{n}.pkl
  sha256 TEXT NOT NULL,
  size_bytes BIGINT NOT NULL,
  created_at DOUBLE PRECISION NOT NULL DEFAULT extract(epoch from now()),
  PRIMARY KEY (org_id, version),
  FOREIGN KEY (org_id, version) REFERENCES model_versions(org_id, version)
);

CREATE TABLE scores (
  id TEXT PRIMARY KEY,
  org_id UUID NOT NULL REFERENCES orgs(id),
  entity_id TEXT NOT NULL,
  model_version INT NOT NULL,
  probability DOUBLE PRECISION NOT NULL CHECK (probability BETWEEN 0 AND 1),
  band TEXT NOT NULL CHECK (band IN ('Low','Medium','High')),
  reasons JSONB NOT NULL DEFAULT '[]',
  scored_at DOUBLE PRECISION NOT NULL DEFAULT extract(epoch from now())
);
CREATE INDEX idx_scores_org_band ON scores (org_id, band, scored_at DESC);

CREATE TABLE crm_outcomes (
  org_id UUID NOT NULL REFERENCES orgs(id),
  entity_id TEXT NOT NULL,
  event TEXT NOT NULL,
  payload JSONB NOT NULL DEFAULT '{}',
  received_at DOUBLE PRECISION NOT NULL DEFAULT extract(epoch from now())
);
CREATE INDEX idx_crm_outcomes_org ON crm_outcomes (org_id, received_at DESC);

CREATE TABLE jobs (
  org_id UUID NOT NULL REFERENCES orgs(id),
  id TEXT PRIMARY KEY,
  kind TEXT NOT NULL,
  idempotency_key TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'queued',
  progress INT NOT NULL DEFAULT 0,
  result JSONB NOT NULL DEFAULT '{}',
  payload JSONB NOT NULL DEFAULT '{}',
  attempts INT NOT NULL DEFAULT 0,
  created_at DOUBLE PRECISION NOT NULL DEFAULT extract(epoch from now()),
  UNIQUE (org_id, idempotency_key)
);

CREATE TABLE org_secrets (
  org_id UUID PRIMARY KEY REFERENCES orgs(id),
  crm_webhook_secret TEXT NOT NULL
);
CREATE TABLE webhook_nonces (
  org_id UUID NOT NULL REFERENCES orgs(id),
  nonce TEXT NOT NULL,
  seen_at DOUBLE PRECISION NOT NULL DEFAULT extract(epoch from now()),
  PRIMARY KEY (org_id, nonce)
);

-- ============ Immutable audit log ============
CREATE TABLE audit_log (
  org_id UUID NOT NULL REFERENCES orgs(id),
  seq BIGINT NOT NULL,
  ts DOUBLE PRECISION NOT NULL DEFAULT extract(epoch from now()),
  actor TEXT NOT NULL,
  action TEXT NOT NULL,
  detail JSONB NOT NULL DEFAULT '{}',
  prev_hash TEXT NOT NULL,
  hash TEXT NOT NULL,
  PRIMARY KEY (org_id, seq)
);

CREATE OR REPLACE FUNCTION audit_append(
  p_org UUID, p_actor TEXT, p_action TEXT, p_detail JSONB)
RETURNS TEXT LANGUAGE plpgsql AS $$
DECLARE
  v_seq BIGINT; v_prev TEXT; v_hash TEXT;
BEGIN
  -- Serialize appends per org so the chain cannot fork
  PERFORM pg_advisory_xact_lock(hashtext(p_org::text));
  SELECT COALESCE(MAX(seq), 0) + 1 INTO v_seq
    FROM audit_log WHERE org_id = p_org;
  SELECT hash INTO v_prev FROM audit_log
    WHERE org_id = p_org ORDER BY seq DESC LIMIT 1;
  v_prev := COALESCE(v_prev, 'GENESIS');
  v_hash := encode(sha256(convert_to(
    v_prev || p_org::text || v_seq::text || p_actor || p_action
    || p_detail::text, 'UTF8')), 'hex');
  INSERT INTO audit_log(org_id, seq, actor, action, detail, prev_hash, hash)
  VALUES (p_org, v_seq, p_actor, p_action, p_detail, v_prev, v_hash);
  RETURN v_hash;
END $$;

CREATE OR REPLACE FUNCTION audit_immutable() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'audit_log is append-only';
END $$;

CREATE TRIGGER audit_no_update BEFORE UPDATE ON audit_log
  FOR EACH ROW EXECUTE FUNCTION audit_immutable();
CREATE TRIGGER audit_no_delete BEFORE DELETE ON audit_log
  FOR EACH ROW EXECUTE FUNCTION audit_immutable();

-- ============ Row-Level Security ============
-- App role: CREATE ROLE retainiq_app LOGIN PASSWORD '...' NOBYPASSRLS;
DO $$
DECLARE t TEXT;
BEGIN
  FOREACH t IN ARRAY ARRAY['users','user_roles','identities','feature_events',
    'feature_latest','model_versions','model_artifacts','scores',
    'crm_outcomes','jobs','audit_log','org_secrets','webhook_nonces']
  LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format(
      'CREATE POLICY tenant_isolation ON %I '
      'USING (org_id = nullif(current_setting(''app.org_id'', true),'')::uuid) '
      'WITH CHECK (org_id = nullif(current_setting(''app.org_id'', true),'')::uuid)', t);
  END LOOP;
END $$;

GRANT SELECT, INSERT, UPDATE, DELETE ON
  orgs, users, user_roles, identities, feature_events, feature_latest,
  model_versions, model_artifacts, scores, crm_outcomes, jobs,
  org_secrets, webhook_nonces
  TO retainiq_app;
GRANT SELECT, INSERT ON audit_log TO retainiq_app;  -- never UPDATE/DELETE
GRANT EXECUTE ON FUNCTION audit_append(UUID, TEXT, TEXT, JSONB)
  TO retainiq_app;

-- Persisted orchestration + alert dedupe (RLS enforced)
CREATE TABLE IF NOT EXISTS interventions (
  id TEXT PRIMARY KEY,
  org_id UUID NOT NULL,
  workspace_id TEXT NOT NULL,
  customer_id TEXT NOT NULL,
  playbook TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'sent',
  assigned_owner TEXT DEFAULT '',
  notes TEXT DEFAULT '',
  root_cause_theme TEXT DEFAULT '',
  created_at DOUBLE PRECISION NOT NULL,
  updated_at DOUBLE PRECISION NOT NULL,
  sla_due_at DOUBLE PRECISION NOT NULL
);
CREATE TABLE IF NOT EXISTS alerts_sent (
  id TEXT PRIMARY KEY,
  org_id UUID NOT NULL,
  dedupe_key TEXT NOT NULL UNIQUE,
  channel TEXT NOT NULL,
  detail JSONB DEFAULT '{}',
  sent_at DOUBLE PRECISION NOT NULL
);
ALTER TABLE interventions ENABLE ROW LEVEL SECURITY;
ALTER TABLE interventions FORCE ROW LEVEL SECURITY;
ALTER TABLE alerts_sent ENABLE ROW LEVEL SECURITY;
ALTER TABLE alerts_sent FORCE ROW LEVEL SECURITY;
CREATE POLICY interventions_tenant ON interventions
  USING (org_id = nullif(current_setting('app.org_id', true),'')::uuid);
CREATE POLICY alerts_tenant ON alerts_sent
  USING (org_id = nullif(current_setting('app.org_id', true),'')::uuid);
GRANT SELECT, INSERT, UPDATE, DELETE ON interventions, alerts_sent
  TO retainiq_app;

CREATE TABLE IF NOT EXISTS relation_tuples (
  org_id UUID NOT NULL, object TEXT NOT NULL,
  relation TEXT NOT NULL, subject TEXT NOT NULL,
  created_at DOUBLE PRECISION NOT NULL,
  deleted_at DOUBLE PRECISION
);
CREATE TABLE IF NOT EXISTS usage_daily (
  org_id UUID NOT NULL, day TEXT NOT NULL,
  meter TEXT NOT NULL, used INTEGER DEFAULT 0
);
ALTER TABLE relation_tuples ENABLE ROW LEVEL SECURITY;
ALTER TABLE relation_tuples FORCE ROW LEVEL SECURITY;
ALTER TABLE usage_daily ENABLE ROW LEVEL SECURITY;
ALTER TABLE usage_daily FORCE ROW LEVEL SECURITY;
CREATE POLICY tuples_tenant ON relation_tuples
  USING (org_id = nullif(current_setting('app.org_id', true),'')::uuid);
CREATE POLICY usage_tenant ON usage_daily
  USING (org_id = nullif(current_setting('app.org_id', true),'')::uuid);
GRANT SELECT, INSERT, UPDATE ON relation_tuples TO retainiq_app;
GRANT SELECT, INSERT, UPDATE ON usage_daily TO retainiq_app;
