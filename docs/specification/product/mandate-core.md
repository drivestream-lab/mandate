# Mandate core

The `mandate` repo's slice of INIT-MANDATE-001. Where this index and the documents it points to disagree, raise it; do not pick one silently.

## What this repo builds

All of Mandate, as one Python service in one image with two processes (ADR-001): the API process (Mandate's MCP interface for agents, the read-only GitHub front and the operator API) and the Temporal worker (the initiative, gate-visit and programme workflows and their activities). It is the trust layer between persona agents working natively in Paperclip, the method in the pin and the record in GitHub: it hires the team, starts initiatives, publishes and routes handed-off work, runs gates, holds the org ceiling, watches lanes and keeps the ledger. There is no Paperclip plugin and no other Mandate repo (ADR-004, ADR-006).

## Documents

| Document | Holds |
| --- | --- |
| [`INIT-MANDATE-001.md`](INIT-MANDATE-001.md) | Product PRD: problem, actors, outcome, scope, success measures, and the requirements with their acceptance |
| [`INIT-MANDATE-001-engineering.md`](INIT-MANDATE-001-engineering.md) | Engineering-ready PRD: components, seams (CTR-01 to CTR-09), data, flows, rules (ER) and decisions (EOQ) |
| [`../adr/`](../adr/README.md) | Why it is built this way: ADR-001 to ADR-012 |
| [`../as-built/requirements.md`](../as-built/requirements.md) | What is live, per requirement |
| `docs/plan/implementation-plan.md`, `docs/plan/todo.md` | Waves, the WorkManifest (section 14) and the tracker |

## Components

| Component | Requirement prefix | Wave |
| --- | --- | --- |
| C1 Hiring | `HIR` | G3 |
| C2 Intake | `INT` | G4 |
| C3 Handoff and ask | `HND` | G4 |
| C4 Router | `RTE` | G2 (the pin reader), G4, G5, G6 |
| C5 Gates | `GTE` | G5 |
| C6 Policy and ceiling | `CEL` | G5 |
| C7 Watcher | `WCH` | G4 (the watchdog per step), G5 (timers) |
| C8 Ledger | `LED` | G2, G5 |
| C9 Operator API | `OPS` | G2 (the ingress), growing to G6 |

Tests (ADR-012): `tests/unit/` (run by `make test`), `tests/integration/` and the black-box `tests/verify/` scenarios, which drive Mandate only through the operator ingress (both run by `make verify`). Every test carries its `@pytest.mark.req("<id>")` marker.
