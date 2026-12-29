#!/bin/bash
# Runs once on first Postgres init (docker-entrypoint-initdb.d).
# Creates the restricted, non-superuser application role BEFORE
# schema.sql grants it table access. RLS applies because the role
# has NOBYPASSRLS and does not own the tables.
set -e
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-EOSQL
  CREATE ROLE retainiq_app LOGIN PASSWORD '${APP_DB_PASSWORD}'
    NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
EOSQL
