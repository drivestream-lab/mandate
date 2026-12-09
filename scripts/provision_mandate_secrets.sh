#!/usr/bin/env bash
# One-time, run by a person: Mandate's own secret files in MANDATE_SECRETS_DIR (named in .env;
# ADR-005). Idempotent: an existing file is never overwritten. Prints file names only, never a value.
# The Paperclip board key and the GitHub App keys already exist; .env names their files.
#
#   operator-token          the operator ingress token (make verify reads it)
#   connector-token         the bearer token Paperclip's gateway sends to /mcp and /github/mcp
#   postgres-app-password   mandate_app's password (provision_postgres.sh sets it on the server)
#   postgres-owner-password mandate_owner's password (migrations only)
set -euo pipefail

ENV_FILE="${1:?usage: provision_mandate_secrets.sh <env file>}"
[ -f "${ENV_FILE}" ] || { echo "[ERROR] ${ENV_FILE} is missing: copy its .example"; exit 1; }
set -a; . "${ENV_FILE}"; set +a
DIR="${MANDATE_SECRETS_DIR:?MANDATE_SECRETS_DIR is not set in .env}"

umask 077
mkdir -p "${DIR}"
chmod 700 "${DIR}"

for name in operator-token connector-token postgres-app-password postgres-owner-password; do
    if [ -s "${DIR}/${name}" ]; then
        echo "[OK] ${name} exists; left as it is"
    else
        openssl rand -hex 32 > "${DIR}/${name}"
        echo "[OK] ${name} written"
    fi
done

for name in PAPERCLIP_BOARD_KEY_FILE; do
    if [ -s "${!name}" ]; then echo "[OK] ${name} names an existing file"
    else echo "[ERROR] ${name} (${!name}) is missing or empty"; exit 1; fi
done
