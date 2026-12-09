# Mandate build tracker (INIT-MANDATE-001)

This is the working checklist for the greenfield build, phase by phase. The plan (`docs/plan/implementation-plan.md`) says **what** each wave delivers and why. This file tracks **where we are**.

**How to use it**
- Each phase is built on one branch, one local commit per task. Tick an item in the commit that delivers it.
- Verification runs once per phase, not per task: nikd10x verifies the whole phase in the builder's clean worktree, then one PR per phase. Add the PR number to the phase's status row and exit line.
- An item done outside a commit (lab work, a KD walk) is ticked in the next commit, with the date.
- A phase closes when every item is ticked and its exit is met. KD confirms each exit.
- Items for Phase 3 onwards are a draft until G1-03 adds the task-level manifest. Edit them in place then; do not keep stale items.

Legend: `[x]` done, `[ ]` to do, `[~]` in progress.

| Phase | Wave | Status |
| --- | --- | --- |
| 0 | G-1 Clear the decks | Done |
| 1 | G0 Proofs on rc.7 | In progress |
| 2 | G1 Documents | Not started (ADR-001 may start early) |
| 3 | G2 Foundation | Not started |
| 4 | G3 Hiring | Not started |
| 5 | G4 Handoff and routing | Not started |
| 6 | G5 Gates and ceiling | Not started |
| 7 | G6 Watcher | Not started |
| 8 | G7 Spec lane and W2 acceptance | Not started |
| 9 | G8 to G14 (W3 to W9) | Planned later |

---

## Phase 0: G-1 Clear the decks

- [x] G-1-01 Tag `pre-greenfield` (46046c9) and `pre-greenfield-r6b` (a76cc91)
- [x] G-1-02 Close the R6b branch without merging (kept only as the tag)
- [x] G-1-03 Delete the old code, journeys and policy (#92)
- [x] G-1-04 Delete the old ADR set (#92)
- [x] G-1-05 Delete the old plans and design notes (#92, #93)
- [x] G-1-06 Retire the w2 runtime: the `w2-mandate-api` and `w2-mandate-worker` containers, the `mandate-wave` namespace's workflows and schedule, and the w2 work-item tables (the whole `mandate_wave` database was dropped)
- [x] G-1-07 Purge 3190: rc.6 agents terminated, personas restored, old issues cancelled, desk cleaned
- [x] G-1-08 Fold `mandate-meta` into `mandate`, delete `mandate-verify`, `mandate-control-tower` and `mandate-meta`, uninstall the build Apps and `mandate-lab`, remove the runner and the old lab databases, switch to the local build flow (#93, #94)
- [x] Process decisions recorded: same-worktree verify, no branch rules while building (#94); ADR numbering and Temporal layering (#95)
- [x] **Exit:** KD confirms the repos and the lab hold nothing from the old design (KD confirmed 9 Dec 2026)

## Phase 1: G0 Proofs on rc.7

Scratch services only; nothing goes into `src/`. KD sees each PoC live on 3190.

**PoC 6a: MCP-first, no plugin and no event stream** (KD, 9 Dec 2026: a plugin's `ctx.http.fetch` cannot reach a private Mandate, and the live events socket refuses a board key; both recorded as findings in `poc/g0/poc-6a-mcp-handoff/EVIDENCE.md`)

*6a-1: the handoff as an MCP tool and a Temporal Update*
- [x] Scratch MCP server with the tool `handoff` (`initiative`, `step`, `handoff path`), registered through the native connector flow with access for the PM only
- [x] Scratch Temporal initiative workflow, with the handoff handled as an Update that runs `check.py` and returns accepted or a typed refusal
- [x] One write-outline step on 3190 (MAN-395): the agent calls the tool and the answer reaches it in the same turn; tool timeout measured
- [ ] KD has seen it

*6a-2: a gateway approval as the org ceiling*
- [x] A second Mandate tool with a `require_approval` policy; the agent's call waits on an Action Request (MAN-401)
- [x] KD approves in Paperclip, and Mandate receives the approved call with its action request id (Paperclip runs it on approval; no agent retry)
- [ ] KD has seen it

*6a-3: the native task watchdog*
- [x] A task watchdog on a step's issue tree catches a stalled step, with no Mandate code (MAN-402)
- [ ] KD has seen it

**PoC 6: the PRD gate** (KD, 9 Dec 2026: #1873 stays open and unsigned as the evidence that its kill assumption ASM-01 fired; the gate runs on a fresh initiative. Evidence in `poc/g0/poc-6-prd-gate/EVIDENCE.md`)
- [x] Agents read GitHub through the official `github-mcp-server` in `--read-only` mode, fronted by Mandate on `mandate-test-3`; a write is refused by the server and by the gateway
- [x] The real loop on #1873: the Tech Lead checks ASM-01 in `mandate-sandbox-svc` (MAN-406), finds it false, and the Senior PM chooses to reshape (MAN-407); no signature on a failing head
- [x] One desk per initiative (C1/ADR-006): a git worktree at `/desk/mandate-sandbox/<id>`, which Mandate's activities take from the initiative
- [x] The fresh initiative INIT-MANDATE-902 walked by the real agents to a promoted PRD (outline, write-prd, four readiness rounds; ASM-01 fired and the shape was revised)
- [x] prd-pr-action: the Senior PM authorises (MAN-438) and Mandate's forge App opens PR #1874
- [ ] The gate App (`mandate-test`) drops its review, with attestation and signature
- [ ] The decider agent runs `sign-gate`
- [ ] Dismissal on push and re-review
- [ ] Merge into sandbox-meta `develop`
- [ ] KD has seen it

**PoC 6b: the org ceiling** (KD, 9 Dec 2026: covered by 6a-2; what it did and did not prove is in `poc/g0/poc-6a-mcp-handoff/EVIDENCE.md`)
- [x] A capped loop or override reaches KD in Paperclip (an ask-first approval card, MAN-401)
- [ ] KD answers, and the workflow resumes the right branch (approve proved; the reject branch is left to G5)
- [ ] KD has seen it

**PoC 7: the spec lane**: Dropped (KD, 9 Dec 2026): same mechanisms as the PM lane; walked first in G7
- ~~The rc.7 spec lane runs into `mandate-sandbox-svc` up to its gate and merge~~

- [ ] **Exit:** every PoC passes on 3190 and KD has seen each

## Phase 2: G1 Documents

**G1-01 ADR set** (numbered in this order and written to agree with each other; never deprecated, only edited in place or deleted and rewritten)
- [ ] ADR-001 Code structure and layering (python-services-rules v0.5.12, two entry points, `workflows/` and `activities/` layering, purpose names)
- [ ] ADR-002 The trust layer on native Paperclip
- [ ] ADR-003 Temporal as conductor
- [ ] ADR-004 The Mandate Paperclip plugin
- [ ] ADR-005 Secrets and identities, including the App roles
- [ ] ADR-006 Repos, branches and what Mandate governs
- [ ] ADR-007 The handoff and publishing by App
- [ ] ADR-008 Gates, attestation and merge
- [ ] ADR-009 Hiring, rights and persona overrides
- [ ] ADR-010 Policy, escalation and the org ceiling
- [ ] ADR-011 The ledger and the database
- [ ] ADR-012 Testing with real agents

**G1-02 PRDs**
- [ ] Rewrite the engineering PRD to the components C1 to C9
- [ ] Update the product PRD where intent changed (agent org, ceiling, autonomy)
- [ ] Update `mandate-core.md`, and remove the last old ADR numbers and old-swarm passages from all three

**G1-03 Plan detail**
- [ ] Task-level WorkManifest for G2 to G7 in the plan, and Phases 3 to 8 of this file brought in line

- [ ] **Exit:** KD signs off

## Phase 3: G2 Foundation (draft until G1-03)

**Repos and skeleton**
- [ ] Create the `mandate-paperclip-plugin` repo with the same Makefile contract, pre-commit and `ci`
- [ ] `src/` skeleton per ADR-001: `main.py`, `worker_main.py`, `app.py`, `configs/`, `logging/`, `di/`, `exceptions/`, `models/`
- [ ] Auth: the plugin-to-Mandate signed calls, GitHub webhook signatures and the operator API
- [ ] import-linter contracts for every layer, including `workflows/` and `activities/`

**Data**
- [ ] `PostgresService`, migration scripts, ledger schema, `LedgerRepository` (insert and select only), outbox

**Outward clients (`infra_services/`)**
- [ ] `PaperclipService`, a new native REST client
- [ ] `GitHubAppService` per App role, ported from the tag
- [ ] `DeskService` and `CheckRunnerService`, ported from the tag
- [ ] `TemporalClientService`

**Pure rules (`engine/`)**
- [ ] Pin reader (`workflow.yaml`, manifest `handoff`, forge policy), ported from the tag

**Conductor**
- [ ] Temporal worker and the initiative workflow skeleton

**Interfaces**
- [ ] API: health, plugin ingress (handoff, events)
- [ ] Plugin: the `mandate:handoff` tool and the event forwarder

**Verification**
- [ ] `make deploy` and `make verify` run for real (local stack: Paperclip pinned, Postgres, Temporal)
- [ ] Native-behaviour check suite for the pinned Paperclip build (D6)
- [ ] Contract tests against real GitHub, Paperclip and Temporal

**Clean-up**
- [ ] Delete `poc/` (G0 scratch code) once the foundation replaces it

- [ ] **Exit:** unit and contract tests pass

## Phase 4: G3 Hiring (C1) (draft)

- [ ] Create the Paperclip company and agents from the pin's personas plus overrides
- [ ] Persona-override layer per pin (D5)
- [ ] Skill sync from the pin
- [ ] Rights by skill (`canAssignTasks`, `interactions.canAssignTasksToAgents`)
- [ ] Model check per persona by a test-open (D7)
- [ ] App installation check on the programme repos
- [ ] Desks prepared, the plugin installed and configured
- [ ] **Exit:** a fresh programme on 3190 is hired and ready, checked by a journey

## Phase 5: G4 Handoff and routing (C2, C3, C4) (draft)

- [ ] Intake: a brief becomes an initiative, its workflow and the first step issue
- [ ] Handoff: check, commit with the forge App, re-check, open the PR at `open_pr` nodes, ledger
- [ ] Router: the next step issue for the persona the pin names, or a gate
- [ ] **Exit:** journey from brief to PRD PR raised, by real agents on Haiku, with no human answers

## Phase 6: G5 Gates and ceiling (C5, C6) (draft)

- [ ] Gate child workflow: `sign-gate`, the App's review drop, attestation and signature, dismissal and re-review, merge
- [ ] Policy: caps, overrides and budget escalate to a person (D20), and the workflow waits on the decision
- [ ] **Exit:** journey with the PRD merged into sandbox-meta `develop`; KD exercises an override in Paperclip

## Phase 7: G6 Watcher (C7) (draft)

- [ ] Plugin events reach the workflow as signals
- [ ] Re-wake a blocked step that has no open question, with one comment
- [ ] Durable timers escalate a stale step to its owner, then to the ceiling
- [ ] **Exit:** journeys for stuck-step re-wake and escalation pass

## Phase 8: G7 Spec lane and W2 acceptance (draft)

- [ ] The spec lane on `mandate-sandbox-svc`
- [ ] Operator surface: the minimal API and the plugin panel (C9)
- [ ] KD's live walk: outline, then PRD merged, then spec merged
- [ ] Discuss branch rules for `develop` and `main` (deferred by KD until the PM and spec lane walks are complete)
- [ ] **Exit:** KD accepts W2

## Phase 9: Later waves (planned when G7 closes)

- [ ] G8 (W3) Spec to released waves: the implement lane, code review, close-wave
- [ ] G9 (W4) Triage, bugs, enhancements, repos
- [ ] G10 (W5) Policy and control tower
- [ ] G11 (W6) Earning autonomy
- [ ] G12 (W7) Breadth: several programmes
- [ ] G13 (W8) Process and context: skill evals, review-learnings
- [ ] G14 (W9) Operational hardening: the Paperclip upgrade check, credential rotation, Temporal versioning
