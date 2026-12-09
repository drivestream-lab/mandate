# Implementation plan: INIT-MANDATE-001

> Walk-time plan for building Mandate. Product intent: `docs/specification/product/INIT-MANDATE-001.md`. Design: `docs/specification/product/INIT-MANDATE-001-engineering.md` (to be rewritten in G1). Vision: `docs/vision.md`. Durable spec for the code: `docs/specification/` (to be rewritten in G1).
>
> **Revision of 8 Dec 2026 (KD): greenfield re-plan on native Paperclip.** This revision replaces the earlier plan in full; git keeps the history. It follows five proofs of concept on the probe Paperclip (PoC 1 to 5, 8 Dec 2026), in which persona agents walked the rc.7 PM lane natively up to a raised PRD pull request (mandate-sandbox-meta #1873, opened by the forge App) with no human answers. Nothing from the earlier W0 to W2 build carries over by default: a module comes over only if it serves a job below and passes review.

## 1. What this initiative delivers

Mandate built to completion (every capability up to phase 3) as one initiative, in the product waves below, followed by a sandbox fix stage and a Conduit fix stage. Programme two (phase 4) is a later initiative.

**What Mandate is.** A programme gets an autonomous delivery team. Each persona is an agent, hired per programme, and the team walks prayog-skills the way a human team does. A human comes in only at the org ceiling.

## 2. First principles

1. **Paperclip is the team's workplace.** It runs agents, holds the work (issues), lets agents hand work to each other (assignment, child issues, blockers), wakes and recovers them, and lets people watch and step in (comments, cards, approvals). Mandate never rebuilds any of this. It never reads run rows, classifies turns, retries runs, resets sessions or relays answers.
2. **prayog-skills is the method.** The pin says what each step does, what it produces and what comes next (the manifest `handoff`, `check.py` `Next:`/`Handoff:` lines, `workflow.yaml`). It also says when to publish, when to open a pull request and which gate follows. Mandate reads the pin and never invents step logic.
3. **GitHub is the record of the work.** Only Mandate's GitHub Apps write to programme repos. Agents never hold GitHub credentials and never run the prayog forge skills (commit-workspace, open-pr, sync-board), which are for human walkers.
4. **Mandate is the trust layer.** It owns:
   1. judging the work with `check.py` at a committed head;
   2. publishing through the Apps;
   3. moving the work to the next step the pin names;
   4. running gates, attesting and merging;
   5. policy and the org ceiling;
   6. an append-only ledger;
   7. hiring and equipping the team.
5. **Every Mandate action reacts to an event:** an agent's handoff, a Paperclip event, a GitHub event or a timer. Temporal is the conductor that makes those reactions durable and exactly-once.
6. **No debt.** Old code, ADRs and plans are cleared first (G-1). Everything after is built fresh, with deliberate ports of reviewed modules.

## 3. Decisions (KD, 8 Dec 2026)

| # | Decision |
| --- | --- |
| D0 | The pin stays prayog-skills `v3.0.0-rc.7` (`7a1dd09`) with launchpad `v0.5.40-rc.7`. contract-v3 / rc.8 is tracked but not adopted. |
| D1 | **Temporal is Mandate's conductor.** One signal-driven workflow per initiative tracks its path through the pin's `workflow.yaml`. Handoff sequences run as idempotent activities, each gate visit is a child workflow, escalation runs on durable timers, the org ceiling is a wait on approval signals, there is one writer per desk, and programme workflows handle hiring and schedules. Temporal never polls runs, reads turns or recovers agents. |
| D2 | **A new `src/` tree.** The old tree is deleted in G-1 (tagged `pre-greenfield`). Kept modules are ported from the tag one by one, reviewed, with their tests. |
| D3 | **A Mandate Paperclip plugin, built in the foundation.** It provides the agent tool `mandate:handoff`, forwards Paperclip events to Mandate, and acts on issues as the plugin (it replaces the relay agent). It also gives a Mandate panel and board actions. It is thin and stateless: no GitHub credentials and no decisions. |
| D4 | **Journeys use real agents on Haiku 5.5 against a real Paperclip.** There are no scripted test agents, and nothing is faked (ADR-012). |
| D5 | **A declared persona-override layer per pin,** owned by Mandate. It sets the turn contract (finish or block), questions as child issues to the owner, the handoff call and the answer format. It is recorded against the pin; prayog is never edited. |
| D6 | **The Paperclip build is pinned per environment,** with a native-behaviour check suite run on every upgrade. |
| D7 | **Model per persona in policy,** checked at readiness by a test-open. Haiku 5.5 is the default until Opus access is fixed. |
| D20 | **Escalations go to a person:** any question raised on a capped loop, gate overrides, and budget. Escalation is a child issue assigned to the programme's ceiling person, or a Paperclip approval where a formal yes or no is needed. |
| D21 | **Mandate's GitHub identities are the existing Apps `mandate-test`, `mandate-test-2`, `mandate-test-3` and `mandate-test-4`.** No new App. The role of each App is fixed in G1 (proposal: `mandate-test-2` forge, i.e. commits and PRs; `mandate-test` gate, i.e. signs and merges; `mandate-test-3` review and verify; `mandate-test-4` held for journeys that need an independent identity). |
| D22 | **Sandbox autonomy is agent** for the signer, reviewer and verifier. Escalations stay with people (D20). |

## 4. What Mandate is made of

| # | Component | Job |
| --- | --- | --- |
| C1 | Hiring | It creates the Paperclip company and agents from the pin's personas plus overrides (D5) and syncs skills from the pin. Rights are granted by skill (askers get `canAssignTasks` and `interactions.canAssignTasksToAgents`). It runs a model check (D7), checks the Apps are installed on the programme repos, prepares desks, installs the plugin and configures it. Readiness means all of this has been verified. |
| C2 | Intake | A brief becomes an initiative: the id, the branch, the initiative workflow and the first step issue. |
| C3 | Handoff | The agent's `mandate:handoff` call (`initiative`, `step`, `handoff path`) becomes a Temporal Update. The workflow: (1) runs `check.py` on the working tree, returning a typed refusal with findings on FAIL; (2) reads the manifest handoff from the desk; (3) applies the pin's forge policy; (4) commits `handoff.forge.includable` with the forge App; (5) re-checks at H; (6) opens the PR at `open_pr` nodes, with the title from the handoff and the body composed from the live artifact, the changes and the checks; (7) writes the ledger. |
| C4 | Router | It opens the next step issue for the persona the pin names, or starts a gate. |
| C5 | Gates | A child workflow per gate visit: the decider agent's `sign-gate` step, the gate App's drop, attestation and signature, dismissal and re-review on push, and merge into develop. |
| C6 | Policy and ceiling | Caps, overrides and budget go to a person (D20). The workflow waits on the decision. |
| C7 | Watcher | Plugin events reach the workflow as signals. A blocked step with no open question gets one comment re-wake. Durable timers escalate a stale step to its owner, then to the ceiling. |
| C8 | Ledger | Append-only in Postgres: checks, commits, PRs, decisions, who answered (agent or person), attestations, escalations. |
| C9 | Operator surface | A minimal API plus the plugin panel. People otherwise work in Paperclip and GitHub. |

## 5. How it is built

Revised 9 Dec 2026 (KD): building Mandate uses two human accounts. There are no build Apps, no external runner and no challenger. Verification is local, as in the abhilekh project.

- **Builder (`0xbeefdead`).** Builds a whole phase of `docs/plan/todo.md` on one branch in its own local worktree, one local commit per task, and runs `make check` and `make test` on every commit through pre-commit. It does not push until the phase verify passes.
- **Verifier (`nikd10x`), once per phase, not per task** (KD, 9 Dec 2026). When the builder has committed the phase's last task and handed over, works in the builder's own worktree path (no clone). It first confirms the tree is clean (`git status` empty) and HEAD is the sha it was given, then runs `make check`, `make test`, `make deploy` and `make verify`. It also checks the phase's exit and each ticked item. It edits nothing. It reports issues back to the builder, who fixes and commits locally until verify passes.
- **Pull request, one per phase.** The builder pushes and opens the phase's PR only after verify passes. The other user (not the author) merges it.
- **No ruleset while building** (KD, 9 Dec 2026). `develop` and `main` have no branch rules; the verify step is the control. Branch rules are discussed again after the PM lane and spec lane walks. The PR's `ci` job runs `make setup` and the pre-commit hooks.
- **Model per task** as the task needs; one PR per phase into `develop`, with one commit per task. Each wave closes with a PR from `develop` into `main`.
- **Inner loop:** fix, unit tests, deploy to the probe Paperclip (127.0.0.1:3190), and KD verifies live. Full journeys run before the PR.
- **Proofs first:** an open design question is settled by a proof of concept on 3190 before code, and design notes go to KD before the builder starts.
- Tested against the real Paperclip and real GitHub sandbox repos; nothing is faked.
- Branches: `feature/INIT-MANDATE-001-g<n>-<task-slug>` (or `chore/` for housekeeping).
- The roles are in `.claude/agents/builder.md` and `.claude/agents/verifier.md`; the rules in `CLAUDE.md`.

## 6. Wave B0: the build swarm (retired)

Retired 9 Dec 2026. B0 built the old swarm (`mandate-runner` in `mandate-verify`, the builder, challenger and runner Apps, rulesets and `as_role.sh`). All of it is gone (see G-1-08); section 5 describes the flow in force.

## 7. Product waves and greenfield waves

Progress is tracked phase by phase in `docs/plan/todo.md` (Phase 0 is G-1, Phase 1 is G0, and so on).

| Product wave | Greenfield waves | Scope |
| --- | --- | --- |
| (debt) | **G-1** | Clear the decks |
| (proofs) | **G0** | Open questions settled on 3190 |
| (documents) | **G1** | New ADRs, PRDs, this plan's detail |
| W1 Walking skeleton | **G2, G3** | Foundation, plugin, conductor skeleton; hiring |
| W2 Intake to merged PRD and spec | **G4, G5, G6, G7** | Handoff and routing; gates and ceiling; watcher; the spec lane and KD's live walk |
| W3 Spec to released waves | G8 | Planned when G7 closes: the rc.7 implement lane (build waves, code review, close-wave) with task fan-out as child issues and child workflows |
| W4 Triage, bugs, enhancements, repos | G9 | Planned later; triage entry and cross-repo rules may move earlier when the pin requires it |
| W5 Policy and control tower | G10 | Planned later; the control tower reads Temporal queries and the ledger |
| W6 Earning autonomy | G11 | Planned later; autonomy earned from ledger evidence |
| W7 Breadth | G12 | Planned later; multi-programme (Temporal namespaces and task queues, a Paperclip company per programme) |
| W8 Process and context | G13 | Planned later; skill evals and review-learnings as scheduled workflows |
| W9 Operational hardening | G14 | Planned later; the Paperclip upgrade check, credential rotation and Temporal versioning start in G2 and are completed here |
| Fix stages | | Sandbox, then Conduit |

## 8. Wave G-1: clear the decks

Nothing new starts until G-1 closes.

| Task | Delivers | Who merges |
| --- | --- | --- |
| G-1-01 Tag | Tag `pre-greenfield` on `mandate` develop, plus the tip of `feature/INIT-MANDATE-001-w2-r6b-gate-code`. Ports in G2 come from the tag. | Builder |
| G-1-02 Close R6b | Close the W2-R6b branch without merging. Its gate logic is reference only. | Builder |
| G-1-03 Delete old code | Remove `src/`, the journeys, the policy YAML and the old swarm-era runtime config from `mandate`. Keep the Makefile targets, `CLAUDE.md` (updated) and the empty package layout. | Other user |
| G-1-04 Delete old ADRs | Remove the old ADR set from `mandate/docs/specification/adr/` (numbering restarts at ADR-001 in G1). Substance worth keeping is rewritten in G1. | Other user |
| G-1-05 Delete old plans | Remove the earlier W0 to W2 plan detail, the decisions logs and the rc.6/rc.7 design notes from `mandate` and the old meta repo. Git keeps the history. | Other user |
| G-1-06 Retire the runtime | Stop and remove `w2-mandate-api` and `w2-mandate-worker`, the `mandate-wave` Temporal namespace's workflows, and the w2 work-item tables. | Builder |
| G-1-07 Purge 3190 | Remove the rc.6 agents (including `mandate-relay`), old issues, the PoC persona edits (restore from backup) and stale desks. Keep mandate-sandbox-meta PR #1873 for G0. | Builder |
| G-1-08 Fold and switch process (G-1b, done 9 Dec 2026) | The `mandate-verify` and `mandate-control-tower` repos deleted; the build Apps (`mandate-builder`, `mandate-challenger`, `mandate-runner`) uninstalled; the runner removed; stale branches deleted; `mandate-meta` folded into `mandate` (this plan to `docs/plan/`, the PRDs to `docs/specification/product/`, the vision to `docs/vision.md`); `scripts/swarm/` deleted; `.claude/agents/` reduced to builder and verifier; `CLAUDE.md`, `AGENTS.md`, README, the `ci` workflow and pre-commit moved to the flow in section 5. | Other user, after verify |

**Exit:** the repos and the lab hold nothing from the old design, and KD confirms.

## 9. Wave G0: proofs on rc.7

Scratch services only; nothing goes into `src/`.

| PoC | Proves |
| --- | --- |
| PoC 6a | The Mandate plugin on 3190: the agent tool `mandate:handoff` and one event subscription. One write-outline step, with the handoff landing as a Temporal Update on a scratch initiative workflow. |
| PoC 6 | The PRD gate on #1873 (rc.7): the gate App drop, attestation and signature, the decider agent's `sign-gate`, dismissal and re-review, and merge into sandbox-meta develop. |
| PoC 6b | The org ceiling: a capped loop or override assigned to KD in Paperclip. KD answers, and the workflow resumes the right branch. |
| PoC 7 | The rc.7 spec lane into sandbox-svc, up to its gate and merge. |

**Exit:** every PoC passes on 3190, and KD has seen each.

## 10. Wave G1: documents

**ADR rules (KD, 9 Dec 2026).** ADRs are numbered sequentially from ADR-001 and must agree with each other. An ADR is never marked deprecated or superseded: when a decision changes, the ADR is edited in place, or deleted and rewritten from what we learned. Git keeps the history. A PR that changes a decision fixes every ADR it touches.

| Task | Delivers |
| --- | --- |
| G1-01 ADR set | New ADRs, numbered in this order and written together so they agree: ADR-001 code structure and layering (python-services-rules v0.5.12 unchanged, one repo and one image with two entry points, `main.py` for the API and `worker_main.py` for the Temporal worker; `workflows/` import only `engine/` and `models/`, `activities/` are thin adapters to `business_services/`, all enforced by import-linter); ADR-002 the trust layer on native Paperclip (what Mandate owns and what Paperclip, the pin and GitHub own); ADR-003 Temporal as conductor; ADR-004 the Mandate Paperclip plugin (thin, stateless, TypeScript conventions and the same Makefile contract); ADR-005 secrets and identities, including the App roles of D21; ADR-006 repos, branches and what Mandate governs; ADR-007 the handoff and publishing by App; ADR-008 gates, attestation and merge; ADR-009 hiring, rights and persona overrides; ADR-010 policy, escalation and the org ceiling; ADR-011 the ledger and the database (a schema per capability, grants such as insert and select only on the ledger, migrations created by script and applied by a human); ADR-012 testing with real agents. |
| G1-02 PRDs | Rewrite `docs/specification/product/INIT-MANDATE-001-engineering.md` to the components in section 4, and update `docs/specification/product/INIT-MANDATE-001.md` where product intent changed (agent org, ceiling, autonomy). |
| G1-03 Plan detail | Add the task-level manifest for G2 to G7 to this plan. |

**Exit:** KD signs off.

## 11. Waves G2 to G7

Task detail is added in G1-03, after the proofs.

| Wave | Scope | Exit |
| --- | --- | --- |
| G2 Foundation | The new `src/` skeleton (service, config, auth, database, ledger and outbox). Ported after review: the GitHub App clients, the desk, the pin tree and the `check.py` runner. New: the native Paperclip client, the Mandate plugin, the Temporal worker and the initiative workflow skeleton, and the native-behaviour check suite (D6). | Unit tests pass, and contract tests run against real GitHub, Paperclip and Temporal. |
| G3 Hiring | C1 complete. | A fresh programme on 3190 is hired and ready, checked by a journey. |
| G4 Handoff and routing | C2, C3 and C4. | Journey: brief to PRD PR raised, by real agents on Haiku, with no human answers. |
| G5 Gates and ceiling | C5 and C6. | Journey: the PRD is merged into sandbox-meta develop, and KD exercises an override in Paperclip. |
| G6 Watcher | C7, through plugin events. | Journeys for stuck-step re-wake and escalation pass. |
| G7 Spec lane and W2 acceptance | The spec lane on sandbox-svc. | KD's live walk: outline, then PRD merged, then spec merged. |

## 12. Upstream

| Change | Repo | When |
| --- | --- | --- |
| Addressed interaction cards are cancelled by the ownership gate (the addressee never runs) | Paperclip | Report when convenient; Mandate uses child issues instead |
| The persona turn contract ("no tool call after the body") conflicts with Paperclip's native finish | prayog-skills | Optional; Mandate's override layer (D5) covers it |
| The runtime rejects `claude-opus-5-5` | Paperclip runtime or account | KD checks access; Haiku until then |

## 13. Risks

1. Paperclip behaviour changes between builds. Mitigation: D6.
2. Agents that ask questions hold wide assign rights. Mitigation: the ledger records assignments, and the watcher flags any outside the pin's roles.
3. The readiness loop dominates time and cost (5 rounds, about 50 minutes in PoC 5). Mitigation: a budget per initiative and caps at the ceiling.
4. A rebuild delays W2. Mitigation: half the proofs are done, and kept modules are ported, not rewritten.
5. A desk written by two steps. Mitigation: one writer per desk through the initiative workflow, and the desk is never reset while a step issue is open.

## 14. WorkManifest

```yaml
apiVersion: prayog/v1
kind: WorkManifest

initiative: INIT-MANDATE-001
metadata:
  title: Mandate, the trust layer for an autonomous agent delivery organisation on native Paperclip
  summary: |
    Greenfield re-plan of 8 Dec 2026. This revision covers G-1 (clear the decks),
    G0 (proofs) and G1 (documents). G2 to G7 are detailed in G1-03.
  playbook:
    - docs/specification/product/mandate-core.md

target:
  org: drivestream-lab
  project: none

defaults:
  initiative: INIT-MANDATE-001
  parent: EPIC
  labels:
    - init-mandate-001

epic:
  id: EPIC
  repo: mandate
  title: "INIT-MANDATE-001: Mandate core (greenfield on native Paperclip)"
  codebase: mandate
  spec_path: docs/specification/product/mandate-core.md
  verify_command: make journeys

work:
  - id: G-1
    kind: wave
    title: "Clear the decks"
    tasks: [G-1-01, G-1-02, G-1-03, G-1-04, G-1-05, G-1-06, G-1-07, G-1-08]
    exit: "Repos and lab hold nothing from the old design; KD confirms"
  - id: G0
    kind: wave
    title: "Proofs on rc.7"
    depends_on: [G-1]
    tasks: [PoC-6a, PoC-6, PoC-6b, PoC-7]
    exit: "Every PoC passes on 3190 and KD has seen each"
  - id: G1
    kind: wave
    title: "Documents"
    depends_on: [G0]
    tasks: [G1-01, G1-02, G1-03]
    exit: "KD signs off"
    stop_conditions:
      - "Any agent holding a GitHub credential, a forge skill run by an agent, a merge without the gate, an escalation answered by anyone but a person, or untrusted text acted on: stop and report"
```
