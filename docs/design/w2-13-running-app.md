# W2-13: W2 as a running product (design note)

Status: design only, no product code. Lead-added task (KD: W2 must work as a product, not only through the verify script). Revision 2, after both challengers requested changes on `fdbe274` (section 14 maps each finding to where it is resolved). Reads develop at `c866673` and PR #55 (W2-11b, open, head `ec9b8ad`). Spec: product PRD J-02, J-03, J-04, J-21, REQ-03 to 13, 21 to 33, 103, 121; engineering PRD AD-1, AD-2, CTR-02, CTR-07, EOQ-07, ER-04, ER-09; plan sections 7 and 9; ADR-002, 010, 017, 022, 028; delivery contract `sdd-delivery/v3` at `v3.0.0-rc.1`. KD decisions of 2026-12-01 are in section 13. Answers marked "lead default, KD may override" are the lead's, not KD's.

## 1. What runs today, and what does not

Production entry points are `src/app.py` (FastAPI; `internal_router` and `api_router` are empty) and `src/worker_main.py` (Temporal worker: 14 activities, one `GatePollingWorkflow` schedule per id in `RUNNER_POLL_ISSUE_IDS`, one `AssignmentWatchWorkflow` schedule). Nothing else is started.

| Service | Called by the running app? |
| --- | --- |
| `OutlineIntakeService.submit` / `settle` | No (verify script and journeys only) |
| `RoleService.open_hiring` / `record_hiring` | No (only reads: `assignments`, `require_in_role`) |
| `ReadinessService` (all ten calls) | No |
| `GateResumeService.resume` | Only from `_carry_on` after a `settle` nobody calls |
| `StepWorkflow` start | Only through `TemporalStepStarterService.start_at(resume_at=...)`; the `entrypoint` path is never used |
| `StepWorkflow.submit_result` signal | No sender in `src`; the journey support signals it by hand |
| `IssueCopyService` | Only inside a running step, so never |
| Production `DecidingRoleCallSource` | `NoDecidingRoleSource` raises on every call |
| `ReviewersService` | Reached by `GateDecisionCheckService` (section 3) |
| PRD gate of a real initiative | Rechecks run `walking_skeleton_runner.recheck_open_gates(issue_id)` over a filed `SkeletonWorkItem` with a `SkeletonExemption`; a real PRD pull request fails closed (`readiness_not_wired`). PR #55 adds `ReadinessRequirement` but keyed by a filed skeleton item |

Gaps found beyond the task text, each blocking a real initiative: G1 no production deciding-role call source; G2 nothing delivers a step's result to `StepWorkflow` (it waits for `submit_result` after each automatic step, so the item stops at its first step); G3 no hire can be recorded in the app, so `StepRunnerService._hired_agent` refuses every step.

EOQ-07 and assignment: the engineering PRD's EOQ-07 text still says Mandate's agent cannot assign tasks. KD amended it (plan section 7, "Decisions taken during W2", 30 Nov 2026): Mandate's agent may assign tasks to agents and nothing more, readiness checks exactly that permission set, and each assignment is recorded in the ledger first. The merged step engine and the new call source rely on that amended rule. This is not a gap; the amendment lives in the plan until `paperclip-plugin-rules` (W5) takes the check.

## 2. Rules every poll follows

These apply to every activity this task adds. Each is a pure rule where it can be, unit-tested on the pure function (ADR-017).

R1. First valid version wins. At first sight Mandate records in the ledger the input's content and digest, keyed by its Paperclip id (issue, or issue plus comment for a result). Later polls compare. A change is recorded and escalated once and never applied. A reopened then re-done issue is not a new result.

R2. Mandate settles from the ledger, never from current Paperclip text. The ledger holds the text stored at first sight, so an in-place edit cannot orphan an answered question or swap what the holder answered on.

R3. One issue maps to at most one initiative (or hire, release, programme change). A different text on the same issue after the ask or accept is refused and recorded, never a second initiative. This keeps REQ-13 true in the running product.

R4. Proposal identity is content. A hire, release or programme-change proposal id is derived from the issue id plus the digest of the normalised content (programme, role, agent id, card commit, reason; or the release or change content). The Paperclip question text shows those fields. Before recording, the service confirms the digest it holds equals the digest the question was opened for.

R5. Authorship is read from Paperclip records, never from the ledger alone. A step result is taken only from a comment whose `author_agent_id` equals the agent the ledger shows assigned (a null author, a person, or a board key is refused), and only when the issue's activity log shows no reassignment since the assignment and the issue was marked done by that same agent (`PaperclipActivity.actor_id`). A `done` set by a person or another agent does not count. The refusal is recorded once.

R6. Where an agent's word is not the fact. The outcome of a `review` node such as `run-readiness` is never read from the agent's text: `pass` is taken only from `ReadinessService.finish` in the ledger and `needs-input` only while a question or difference is open. An outcome outside the node's closed set is refused.

R7. Pull request binding. A pull request named by a result becomes a work item's pull request only if: its repo is in the programme's repos at the pinned commit; its base is the node's declared branch (`develop` for the PRD); its head is in the same repo (no fork); the head branch and the artifact path match this item's id; its author is the hired agent; and it is not already bound to another item. The first binding wins; a rebind is refused and recorded. `ground`, `bind_outputs` and the gate check read at that head only. The gate item key never comes from an unconstrained link or from a pull request body.

R8. Fenced block rules. The block is read only from the issue description, never a comment. It must be the first element, exactly one block; a fenced block inside the outline text is text. A missing or unknown `version`, `kind` or key is refused and recorded (unknown means stop, ER-09), not ignored. A block in an issue created by a non-lead user or by an agent is recorded once as a refused input (a forgery attempt stays visible) and never acted on. The programme is read from the issue's `project_id` at first sight and recorded; a later project move does not change it. Agent-created issues (the step engine's) never carry a block.

R9. Wrong-identity answers cost nothing permanent. `BOARD_OR_AGENTS` lets any user resolve a question, which would consume it. A refused answer (not a holder, the submitter, the proposer, not the PM) is recorded, its option is never accepted, and a fresh question is opened under the key (digest, attempt n). Attempts are bounded (3), then the item escalates (J-21). Applies to the outline, hire, release, programme-change, blocking-confirmation and difference questions.

R10. Outages and partial data. Any Paperclip or GitHub error, timeout, truncated page or missing field (comment page limit, activity pagination, absent `resolved_by_user_id`) means no decision and no result this poll, and the Temporal activity fails (so it retries) instead of returning an empty set. An empty or short list is never read as "no open gates" or "nothing running": `list_active_gates` reads running items from the ledger, not from Paperclip, so an outage cannot shrink the set the sweep and the stall escalation watch. Comments and activity are paged fully or the poll fails. A unit test covers a partial page on the pure paging function.

R11. Identity sets. At start `verify_wiring()` (section 3) checks that the lead set, each holder set and Mandate's own agent are pairwise non-overlapping where overlap would make a decision impossible or self-decidable, and that each configured decision owner has a Paperclip user id (OQ-13).

## 3. Decision 1: DI completeness and fail closed

Measured, not assumed: the real container (`configure_container`, dummy settings paths, no connection) resolves `RoleService`, `ReviewersService`, `GateDecisionCheckService` (with `_reviewers` set), `OutlineIntakeService`, `ReadinessService`, `GateResumeService`, `StepRunnerService` and `WalkingSkeletonRunnerService`. `ReviewersService` is bound today only by injector auto-binding (`reviewers: ReviewersService | None = None` resolves as the class); nothing tests it. If it stopped resolving, every gate check under profile `MANDATE` would fail with "no REVIEWERS service is wired": fail closed and total.

Decision:

1. Bind explicitly in `BusinessServicesModule` and `RunnerModule` every service the app runs (`RoleService`, `ReviewersService`, `ReviewersScopeService`, `NonMergeDecisionService`, `GateDecisionCheckService`, `OutlineIntakeService`, `ReadinessService`, `GateResumeService` and this task's new ones).
2. `verify_wiring()`, called from the app lifespan and `run_worker()` before any schedule is created, refuses to start (non-zero exit) if a required service does not resolve, if `GateDecisionCheckService` lacks `ReviewersService` or the profile is not `MANDATE`, if R11 fails, or if the Paperclip trust contract (section 5) does not hold. Valid settings combinations:
   - skeleton-only lab: `RUNNER_PROGRAMMES` empty and `RUNNER_POLL_ISSUE_IDS` non-empty. Only the skeleton schedules and the assignment watch run; the intake, hiring, step-result and readiness pollers are not created and the lead and holder checks are not required.
   - product: `RUNNER_PROGRAMMES` non-empty. Every holder set (outline, hiring, product managers, release, programme change) and the lead set must be non-empty and satisfy R11. `RUNNER_POLL_ISSUE_IDS` may also be set (skeleton plus product).
   - both empty: refused (nothing to do is a misconfiguration, not a pass).
3. A container-resolution test in `tests/unit/` (construction only, no external service) and a unit test of the pure "required minus resolvable" function with one binding missing.
4. `/health` reports the wiring status.

## 4. Decision 2: the deciding role's call, blind-first (REQ-103, ADR-010)

Today `DecidingRoleCallSource.request_call` returns the whole call and `SealedCallService` seals it. A fenced JSON comment in the programme's Paperclip would be readable by the people who then decide, which breaks blind-first. Lead decision: commit then reveal.

- Task issue: Mandate opens a Paperclip task for the agent the ledger shows hired as the deciding role (assigned and recorded first, section 1). The brief is the one the holder sees, without the author's recommendation (ADR-010).
- Commit: the agent's first comment on the task carries only a fenced JSON `{"commitment": <hex>}` where the commitment is a salted SHA-256 of the canonical call (`sha256(salt || canonical call JSON)`). Mandate takes the first valid commitment from a comment whose `author_agent_id` is the assigned agent (R5), seals that digest in the ledger together with the gate state, and only then opens the human question or posts the brief. Holders can read the commitment, which reveals nothing about the option or reasons.
- Reveal: after the holder's decision is recorded, Mandate comments on the task asking for the reveal. The agent posts the full call and the salt. Mandate recomputes the digest and compares it with the sealed one. A match makes the call count and the existing reveal and agreement bookkeeping run. A mismatch, a malformed call or a missing reveal within the policy time is recorded and the call does not count (ADR-010's "counts as no call"). The first valid reveal wins (R1). The holders never see the call before they decide.
- Protocol change in 13d: `DecidingRoleCallSource` gets two steps (`request_commitment`, `request_reveal`); `SealedCallService` seals the digest and verifies the reveal. The one-phase `request_call` is not wired in production. Test agents in `tests/agents/` gain the salted commitment step (ADR-022).
- Bootstrap (lead default, KD may override): the first deciding-role agent is itself hired by a `kind: hire`. Hires are decided by people in `RUNNER_HIRING_HOLDERS`; for a hire the ledger records "no agent call" explicitly, and sealed-first applies only where an agent decides. Mandate never fills in a call (ER-04). This is the only path without a call, it is recorded as such, and it departs from REQ-121's "deciding role's call sealed first on both" for hires, so it needs KD's confirmation (OQ-14). A hire in a programme that already has a hired deciding role still follows the commit-reveal path if KD overrides.

## 5. Decision 3: intake

Spec: REQ-10 to 13, REQ-121, CTR-02 (outline acceptance has no pull request, so it is a Paperclip question with the call sealed first, where an agent decides), AD-2 (events trigger, state is truth; Paperclip events need the W5 plugin, so Mandate polls), ADR-028 (schedules outside any run, I/O in activities).

- Entry (KD, OQ-1 and OQ-2): the lead files an issue in the programme's project with a fenced `mandate` block (`kind: outline`), parsed by R8; the outline text follows the block.
- Submitter (KD, OQ-3): `createdByUserId` and `createdByAgentId` are recorded by the pinned Paperclip. `PaperclipIssue` gains `created_by_user_id`. Trust rests on properties that must be proven against the pinned image before any intake code (contract tests in 13b, ER-09 stop if any fails, no fallback to assignee or comment author):
  a. an issue created with an agent key has a null `createdByUserId`;
  b. a board key creates the issue as that key's own user, and create and update payloads cannot set `createdByUserId` or `createdByAgentId` (no mass assignment);
  c. both fields are immutable on update;
  d. the deployment is authenticated mode with distinct users (a local-trusted deployment makes lead, holder and submitter one user and is refused);
  e. which user each key maps to, and that no key used by the tests, the verify script or the swarm is a lead or holder (checked by `verify_wiring()`).
  The submitter is the creating user, who must be in `RUNNER_OUTLINE_LEADS`.
- Edits: the pinned Paperclip carries no revision or last-editor field on issues (to be confirmed by the same contract test); the design does not depend on it. R1 and R3 make an edit after first sight a recorded, escalated event that changes nothing.
- Discovery: schedule `poll-intake` (same pattern as `watch-step-assignments`, overlap skipped, interval `RUNNER_INTAKE_POLL_INTERVAL_SECONDS`, default 60) runs `IntakePollWorkflow`, which calls the `poll_intake` activity per registered programme.
- What `poll_intake` does: for each issue with a valid block (R8), record first sight (content, digest, programme, creator; R1); call `submit` with the stored text. A `RETURNED` outcome is posted once on the issue as a Mandate comment naming each gap, keyed by digest. The Paperclip question carries the digest-checked text (or the digest and the text) so the owner answers on exactly what is stored. For each outline in the ledger with status `ASKED`, call `settle` with the text from the ledger (R2); a changed issue is recorded and not applied (R1). A wrong-identity answer follows R9; the submitter's own answer is a refused answer. Accept creates the initiative id and work item as today. A typo fix after acceptance never makes a second initiative (R3).
- Decision (KD): the intent decision is the answer to the Paperclip question, read by `decision_from_answer` from `RUNNER_OUTLINE_HOLDERS` (a person) and never the submitter. Where the deciding role is an agent, its call is committed, then revealed (section 4).
- The outline file (refines KD's OQ-1; lead decision, mark for KD): the outline starts as a Paperclip issue. Mandate does not write `docs/outline/{id}.md`. After acceptance, the item opens the pinned workflow's own first step, `write-outline`, for the PM agent, with the accepted text (the text stored at submit, from the ledger) as the step's input. The PM agent commits it through its normal flow and gate, in the meta repo, as the workflow already specifies. Mandate only records and checks: the result is taken only if the file at the bound pull request head (R7) has content whose digest equals the accepted outline digest. Different content is refused and recorded; the step stays open. The outline gate's decision is already recorded by intake, so once `write-outline` finishes, the item moves through that gate's `pass` outcome to `write-prd` via `GateResumeService` as today. This changes the merged order in `_carry_on` (resume after the `write-outline` result rather than straight after acceptance); the change is part of 13e.
- Walking skeleton release and programme change (`record_walking_skeleton_release`, `record_programme_change`) are never called by the app. OQ-4, lead default, KD may override: the lead files `kind: release` (citing the merge) and `kind: programme-change` issues; Mandate opens a question to the decision owners, derived by R4; the existing record methods write the decision, never the filer. They use their own named holder sets in settings, `RUNNER_RELEASE_HOLDERS` and `RUNNER_PROGRAMME_CHANGE_HOLDERS`, not `RUNNER_OUTLINE_HOLDERS`, and `verify_wiring()` checks them as for outline and hiring.
- Idempotency: (programme, digest) locks and ledger status as today, plus R1 to R4.

## 6. Decision 4: hiring

Spec: J-02, REQ-06, 08, 09, 121; CTR-02. Decided by KD (OQ-5): the lead proposes every hire as `kind: hire` (agent id, role, card commit, reason; the card is read from the meta repo at `config/roles/{role}.yaml` at that commit); a named person in `RUNNER_HIRING_HOLDERS` decides through the Paperclip question; Mandate never decides its own hire.

- The proposer is the creating user (a lead). `proposal_id` and the question key come from R4 (issue id plus content digest). `HiringProposal.proposal_id` today defaults to a random UUID; the driver passes the derived one.
- Mandate opens the question (`open_hiring`) and calls `record_hiring` every poll until answered. The decider's identity is `resolvedByUserId` in the hiring holder set; the proposer, the agent hired, and Mandate's own agent can never decide (the service already refuses the first two; Mandate's agent is not in the set and R11 checks it).
- Where an agent decides the hire's gate class, the call follows section 4. The first hire of a programme has no deciding-role agent: it follows the human-only path of section 4 and the ledger records "no agent call".
- Bootstrap: Mandate files no proposal of its own, including the initial roles from `ProgrammeConfig.roles`. Until the lead's hire issues are answered, steps are refused ("no agent is hired"), which is the intended fail-closed state.
- Edits after the question opened: R1, R4. A refused (wrong-identity) answer: R9.

## 7. Decision 5: the step engine, step results and restarts

`StepWorkflow` is started only by `GateResumeService` (through `TemporalStepStarterService`, run name `step-engine-{item}-after-{gate}-{decision}`); that stays the one starter. Section 5 changes which node it resumes at after an outline.

Results (G2): schedule `poll-step-results` runs the `poll_step_results` activity for every running item with an open automatic step (found in the ledger: the assignment record names the node, visit and issue). One step issue exists per (node, visit) (`step_key`), so an earlier round's `pass` comment cannot be replayed into a later `needs-input` loop. For each open step the activity applies R10, then R5: the final comment must come from the ledger-assigned agent with no reassignment and the issue marked done by that agent. It builds the typed `StepResultInput` from facts only (R6 for review nodes, R7 for pull requests, paths and schema by reading the repo at the bound head), records the first valid result in the ledger keyed by (work item, node, visit, issue) (R1), then signals the workflow. `finish_step` still refuses a wrong node, wrong issue, wrong author or undefined outcome.

Restart and signalling: the workflow id of the open step's run is recorded in the ledger with the assignment. The poller finds the run by that id. A signal to a finished run is dropped, not an error (the result is already in the ledger). If the run is gone while the item is still at the open step (a killed worker), the poller restarts it with `start_at(resume_at=node)`; `resume_work_item` counts visits from the ledger, so no step issue is duplicated. A duplicate signal for the same (node, issue) is refused by `_wait_for_the_step`.

Completion signal (OQ-6, lead default, KD may override): the assigned agent marks the issue done and its final comment carries a closed `outcome` field from the node's defined outcomes; anything else is not a result.

W2 ends at the PRD merge: `GateResumeService.resume` after the PRD merge leads to the per-repo spec step, for which no spec writer is hired and W3 is not built. The runner refuses that step and records it once, keyed by (item, node), as "outside W2", not as a stall escalation (no step was assigned, so the assignment watch has nothing to escalate). This does not contradict merged resume behaviour (resume is generic; only the outline gate is called today). Journeys that reach the PRD merge expect that refusal.

## 8. Decision 6: readiness from Paperclip to `ReadinessService`

Spec: REQ-27 to 33; the pinned `run-readiness` skill has the principal engineer write `docs/readiness/{id}/report.md` (`impact`, `grounding`, `questions`) and `docs/readiness/{id}/questions.md` (the question log); the node is a `review` block with `needs-input: run-readiness`.

- Which files count: a readiness file is accepted only if it comes from a commit authored by the hired principal engineer (when the programme config maps the agent to its GitHub login), or from a head sha the engineer attests in its own result comment (author checked as R5) that is an ancestor of the bound PRD pull request head, with the file's last touching commit equal to the attested one. A `questions.md` or `report.md` written by the PM or anyone with push is refused and recorded. A pure unit test covers the check.
- Who raises: the driver parses `questions.md` at the accepted head into `ProductQuestion` records (pure `question_rules`) and calls `raise_question` with `raiser` set to the ledger's hired principal engineer, never an id from the file; `_require_engineer` still refuses any other agent. The file's `blocks` field is the engineer's proposal (`propose_blocking`).
- Who answers and confirms (OQ-7, lead default, KD may override): the PM answers the Paperclip question Mandate opened; a sibling question "Does this block the PRD?" goes to the PM and its answer is passed to `confirm_blocking`. The PM is a person in `RUNNER_PRODUCT_MANAGERS` or the hired PM agent id, never any resolver. A refused answer follows R9.
- Differences: `report.md`'s `questions` section lists them; `list_difference` and `record_difference_answer`, with R9.
- Triggers, one activity `drive_readiness(work_item_id)`, safe to repeat: `begin` when the PRD result is taken (R6, R7) and the PRD is attached valid, `prd_version` the bound head (a push means a new version and a new readiness); `ground` when `report.md` is accepted at the head; `bind_outputs` when report, question log, engineering-ready PRD, impact per repo and contract seeds exist at the head (digests recomputed by the service); `finish` on every poll after binding, which refuses while a blocking question or unconfirmed difference is open and records the measures. A round past the limit is recorded for escalation by `raise_question`.
- The `run-readiness` node's `pass` comes from `ReadinessService.finish` state in the ledger, not from the engineer's word (R6).
- PRD gate input: `ReadinessRequirement(checker, work_items)` is built from the gate-item record of section 9 and PR #55's `ReadinessService` wiring; this task depends on PR #55 merging.

## 9. Decision 7: the PRD gate driven by discovery

`RUNNER_POLL_ISSUE_IDS` names issues holding a filed `SkeletonWorkItem`; it is a harness shape. For real initiatives:

- Gate item record: when `finish_step` takes the `write-prd` result, and only then, it writes one ledger decision record: (work item id, programme slug, gate node, repo, pull number), the pull request having passed R7. Lead default, KD may override (OQ-8): read from the ledger, no new table, because a table needs a migration a human applies (a new human step the spec does not require), the ledger is already the record for every gate-check fact ("fixed by the caller from the ledger"), and the read is bounded by role and running items (`decision_records(actor, role, target)`). The scan grows with the ledger, as the readiness service's already does; a table is clearly better only at a size this initiative will not reach and can be added later without changing the records.
- Discovery: `list_active_gates` reads from the ledger (R10: never from a Paperclip list) the running items at a merge gate. `GatePollingWorkflow` runs, per item, `recheck_open_gates`, `sweep_governed_branches` and the gate steps below.
- `PrdGateDriverService` builds, for a real PRD, the brief, rule, links, `ReviewersProgramme` (from the registered `Programme`) and `ReadinessRequirement`, reusing `GateOpeningService`, `GateDecisionCheckService`, `MergeService` and `SignoffService`. At L0 the human holder signs on GitHub; Mandate opens the gate when readiness has finished, posts the check each poll and resumes the item when it sees the PRD merged (`resume(..., decision=merge commit)`). At L2 and L3 the deciding role signs and Mandate settles as the skeleton runner does. OQ-10 (lead default): W2 scope is the L0 path plus the already-built L2 settle; L3 untouched.
- `RUNNER_POLL_ISSUE_IDS` stays for the walking skeleton only (OQ-9, lead default).
- As-built: the REQ-27 row currently says the production `ReadinessRequirement` for non-skeleton items moves to W2-11b. 13h updates those rows to live-verified with its own journey; 13i must not claim them again.

## 10. Other pieces

- Programme registry (new setting, fail closed): `RUNNER_PROGRAMMES`, a tuple of (meta repo, commit) read at start; `ProgrammeFromMetaService.create_programme` makes each `Programme` (idempotent). The pinned commit is changed only by editing the setting and restarting (OQ-11, lead default). A moved pin is refused as the services already do.
- Issue copies (REQ-68) need no new code; they begin running once steps run, and the journey asserts one GitHub issue per work item.
- The production call source replaces `NoDecidingRoleSource` for intake, hiring and gate opening (section 4).

## 11. Split into PRs

Each is a task PR into develop, about 600 changed lines at most, one Sonnet builder, journeys through the deployed app (an outside actor is the trigger; the test only waits for the schedule). No PR is stacked on unmerged work. Order is strictly sequential through 13h except where noted; 13h also needs PR #55 merged.

| PR | Delivers | Proof (journey) | Challengers | Split point |
| --- | --- | --- | --- | --- |
| 13a Wiring | Explicit bindings, `verify_wiring()` with settings combinations and R11, container test, `/health` | `app_starts_wired`: stack starts, REVIEWERS held; one binding withheld or an identity overlap and the process exits non-zero | 1 (2 if it touches gate check or reviewers) | none (about 300) |
| 13b Registry and convention | `RUNNER_PROGRAMMES`, fenced block parser (R8), first-sight records (R1), `PaperclipIssue.created_by_user_id`, Paperclip trust contract tests (section 5 a to e), `poll-intake` skeleton | `lead_input_is_seen_once`: a lead files a block, Mandate records it once; a block from a non-lead, in a comment, with an unknown key or kind is refused and recorded; an edited issue is recorded and not applied; Paperclip stopped mid-poll yields no decision and no shrunk set | 2 (identity trust) | contract tests vs parser |
| 13c Hiring (human decided) | `kind: hire` issues, R4 ids, `open_hiring`, `record_hiring`, "no agent call" record, R9 re-ask | `lead_hires_by_issue`: the lead files; a hiring holder answers; the ledger shows the hire and the next step is assigned to that agent; proposer, agent, Mandate's agent and the submitter as answerers are refused then a fresh question opens; an edited agent id after the ask is not applied | 2 | registry plus poller vs the hire path (13b already carries the registry) |
| 13d Deciding-role call | Commit-reveal call source, two-phase `SealedCallService`, test agents with the salted commitment | `call_is_committed_then_revealed`: with a hired deciding role, a second hire's task holds only a commitment before the holder decides; the reveal verifies after; a wrong reveal and a missing reveal do not count; the first valid commitment wins | 2 (blind-first, ADR-010) | none (about 450) |
| 13e Intake | `kind: outline`, `submit`, gap comment, `settle` from the ledger, id and work item, `write-outline` step and digest check, resume after its result; `kind: release` and `kind: programme-change` with their holder sets | `outline_issue_becomes_initiative`: outline missing success measures gets a gap comment; the lead edits; the owner answers; the id, work item and `write-outline` task appear; the PM commits the outline; the item reaches `write-prd`; a duplicate issue and a typo edit after acceptance create nothing; the submitter's and a wrong person's answer are refused then recovered | 2 (decision recording path with OQ-4) | outline path vs release and programme-change paths |
| 13f Step results | `poll_step_results`, R5, R6, R7 (pure rule), first-result record, restart and signal handling, W2-ends refusal, issue copies | `finished_step_moves_the_item`: the PM agent finishes `write-prd`; the item moves with no test signal; a different hired agent and a board user each post a final comment and mark done and nothing moves; a reassigned issue is refused; a pull request in another repo or a fork is refused; a killed worker resumes the open step | 1 (2 if it touches ledger writes of `finish_step`) | R7 and rules vs poller |
| 13g Readiness driver | `drive_readiness`: accepted-file check, parse, `begin`, `ground`, `raise_question`, `propose_blocking`, sibling confirmation, `record_answer` | `only_the_engineer_files_and_only_the_pm_answers`: the PM pushes a `questions.md` and it is refused; the engineer's question appears; a non-PM answer is refused and re-asked; the PM's answer is recorded; a blocking question holds the stage | 1 | 13g1: file check, parse, begin, ground, raise, propose. 13g2: confirmation, answers, differences, `bind_outputs`, `finish` |
| 13h Gate discovery | `finish_step` gate-item record, `list_active_gates`, `PrdGateDriverService`, `ReadinessRequirement`, resume on merge, REQ-27 and related as-built rows | `real_prd_gate_follows_readiness`: with `RUNNER_POLL_ISSUE_IDS` unset the check fails until readiness finishes, passes with REVIEWERS on the head, and the human merge resumes the item to the recorded "outside W2" step; another item's pull request cannot borrow this item's readiness | 2 (signoff check, merge control) | 13h1: gate-item record via `finish_step`. 13h2: driver and discovery |
| 13i Black-box verify | `tests/verify/verify_intake_to_prd.py` acting only as outside actors; as-built rows for REQ-03 to 33 except those 13h owns | Whole J-03 and J-04 on mandate-sandbox against the deployed app, PASS with the ledger chain verified | 2 (protected path, wave close) | none |

Estimated sizes: 13a 300, 13b 550, 13c 500, 13d 450, 13e 600, 13f 600, 13g 600 (splits at 13g1 and 13g2), 13h 600 (splits at the gate-item record), 13i 450. A PR that runs over splits at its split point, with its own proof. Cost: Sonnet only, no Opus; the lead checks spend against the wave cap before each launch and warns KD at 80 percent.

## 12. Test approach

Every proof is live: real Paperclip (pinned), Postgres, Temporal and GitHub sandbox repos. Role agents are real Paperclip agents on the `process` adapter running `tests/agents/` scripts (ADR-022), extended with: a PM script that finishes a step with the closed outcome field, an engineer script that writes `questions.md` and `report.md`, and a deciding-role script with the salted commitment. Adversarial journeys, each placed in the PR above: forged result by another agent or a board user (13f); description or comment edited after decision (13b, 13c, 13e); PM-written readiness file (13g); pull request in another repo or a fork (13f); submitter and wrong-person answers then recovery (13c, 13e, 13g); a block in a non-lead issue and in a comment (13b); reassigned issue (13f); Paperclip stopped mid-poll (13b, 13h). Only conditions that cannot be produced live (a partial page, a malformed question log, an undefined outcome, the wiring check with a binding removed) are unit-tested on the pure function.

## 13. Decisions and open questions

Scope: the full split, all in W2 (KD, 2026-12-01).

Decided by KD, 2026-12-01:

- OQ-1. The lead writes an outline as a Paperclip issue in the programme project with a fenced `mandate` block (`kind: outline`); once accepted, the outline is committed to `docs/outline/{id}.md` in the programme meta repo. Refined by the lead (mark for KD): the commit is made by the PM agent's `write-outline` step through its normal gate, not by Mandate, from the text stored at submit; Mandate only records and checks (section 5).
- OQ-2. One issue convention (fenced `mandate` block with `kind`) for all lead inputs: outline, hire and decisions.
- OQ-3. The pinned Paperclip records an issue's creator (`createdByUserId`, `createdByAgentId`); it identifies the submitter and the submitter's own decision is refused. The trust properties in section 5 must be proven first.
- OQ-5. The lead proposes hires; a named person in `RUNNER_HIRING_HOLDERS` decides; Mandate never decides its own hire.

Lead defaults, KD may override:

- OQ-4. Release and programme-change entries as `kind: release` and `kind: programme-change` issues, with their own named holder sets (section 5).
- OQ-6. Step completion signal: assigned agent marks the issue done and the final comment carries a closed `outcome` (section 7).
- OQ-7. Blocking confirmation by a sibling PM question (section 8).
- OQ-8. Gate items as ledger records, no new table (section 9).
- OQ-9. Keep `RUNNER_POLL_ISSUE_IDS` for the skeleton only.
- OQ-10. W2 product scope is L0 plus the built L2 settle.
- OQ-11. Pinned meta commit is changed only in `RUNNER_PROGRAMMES`.
- OQ-12. Blind-first by commit-reveal (section 4), replacing the earlier fenced-JSON-in-a-comment default.
- OQ-13. `decision_owners` map to Paperclip user ids only in deployed settings; `verify_wiring()` checks them and R11.
- OQ-14. Bootstrap hires are decided by holders with "no agent call" recorded; sealed-first applies only where an agent decides. This departs from REQ-121 for hires and needs KD's confirmation.
- OQ-15. W2 ends at the PRD merge; the next step is refused and recorded once as outside W2.

## 14. Resolved by

First challenger (review 6131171263):

| Finding | Resolved in |
| --- | --- |
| 1 Blind-first leak | Section 4 (commit-reveal), OQ-12 |
| 2 Intake reads a mutable issue (2a, 2b, 2c, hire proposal id) | R1 to R4, section 5, section 6 |
| 3 Gate item from an agent-reported pull request | R7, section 9, 13f and 13h |
| 4 Outcome from agent text | R5, R6, section 7, section 8 |
| 5 13b circularity and first-hire bootstrap | Section 11 order (13b registry, 13c hiring, 13d call), section 4 bootstrap, OQ-14 |
| 6 Mandate assigning tasks | Section 1 (EOQ-07 amended by KD, plan section 7) |
| 7 Who commits the outline | Section 5 (PM `write-outline` step), OQ-1 |
| 8 Resume reaches a node W2 cannot run | Section 7, OQ-15 |
| 9a Restart and signals | Section 7 |
| 9b OQ-4 challenger count | Section 11 (13e: two) |
| 9c Sizes and split points | Section 11 |
| 9d REQ-27 as-built rows | Section 9, 13h and 13i |
| 9e `verify_wiring()` valid combinations | Section 3 |

Second challenger (review 6131170135):

| Finding | Resolved in |
| --- | --- |
| 1 Result author not read from Paperclip | R5, section 7 |
| 2 Edit after the fact, first result wins, one issue per (node, round) | R1, R2, section 5, section 7 |
| 3 Proposals keyed by issue id | R4, section 6, section 5 (release, programme change) |
| 4 Readiness files from the wrong role | Section 8 (accepted-file check), 13g |
| 5 Which pull request, repo and branch | R7, sections 7 and 9 |
| 6 Wrong-identity answer consumes the question | R9, 13c, 13e, 13g |
| 7 Trust in `createdByUserId` and `resolvedByUserId` | Section 5 (a to e), section 3, R11, 13b |
| 8 Fenced block parsing | R8, 13b |
| 9 Reassignment, agent-created issues | R5, R8, section 7, 13f |
| 10 Deciding-role bootstrap | Section 4, section 6, OQ-14 |
| 11 Down or partial data | R10, 13b and 13h journeys |
| 12 Defaults to tighten (OQ-4, 6, 7, 8, 13) | Sections 5, 7, 8, 9, 3 (R11), section 13 |
| 13 Test coverage | Section 12 and the proofs in section 11 |
