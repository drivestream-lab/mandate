# ADR-001: Code structure and layering

- Date: 9 Dec 2026
- Plan: D2, D3, section 5; components C1 to C9
- Learnings: A1, A4, G3

## Context

The code tree is greenfield (D2). `python-services-rules` v0.5.12 (`.cursor/rules/`, never edited here) fixes the layered `src/` layout, naming, DI, typing and tooling for every service in the org. Those rules have no slot for Temporal workflows or activities, and they were written for HTTP services behind a platform identity provider, not for an MCP server behind Paperclip's connector gateway (A1). Mandate's tool calls arrive as Temporal Updates (A4), so the worker process is as central as the API. This ADR maps the rules onto Mandate; it does not restate them.

## Decision

**One repo, one image, two entry points.** `mandate` builds one container image. `src/main.py` starts the API process (FastAPI app from `app.create_app()`, with Mandate's MCP interface and the read-only GitHub front mounted in it, ADR-004). `src/worker_main.py` starts the Temporal worker. Both use the same `configure_container()` composition root. There is no third process and no plugin.

**Packages.** The rules' packages apply unchanged: `configs/`, `logging/`, `di/`, `exceptions/`, `models/`, `utils/`, `api/`, `business_services/`, `infra_services/`, `database/`, `engine/`. Mandate adds two:

| Package | Holds | May import |
| --- | --- | --- |
| `workflows/` | Temporal workflow definitions (deterministic) | `engine/`, `models/`, `temporalio.workflow` |
| `activities/` | Temporal activities: thin adapters that call one business service each | `business_services/`, `models/` |

Inside the rule layers:

- `api/` holds the HTTP routes, the MCP tool handlers (`api/mcp/`) and the GitHub front route. A tool handler validates input, reads the caller identity (ADR-004) and calls a business service; it never talks to Temporal or Paperclip directly.
- `engine/` holds pure rules with no IO: the pin reader (it parses pin content handed to it; reading files is infra), forge path resolution from the pin, routing from the pin's `Next:` line and workflow outcomes, policy evaluation, the ledger hash chain, profile comparison for hiring.
- `infra_services/` is the only layer that talks to Paperclip, GitHub, Temporal, LiteLLM, git and `check.py`: for example `paperclip_service.py`, `github_app_service.py` (one client per App role, ADR-005), `temporal_client_service.py`, `desk_service.py` (git with porcelain read as `-z`, unstripped, G3), `check_runner_service.py`.
- `database/postgres/` follows the repository pattern; ADR-011 sets the schemas and grants.

**Activities are called by typed name.** Each activity has a `StrEnum` name and Pydantic input and output models in `models/`. A unit test checks that every name is registered in `worker_main.py`.

**Extension points** are typed `Protocol`s with a `StrEnum` registry, bound in `di/modules/`.

**Enforcement.** import-linter contracts in `.importlinter` enforce the rules' layer contract (`api` to `business_services` to repository to schema) plus: `engine` imports no IO layer; only `workflows` imports `temporalio.workflow`; `workflows` imports only `engine` and `models`; `activities` imports only `business_services` and `models`; only `infra_services` imports the Paperclip, GitHub, Temporal client, LiteLLM and subprocess libraries. pyright strict, Black, Ruff and the contracts run in `make check` from the first commit of G2.

**Tests layout** (KD, 9 Dec 2026). `tests/` has three folders: `tests/unit/` (pure rules, properties and simulation, run by `make test`), `tests/integration/` (each seam live, run by `make verify`) and `tests/verify/` (black-box scenarios that drive the deployed Mandate only through the operator API ingress and never import `src/`, run by `make verify` after the integration tests). There is no `tests/journeys/`, `tests/properties/` or `tests/simulation/`. Shared test helpers live in `tests/_helpers/`.

**Purpose names.** Modules, files, functions, tests, fixtures, scripts and branches are named for what they do. Serial ids (requirement ids such as `HIR-01`, CTR, ER, AD, PL, D, C, task ids) appear in code only as `@pytest.mark.req("HIR-01")` markers carrying a product PRD requirement id, which the coverage check reads.

**How the rules map.**

| Rule | Applied as |
| --- | --- |
| `architecture.mdc` | As written, plus `workflows/` and `activities/` above. The rules' RS256 JWT verification does not apply: Mandate has no platform identity issuer; inbound calls carry the connector's bearer token or a GitHub webhook signature (ADR-005) |
| `dependency-injection.mdc` | As written; both entry points share the container; settings via `get_instance()` |
| `repository-pattern.mdc`, `pydantic-schemas.mdc`, `strong-typing.mdc`, `python-imports.mdc` | As written: no `Any`, no `# type: ignore`, no `TYPE_CHECKING` imports, `StrEnum` with a `Type` suffix, Pydantic at every boundary |
| `database-migrations.mdc` | As written (ADR-011) |
| `fail-fast.mdc` | As written; Mandate's form is "unknown means stop" (ER-09) |
| `testing-verify-flows.mdc` | Layout as written; Mandate is stricter on mocks (ADR-012) |
| `spec-driven-development.mdc` | Truth hierarchy and same-PR discipline as written. Where the rule says an accepted ADR is superseded by a new one, Mandate edits the ADR in place or deletes and rewrites it (KD, 9 Dec 2026; plan section 10) |
| `infra-services.mdc`, `logging-loguru.mdc`, `python-tooling.mdc`, `http-api-conventions.mdc` | As written |

**Settled (KD, 9 Dec 2026).** `workflows/` and `activities/` are top-level packages, not inside `engine/`. Mandate's MCP interface and the GitHub front live in the API process (`api/mcp/`, `api/github_front/`); there is no third entry point.

## Consequences

- The current `.importlinter` names `src.engine.workflows`; G2 replaces it with the contracts above.
- Adding an activity is an enum value, its models, a business service method and a registration; the registry test fails until all exist.
- Workflow code can be unit-tested without IO because it sees only `engine` and `models`.

## Out of scope

- Repos and branches (ADR-006); the database (ADR-011); what each test folder proves (ADR-012).
- Any change to `python-services-rules`; none is needed.
