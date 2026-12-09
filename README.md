# mandate

Greenfield in progress. On 8 Dec 2026 the old code, ADRs, journeys, policy and design notes were removed (wave G-1, "clear the decks"). The new build follows the greenfield plan in [`docs/plan/implementation-plan.md`](docs/plan/implementation-plan.md); the product vision is in [`docs/vision.md`](docs/vision.md).

The state before the deletion is tagged and stays recoverable:

- `pre-greenfield` (develop 46046c9)
- `pre-greenfield-r6b`

Ports come from those tags, one task at a time.

## What is here

- `src/`: the service: the API (`src.main`) and the worker (`src.worker_main`), one image (ADR-001).
- `docker/`, `.env.verify.example`, `.env.walk.example`: deploying Mandate's own containers onto the existing infrastructure (ADR-012).
- `postgres_migrations/`, `scripts/`: migrations (created by script, applied by a person; ADR-011), and the person-run provision and purge scripts.
- `docs/`: the vision, the plan, and the specification (the product and engineering PRDs are in `docs/specification/product/`).
- `.github/`, `.claude/agents/`, `Makefile`: the build tooling. The builder and verifier flow is in `CLAUDE.md`.
- `docs/specification/product/mandate-core.md`: the `mandate` repo's slice of the spec; the WorkManifest playbook refers to it.

## Checks

```bash
make setup     # .venv and packages
make check     # Black, Ruff, pyright, import-linter, vulture
make test      # tests/unit/ only
```

## Deploy and verify

Mandate runs on existing, long-lived infrastructure (lab-postgres, lab Temporal, the probe
Paperclip on 3190, the mandate-test Apps), named in `.env.verify` or `.env.walk` (copy the
`.example`; no secrets, only file paths). `make deploy` starts only Mandate's containers.

```bash
make deploy              # ENV=verify (default) or ENV=walk; stops if the database is behind head
make verify              # tests/integration/ then tests/verify/, on the verify deployment
make deploy-down         # removes Mandate's containers only
```

The one-time steps a person runs, and the purge, are in [`tests/README.md`](tests/README.md).
