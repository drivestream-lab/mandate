# Implementation plan: INIT-MANDATE-001

> Walk-time plan for building Mandate. Product intent: `docs/specification/product/INIT-MANDATE-001.md`. Design: `docs/specification/product/INIT-MANDATE-001-engineering.md` (to be rewritten in G1). Vision: `docs/vision.md`. Durable spec for the code: `docs/specification/` (to be rewritten in G1).
>
> **Revision of 8 Dec 2026 (KD): greenfield re-plan on native Paperclip.** This revision replaces the earlier plan in full; git keeps the history. It follows five proofs of concept on the probe Paperclip (PoC 1 to 5, 8 Dec 2026), in which persona agents walked the rc.7 PM lane natively up to a raised PRD pull request (mandate-sandbox-meta #1873, opened by the forge App) with no human answers. Nothing from the earlier W0 to W2 build carries over by default: a module comes over only if it serves a job below and passes review.
>
> **Revision of 9 Dec 2026 (KD): after G0.** The proofs moved Mandate to MCP-first (no plugin), confirmed the App roles, and walked the PM lane on INIT-MANDATE-902 to a PRD pull request opened by the forge App (#1874). What was learned, with evidence, is in `docs/plan/g0-learnings.md`; this plan is edited in place to match.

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
5. **Every Mandate action reacts to an event:** an agent's tool call, an approval, a GitHub event or a timer. Temporal is the conductor that makes those reactions durable and exactly-once.
6. **No debt.** Old code, ADRs and plans are cleared first (G-1). Everything after is built fresh, with deliberate ports of reviewed modules.

## 3. Decisions (KD, 8 and 9 Dec 2026)

| # | Decision |
| --- | --- |
| D0 | The pin stays prayog-skills `v3.0.0-rc.7` (`7a1dd09`) with launchpad `v0.5.40-rc.7`. contract-v3 / rc.8 is tracked but not adopted. |
| D1 | **Temporal is Mandate's conductor.** One workflow per initiative tracks its path through the pin's `workflow.yaml`. An agent's tool call arrives as a Temporal Update (update-with-start), answered inside the gateway's tool timeout (10 s default, 60 s at most): fast work such as the check answers inline, slow work such as the forge or a gate visit is queued and reports on the caller's issue. Each gate visit is a child workflow, deadlines and escalation run on durable timers, the org ceiling is a wait on an approval, there is one writer per desk, and programme workflows handle hiring and schedules. Temporal never polls runs, reads turns or recovers agents. |
| D2 | **A new `src/` tree.** The old tree is deleted in G-1 (tagged `pre-greenfield`). Kept modules are ported from the tag one by one, reviewed, with their tests. |
| D3 | **Mandate is an MCP server behind Paperclip's connector gateway; there is no Mandate plugin** (KD, 9 Dec 2026, proved in G0). Agents get Mandate's tools (`handoff`, `ask`, `sign_gate`, `override_cap` and the like) through native installs and tool profiles; the gateway gives the caller's identity and an audit row per call. Mandate does not subscribe to a Paperclip event stream: it reacts to tool calls, approvals, GitHub events and its own timers. Every Mandate tool carries an explicit gateway policy (a tool with no annotations is rated `read`). A plugin is reconsidered only if a later wave needs a panel that the operator surface cannot give. |
| D4 | **End-to-end verify scenarios use real agents on Haiku 5.5 against a real Paperclip.** There are no scripted test agents, and nothing is faked (ADR-012). Scenario briefs carry assumptions that the sandbox can actually confirm. |
| D5 | **A declared persona-override layer per pin,** owned by Mandate. It sets the turn contract (finish or block), questions **and confirmations** through Mandate's `ask` tool to the owner for every persona that asks (D26), the handoff call and the answer format. Each step declares its deliverable kind (a file, a decision comment, or none), so a decision-only step can finish. It is recorded against the pin; prayog is never edited. |
| D6 | **The Paperclip build is pinned per environment,** with a native-behaviour check suite run on every upgrade. |
| D7 | **Model per persona in policy,** checked at readiness by a test-open. Haiku 5.5 is the default until Opus access is fixed. |
| D20 | **Escalations go to a person:** any question raised on a capped loop, gate overrides, and budget. Escalation is a child issue assigned to the programme's ceiling person, or a Paperclip approval where a formal yes or no is needed. |
| D21 | **Mandate's GitHub identities are the existing Apps `mandate-test`, `mandate-test-2`, `mandate-test-3` and `mandate-test-4`.** No new App. Roles, as used in G0: `mandate-test-2` forge (commits, person-authorised reverts, PRs); `mandate-test` gate (signs and merges); `mandate-test-3` read (fronts agents' GitHub reads, D23) and later review and verify; `mandate-test-4` held for journeys that need an independent identity. |
| D22 | **Sandbox autonomy is agent** for the signer, reviewer and verifier. Escalations stay with people (D20). |
| D23 | **Agents read GitHub through GitHub's official `github-mcp-server --read-only`**, run by Mandate behind the Mandate connector with `mandate-test-3`'s installation token. Writes are refused by the server and by the gateway. Paperclip's managed GitHub connection is ruled out: it puts `GH_TOKEN` into agent processes. |
| D24 | **The org ceiling is a gateway approval.** A ceiling tool uses `require_approval`; the person approves on the Action Request card and Paperclip executes the call. Mandate records the approval id, refuses to run a ceiling tool under a standing trust rule ("remember this action"), and bounds the wait with its own timer (cards have no expiry). |
| D25 | **Mandate checks a person's instruction against the pin** before relaying it into a step, and sends a conflict back with the rule quoted. A forge action the pin has no step for (such as un-promoting a PRD) runs only as a declared, person-authorised action with the authoriser recorded. |
| D26 | **One issue tree per initiative, built natively in Paperclip** (KD, 9 Dec 2026): programme (the company), then the initiative's root issue, then one lane issue per lane (`pm-lane`, `spec-lane`, and so on), then the step and gate-visit issues, then questions and confirmations under their step. Mandate creates and closes the initiative and lane issues (as the board, which may nest to any depth) and opens every step under its lane, with a native watchdog on the step for as long as the step is open; agents never create or close them. The initiative and lane issues are not assigned to an agent; the lane issue names its owner persona and holds the lane's facts (desk, branch, current step, PR and gate links). Agents may nest only 2 levels (`MAX_AGENT_TASK_HIERARCHY_DEPTH`), so **questions and confirmations go through Mandate's `ask` tool**, which creates them under the asking step. Paperclip's `descendantOf` listing shows a whole initiative or lane, and tree holds pause, resume or cancel one. |

## 4. What Mandate is made of

| # | Component | Job |
| --- | --- | --- |
| C1 | Hiring | In the programme's existing Paperclip company (named in settings; its AI connection is a person's login), it creates or puts back one agent per persona of the pin's hiring manifest plus overrides (D5) and syncs skills from the pin. No agent holds the right to assign tasks: askers get the `ask` tool instead (proved in G3-07). It registers the Mandate connector and binds a tool profile per role (D3, D23), then checks every agent's **effective** profile, not the access preview, after each catalog refresh and install, with new tool entries quarantined. It runs a model check (D7) and checks the Apps are installed on the programme repos. Readiness means all of this has been verified. |
| C2 | Intake | A brief becomes an initiative: the id, the branch, a desk (one git worktree per initiative at `/desk/<programme>/<id>` on `initiative/<id>`), the initiative workflow, the initiative's root issue, its `pm-lane` issue and the first step under that lane (D26). |
| C3 | Handoff and ask | `ask` (`step`, `owner`, `question`, `options`): Mandate creates the question or confirmation as a child of the asking step, assigned to the owner, and records who asked whom; the agent then blocks on it. `handoff`: the agent's tool call (`initiative`, `step`, `handoff path`) becomes a Temporal Update. The workflow: (1) runs `check.py` on the desk, returning `accepted` or a typed refusal with findings in the same turn; (2) reads the manifest handoff from the desk; (3) applies the pin's forge policy, with the step's paths taken from the pin, never from a table in Mandate; (4) commits `handoff.forge.includable` with the forge App, after the answer; (5) re-checks at H; (6) opens the PR at `open_pr` nodes once the pin's authoriser has authorised, with the title from the handoff, the body composed from the live artifact, the changes, the checks and the authoriser; (7) writes the ledger. |
| C4 | Router | It opens the next step issue under its lane for the persona the pin names (the `Next:` line), with the step's declared deliverable (D5) and its watchdog (C7), or starts a gate visit under the lane; it ends a step's watchdog as it finishes the step. It handles every outcome: accepted, refused, held on a named condition, or sent back by the pin's own rule. It updates the lane issue's facts and syncs the desk before it wakes an agent. It opens the next lane when a gate merges, and closes a lane at its merge and the initiative after its last lane. |
| C5 | Gates | A child workflow per gate visit: the decider agent's `sign_gate` tool, the gate App's drop, attestation and signature, dismissal and re-review on push (re-signed only when every gated artifact is byte-identical to the facts head), and merge into develop. |
| C6 | Policy and ceiling | Caps, overrides and budget go to a person (D20) through ask-first tools (D24). The workflow waits on the approval, bounded by a timer. A person's answer is checked against the pin before it is relayed (D25). |
| C7 | Watcher | Paperclip's native task watchdog re-wakes a step at rest; Mandate configures one on each step issue as the step opens and ends it as the step finishes (a lane watchdog would fire between steps, and a watchdog on a done issue reviews it), and adds no stuck-step classifier. Durable timers per step escalate a waiting or stale step to its owner, then to the ceiling, which the watchdog cannot do. |
| C8 | Ledger | Append-only in Postgres, every entry keyed to its initiative and lane (D26): checks, commits, PRs, decisions, who answered or authorised (agent or person), approval ids, attestations, escalations. |
| C9 | Operator surface | A minimal API. People otherwise work in Paperclip and GitHub. |

The pin is read at runtime (KD, 9 Dec 2026): `workflow.yaml` and `delivery-contract.yaml` are vendored byte-exact into `config/pins/<pin>/` with a `pin.lock` of their sha256; at start-up Mandate loads them, checks the hiring manifest against them and refuses to start on any mismatch (ADR-009). Every component takes roles, skills, lanes, steps, outcomes, forge policy and gates from that pin.

## 5. How it is built

Revised 9 Dec 2026 (KD): building Mandate uses two human accounts. There are no build Apps, no external runner and no challenger. Verification is local, as in the abhilekh project.

- **Builder (`0xbeefdead`).** Builds a whole phase of `docs/plan/todo.md` by following the plan, on one branch in its own local worktree, one local commit per task, and runs `make check` and `make test` on every commit through pre-commit. It shows all unit tests passing (the test count in the commit or the hand-over), then tells the verifier the head sha. It does not push until the phase verify passes.
- **Verifier (`nikd10x`), once per phase, not per task** (KD, 9 Dec 2026). Works in the builder's own worktree path (no clone), after confirming the tree is clean (`git status` empty) and HEAD is the sha it was given. It runs `make deploy` and then `make verify` as a black box: it judges only by what the deployed system does, not by reading the code. It edits nothing.
- **Monitor loop.** While the `tests/verify/` scenarios run, the verifier posts progress on whether the work is running in Paperclip (the scenario's step issues and agent runs) until it is done or an error occurs. On an error it sends the builder an error report: the first real error, where it was seen (issue, run or log) and the exit criterion involved. The builder fixes and commits locally, and the loop repeats until verify passes.
- **Pull request, one per phase.** The builder pushes and opens the phase's PR only after verify passes. The other user (not the author) merges it before the next phase's work starts.
- **Before G2.** The verifier's black-box verify and monitor loop start in G2, when `make deploy` and `make verify` first run something. Phases before G2 (G-1, G0, G1) close on `make check`, `make test` and KD's review, with no verifier step.
- **No ruleset while building** (KD, 9 Dec 2026). `develop` and `main` have no branch rules; the verify step is the control. Branch rules are discussed again after the PM lane and spec lane walks. The PR's `ci` job runs `make setup` and the pre-commit hooks.
- **Model per task** as the task needs; one PR per phase into `develop`, with one commit per task. Each wave closes with a PR from `develop` into `main`.
- **Inner loop:** fix, unit tests, deploy to the probe Paperclip (127.0.0.1:3190), and KD verifies live. The full verify scenarios run before the PR.
- **Tests** (KD, 9 Dec 2026; ADR-012). `tests/unit/` holds pure rules, properties and simulation with an injected clock, run by `make test` on every commit. `tests/integration/` checks each seam live against the pinned Paperclip (with the native-behaviour checks), the GitHub sandbox repos with the Apps, Temporal and Postgres. `tests/verify/` holds the black-box scenarios: they drive the deployed Mandate only through its operator API ingress (start an intake, pause, resume or stop an initiative, read health and position) and judge only by what is observable: the API's answers, the Paperclip issue tree and agent runs, GitHub pull requests and checks, and the ledger as the API shows it. They never import `src/`. `make verify` runs `tests/integration/` and then `tests/verify/` against the verify deployment `make deploy` started on the existing infrastructure named in `.env.verify` (KD, 9 Dec 2026; ADR-012), reading the ingress URL and the operator token from settings (a file under the env file's `MANDATE_SECRETS_DIR`). The ingress is built in G2 so every phase's scenarios can trigger through it.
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
| W1 Walking skeleton | **G2, G3** | Foundation, MCP interface, conductor skeleton; hiring. Built on one branch, verified once and merged as one PR (KD, 9 Dec 2026): G2's native checks use G3's connections |
| W2 Intake to merged PRD and spec | **G4, G5, G6** | Intake, handoff, ask and routing (with a watchdog per step); gates and ceiling (with timers and escalation); the spec lane and KD's live walk. The separate watcher wave was removed after G0 (KD, 9 Dec 2026): the native watchdog made it small. |
| W3 Spec to released waves | G7 | Planned when G6 closes: the rc.7 implement lane (build waves, code review, close-wave) with task fan-out under the initiative's tree and child workflows |
| W4 Triage, bugs, enhancements, repos | G8 | Planned later; triage entry and cross-repo rules may move earlier when the pin requires it |
| W5 Policy and control tower | G9 | Planned later; the control tower reads Temporal queries and the ledger |
| W6 Earning autonomy | G10 | Planned later; autonomy earned from ledger evidence |
| W7 Breadth | G11 | Planned later; multi-programme (Temporal namespaces and task queues, a Paperclip company per programme) |
| W8 Process and context | G12 | Planned later; skill evals and review-learnings as scheduled workflows |
| W9 Operational hardening | G13 | Planned later; the Paperclip upgrade check, credential rotation and Temporal versioning start in G2 and are completed here |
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

Scratch services only; nothing goes into `src/`. The learnings are in `docs/plan/g0-learnings.md`.

| PoC | Proved |
| --- | --- |
| PoC 6a | MCP-first (KD, 9 Dec 2026). 6a-1: the `handoff` tool through the connector gateway, answered in the same turn by a Temporal Update that runs `check.py`. 6a-2: an ask-first tool as the org ceiling, approved by KD. 6a-3: Paperclip's native task watchdog re-wakes a stalled step. |
| PoC 6 | Read-only GitHub for agents (D23); the kill assumption firing honestly on #1873 (INIT-MANDATE-901, left open and unsigned as evidence); the PM lane walked by real agents on INIT-MANDATE-902 to `prd-pr-action`, with PR #1874 opened by the forge App. The gate itself (drop, attestation, signature, `sign_gate`, dismissal, merge) moved to G5 (KD, 9 Dec 2026). |
| PoC 6b | Covered by 6a-2 (approve). The reject branch moved to G5. |
| PoC 7 | Dropped (KD, 9 Dec 2026): the spec lane uses the same mechanisms as the PM lane; it is walked first in G6. |

**Exit (met, KD 9 Dec 2026):** the PM lane walked to a PRD PR raised by the forge App; the remaining gate mechanics are G5's.

## 10. Wave G1: documents

**ADR rules (KD, 9 Dec 2026).** ADRs are numbered sequentially from ADR-001 and must agree with each other. An ADR is never marked deprecated or superseded: when a decision changes, the ADR is edited in place, or deleted and rewritten from what we learned. Git keeps the history. A PR that changes a decision fixes every ADR it touches.

| Task | Delivers |
| --- | --- |
| G1-01 ADR set | New ADRs, numbered in this order and written together so they agree: ADR-001 code structure and layering (python-services-rules v0.5.12 unchanged, one repo and one image with two entry points, `main.py` for the API and `worker_main.py` for the Temporal worker; `workflows/` import only `engine/` and `models/`, `activities/` are thin adapters to `business_services/`, all enforced by import-linter); ADR-002 the trust layer on native Paperclip (what Mandate owns and what Paperclip, the pin and GitHub own); ADR-003 Temporal as conductor; ADR-004 Mandate as an MCP server and agent tool access (the connector gateway, tool profiles per role, policies per tool, the Update and timeout model, read-only GitHub through `github-mcp-server`; no plugin); ADR-005 secrets and identities, including the App roles of D21; ADR-006 repos, branches, desks per initiative, the issue tree per initiative (D26) and what Mandate governs; ADR-007 the handoff, `ask`, and publishing by App (forge paths from the pin, person-authorised forge actions); ADR-008 gates, attestation and merge; ADR-009 hiring, rights, effective tool-profile checks and persona overrides; ADR-010 policy, escalation and the org ceiling (gateway approvals, trust-rule guard, timers, the pin check on a person's answer); ADR-011 the ledger and the database (a schema per capability, grants such as insert and select only on the ledger, migrations created by script and applied by a human); ADR-012 testing with real agents. |
| G1-02 PRDs | Rewrite `docs/specification/product/INIT-MANDATE-001-engineering.md` to the components in section 4, update `docs/specification/product/INIT-MANDATE-001.md` where product intent changed (agent org, ceiling, autonomy, the issue tree), and update `mandate-core.md`, removing the last old ADR numbers and old-swarm passages from all three. |
| G1-03 Plan detail | Add the task-level manifest for G2 to G6 to this plan. |
| G1b Simplify the PRDs (KD, 9 Dec 2026) | Rewrite the product PRD to Mandate's jobs with its requirements renumbered from scratch per component (`HIR`, `INT`, `HND`, `RTE`, `GTE`, `CEL`, `WCH`, `LED`, `OPS`), re-point the engineering PRD, `mandate-core.md`, the ADRs, the WorkManifest, the tracker and as-built to them. G1b-06 sets the tests layout (`tests/unit/`, `tests/integration/`, black-box `tests/verify/` through the operator API ingress) and moves the ingress to G2 (G2-13). |

**Exit:** KD signs off.

## 11. Waves G2 to G6

Task detail is in the WorkManifest (section 14), added in G1-03. Each requirement's wave is in the product PRD (`docs/specification/product/INIT-MANDATE-001.md`, section 6), and each task lists the requirements it delivers.

| Wave | Scope | Exit |
| --- | --- | --- |
| G2 Foundation | The new `src/` skeleton (service, config, auth, database and ledger), and the operator API ingress that every later verify scenario triggers through. Ported after review: the GitHub App clients, the desk (a worktree per initiative), the pin tree and the `check.py` runner. New: the native Paperclip client (issue tree, tree holds, connector and tool-profile APIs), Mandate's MCP interface, the read-only GitHub front (D23), the Temporal worker and the initiative workflow skeleton, and the native-behaviour check suite (D6), which also proves D26 on the pinned build (a nested question through `ask`, a tree hold on a lane, an unassigned lane issue stays quiet, a step watchdog does not fire while the step's run is live, fires once at rest and ends with the step). | Unit tests pass, and contract tests run against real GitHub, Paperclip and Temporal. |
| G3 Hiring | C1 complete. | A fresh programme is hired and ready, with every agent's effective tool profile checked, by a verify scenario on the verify deployment (`make verify`); KD sees it on 3190 (ADR-012). |
| G4 Intake, handoff, ask and routing | C2, C3 (`handoff` and `ask`), C4, and C7's watchdog per step. | Verify scenario: brief to PRD PR raised by the forge App, by real agents on Haiku, with agents answering each other and the whole trail under the initiative's tree. |
| G5 Gates and ceiling | C5, C6 and C7's durable timers and escalation, including what G0 did not prove: the gate App's drop, attestation and signature, `sign_gate`, dismissal and re-review, merge, and the ceiling's reject branch. | Verify scenarios: the PRD is merged into sandbox-meta develop; KD approves and rejects an override in Paperclip; a stale step escalates to its owner, then to the ceiling. |
| G6 Spec lane and W2 acceptance | The spec lane on sandbox-svc (its first walk), and the operator API completed for both lanes (C9). | KD's live walk: outline, then PRD merged, then spec merged. |

## 12. Upstream

The upstream reports were dropped (KD, 9 Dec 2026): Mandate fills each gap itself, as a declared override, an effective-profile check or a person-authorised action, and sends nothing upstream. The table stays as the record of the gaps.

| Gap | Repo | How Mandate covers it |
| --- | --- | --- |
| Addressed interaction cards are cancelled by the ownership gate (the addressee never runs) | Paperclip | Mandate uses child issues instead |
| The persona turn contract ("no tool call after the body") conflicts with Paperclip's native finish | prayog-skills | Mandate's override layer (D5) |
| The runtime rejects `claude-opus-5-5` | Paperclip runtime or account | KD checks access; Haiku until then |
| The watchdog's reassign tool is refused, and its fallback PATCH drops the version guard | Paperclip | Mandate does not rely on watchdog reassignment |
| The access preview reports `allowed` for an agent with no tool; a catalog refresh puts new tools into existing profiles unreviewed; failed connects leave undeletable hidden drafts | Paperclip | Mandate checks effective profiles (C1) |
| The docs say the agent retries an approved call; the build executes it on approve | Paperclip | Mandate records the approval id on the executed call (D24) |
| A plugin cannot fetch a private address; the events socket refuses a board key | Paperclip | Not needed (D3) |
| A decision-only step cannot finish (`paperclip_finish` wants a deliverable) | Paperclip | Mandate declares a deliverable kind per step (D5) |
| No path for a new candidate after promote; `check.py write-prd` resolves to the live PRD | prayog-skills | Mandate's person-authorised un-promote (D25) |

## 13. Risks

1. Paperclip behaviour changes between builds. Mitigation: D6.
2. Agents that ask questions hold wide assign rights. Closed in G3-07: questions go through Mandate's `ask` tool (D26), and the proof on the pinned build showed askers need no `canAssignTasks`, so none holds it.
3. The readiness loop dominates time and cost (about 10 minutes a round; 902 took 4 rounds and 8 questions). Mitigation: a budget per initiative and caps at the ceiling.
4. A rebuild delays W2. Mitigation: the proofs are done, and kept modules are ported, not rewritten.
5. A desk written by two steps or two initiatives. Mitigation: a desk per initiative (C2), one writer per desk through the initiative workflow, and the desk is never reset while a step issue is open.
6. Tool access drifts after a catalog refresh or install. Mitigation: effective-profile checks after every change (C1).
7. A standing trust rule opens a hole in the ceiling. Mitigation: Mandate refuses a ceiling tool run under a trust rule (D24).
8. Verify scenarios stall on kill assumptions the sandbox cannot confirm. Mitigation: scenario briefs carry confirmable assumptions (D4).

## 14. WorkManifest

```yaml
apiVersion: prayog/v1
kind: WorkManifest

initiative: INIT-MANDATE-001
metadata:
  title: Mandate, the trust layer for an autonomous agent delivery organisation on native Paperclip
  summary: |
    Greenfield re-plan of 8 Dec 2026, revised after G0 on 9 Dec 2026. Covers G-1 (clear the decks), G0 (proofs),
    G1 (documents) and, task by task since G1-03, G2 to G6. Each task lists its files (its scope), ADRs, requirements,
    exit and verify command. KD settled the engineering questions (EOQ-01 to EOQ-10) on 9 Dec 2026; a task whose exit names a proof runs it on 3190 before its code.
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
  verify_command: make deploy && make verify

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
    tasks: [PoC-6a, PoC-6, PoC-6b]
    exit: "The PM lane walked to a PRD PR raised by the forge App; gate mechanics moved to G5 (KD, 9 Dec 2026)"
  - id: G1
    kind: wave
    title: "Documents"
    depends_on: [G0]
    tasks: [G1-01, G1-02, G1-03]
    exit: "KD signs off"
    stop_conditions:
      - "Any agent holding a GitHub credential, a forge skill run by an agent, a merge without the gate, an escalation answered by anyone but a person, or untrusted text acted on: stop and report"
  - id: G2
    kind: wave
    title: "Foundation"
    depends_on: [G1]
    tasks: [G2-01, G2-02, G2-03, G2-04, G2-05, G2-06, G2-07, G2-08, G2-09, G2-10, G2-11, G2-12, G2-13]
    verify_command: make check && make test && make deploy && make verify
    exit: "Unit tests pass; the integration tests and the native-behaviour checks run against real GitHub, Paperclip and Temporal; a verify scenario reads health and starts and reads the initiative workflow skeleton through the operator ingress"
  - id: G2-01
    kind: task
    title: "The src/ skeleton and the layer contracts"
    adr: [ADR-001, ADR-005]
    files: [src/main.py, src/worker_main.py, src/app.py, src/configs/, src/logging/, src/di/, src/exceptions/, src/models/, src/api/health/, .importlinter, tests/unit/]
    exit: "Both entry points start through one DI container and fail fast when a secret file is missing; health answers; import-linter enforces every contract in ADR-001"
    verify_command: make check && make test
  - id: G2-02
    kind: task
    title: "Database, roles and the ledger"
    depends_on: [G2-01]
    adr: [ADR-011]
    requirements: [LED-01, LED-03]
    files: [src/infra_services/postgres_service.py, src/database/postgres/, postgres_migrations/, scripts/create_postgres_migration.sh, scripts/run_postgres_migration.sh, src/engine/ledger/, src/business_services/ledger/, src/models/ledger_models.py, tests/unit/, tests/integration/]
    exit: "A schema per capability; mandate_app may only insert and select on ledger.entries and the trigger refuses update and delete; the hash chain detects any edit or deletion (property tests); one entry per idempotency key; the migration is created by script and applied by a human"
    verify_command: make test && make deploy && make verify
  - id: G2-03
    kind: task
    title: "Deploying Mandate, make deploy and make verify"
    depends_on: [G2-01]
    adr: [ADR-011, ADR-012]
    files: [docker/, Makefile, .env.verify.example, .env.walk.example, scripts/provision_mandate_secrets.sh, scripts/provision_postgres.sh, scripts/purge_mandate_data.sh, scripts/check_database_revision.py, tests/integration/, tests/verify/, tests/README.md, README.md]
    exit: "make deploy ENV=verify|walk builds and starts only Mandate's containers (API, worker, github-mcp-server sidecar) against the existing infrastructure named in .env.<ENV> (lab-postgres database mandate_verify_<label> or mandate_walk_<label>, Temporal namespace mandate, Paperclip 3190 company Mandate Sandbox, the mandate-test Apps), and stops when the database is behind head or a secret file is missing; settings refuse a database without one of the two prefixes; make verify runs tests/integration/ and then tests/verify/ against the verify deployment, reading the ingress URL from settings; make test runs tests/unit/ only; make deploy-down removes only Mandate's containers; the one-time provisioning and the purge are person-run scripts that take the env file and refuse any other database"
    verify_command: make deploy && make verify && make deploy-down
  - id: G2-04
    kind: task
    title: "PaperclipService, the native REST client"
    depends_on: [G2-03]
    adr: [ADR-002, ADR-006]
    files: [src/infra_services/paperclip_service.py, src/models/paperclip_models.py, tests/integration/]
    exit: "Issues and the tree (children, descendantOf, tree holds), comments, watchdogs, companies and agents, instruction bundles with a base hash, connections, tool profiles, installs, effective profiles, trust rules and approval state, each with a contract test against the pinned build; an unknown build stops"
    verify_command: make deploy && make verify
  - id: G2-05
    kind: task
    title: "GitHub App clients per role, ported"
    depends_on: [G2-03]
    adr: [ADR-005]
    files: [src/infra_services/github_app_service.py, src/models/github_models.py, tests/integration/]
    exit: "One client per App role (forge, gate, read, held); installation tokens minted in process; an empty token stops; contract tests on the sandbox repos"
    verify_command: make deploy && make verify
  - id: G2-06
    kind: task
    title: "DeskService and CheckRunnerService, ported"
    depends_on: [G2-03]
    adr: [ADR-006, ADR-007]
    files: [src/infra_services/desk_service.py, src/infra_services/check_runner_service.py, src/models/desk_models.py, tests/unit/, tests/integration/]
    exit: "A worktree per initiative and repo; porcelain read with -z, unstripped (unit test on the parser); check.py run on a desk returns a typed result"
    verify_command: make test && make deploy && make verify
  - id: G2-07
    kind: task
    title: "The pin reader, ported"
    depends_on: [G2-01]
    adr: [ADR-002, ADR-007]
    requirements: [RTE-01]
    files: [src/engine/pin/, src/models/pin_models.py, tests/unit/]
    exit: "Reads workflow.yaml, the contract, each step's forge policy and paths, outcomes, authorisation and the manifest handoff from content handed to it; an unknown pin version is refused"
    verify_command: make test
  - id: G2-08
    kind: task
    title: "The Temporal worker and the initiative workflow skeleton"
    depends_on: [G2-02, G2-03]
    adr: [ADR-003]
    requirements: [LED-03]
    files: [src/infra_services/temporal_client_service.py, src/workflows/, src/activities/, src/models/workflow_models.py, src/worker_main.py, tests/unit/, tests/integration/]
    exit: "The initiative workflow takes its input in @workflow.init and accepts a tool call as an update-with-start; every activity name is registered (registry test); workflow versioning in place"
    verify_command: make test && make deploy && make verify
  - id: G2-09
    kind: task
    title: "Mandate's MCP interface"
    depends_on: [G2-04, G2-06, G2-08]
    adr: [ADR-004]
    requirements: [HND-01, HIR-03]
    files: [src/api/mcp/, src/business_services/handoff/, src/models/tool_models.py, tests/unit/, tests/integration/]
    exit: "Streamable HTTP at /mcp behind the connector's bearer token; caller headers read into a typed model; tools declared with annotations and an explicit gateway policy; handoff answers a check through an Update inside the gateway timeout"
    verify_command: make deploy && make verify
  - id: G2-10
    kind: task
    title: "The read-only GitHub front"
    depends_on: [G2-05, G2-09]
    adr: [ADR-004, ADR-005]
    requirements: [HIR-04]
    files: [src/api/github_front/, src/business_services/github_front/, docker/, tests/integration/]
    exit: "/github/mcp forwards every mcp-* header, swaps in a mandate-test-3 token, and a write is refused by the server and by the gateway"
    verify_command: make deploy && make verify
  - id: G2-11
    kind: task
    title: "The native-behaviour suite"
    depends_on: [G2-04, G2-09]
    adr: [ADR-012, ADR-006]
    files: [tests/integration/native/]
    exit: "On the pinned build: the gateway timeout; an ask-first call executed on approve with its id; effective profiles; a nested question through ask; a tree hold pauses and resumes a lane; an unassigned lane issue stays quiet; a step watchdog does not fire while the step's run is live, fires once when the step stalls at rest, and ends with the step"
    verify_command: make deploy && make verify
  - id: G2-12
    kind: task
    title: "Clean up the G0 scratch"
    depends_on: [G2-11]
    files: [poc/]
    exit: "poc/ deleted; the scratch MCP service and the mandate-poc-github-mcp container stopped"
    verify_command: make check && make test
  - id: G2-13
    kind: task
    title: "The operator API ingress"
    depends_on: [G2-02, G2-03, G2-08]
    adr: [ADR-002, ADR-005, ADR-012]
    requirements: [OPS-01, OPS-02, OPS-03]
    files: [src/api/v1/, src/business_services/operator/, src/models/operator_models.py, tests/unit/, tests/verify/]
    exit: "The ingress refuses a call without the operator token read from a secret file; GET /health answers; the position read shows an initiative's workflow state from Temporal queries and the ledger; the start, pause, resume and stop triggers act on the initiative workflow skeleton; a verify scenario drives all of it through the ingress only"
    verify_command: make deploy && make verify
  - id: G3
    kind: wave
    title: "Hiring"
    depends_on: [G2]
    tasks: [G3-01, G3-02, G3-03, G3-04, G3-05, G3-06, G3-07, G3-08]
    verify_command: make deploy && make verify
    exit: "A fresh programme is hired and ready, with every agent's effective tool profile checked, by a verify scenario on the verify deployment; KD sees it on 3190"
  - id: G3-01
    kind: task
    title: "The hiring manifest per pin"
    adr: [ADR-009]
    requirements: [HIR-01]
    files: [config/pins/v3.0.0-rc.7/hiring.yaml, src/models/hiring_models.py, src/business_services/hiring/, tests/unit/]
    exit: "Persona, model, skills, rights, tool profile per connection and overrides per persona, validated at load; its hash is recorded with every hire"
    verify_command: make test
  - id: G3-02
    kind: task
    title: "The persona override layer"
    depends_on: [G3-01]
    adr: [ADR-009, ADR-007]
    requirements: [HIR-02]
    files: [config/pins/v3.0.0-rc.7/overrides/, src/business_services/hiring/, tests/unit/, tests/integration/]
    exit: "Turn contract, ask for questions and confirmations, the handoff call, a declared deliverable kind per step and role tools, applied through the instruction bundle with a base hash and recorded with the hashes before and after"
    verify_command: make test && make deploy && make verify
  - id: G3-03
    kind: task
    title: "Company, agents, skills and rights"
    depends_on: [G3-02]
    adr: [ADR-009]
    requirements: [HIR-01, OPS-03]
    files: [src/workflows/, src/activities/, src/business_services/hiring/, src/api/v1/, tests/integration/]
    exit: "The programme workflow, started by a hire trigger on the operator ingress, creates the company and one agent per persona, syncs skills from the pin and grants rights by skill"
    verify_command: make deploy && make verify
  - id: G3-04
    kind: task
    title: "Connections, tool profiles and policies"
    depends_on: [G3-03]
    adr: [ADR-004, ADR-009]
    requirements: [HIR-03, HIR-04]
    files: [src/business_services/hiring/, tests/integration/]
    exit: "Both connections registered; a profile per role, default deny, bound with installs; every tool's gateway policy set; the write block on the GitHub connection"
    verify_command: make deploy && make verify
  - id: G3-05
    kind: task
    title: "Effective-profile checks and drift"
    depends_on: [G3-04]
    adr: [ADR-009, ADR-010]
    requirements: [HIR-05, CEL-02]
    files: [src/engine/hiring/, src/business_services/hiring/, tests/unit/, tests/integration/]
    exit: "After every catalog refresh and install every agent's effective profile is compared with the manifest; extra entries removed and recorded; no trust rule on a ceiling tool"
    verify_command: make test && make deploy && make verify
  - id: G3-06
    kind: task
    title: "Model check, App installation check and readiness"
    depends_on: [G3-05]
    adr: [ADR-009, ADR-005]
    requirements: [HIR-06]
    files: [src/business_services/hiring/, tests/integration/]
    exit: "A test-open per persona; the Apps installed with their role's permissions on the programme repos; readiness recorded, each failure with its cause"
    verify_command: make deploy && make verify
  - id: G3-07
    kind: task
    title: "Askers without assign rights"
    depends_on: [G3-06]
    adr: [ADR-009]
    files: [tests/integration/native/, config/pins/v3.0.0-rc.7/hiring.yaml]
    exit: "Proof on the pinned build whether askers can drop canAssignTasks once questions go through ask; the manifest follows the result"
    verify_command: make deploy && make verify
  - id: G3-08
    kind: task
    title: "Verify scenario: a fresh programme hired and ready"
    depends_on: [G3-07]
    adr: [ADR-012]
    requirements: [HIR-06]
    files: [tests/verify/hiring/]
    exit: "Triggered through the operator ingress: a fresh programme is hired and ready, every effective profile checked, judged by the API, Paperclip and the ledger as the API shows it"
    verify_command: make deploy && make verify
  - id: G4
    kind: wave
    title: "Intake, handoff, ask and routing"
    depends_on: [G3]
    tasks: [G4-05a, G4-01, G4-02, G4-03, G4-04, G4-05, G4-06, G4-07]
    verify_command: make deploy && make verify
    exit: "Verify scenario: brief to PRD PR raised by the forge App, by real agents on Haiku, with agents answering each other and the whole trail under the initiative's tree"
  - id: G4-01
    kind: task
    title: "Intake"
    adr: [ADR-006, ADR-003]
    requirements: [INT-01, INT-02, OPS-03]
    files: [src/business_services/intake/, src/workflows/, src/activities/, src/api/, tests/integration/]
    exit: "The ingress's start trigger runs a real intake: a brief becomes an initiative: id, branch, desk, initiative workflow, root issue, pm-lane issue and the first step under it; the same brief twice makes one initiative"
    verify_command: make deploy && make verify
  - id: G4-02
    kind: task
    title: "The ask tool"
    depends_on: [G4-01]
    adr: [ADR-007, ADR-004]
    requirements: [HND-02, HND-05]
    files: [src/api/mcp/, src/business_services/handoff/, tests/integration/]
    exit: "A question or confirmation created under the asking step, assigned to the owner the pin names, recorded with who asked whom"
    verify_command: make deploy && make verify
  - id: G4-03
    kind: task
    title: "The handoff, end to end"
    depends_on: [G4-01]
    adr: [ADR-007, ADR-003]
    requirements: [HND-01, HND-02, HND-03, LED-02]
    files: [src/business_services/handoff/, src/engine/pin/, src/workflows/, src/activities/, tests/unit/, tests/integration/]
    exit: "Check in the same turn; the manifest handoff read; forge paths from the pin only; commit with the forge App after the answer; re-check at H; ledger entries for each"
    verify_command: make test && make deploy && make verify
  - id: G4-04
    kind: task
    title: "Authorisation and the pull request at open_pr nodes"
    depends_on: [G4-03]
    adr: [ADR-007, ADR-004]
    requirements: [HND-02, HND-04]
    files: [src/api/mcp/, src/business_services/handoff/, tests/integration/]
    exit: "A proof on 3190 that the authorise tool carries the authoriser through the gateway first (EOQ-03); then the authoriser's call opens the PR with the forge App, title from the handoff, body composed from the artifact, changes, checks and authoriser"
    verify_command: make deploy && make verify
  - id: G4-05a
    kind: task
    title: "The pin at runtime"
    adr: [ADR-009, ADR-002]
    requirements: [RTE-01]
    files: [config/pins/v3.0.0-rc.7/, src/engine/pin/, src/business_services/pin/, src/di/, src/business_services/health/, tests/unit/, tests/integration/]
    exit: "workflow.yaml and delivery-contract.yaml vendored byte-exact with pin.lock; loaded at start with the hiring manifest checked against them; a tampered, unknown or ill-fitting pin stops the start; /health reports the pin; one copy of the pin in the repo"
    verify_command: make test && make deploy && make verify
  - id: G4-05
    kind: task
    title: "The router"
    depends_on: [G4-03]
    adr: [ADR-003, ADR-006]
    requirements: [RTE-02, RTE-03, RTE-05]
    files: [src/engine/routing/, src/workflows/, src/activities/, tests/unit/, tests/integration/]
    exit: "The next step from the pin's Next line with its deliverable kind; accepted, refused, held and sent-back outcomes; lane facts updated; desk synced before a wake; lanes opened and closed"
    verify_command: make test && make deploy && make verify
  - id: G4-06
    kind: task
    title: "A watchdog per step"
    depends_on: [G4-01]
    adr: [ADR-006]
    requirements: [WCH-01]
    files: [src/business_services/intake/, tests/integration/]
    exit: "A task watchdog set on each step issue as the router opens it, and ended as the step finishes, before it goes done; it does not fire while the step's run is live and re-wakes a step stalled at rest once"
    verify_command: make deploy && make verify
  - id: G4-07
    kind: task
    title: "Verify scenario: brief to PRD pull request"
    depends_on: [G4-02, G4-04, G4-05, G4-06]
    adr: [ADR-012]
    requirements: [INT-01, INT-02, HND-05, RTE-02]
    files: [tests/verify/pm_lane/]
    exit: "Started through the operator ingress, by real agents on Haiku with a confirmable brief: outline, write-prd, readiness rounds and promotion, the PR opened by the forge App, every issue under the initiative's tree"
    verify_command: make deploy && make verify
  - id: G5
    kind: wave
    title: "Gates and ceiling"
    depends_on: [G4]
    tasks: [G5-01, G5-02, G5-03, G5-04, G5-05, G5-06, G5-07, G5-08]
    verify_command: make deploy && make verify
    exit: "Verify scenarios: the PRD is merged into sandbox-meta develop; KD approves and rejects an override in Paperclip; a stale step escalates to its owner, then to the ceiling"
  - id: G5-01
    kind: task
    title: "The gate-visit child workflow and sign_gate"
    adr: [ADR-008, ADR-003]
    requirements: [GTE-01, GTE-02]
    files: [src/workflows/, src/activities/, src/business_services/gates/, src/api/mcp/, tests/integration/]
    exit: "A gate-visit issue under the lane, assigned to the holder; sign_gate accepted only from the holder; refuse follows the gate's failed outcome"
    verify_command: make deploy && make verify
  - id: G5-02
    kind: task
    title: "Drop, then sign, and merge"
    depends_on: [G5-01]
    adr: [ADR-008]
    requirements: [GTE-03, RTE-05]
    files: [src/business_services/gates/, tests/integration/]
    exit: "Facts at H; the drop commit H'; re-check at H; the attestation from attest.py as an Approve on H'; labels; mandate/gate-decision on H'; merge pinned to H'; each step in the ledger"
    verify_command: make deploy && make verify
  - id: G5-03
    kind: task
    title: "Dismissal and re-review on push"
    depends_on: [G5-02]
    adr: [ADR-008]
    requirements: [GTE-04]
    files: [src/business_services/gates/, src/workflows/, src/engine/, tests/unit/, tests/integration/]
    exit: "A push after the approval is seen by a durable timer per open gate visit (EOQ-08); re-signed only when every gated artifact is byte-identical to the facts head, otherwise refused and sent back"
    verify_command: make test && make deploy && make verify
  - id: G5-04
    kind: task
    title: "Policy and the ceiling"
    depends_on: [G5-01]
    adr: [ADR-010, ADR-004]
    requirements: [CEL-01, CEL-02, CEL-03]
    files: [config/policy/, src/engine/policy/, src/business_services/ceiling/, src/api/mcp/, tests/unit/, tests/integration/]
    exit: "The versioned policy file; ceiling tools require an approval id; a ceiling tool under a standing trust rule refused; a proof on 3190 that the wait timer reads a rejection from the card's state (EOQ-03), then approve and reject branches"
    verify_command: make test && make deploy && make verify
  - id: G5-05
    kind: task
    title: "The pin check on a person's answer, and person-authorised actions"
    depends_on: [G5-04]
    adr: [ADR-010, ADR-007]
    requirements: [CEL-04, CEL-05]
    files: [src/engine/policy/, src/business_services/ceiling/, tests/unit/, tests/integration/]
    exit: "A person's answer checked against the pin's typed rules and sent back with the rule quoted on a conflict; un-promote runs only through the ceiling with the authoriser recorded"
    verify_command: make test && make deploy && make verify
  - id: G5-06
    kind: task
    title: "Durable timers and escalation"
    depends_on: [G5-04]
    adr: [ADR-003, ADR-010]
    requirements: [WCH-02, CEL-03]
    files: [src/workflows/, src/business_services/ceiling/, tests/unit/, tests/integration/]
    exit: "A timer per step and per approval wait escalates to the owner, then to the ceiling person; nothing is accepted on timeout"
    note: "Partly pulled into G4 (KD, 10 Dec 2026, G4-07 fix): one durable timer per open step that wakes a stuck step once and escalates it to the lane's owner (WCH-02 first part, ADR-010). G5-06 adds policy durations, approval waits, calendars and the ceiling person's tier"
    verify_command: make test && make deploy && make verify
  - id: G5-07
    kind: task
    title: "The required check on the sandbox repos"
    depends_on: [G5-02]
    adr: [ADR-008]
    requirements: [GTE-05]
    files: [tests/integration/, tests/verify/prd_gate/]
    exit: "The pin's mandate ruleset on the sandbox repos only (EOQ-07, KD 9 Dec 2026), and a verify scenario shows a merge without mandate/gate-decision refused; Mandate's own repos stay without branch rules"
    verify_command: make deploy && make verify
  - id: G5-08
    kind: task
    title: "Verify scenarios: PRD merged, override approved and rejected, stale step escalated"
    depends_on: [G5-03, G5-05, G5-06]
    adr: [ADR-012]
    requirements: [GTE-03, CEL-02, CEL-03, WCH-02, LED-02]
    files: [tests/verify/prd_gate/, tests/verify/ceiling/]
    exit: "The PRD merged into sandbox-meta develop through the gate; KD approves and rejects an override in Paperclip; a stale step escalates to its owner, then to the ceiling"
    verify_command: make deploy && make verify
  - id: G6
    kind: wave
    title: "Spec lane and W2 acceptance"
    depends_on: [G5]
    tasks: [G6-01, G6-02, G6-03, G6-04]
    verify_command: make deploy && make verify
    exit: "KD's live walk: outline, then PRD merged, then spec merged, all under one initiative tree"
  - id: G6-01
    kind: task
    title: "The spec lane on mandate-sandbox-svc"
    adr: [ADR-006, ADR-007, ADR-008]
    requirements: [RTE-04]
    files: [src/engine/routing/, src/business_services/, config/pins/v3.0.0-rc.7/, tests/verify/spec_lane/]
    exit: "The spec-lane issue opened at the prd merge; the svc desk; ground-prd, write-spec, write-tests, review-spec; the spec gate merges into sandbox-svc develop"
    verify_command: make deploy && make verify
  - id: G6-02
    kind: task
    title: "The operator API, completed for both lanes"
    adr: [ADR-002]
    requirements: [OPS-02, OPS-03]
    files: [src/api/v1/, src/business_services/, src/models/, tests/verify/]
    exit: "The position read covers the pm and spec lanes; pause, resume and stop act on the whole tree with a tree hold, recorded with the reason; verify scenarios drive them through the ingress"
    verify_command: make deploy && make verify
  - id: G6-03
    kind: task
    title: "KD's live walk"
    depends_on: [G6-01, G6-02]
    requirements: [RTE-04, OPS-02]
    files: []
    exit: "KD walks outline, PRD merged, spec merged on 3190, under one initiative tree"
    verify_command: make deploy && make verify
  - id: G6-04
    kind: task
    title: "Branch rules for develop and main"
    depends_on: [G6-03]
    files: []
    exit: "KD decides branch rules for Mandate's repos after the PM and spec lane walks"
```
