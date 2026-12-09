# ADR-012: Testing with real agents

- Date: 9 Dec 2026
- Plan: D4, D6, section 5; risks 1 and 8
- Learnings: C2, I1, I2, J2, J3

## Context

Mandate's value is that it behaves correctly with real agents in a real Paperclip and real GitHub. Fakes hid failures in the earlier build, and its scripted test agents never met the turn contract problems real agents hit in G0 (F1 to F3). Both 901 and 902 stopped at kill assumptions the sandbox could not confirm (I2). A readiness round costs about 10 minutes (I1). The rules' `testing-verify-flows.mdc` allows mocks in in-process pytest; Mandate is stricter.

## Decision

**Nothing is faked.** No fake, stub or mock of Paperclip, GitHub, Postgres, Temporal or the agents, at any layer. Where a condition cannot be produced live (a GitHub 502 on merge, a timer at an exact instant), the pure function that handles it is unit-tested in `engine/`.

**Layout** (KD, 9 Dec 2026). `tests/` has three parts:

| Folder | What it proves | Runs |
| --- | --- | --- |
| `tests/unit/` | Pure rules, properties and simulation: pin reading, forge path resolution, routing, policy, the ledger chain (property tests prove it detects any edit or deletion), profile comparison, idempotency keys. An injected clock | `make test`, on every commit; nothing else |
| `tests/integration/` | Each seam live against real dependencies: Mandate against the pinned Paperclip build, including the native-behaviour checks (D6: the gateway timeout, approvals executing on approve, effective profiles, `descendantOf`, tree holds, nesting through `ask` (J2, J3), the watchdog), the real GitHub sandbox repos with the Apps, Temporal and Postgres | `make verify`, after `make deploy`, first; and on every Paperclip upgrade |
| `tests/verify/` | Black-box scenarios. They drive the deployed Mandate only through its operator API ingress: they send triggers to the API endpoint (start an intake on a sandbox brief, pause, resume or stop an initiative, read health and position) and judge only by observable outcomes: the API's answers, the Paperclip issue tree and agent runs, GitHub pull requests and checks, and the ledger as read through the API. They never import `src/`. The end-to-end scenarios run real agents on Haiku 5.5 (D4) in a real Paperclip against the sandbox programme repos | `make verify`, after `tests/integration/` |

**The ingress comes first.** Black-box verify needs a trigger from G2 on, so the operator API ingress (C9) is built in G2: authenticated with the operator token, `GET /health`, the position read, and the triggers, which grow as the phases deliver them (in G2 they start the initiative workflow skeleton; hiring is real from G3, intake from G4). `make verify` reads the ingress URL and the operator token from settings, as a file path under the env file's `MANDATE_SECRETS_DIR`.

**Scenario briefs carry confirmable assumptions** (I2): a scenario's brief only names assumptions the sandbox can actually confirm, so a scenario proves Mandate and not the brief.

**Budgets.** Each end-to-end scenario has a token and time budget; a scenario over budget fails and says so (I1).

**Traceability.** Every test carries `@pytest.mark.req("<id>")` with a product PRD requirement id such as `GTE-03`; the build fails if a built requirement has no test.

**Verification is black-box.** The verifier deploys with `make deploy` and judges only by what the deployed system does under `make verify`, watching the step issues and agent runs in Paperclip while the `tests/verify/` scenarios run (plan section 5). It does not judge by reading the code. `make deploy` and `make verify` run nothing until G2; phases before G2 are verified by `make check`, `make test` and review.

**Where the scenarios run** (KD, 9 Dec 2026). On the existing, long-lived infrastructure; there is no throwaway stack. `make deploy ENV=verify|walk` builds and starts only Mandate's own containers (the API, the worker and the github-mcp-server sidecar) and never creates, starts or changes Postgres, Temporal or Paperclip. Every name is in the env file (`.env.verify` or `.env.walk`, gitignored, from the committed `.env.verify.example` and `.env.walk.example`; no secrets, only file paths): lab-postgres with a database `mandate_verify_<label>` or `mandate_walk_<label>` (ADR-011), lab Temporal in the existing namespace `mandate` with a task queue per purpose, the probe Paperclip on 3190 in its existing company "Mandate Sandbox" with Mandate's existing board key, and the mandate-test Apps. `make verify` always uses the verify env; `make deploy-down` removes only Mandate's containers. One-time steps and the purge are person-run scripts (`scripts/provision_mandate_secrets.sh`, `scripts/provision_postgres.sh`, `scripts/purge_mandate_data.sh`, each taking the env file); the purge is scoped by the env file's names, never the infrastructure, and a walk database needs an explicit confirmation.

## Consequences

- End-to-end scenarios are slow and cost tokens; unit tests stay fast and pure.
- A Paperclip upgrade is adopted only after the native-behaviour checks in `tests/integration/` pass on it.
- A scenario can only test what the ingress exposes, so the ingress grows with each phase's triggers and reads; there is no back door for tests.
- Verify and walk deployments share Paperclip's company and Temporal's namespace, so a scenario must scope what it reads to its own initiatives, and the purge removes only what the env file's database records.
- A failure in a scenario points at a step issue or an agent run in Paperclip, which is where the verifier reports it.

## Out of scope

- Fault injection, upgrade tests and drills (G13).
- The sandbox and Conduit fix stages after the last wave.
