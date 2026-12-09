# ADR-012: Testing with real agents

- Date: 9 Dec 2026
- Plan: D4, D6, section 5; risks 1 and 8
- Learnings: C2, I1, I2, J2, J3

## Context

Mandate's value is that it behaves correctly with real agents in a real Paperclip and real GitHub. Fakes hid failures in the earlier build, and its scripted test agents never met the turn contract problems real agents hit in G0 (F1 to F3). Both 901 and 902 stopped at kill assumptions the sandbox could not confirm (I2). A readiness round costs about 10 minutes (I1). The rules' `testing-verify-flows.mdc` allows mocks in in-process pytest; Mandate is stricter.

## Decision

**Nothing is faked.** No fake, stub or mock of Paperclip, GitHub, Postgres, Temporal or the agents, at any layer. Where a condition cannot be produced live (a GitHub 502 on merge, a timer at an exact instant), the pure function that handles it is unit-tested in `engine/`.

**Layers.**

| Layer | What it proves | Runs |
| --- | --- | --- |
| `tests/unit/`, `tests/properties/`, `tests/simulation/` | Pure rules: pin reading, forge path resolution, routing, policy, the ledger chain (property tests prove it detects any edit or deletion), profile comparison, idempotency keys. An injected clock | `make test`, on every commit |
| `tests/verify/` contract tests | Each seam live: Mandate against the pinned Paperclip build, real GitHub sandbox repos with the Apps, Temporal and Postgres | `make verify`, after `make deploy` |
| Native-behaviour suite | Every Paperclip behaviour Mandate relies on, on the pinned build (D6): the gateway timeout, approvals executing on approve, effective profiles, `descendantOf`, tree holds, nesting through `ask` (J2, J3), the watchdog | `make verify`, and on every Paperclip upgrade |
| `tests/journeys/` | End-to-end flows by real agents on Haiku 5.5 (D4) in a real Paperclip, against the sandbox programme repos | `make journeys` |

**Journey briefs carry confirmable assumptions** (I2): a journey's brief only names assumptions the sandbox can actually confirm, so a journey proves Mandate and not the brief.

**Budgets.** Each journey has a token and time budget; a journey over budget fails and says so (I1).

**Traceability.** Every test carries `@pytest.mark.req("REQ-nn")`; the build fails if a requirement has no test.

**Verification is black-box.** The verifier deploys with `make deploy` and judges only by what the deployed system does under `make verify` and the journeys, watching the step issues and agent runs in Paperclip while they run (plan section 5). It does not judge by reading the code. `make deploy`, `make verify` and `make journeys` run nothing until G2; phases before G2 are verified by `make check`, `make test` and review.

## Consequences

- Journeys are slow and cost tokens; unit tests stay fast and pure.
- A Paperclip upgrade is adopted only after the native-behaviour suite passes on it.
- A failure in a journey points at a step issue or an agent run in Paperclip, which is where the verifier reports it.

## Out of scope

- Fault injection, upgrade tests and drills (G13).
- The sandbox and Conduit fix stages after the last wave.

## Open questions

1. **Where journeys run.** The rules and the earlier stack used an ephemeral pinned Paperclip per run; the plan's G3 exit names a fresh programme on 3190. Options: (a) `make deploy` brings up an ephemeral pinned stack and journeys run there, while KD's live checks use 3190; (b) journeys run on 3190 with a fresh company per run. Recommendation: (a) for `make journeys`, keeping 3190 for KD's live walks.
