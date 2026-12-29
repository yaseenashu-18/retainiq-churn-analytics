# RetainIQ Self-Hosted Launch + Verification Checklist

Stack: Keycloak 26.8.4, PostgreSQL 18.7, Valkey 9.1, Garage v2.6.0,
Caddy 2.11, FastAPI API/workers, dashboard. Only Caddy exposes
80/443/443udp on the host.

## 1. Prepare
- [ ] DNS A/AAAA for APP_DOMAIN, API_DOMAIN, AUTH_DOMAIN -> host
- [ ] Firewall: allow 80/443 (+443/udp); nothing else public
- [ ] Copy `.env.example` to `.env`; generate every secret privately
      (`openssl rand -hex 32`; Fernet key per comment in the file)
- [ ] Edit `keycloak/realm-retainiq.json`: replace example.com
      redirect URI/web origin with your API/APP domains
- [ ] Edit `garage/garage.toml`: set rpc_secret/admin_token from .env
- [ ] arm64 hosts: confirm image manifests, e.g.
      `docker manifest inspect dxflrs/garage:v2.6.0`

## 2. Launch
```bash
docker compose up -d postgres valkey garage keycloak
docker compose exec garage sh -c 'garage status'
# one-time Garage layout/bucket/key (scripts/garage-init.sh),
# put printed S3 keys into .env
docker compose up -d --build
docker compose --profile ops up -d backup
docker compose ps        # only caddy shows published ports
```

## 3. First org + admin
- [ ] Keycloak admin console (AUTH_DOMAIN): create realm user for
      the first admin, set password + MFA; copy the user ID (sub)
- [ ] Set the dashboard client secret in Keycloak to
      OIDC_CLIENT_SECRET from .env
- [ ] Bootstrap:
```bash
docker compose exec api python scripts/bootstrap.py \
  --org-name "Your Org" --admin-sub <keycloak-user-uuid> \
  --admin-email admin@example.com
```

## 4. Verify
- [ ] `https://API_DOMAIN/health` returns healthy
- [ ] Dashboard login redirects to Keycloak, returns authenticated
- [ ] Refresh cookie is HttpOnly + Secure + SameSite=Lax (devtools)
- [ ] Replaying an old refresh token returns 401 (reuse rejection;
      Keycloak refreshTokenMaxReuse=0 plus API single-use check)
- [ ] Unprovisioned Keycloak user login returns 403 (strict identity)
- [ ] Upload/train: model.ubj + meta.json appear in Garage bucket
      under {org_id}/models/model-v1/; scoring returns SHAP reasons
- [ ] Second org cannot see first org data (RLS): overview = 0
- [ ] Audit UPDATE/DELETE fail in psql as retainiq_app
- [ ] Webhook to a private IP URL is rejected (SSRF guard)
- [ ] `docker compose port postgres 5432` shows nothing published
- [ ] Backup file appears in the backups volume; test a restore

## 5. Operate
- Rotate secrets in .env + Keycloak/Garage together; restart api
- Nightly pg_dump retained BACKUP_RETENTION_DAYS; copy off-host
- Upgrade path: OpenBao via OPENBAO_ADDR/OPENBAO_TOKEN (same
  secrets interface), R2/S3 via S3_ENDPOINT_URL/S3_PATH_STYLE=false

## Final live boot checklist (host required)
- [ ] DNS: app/api/auth domains -> host; firewall 80/443 only
- [ ] Generate private .env (all secrets, chmod 600)
- [ ] Edit Keycloak realm redirect URIs/web origins to real domains
- [ ] Replace Garage rpc_secret/admin_token placeholders
- [ ] docker compose up postgres valkey garage keycloak; garage-init
- [ ] docker compose up api workers dashboard caddy; backup profile
- [ ] Verify only Caddy ports published; TLS certificates issued
- [ ] Keycloak admin + MFA; client secret; bootstrap first org/admin
- [ ] Alembic upgrade head against production PostgreSQL
- [ ] Verify login, refresh reuse 401, unprovisioned 403, RLS
      cross-org isolation, audit UPDATE/DELETE blocked, SSRF
      private-IP rejection, Garage artifact SHA-256, backup restore
## Live provider sandbox verification
- [ ] Twilio/Vonage test SMS + WhatsApp; WAHA/Evolution session QR
- [ ] SMTP test email; LLM Gemini/Groq key + 429 fallback check
- [ ] CRM webhook inbound/outbound signed delivery + replay block
- [ ] Alert email/WhatsApp on SLA breach + high-risk threshold
- [ ] Penetration test before real client data
