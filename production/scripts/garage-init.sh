#!/bin/sh
# One-time Garage layout + bucket + key setup.
# Run: docker compose exec garage sh /scripts/garage-init.sh
# (mount scripts/ into the garage container or copy this file in)
set -eu
NODE=$(garage node id -q | cut -d@ -f1)
garage layout assign -z dc1 -c 10G "$NODE" || true
garage layout apply --version 1 || true
garage bucket create "${S3_BUCKET:-retainiq}" || true
garage key create retainiq-app || true
garage bucket allow --read --write \
  "${S3_BUCKET:-retainiq}" --key retainiq-app
echo "Copy the access key id/secret printed above into .env as"
echo "S3_ACCESS_KEY_ID / S3_SECRET_ACCESS_KEY, then restart api/workers."
