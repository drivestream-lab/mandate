# mandate

Greenfield in progress. On 8 Dec 2026 the old code, ADRs, journeys, policy and design notes were removed (wave G-1, "clear the decks"). The new build follows the greenfield plan in `mandate-meta` (branch `chore/greenfield-native-plan`).

The state before the deletion is tagged and stays recoverable:

- `pre-greenfield` (develop 46046c9)
- `pre-greenfield-r6b`

Ports come from those tags, one task at a time.

## What is here

- `src/`: an empty package.
- `scripts/swarm/`, `.github/`, `.claude/agents/`, `Makefile`: the build tooling.
- `docs/specification/product/mandate-core.md`: kept, the WorkManifest playbook refers to it.

## Checks

```bash
make setup     # .venv and packages
make check     # Black, Ruff, pyright, import-linter, vulture
make test      # unit tests (a smoke test and the requirement-coverage helper)
```

`make journeys`, `make deploy`, `make verify`, `make run` and `make integration` run nothing yet and say so. There are no journeys until G2.
