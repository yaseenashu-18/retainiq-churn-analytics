#!/usr/bin/env bash
# RetainAI EC2 deploy (Ubuntu t3.small). Run on the server.
set -euo pipefail

# 1. Swap 2 GB (persisted)
if [ ! -f /swapfile ]; then
  sudo fallocate -l 2G /swapfile
  sudo chmod 600 /swapfile
  sudo mkswap /swapfile
  sudo swapon /swapfile
  echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
fi
free -h

# 2. Docker + Compose
if ! command -v docker >/dev/null; then
  curl -fsSL https://get.docker.com | sudo sh
  sudo usermod -aG docker ubuntu
fi
docker --version
docker compose version

# 3. Code
cd ~
if [ ! -d retainai ]; then
  git clone https://github.com/yaseenashu-18/retainiq-churn-analytics.git retainai
fi
cd retainai
git pull
cd production

# 4. Secrets (.env generated once, never committed)
if [ ! -f .env ]; then
  python3 - <<'PY'
import secrets, base64, os
def pw(): return secrets.token_urlsafe(24)
fernet = base64.urlsafe_b64encode(os.urandom(32)).decode()
lines = {
 "APP_DOMAIN": "retainai.duckdns.org",
 "API_DOMAIN": "retainai.duckdns.org",
 "AUTH_DOMAIN": "retainai.duckdns.org",
 "ACME_EMAIL": "yaseenashu18@gmail.com",
 "POSTGRES_PASSWORD": pw(),
 "APP_DB_PASSWORD": pw(),
 "KEYCLOAK_DB_PASSWORD": pw(),
 "KEYCLOAK_ADMIN": "admin",
 "KEYCLOAK_ADMIN_PASSWORD": pw(),
 "OIDC_CLIENT_ID": "retainai-dashboard",
 "OIDC_CLIENT_SECRET": pw(),
 "VALKEY_PASSWORD": pw(),
 "GARAGE_RPC_SECRET": secrets.token_hex(32),
 "GARAGE_ADMIN_TOKEN": pw(),
 "S3_BUCKET": "retainai-artifacts",
 "S3_ACCESS_KEY_ID": "pending-garage-init",
 "S3_SECRET_ACCESS_KEY": "pending-garage-init",
 "SECRETS_ENCRYPTION_KEY": fernet,
 "BACKUP_RETENTION_DAYS": "14",
}
with open(".env", "w") as fh:
    for k, v in lines.items():
        fh.write(f"{k}={v}\n")
os.chmod(".env", 0o600)
print(".env generated with fresh secrets (chmod 600)")
PY
fi

# 5. First boot: infra, then Garage init, then full stack
sudo docker compose up -d postgres valkey garage keycloak
echo "Waiting for infra health..."
sleep 20
sudo docker compose ps
bash scripts/garage-init.sh || echo "Garage init needs manual check - see LAUNCH.md"
echo "Put Garage S3 keys into production/.env, then run:"
echo "  sudo docker compose up -d --build"
echo "  sudo docker compose ps"
echo "Verify: curl -I https://retainai.duckdns.org"
