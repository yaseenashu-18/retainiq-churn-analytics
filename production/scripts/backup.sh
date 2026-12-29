#!/bin/sh
# Nightly PostgreSQL backup (run by the `backup` compose service).
set -eu
STAMP=$(date +%Y%m%d-%H%M%S)
OUT="/backups/retainiq-${STAMP}.dump"
pg_dump -h postgres -U retainiq_owner -d retainiq \
  --format=custom --no-owner --file="$OUT"
pg_dump -h postgres -U retainiq_owner -d keycloak \
  --format=custom --no-owner \
  --file="/backups/keycloak-${STAMP}.dump" || true
find /backups -name '*.dump' -mtime +"${BACKUP_RETENTION_DAYS:-14}" -delete
echo "backup complete: $OUT"
