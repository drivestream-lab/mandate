#!/usr/bin/env bash
# Person-run: purge one Mandate deployment's data, scoped by the names in its env file (KD,
# 9 Dec 2026). Never run by an agent. It refuses a database that is not mandate_verify_<label> or
# mandate_walk_<label>, and a walk database needs --confirm <database name>.
#
#   scripts/purge_mandate_data.sh .env.verify
#   scripts/purge_mandate_data.sh .env.walk --confirm mandate_walk_01
#
# Steps: terminate the workflows on this deployment's task queue; cancel its initiatives' issue
# trees in the configured Paperclip company; close the forge App's PRs from initiative/<id> and
# delete those branches on the sandbox repos; then drop and recreate the database and re-apply the
# migrations (scripts/provision_postgres.sh). Needs ADMIN_PSQL, as provision_postgres.sh does.
# Make deploy-down for the env first, so no worker writes while the database is dropped.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE="${1:?usage: purge_mandate_data.sh <env file> [--confirm <database>]}"
CONFIRM="${3:-}"
[ "${2:-}" = "" ] || [ "${2}" = "--confirm" ] || { echo "[ERROR] unknown option ${2}"; exit 1; }
[ -f "${ENV_FILE}" ] || { echo "[ERROR] ${ENV_FILE} is missing"; exit 1; }
ENV_FILE="$(cd "$(dirname "${ENV_FILE}")" && pwd)/$(basename "${ENV_FILE}")"
set -a; . "${ENV_FILE}"; set +a
: "${ADMIN_PSQL:?set ADMIN_PSQL to a superuser psql command (see provision_postgres.sh)}"

DB_NAME="${POSTGRES_DB:?POSTGRES_DB is not set in ${ENV_FILE}}"
case "${DB_NAME}" in
    mandate_verify_?*) ;;
    mandate_walk_?*)
        if [ "${CONFIRM}" != "${DB_NAME}" ]; then
            echo "[ERROR] ${DB_NAME} is a walk database: pass --confirm ${DB_NAME} to purge it"; exit 1
        fi ;;
    *) echo "[ERROR] POSTGRES_DB=${DB_NAME} is refused: only mandate_verify_* or mandate_walk_*"; exit 1 ;;
esac
if docker compose --env-file "${ENV_FILE}" -f "${REPO_ROOT}/docker/compose.yml" ps -q 2>/dev/null | grep -q .; then
    echo "[ERROR] Mandate (${MANDATE_ENV}) is running: make deploy-down ENV=${MANDATE_ENV} first"; exit 1
fi

cd "${REPO_ROOT}"
POSTGRES_PASSWORD_FILE="${MANDATE_SECRETS_DIR}/postgres-app-password" \
    .venv/bin/python -m scripts.purge_mandate_data

${ADMIN_PSQL} -v ON_ERROR_STOP=1 -q <<SQL
DROP DATABASE IF EXISTS "${DB_NAME}" WITH (FORCE);
SQL
echo "[OK] database ${DB_NAME} dropped"
./scripts/provision_postgres.sh "${ENV_FILE}"
