# Mandate build tracker (INIT-MANDATE-001)

This is the working checklist for the greenfield build, phase by phase. The plan (`docs/plan/implementation-plan.md`) says **what** each wave delivers and why. This file tracks **where we are**.

**How to use it**
- Each phase is built on one branch, one local commit per task. Tick an item in the commit that delivers it.
- Verification runs once per phase, not per task: the builder shows all unit tests passing and gives nikd10x the head sha; nikd10x runs `make deploy` and `make verify` as a black box in the builder's clean worktree, monitors the run in Paperclip and reports the first real error to the builder, until verify passes. Then one PR per phase, merged by the other user before the next phase starts. Add the PR number to the phase's status row and exit line.
- The verifier's black-box verify and monitor loop start in G2, when `make deploy` and `make verify` first run something. Phases before G2 (G-1, G0, G1) close on `make check`, `make test` and KD's review, with no verifier step.
- An item done outside a commit (lab work, a KD walk) is ticked in the next commit, with the date.
- A phase closes when every item is ticked and its exit is met. KD confirms each exit.
- Items for Phases 3 to 7 mirror the WorkManifest tasks (plan section 14, added in G1-03); a task's scope is its listed files. Edit both together; do not keep stale items.

Legend: `[x]` done, `[ ]` to do, `[~]` in progress.

| Phase | Wave | Status |
| --- | --- | --- |
| 0 | G-1 Clear the decks | Done |
| 1 | G0 Proofs on rc.7 | Done (#98) |
| 2 | G1 Documents | Done (#99) |
| 2b | G1b Simplify the PRDs | Done (#100) |
| 3 | G2 Foundation | Done (#101) |
| 4 | G3 Hiring | Done (#101) |
| 5 | G4 Intake, handoff, ask and routing | In progress |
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
- [x] Task-level WorkManifest for G2 to G6 in the plan, and Phases 3 to 7 of this file brought in line

**Upstream reports** (plan section 12): Dropped (KD, 9 Dec 2026): Mandate covers each gap itself (overrides, effective-profile checks, person-authorised actions)
- ~~Paperclip: the watchdog's reassign and unguarded PATCH; the access preview, catalog refresh and hidden drafts; the approve-execution docs; the decision-only finish~~
- ~~prayog-skills: no path for a new candidate after promote~~

- [x] **Exit:** KD signs off (#99; KD accepted every recommendation, 9 Dec 2026)

## Phase 2b: G1b Simplify the PRDs

KD, 9 Dec 2026: the product PRD predated the greenfield. Renumber from scratch, carry no past debt: no list of moved requirements and no map from old ids to new ones. Closes on `make check`, `make test` and KD's review.

- [x] G1b-01 Rewrite the product PRD to Mandate's jobs: problem, actors, outcome, scope, success measures, and 35 requirements with acceptance, per component (`HIR`, `INT`, `HND`, `RTE`, `GTE`, `CEL`, `WCH`, `LED`, `OPS`); later waves one line each
- [x] G1b-02 Re-point the engineering PRD to the new ids; seams, rules and decisions keep theirs
- [x] G1b-03 Make `mandate-core.md` a short index
- [x] G1b-04 Re-point the ADRs, the WorkManifest, this tracker, as-built (reset, all not started), `CLAUDE.md`, the builder role and the requirement coverage check to the new ids
- [x] G1b-05 This section and its row in the phase table
- [x] G1b-06 Tests layout and black-box verify through the API ingress (KD, 9 Dec 2026): `tests/unit/`, `tests/integration/`, `tests/verify/`; `make verify` runs integration then verify; no `make journeys`; the operator ingress moves to G2 (G2-13, OPS-01 to OPS-03)
- [x] **Exit:** KD signs off (#100; KD signed off, 9 Dec 2026)

## Phase 3: G2 Foundation

**Phases 3 and 4 are one branch and one PR** (KD, 9 Dec 2026): G2 and G3 are built together on `feature/INIT-MANDATE-001-g2-foundation`, verified in one verifier run (with `MANDATE_ALLOW_AGENT_RUNS=yes`), and merged as one PR. G2-11's native checks use the connections G3 registers.

Tasks, files, exits and verify commands: plan section 14. Phase verify: `make check && make test && make deploy && make verify`.

- [x] G2-01 The src/ skeleton and the layer contracts
- [x] G2-02 Database, roles and the ledger (LED-01, LED-03)
- [x] G2-03 Deploying Mandate, make deploy and make verify (existing infrastructure named in `.env.verify` / `.env.walk`; one-time provisioning and purge are person-run scripts; KD, 9 Dec 2026)
- [x] G2-04 PaperclipService, the native REST client
- [x] G2-05 GitHub App clients per role, ported
- [x] G2-06 DeskService and CheckRunnerService, ported
- [x] G2-07 The pin reader, ported (RTE-01)
- [x] G2-08 The Temporal worker and the initiative workflow skeleton (LED-03)
- [x] G2-09 Mandate's MCP interface (HND-01, HIR-03)
- [x] G2-10 The read-only GitHub front (HIR-04)
- [x] G2-11 The native-behaviour suite (with G3: the gateway timeout and `queued`, ask-first approve and decline, the nested `ask`, and the watchdog per step)
- [x] G2-12 Clean up the G0 scratch (`poc/` deleted in the branch; outside work done by the lead on KD's instruction, 9 Dec 2026: the scratch MCP service on 8061 stopped, `mandate-poc-github-mcp` removed, the G0 connections "Mandate" and "Mandate GitHub (read-only)" on 3190 deleted, MAN-402, 405 and 416 cancelled and the MAN-402 watchdog removed, sandbox-meta PRs #1873 and #1874 closed by the forge App with the `initiative/INIT-MANDATE-901` and `-902` branches deleted, the probe's desk clone back on `develop`; the Temporal namespaces `mandate-wave` and `mandate-poc` deleted and `mandate` created; G3 registers fresh connections)
- [x] G2-13 The operator API ingress (OPS-01, OPS-02, OPS-03)
- [x] **Exit:** Unit tests pass; the integration tests and the native-behaviour checks run against real GitHub, Paperclip and Temporal; a verify scenario reads health and starts and reads the initiative workflow skeleton through the operator ingress (#101, merged 9 Dec 2026)

## Phase 4: G3 Hiring (C1)

Built, verified and merged with Phase 3 (one branch and one PR; see Phase 3).

Tasks, files, exits and verify commands: plan section 14. Phase verify: `make deploy && make verify`.

- [x] G3-01 The hiring manifest per pin (HIR-01; the persona texts are ported from `pre-greenfield-r6b` into `config/pins/v3.0.0-rc.7/personas/`, prose only: the manifest replaces their frontmatter)
- [x] G3-02 The persona override layer (HIR-02)
- [x] G3-03 Company, agents, skills and rights, started by the hire trigger (HIR-01, OPS-03; the company is the configured one, not created: ADR-009 updated)
- [x] G3-04 Connections, tool profiles and policies (HIR-03, HIR-04)
- [x] G3-05 Effective-profile checks and drift (HIR-05, CEL-02: a trust rule on a ceiling tool fails readiness)
- [x] G3-06 Model check, App installation check and readiness (HIR-06)
- [x] G3-07 Askers without assign rights (proved: no persona holds canAssignTasks; askers hold a minimal `ask`)
- [x] G3-08 Verify scenario: a fresh programme hired and ready (HIR-06)
- [x] **Exit:** A fresh programme is hired and ready, with every agent's effective tool profile checked, by a verify scenario on the ephemeral stack; KD sees it on 3190 (#101; KD confirmed on 3190, 9 Dec 2026)

## Phase 5: G4 Intake, handoff, ask and routing (C2, C3, C4, C7 watchdog)

Tasks, files, exits and verify commands: plan section 14. Phase verify: `make deploy && make verify`.

- [x] G4-05a The pin at runtime (RTE-01; KD, 9 Dec 2026, built first because intake opens the pin's entrypoint): `workflow.yaml` and `delivery-contract.yaml` vendored with `pin.lock`, loaded and checked with the hiring manifest at start
- [x] G4-01 Intake, through the start trigger (INT-01, INT-02, OPS-03)
- [x] G4-02 The ask tool (HND-02, HND-05)
- [x] G4-03 The handoff, end to end (HND-01, HND-02, HND-03, LED-02)
- [x] G4-04 Authorisation and the pull request at open_pr nodes (HND-02, HND-04)
- [x] G4-05 The router (RTE-02, RTE-03, RTE-05)
- [x] G4-06 A watchdog per step (WCH-01)
- [x] G4-07 Verify scenario: brief to PRD pull request (INT-01, INT-02, HND-05, RTE-02)
  - Open (9 Dec 2026): the scenario is built (tests/verify/pm_lane). Its first live walk (INIT-MANDATE-3C180C) reached run-readiness round 4 and stalled: the reviewer would not hand off because the pinned readiness check fails on the rival candidate's unasked owner decisions, which only write-prd can fold, after a handoff that needs that check to pass; it blocked its step on an answered question. KD chose declared overrides (9 Dec 2026): `overrides/prd-writer.md` and `overrides/readiness-reviewer.md` (G4-07 fix); the walk is nikd10x's verify. Second walk (INIT-MANDATE-DA33A5, 10 Dec 2026): the overrides held (findings in rounds 1 and 2, the owner chose promote), then a runnerd crash left run-readiness round 3 blocked with nothing to wake it; KD chose step recovery (G4-07 fix), re-run by nikd10x. Third walk (INIT-MANDATE-6ED215, 10 Dec 2026): passed end to end; PRD PR drivestream-lab/mandate-sandbox-meta#1875 opened by the forge App; the position view's `authoriser` fixed (8edd274) and verified by nikd10x
- [x] **Exit:** Verify scenario: brief to PRD PR raised by the forge App, by real agents on Haiku, with agents answering each other and the whole trail under the initiative's tree

## Phase 6: G5 Gates and ceiling (C5, C6, C7 timers)

Tasks, files, exits and verify commands: plan section 14. Phase verify: `make deploy && make verify`.

- [ ] G5-01 The gate-visit child workflow and sign_gate (GTE-01, GTE-02)
- [ ] G5-02 Drop, then sign, and merge (GTE-03, RTE-05)
- [ ] G5-03 Dismissal and re-review on push (GTE-04)
- [ ] G5-04 Policy and the ceiling (CEL-01, CEL-02, CEL-03)
- [ ] G5-05 The pin check on a person's answer, and person-authorised actions (CEL-04, CEL-05)
- [ ] G5-06 Durable timers and escalation (WCH-02, CEL-03)
  - Part built in G4 (KD, 10 Dec 2026): a durable timer per open step; wake once, then escalate to the lane's owner (G4-07 fix)
- [ ] G5-07 The required check on the sandbox repos (GTE-05)
- [ ] G5-08 Verify scenarios: PRD merged, override approved and rejected, stale step escalated (GTE-03, CEL-02, CEL-03, WCH-02, LED-02)
- [ ] **Exit:** Verify scenarios: the PRD is merged into sandbox-meta develop; KD approves and rejects an override in Paperclip; a stale step escalates to its owner, then to the ceiling

## Phase 7: G6 Spec lane and W2 acceptance (C9 completed)

Tasks, files, exits and verify commands: plan section 14. Phase verify: `make deploy && make verify`.

- [ ] G6-01 The spec lane on mandate-sandbox-svc (RTE-04)
- [ ] G6-02 The operator API, completed for both lanes (OPS-02, OPS-03)
- [ ] G6-03 KD's live walk (RTE-04, OPS-02)
- [ ] G6-04 Branch rules for develop and main
- [ ] **Exit:** KD's live walk: outline, then PRD merged, then spec merged, all under one initiative tree

## Phase 8: Later waves (planned when G6 closes)

- [ ] G7 (W3) Spec to released waves: the implement lane, code review, close-wave
- [ ] G8 (W4) Triage, bugs, enhancements, repos
- [ ] G9 (W5) Policy and control tower
- [ ] G10 (W6) Earning autonomy
- [ ] G11 (W7) Breadth: several programmes
- [ ] G12 (W8) Process and context: skill evals, review-learnings
- [ ] G13 (W9) Operational hardening: the Paperclip upgrade check, credential rotation, Temporal versioning
