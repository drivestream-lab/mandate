# Tests

| Folder | What | Runs |
| --- | --- | --- |
| `tests/unit/` | Pure rules and properties; no IO | `make test` |
| `tests/integration/` | Each seam live: Postgres, Temporal, Paperclip 3190, the GitHub sandbox repos | `make verify`, first |
| `tests/verify/` | Black-box scenarios through the operator ingress only; never import `src/` | `make verify`, after integration |

Nothing is faked (ADR-012). `make verify` reads the verify env file, `.env.verify`.

## The infrastructure

Mandate uses what exists and names it in `.env.verify` / `.env.walk` (from the committed
`.example` files; KD, 9 Dec 2026):

- Postgres: lab-postgres on 127.0.0.1:5432; database `mandate_verify_<label>` or
  `mandate_walk_<label>` (any other name is refused at start); roles `mandate_owner` and
  `mandate_app`, shared by both databases.
- Temporal: lab-temporal on 127.0.0.1:7233, namespace `mandate`; task queue
  `mandate-verify` or `mandate-walk`.
- Paperclip: the probe on 127.0.0.1:3190, company "Mandate Sandbox", Mandate's existing board key
  (`PAPERCLIP_BOARD_KEY_FILE`).
- GitHub: the mandate-test Apps (`~/.mandate/secrets/test`, `test-2`, `test-3`, `test-4`) on the
  mandate-sandbox repos.

`make deploy` never creates, starts or changes any of these, and never migrates.

## One-time steps (a person runs them; idempotent)

From the repo root, for the verify database:

```bash
cp .env.verify.example .env.verify            # set POSTGRES_DB's label if not g2
scripts/provision_mandate_secrets.sh .env.verify
ADMIN_PSQL="docker exec -i lab-postgres psql -U adh -d postgres" \
    scripts/provision_postgres.sh .env.verify # roles, database, then run_postgres_migration.sh head
```

The desk volume (`DESK_VOLUME`, shared with the agents' runner) is external, and Mandate's
containers run as `DESK_OWNER` (502:20), so its root must belong to that owner, or `/health`
reports the desk down (9 Dec 2026):

```bash
docker volume create mandate-sandbox-desk     # if it does not exist yet
docker run --rm -v mandate-sandbox-desk:/desk alpine chown 502:20 /desk
```

For a walk, the same with `.env.walk`. A new migration later is applied with the second command
again (it re-runs `run_postgres_migration.sh head`).

## Purge (a person runs it)

Removes one deployment's data, scoped by its env file, never the infrastructure: terminates the
running workflows on its task queue, cancels its initiatives' issue trees in the company (tree
hold, mode cancel), closes the forge App's PRs from `initiative/<id>` and deletes those branches on
the sandbox repos, then drops and recreates the database and re-applies the migrations.

```bash
make deploy-down
ADMIN_PSQL="docker exec -i lab-postgres psql -U adh -d postgres" \
    scripts/purge_mandate_data.sh .env.verify
# a walk database needs its name confirmed:
ADMIN_PSQL=... scripts/purge_mandate_data.sh .env.walk --confirm mandate_walk_01
```
