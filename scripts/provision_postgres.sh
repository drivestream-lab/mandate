#!/usr/bin/env bash
# One-time, run by a person (ADR-011, database-migrations.mdc): on an existing Postgres server,
# create the mandate_owner and mandate_app login roles with the passwords in
# MANDATE_SECRETS_DIR (named in .env), create the database owned by mandate_owner, then apply the migrations
# with scripts/run_postgres_migration.sh head as mandate_owner. Idempotent: existing roles get their
# password reset to the file's value, an existing database is kept.
#
# The roles are shared by the verify and walk databases. The database must be named
# mandate_verify_<label> or mandate_walk_<label>; anything else is refused.
#
# ADMIN_PSQL is how to reach the server as a superuser; SQL goes in on stdin, so no password
# appears in a process list. For the lab Postgres:
#   ADMIN_PSQL="docker exec -i lab-postgres psql -U postgres -d postgres" \
#       scripts/provision_postgres.sh .env.verify
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE="${1:?usage: provision_postgres.sh <env file>}"
[ -f "${ENV_FILE}" ] || { echo "[ERROR] ${ENV_FILE} is missing: copy its .example"; exit 1; }
ENV_FILE="$(cd "$(dirname "${ENV_FILE}")" && pwd)/$(basename "${ENV_FILE}")"
set -a; . "${ENV_FILE}"; set +a
DIR="${MANDATE_SECRETS_DIR:?MANDATE_SECRETS_DIR is not set in .env}"
DB_NAME="${POSTGRES_DB:?POSTGRES_DB is not set in .env}"
case "${DB_NAME}" in mandate_verify_?*|mandate_walk_?*) ;; *)
    echo "[ERROR] POSTGRES_DB=${DB_NAME} is refused: only mandate_verify_* or mandate_walk_*"; exit 1;; esac
: "${ADMIN_PSQL:?set ADMIN_PSQL to a superuser psql command (see the header)}"

for name in postgres-app-password postgres-owner-password; do
    if [ ! -s "${DIR}/${name}" ]; then
        echo "[ERROR] ${DIR}/${name} is missing; run scripts/provision_mandate_secrets.sh first"
        exit 1
    fi
done
OWNER_PASSWORD="$(cat "${DIR}/postgres-owner-password")"
APP_PASSWORD="$(cat "${DIR}/postgres-app-password")"

${ADMIN_PSQL} -v ON_ERROR_STOP=1 -q <<SQL
SELECT format('CREATE ROLE mandate_owner LOGIN PASSWORD %L', '${OWNER_PASSWORD}')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mandate_owner') \gexec
SELECT format('ALTER ROLE mandate_owner LOGIN PASSWORD %L', '${OWNER_PASSWORD}') \gexec
SELECT format('CREATE ROLE mandate_app LOGIN PASSWORD %L', '${APP_PASSWORD}')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mandate_app') \gexec
SELECT format('ALTER ROLE mandate_app LOGIN PASSWORD %L', '${APP_PASSWORD}') \gexec
SELECT format('CREATE DATABASE %I OWNER mandate_owner', '${DB_NAME}')
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = '${DB_NAME}') \gexec
SQL
echo "[OK] roles mandate_owner and mandate_app, database ${DB_NAME}"

cd "${REPO_ROOT}"
POSTGRES_PASSWORD_FILE="${DIR}/postgres-app-password" \
POSTGRES_MIGRATION_USER=mandate_owner \
POSTGRES_MIGRATION_PASSWORD_FILE="${DIR}/postgres-owner-password" \
    ./scripts/run_postgres_migration.sh head
