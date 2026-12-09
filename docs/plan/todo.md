# Mandate build tracker (INIT-MANDATE-001)

This is the working checklist for the greenfield build, phase by phase. The plan (`docs/plan/implementation-plan.md`) says **what** each wave delivers and why. This file tracks **where we are**.

**How to use it**
- Each phase is built on one branch, one local commit per task. Tick an item in the commit that delivers it.
- Verification runs once per phase, not per task: the builder shows all unit tests passing and gives nikd10x the head sha; nikd10x runs `make deploy` and `make verify` as a black box in the builder's clean worktree, monitors the run in Paperclip and reports the first real error to the builder, until verify passes. Then one PR per phase, merged by the other user before the next phase starts. Add the PR number to the phase's status row and exit line.
- The verifier's black-box verify and monitor loop start in G2, when `make deploy` and `make verify` first run something. Phases before G2 (G-1, G0, G1) close on `make check`, `make test` and KD's review, with no verifier step.
- An item done outside a commit (lab work, a KD walk) is ticked in the next commit, with the date.
- A phase closes when every item is ticked and its exit is met. KD confirms each exit.
- Items for Phase 3 onwards are a draft until G1-03 adds the task-level manifest. Edit them in place then; do not keep stale items.

Legend: `[x]` done, `[ ]` to do, `[~]` in progress.

| Phase | Wave | Status |
| --- | --- | --- |
| 0 | G-1 Clear the decks | Done |
| 1 | G0 Proofs on rc.7 | Done (#98) |
| 2 | G1 Documents | In progress |
| 3 | G2 Foundation | Not started |
| 4 | G3 Hiring | Not started |
| 5 | G4 Intake, handoff, ask and routing | Not started |
| 6 | G5 Gates and ceiling | Not started |
| 7 | G6 Spec lane and W2 acceptance | Not started |
| 8 | G7 to G13 (W3 to W9) | Planned later |

The phases were re-planned after G0 (KD, 9 Dec 2026): what G0 taught us is in `docs/plan/g0-learnings.md`. The separate watcher wave was removed (its watchdog moved to G4, its timers and escalation to G5) and the later waves were renumbered.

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
- [x] KD has seen it (9 Dec 2026)

*6a-2: a gateway approval as the org ceiling*
- [x] A second Mandate tool with a `require_approval` policy; the agent's call waits on an Action Request (MAN-401)
- [x] KD approves in Paperclip, and Mandate receives the approved call with its action request id (Paperclip runs it on approval; no agent retry)
- [x] KD has seen it (KD approved the card, 9 Dec 2026)

*6a-3: the native task watchdog*
- [x] A task watchdog on a step's issue tree catches a stalled step, with no Mandate code (MAN-402)
- [x] KD has seen it (9 Dec 2026)

**PoC 6: the PRD gate** (KD, 9 Dec 2026: #1873 stays open and unsigned as the evidence that its kill assumption ASM-01 fired; the gate runs on a fresh initiative. Evidence in `poc/g0/poc-6-prd-gate/EVIDENCE.md`)
- [x] Agents read GitHub through the official `github-mcp-server` in `--read-only` mode, fronted by Mandate on `mandate-test-3`; a write is refused by the server and by the gateway
- [x] The real loop on #1873: the Tech Lead checks ASM-01 in `mandate-sandbox-svc` (MAN-406), finds it false, and the Senior PM chooses to reshape (MAN-407); no signature on a failing head
- [x] One desk per initiative (C2/ADR-006): a git worktree at `/desk/mandate-sandbox/<id>`, which Mandate's activities take from the initiative
- [x] The fresh initiative INIT-MANDATE-902 walked by the real agents to a promoted PRD (outline, write-prd, four readiness rounds; ASM-01 fired and the shape was revised)
- [x] prd-pr-action: the Senior PM authorises (MAN-438) and Mandate's forge App opens PR #1874
- [x] KD has seen it: the 902 walk and PR #1874 (9 Dec 2026)
- Moved to G5 (KD, 9 Dec 2026): the gate App's drop, attestation and signature; the decider's `sign_gate`; dismissal on push and re-review; merge into sandbox-meta `develop`

**PoC 6b: the org ceiling** (KD, 9 Dec 2026: covered by 6a-2; what it did and did not prove is in `poc/g0/poc-6a-mcp-handoff/EVIDENCE.md`)
- [x] A capped loop or override reaches KD in Paperclip (an ask-first approval card, MAN-401)
- [x] KD answers, and the workflow resumes the right branch (approve; the reject branch moved to G5)
- [x] KD has seen it (9 Dec 2026)

**PoC 7: the spec lane**: Dropped (KD, 9 Dec 2026): same mechanisms as the PM lane; walked first in G6
- ~~The rc.7 spec lane runs into `mandate-sandbox-svc` up to its gate and merge~~

- [x] Learnings recorded in `docs/plan/g0-learnings.md`; plan re-planned in place (D3, D5, D21 revised; D23 to D26 added; C1 to C9; waves G2 to G6)
- [x] **Exit:** the PM lane walked to a PRD PR raised by the forge App, and KD has seen each PoC (KD, 9 Dec 2026); the gate mechanics are G5's (#98)
- [x] Phase verify by nikd10x, then one PR (#98, merged 9 Dec 2026)

## Phase 2: G1 Documents

**G1-01 ADR set** (numbered in this order and written to agree with each other; never deprecated, only edited in place or deleted and rewritten)
- [x] ADR-001 Code structure and layering (python-services-rules v0.5.12, two entry points, `workflows/` and `activities/` layering, purpose names)
- [x] ADR-002 The trust layer on native Paperclip
- [x] ADR-003 Temporal as conductor (tool calls as Updates inside the gateway timeout, async forge and gate visits, timers)
- [x] ADR-004 Mandate as an MCP server, and agent tool access (connector gateway, tool profiles per role, a policy per tool, read-only GitHub through `github-mcp-server`; no plugin)
- [x] ADR-005 Secrets and identities, including the App roles
- [x] ADR-006 Repos, branches, desks per initiative, the issue tree per initiative (D26) and what Mandate governs
- [x] ADR-007 The handoff, `ask`, and publishing by App (forge paths from the pin, person-authorised forge actions)
- [x] ADR-008 Gates, attestation and merge
- [x] ADR-009 Hiring, rights, effective tool-profile checks and persona overrides
- [x] ADR-010 Policy, escalation and the org ceiling (gateway approvals, trust-rule guard, timers, the pin check on a person's answer)
- [x] ADR-011 The ledger and the database
- [x] ADR-012 Testing with real agents (confirmable journey briefs)

**G1-02 PRDs**
- [x] Rewrite the engineering PRD to the components C1 to C9
- [x] Update the product PRD where intent changed (agent org, ceiling, autonomy, the issue tree)
- [x] Update `mandate-core.md`, and remove the last old ADR numbers and old-swarm passages from all three

**G1-03 Plan detail**
- [ ] Task-level WorkManifest for G2 to G6 in the plan, and Phases 3 to 7 of this file brought in line

**Upstream reports** (plan section 12; optional, for KD to send)
- [ ] Paperclip: the watchdog's reassign and unguarded PATCH; the access preview, catalog refresh and hidden drafts; the approve-execution docs; the decision-only finish
- [ ] prayog-skills: no path for a new candidate after promote

- [ ] **Exit:** KD signs off

## Phase 3: G2 Foundation (draft until G1-03)

**Skeleton**
- [ ] `src/` skeleton per ADR-001: `main.py`, `worker_main.py`, `app.py`, `configs/`, `logging/`, `di/`, `exceptions/`, `models/`
- [ ] Auth: the connector's bearer token for Mandate's MCP interface, GitHub webhook signatures, the operator API
- [ ] import-linter contracts for every layer, including `workflows/` and `activities/`

**Data**
- [ ] `PostgresService`, migration scripts, ledger schema keyed to initiative and lane, `LedgerRepository` (insert and select only), outbox

**Outward clients (`infra_services/`)**
- [ ] `PaperclipService`, a new native REST client: issues and the issue tree (children, `descendantOf`, tree holds), comments, watchdogs, connectors and tool profiles, approvals
- [ ] `GitHubAppService` per App role, ported from the tag
- [ ] `DeskService` (a git worktree per initiative, porcelain read with `-z`) and `CheckRunnerService`, ported from the tag
- [ ] `TemporalClientService`

**Pure rules (`engine/`)**
- [ ] Pin reader (`workflow.yaml`, manifest `handoff`, forge policy and each step's paths), ported from the tag

**Conductor**
- [ ] Temporal worker and the initiative workflow skeleton (input in `@workflow.init`, tool calls as Updates)

**Interfaces**
- [ ] Mandate's MCP interface (streamable HTTP) with the tools `handoff` and `ask`, each with a gateway policy
- [ ] The read-only GitHub front: `github-mcp-server --read-only` with `mandate-test-3`, forwarding every `mcp-*` header
- [ ] API: health and the operator endpoints

**Verification**
- [ ] `make deploy` and `make verify` run for real (local stack: Paperclip pinned, Postgres, Temporal)
- [ ] Native-behaviour check suite for the pinned Paperclip build (D6), including D26: `ask` creates a nested question; a tree hold pauses and resumes a lane; an unassigned lane issue stays quiet; a lane watchdog does not misfire between steps
- [ ] Contract tests against real GitHub, Paperclip and Temporal

**Clean-up**
- [ ] Delete `poc/` (G0 scratch code), stop the scratch MCP service and the `mandate-poc-github-mcp` container

- [ ] **Exit:** unit and contract tests pass

## Phase 4: G3 Hiring (C1) (draft)

- [ ] Create the Paperclip company and agents from the pin's personas plus overrides
- [ ] Persona-override layer per pin (D5): `ask` for questions and confirmations, the handoff call, a declared deliverable kind per step
- [ ] Skill sync from the pin
- [ ] Rights by skill; test whether askers can drop `canAssignTasks` now that questions go through `ask`
- [ ] Register the Mandate connector and bind a tool profile per role (D3, D23)
- [ ] Check every agent's effective tool profile after each catalog refresh and install, with new entries quarantined
- [ ] Model check per persona by a test-open (D7)
- [ ] App installation check on the programme repos
- [ ] **Exit:** a fresh programme on 3190 is hired and ready, checked by a journey

## Phase 5: G4 Intake, handoff, ask and routing (C2, C3, C4, C7 watchdog) (draft)

- [ ] Intake: a brief becomes an initiative: the desk, the branch, the workflow, the initiative root issue, `pm-lane` and the first step (D26)
- [ ] Handoff: check in the same turn, forge commit after the answer with paths from the pin, re-check, the PR at `open_pr` nodes with the authoriser recorded, ledger
- [ ] Ask: questions and confirmations under the asking step, assigned to the owner, recorded in the ledger
- [ ] Router: the next step under its lane, gate visits, held and sent-back outcomes, lane facts updated and the desk synced before a wake, lanes opened and closed
- [ ] A task watchdog on each lane issue, configured from the pin
- [ ] **Exit:** journey from brief to PRD PR raised by the forge App, by real agents on Haiku, with agents answering each other and the whole trail under the initiative's tree

## Phase 6: G5 Gates and ceiling (C5, C6, C7 timers) (draft)

- [ ] Gate child workflow: `sign_gate`, the gate App's drop, attestation and signature, dismissal and re-review (re-signed only when gated artifacts are byte-identical), merge
- [ ] Ceiling: ask-first tools with gateway approval (D24); the approval id recorded; a ceiling tool refused under a standing trust rule; approve and reject branches
- [ ] The pin check on a person's answer before it is relayed (D25), and person-authorised forge actions such as un-promote
- [ ] Durable timers per step: escalate a stale step to its owner, then to the ceiling
- [ ] **Exit:** journeys: the PRD merged into sandbox-meta `develop`; KD approves and rejects an override in Paperclip; a stale step escalates

## Phase 7: G6 Spec lane and W2 acceptance (draft)

- [ ] The spec lane on `mandate-sandbox-svc` (its first walk; PoC 7 was dropped)
- [ ] Operator surface: the minimal API (C9)
- [ ] KD's live walk: outline, then PRD merged, then spec merged, all under one initiative tree
- [ ] Discuss branch rules for `develop` and `main` (deferred by KD until the PM and spec lane walks are complete)
- [ ] **Exit:** KD accepts W2

## Phase 8: Later waves (planned when G6 closes)

- [ ] G7 (W3) Spec to released waves: the implement lane, code review, close-wave
- [ ] G8 (W4) Triage, bugs, enhancements, repos
- [ ] G9 (W5) Policy and control tower
- [ ] G10 (W6) Earning autonomy
- [ ] G11 (W7) Breadth: several programmes
- [ ] G12 (W8) Process and context: skill evals, review-learnings
- [ ] G13 (W9) Operational hardening: the Paperclip upgrade check, credential rotation, Temporal versioning
