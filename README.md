# mandate

Greenfield in progress. On 8 Dec 2026 the old code, ADRs, journeys, policy and design notes were removed (wave G-1, "clear the decks"). The new build follows the greenfield plan in [`docs/plan/implementation-plan.md`](docs/plan/implementation-plan.md); the product vision is in [`docs/vision.md`](docs/vision.md).

The state before the deletion is tagged and stays recoverable:

- `pre-greenfield` (develop 46046c9)
- `pre-greenfield-r6b`

Ports come from those tags, one task at a time.

## What is here

- `src/`: an empty package.
- `docs/`: the vision, the plan, and the specification (the product and engineering PRDs are in `docs/specification/product/`).
- `.github/`, `.claude/agents/`, `Makefile`: the build tooling. The builder and verifier flow is in `CLAUDE.md`.
- `docs/specification/product/mandate-core.md`: the `mandate` repo's slice of the spec; the WorkManifest playbook refers to it.

## Checks

```bash
make setup     # .venv and packages
make check     # Black, Ruff, pyright, import-linter, vulture
make test      # tests/unit/ only (a smoke test and the requirement-coverage helper)
```

`make deploy`, `make verify`, `make run` and `make integration` run nothing yet and say so. From G2, `make verify` runs `tests/integration/` and then the black-box `tests/verify/` scenarios, which drive Mandate only through its operator API ingress (ADR-012).
