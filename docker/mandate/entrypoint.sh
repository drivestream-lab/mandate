#!/bin/bash
set -e

echo "[INFO] Starting mandate with database migrations"

# The entrypoint must start as root: it reads both files, runs the migrations, then drops to
# the app user for the service, so the owner's file can be mode 600 and unreadable to the
# service. Started as anyone else it cannot hide that file, so it refuses.
if [ "$(id -u)" != "0" ]; then
    echo "[ERROR] must start as root to protect the owner password; refusing to start"
    exit 1
fi
# Two credential sets, never mixed. The app's (POSTGRES_USER, POSTGRES_PASSWORD_FILE) is the
# service's connection; the owner's (POSTGRES_MIGRATION_USER, POSTGRES_MIGRATION_PASSWORD_FILE)
# runs the migrations only. Each password is a file read by path; no password travels as an
# environment value, and neither set stands in for the other. A missing key or an unreadable
# file stops the start and names it.
for key in POSTGRES_USER POSTGRES_PASSWORD_FILE POSTGRES_MIGRATION_USER POSTGRES_MIGRATION_PASSWORD_FILE; do
    if [ -z "${!key:-}" ]; then
        echo "[ERROR] ${key} is not set; refusing to start (no fallback to the other credential set)"
        exit 1
    fi
done
for key in POSTGRES_PASSWORD POSTGRES_MIGRATION_PASSWORD PGPASSWORD; do
    if [ -n "${!key+x}" ]; then
        echo "[ERROR] ${key} is set; passwords are read from the POSTGRES_*_FILE files, never from the environment"
        exit 1
    fi
done
for key in POSTGRES_PASSWORD_FILE POSTGRES_MIGRATION_PASSWORD_FILE; do
    if [ ! -r "${!key}" ]; then
        echo "[ERROR] ${key}: ${!key} is missing or unreadable; refusing to start"
        exit 1
    fi
done

SERVICE_USER=app
DROP=(setpriv --reuid="${SERVICE_USER}" --regid="${SERVICE_USER}" --init-groups)
if "${DROP[@]}" test -r "${POSTGRES_MIGRATION_PASSWORD_FILE}"; then
    echo "[ERROR] POSTGRES_MIGRATION_PASSWORD_FILE is readable by the service user; make it owner-only (mode 600, root)"
    exit 1
fi

wait_for_db() {
    python -c "
import os, sys, time
from urllib.parse import quote_plus
from sqlalchemy import create_engine, text

def check_postgres():
    try:
        db_host = os.getenv('POSTGRES_HOST', 'localhost')
        db_port = os.getenv('POSTGRES_PORT', '5432')
        db_name = os.getenv('POSTGRES_DB', 'ds_mandate_db')
        db_user = os.environ['POSTGRES_USER']
        db_pass = open(os.environ['POSTGRES_PASSWORD_FILE']).read().strip()
        db_pass_encoded = quote_plus(db_pass)
        connection_string = f'postgresql+psycopg2://{db_user}:{db_pass_encoded}@{db_host}:{db_port}/{db_name}'
        engine = create_engine(connection_string)
        with engine.connect() as conn:
            conn.execute(text('SELECT 1'))
        print('[OK] PostgreSQL is ready')
        return True
    except Exception as e:
        print(f'[ERROR] PostgreSQL not ready: {e}')
        return False

for _ in range(60):
    if check_postgres():
        sys.exit(0)
    time.sleep(1)
print('[ERROR] Database not ready after 60 seconds')
sys.exit(1)
"
}

wait_for_db
# MANDATE_PROCESS picks what this container runs: the API service (the default), which also
# applies the migrations, or the Temporal worker that walks the lane, which waits for the database
# and never migrates (one process owns the schema).
case "${MANDATE_PROCESS:-service}" in
    service)
        PYTHONDONTWRITEBYTECODE=1 ./scripts/run_postgres_migration.sh
        MODULE=src.main
        ;;
    worker)
        MODULE=src.worker_main
        ;;
    *)
        echo "[ERROR] MANDATE_PROCESS must be service or worker, not ${MANDATE_PROCESS}; refusing to start"
        exit 1
        ;;
esac
# The process starts as the app user, without the owner's user or file path in its environment.
exec "${DROP[@]}" env -u POSTGRES_MIGRATION_USER -u POSTGRES_MIGRATION_PASSWORD_FILE HOME=/app python -m "${MODULE}"
