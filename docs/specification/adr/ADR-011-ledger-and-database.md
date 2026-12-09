# ADR-011: The ledger and the database

- Date: 9 Dec 2026
- Plan: section 2 (principle 4.6), D1, D26; component C8
- Learnings: D1, D6, G6, J1

## Context

Mandate's ledger is the record of what happened and who decided: checks, commits, pull requests, decisions, who answered or authorised (agent or person), approval ids, attestations and escalations. G0 recorded authorisers by hand (G6, D6) and approval ids (D1); the trail must tie to the initiative and lane (J1, D26). The rules fix how migrations are made (`database-migrations.mdc`).

## Decision

**One database per deployment, named by purpose, with one Postgres schema per capability** (for example `ledger`, `hiring`, `policy`); each repository touches only its own schema. The database lives on an existing Postgres server (lab-postgres) and is named `mandate_verify_<label>` for verify runs or `mandate_walk_<label>` for KD's walks (KD, 9 Dec 2026); settings refuse any other name at start. Temporal persists to its own database.

**Roles by duty**, shared by the verify and walk databases. `mandate_owner` owns every object and is used only by the human-run migration script. `mandate_app` is the runtime role, with only `INSERT` and `SELECT` on `ledger.entries`. A trigger rejects `UPDATE` and `DELETE` on the ledger, for every role, except in a migration explicitly marked for it.

**Migrations** are created only with `scripts/create_postgres_migration.sh` (Alembic autogenerate), reviewed by the builder, and applied only by a human with `scripts/run_postgres_migration.sh`. Creating a database and its roles, and applying the migrations to it, is the person-run `scripts/provision_postgres.sh <env file>`; recreating it is part of the person-run `scripts/purge_mandate_data.sh <env file>`. Mandate never migrates: at start the runtime role reads `alembic_version` and the service stops, naming the command, when the database is behind the code's head revision; `make deploy` runs the same check first.

**Ledger entries** are append-only. Each entry carries:

- a sequence number, the previous entry's hash and its own hash (a hash chain);
- the programme, initiative and lane (D26), and the step or gate visit;
- its type (check, commit, pull request, decision, authorisation, answer, approval, attestation, merge, escalation, override, hire, policy citation and the like) and a typed Pydantic payload;
- the actor (agent id, person, or App acting for one of them) and, where one exists, the authoriser or approver and the approval id;
- the version stamp (ER-05): pin, Paperclip build, hiring manifest hash, policy version, model, Mandate release;
- an idempotency key, unique, so a repeated activity writes once (ADR-003).

A correction is a new entry that references the original. Secrets and personal data never enter an entry (ER-08, ER-11).

**Settled (KD, 9 Dec 2026).** There is no outbox table (ADR-003). The daily signed checkpoint of the chain, and the repo that holds it, are deferred to the wave that builds the audit export; W2 keeps the hash chain only.

## Consequences

- The database prevents tampering and the hash chain detects it; property tests prove the chain detects any edit or deletion (ADR-012).
- Every Mandate act can be traced to an initiative, a lane, an actor and a version.
- Entries are written by activities, so the ledger write and the action it records share one idempotency key.

## Out of scope

- The daily signed checkpoint of the chain and the audit export (later waves).
- Measures and DORA metrics built on the ledger (G9, G12).
