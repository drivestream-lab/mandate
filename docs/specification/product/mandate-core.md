# Mandate core: product specification

> This is the `mandate` repo's slice of INIT-MANDATE-001. Programme-level intent lives in `INIT-MANDATE-001.md` (product PRD, requirement text) and `INIT-MANDATE-001-engineering.md` (engineering-ready PRD: components, seams, data, flows, rules), both in this folder. Where this file and those disagree, raise it; do not pick one silently. Decisions are in `../adr/`; status per requirement is in `../as-built/requirements.md`. Rewritten on 9 Dec 2026 (G1-02) to the greenfield re-plan.

## What this repo builds

All of Mandate, as one Python service in one image with two processes (ADR-001): the API process (Mandate's MCP interface for agents, the read-only GitHub front, the operator API) and the Temporal worker (the initiative, gate-visit and programme workflows and their activities). It builds the components C1 to C9 of the engineering-ready PRD: hiring, intake, handoff and ask, the router, gates, policy and the ceiling, the watcher, the ledger and the operator surface. There is no Paperclip plugin and no other Mandate repo (ADR-004, ADR-006).

## Current scope: W1 and W2, built as G2 to G6

Waves and tasks are in `docs/plan/implementation-plan.md` (sections 11 and 14) and the tracker `docs/plan/todo.md`.

| Greenfield wave | Delivers | Requirements |
| --- | --- | --- |
| G2 Foundation | The `src/` skeleton, the ledger, the clients, the pin reader, the MCP interface, the read-only GitHub front, the initiative workflow skeleton, the native-behaviour suite | REQ-24, REQ-55 |
| G3 Hiring (C1) | A programme hired and ready, every agent's effective profile checked | REQ-01, REQ-02, REQ-05, REQ-08, REQ-128 |
| G4 Intake, handoff, ask and routing (C2, C3, C4, C7 watchdog) | Brief to PRD pull request opened by the forge App, by real agents, under one issue tree | REQ-10, REQ-11, REQ-12, REQ-13, REQ-21, REQ-22, REQ-23, REQ-25, REQ-27, REQ-29, REQ-32, REQ-44, REQ-123, REQ-124, REQ-125 |
| G5 Gates and ceiling (C5, C6, C7 timers) | The PRD merged through the gate; approvals and rejections at the ceiling; escalation of a stale step | REQ-09, REQ-30, REQ-39, REQ-40, REQ-42, REQ-43, REQ-54, REQ-63, REQ-86, REQ-88, REQ-89, REQ-121, REQ-126, REQ-127 |
| G6 Spec lane and W2 acceptance (C9) | The spec lane walked and merged; the operator API; KD's live walk | REQ-26 |

REQ-120 (how Mandate is built until programme two) is in force from G-1 and recorded in `CLAUDE.md` and plan section 5.

**W1 and W2 requirements that move later** (the product PRD's wave table assigns them to W1 or W2):

| Requirements | Moves to | Why |
| --- | --- | --- |
| REQ-60, REQ-61, REQ-62, REQ-108 | G7 (W3) | Run-signed wave evidence comes with the implement lane; `mandate-verify` was removed in G-1 |
| REQ-103, REQ-118, REQ-06 | G10 (W6) | Sealed calls and earned autonomy; the sandbox runs agent autonomy (D22) |
| REQ-03, REQ-04, REQ-68, REQ-104 | G8 (W4) | Programme setup through Launchpad, triage intake (where outside content enters) and issue copies |
| REQ-33, REQ-122 | G9 (W5) | Measures, and detecting merges made around the gate |
| REQ-34, REQ-35, REQ-38 | G12 (W8) | Codebase context; in W2 agents read files through the read-only GitHub tool |

## Capabilities to components

| Capability | Component (engineering PRD section 2) | Packages (ADR-001) |
| --- | --- | --- |
| CAP-01, CAP-02 Programme setup and hiring | C1 Hiring | `business_services/hiring/`, `engine/hiring/`, programme workflow |
| CAP-03 Outline intake | C2 Intake | `business_services/intake/` |
| CAP-05, CAP-06 Workflow execution and readiness | C3 Handoff and ask, C4 Router | `api/mcp/`, `business_services/handoff/`, `engine/pin/`, `engine/routing/`, `workflows/` |
| CAP-08 Gate decisions | C5 Gates | `business_services/gates/`, gate-visit workflow |
| CAP-14 Policy, CAP-17 Escalation | C6 Policy and ceiling, C7 Watcher | `engine/policy/`, `business_services/ceiling/` |
| CAP-10 Ledger | C8 Ledger | `database/postgres/`, `business_services/ledger/`, `engine/ledger/` |
| CAP-16 Control tower (W2 part) | C9 Operator surface | `api/` |
| CAP-18 Resilience | All, through Temporal and idempotency keys | `workflows/`, `activities/` |
| CAP-22 Agent organisation | C2, C3, C4, C7 | as above, with `infra_services/paperclip_service.py` |

Every outward call goes through `infra_services/`: `paperclip_service.py`, `github_app_service.py`, `temporal_client_service.py`, `desk_service.py`, `check_runner_service.py`.

## Seams, data, flows and rules

These are in the engineering-ready PRD and are not repeated here: seams CTR-01 to CTR-08 (section 3), the conceptual data model (section 4), the key flows (section 5) and the engineering rules ER-01 to ER-16 (section 6). The non-negotiables in `CLAUDE.md` quote the rules every change is checked against (ER-04 Mandate never judges, ER-09 unknown means stop).

## Test strategy

ADR-012. `make check` and `make test` on every commit; `make deploy`, `make verify` and `make journeys` live from G2, run by the verifier as a black box. Every test carries its `@pytest.mark.req("REQ-nn")` marker.
