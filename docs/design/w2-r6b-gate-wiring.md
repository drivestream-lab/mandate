# Design note: W2-R6b, wiring the rc.7 merge gate

Status: for challenger review before any code. Task W2-R6b of INIT-MANDATE-001, second slice of plan row W2-R6 (prd gate).
Spec: `docs/design/w2-rc7-agent-org.md` sections 5.4, 5.5, 7, 8, 10, 11. Pin: prayog-skills `v3.0.0-rc.7` (`7a1dd09`).
Base: `origin/develop` at `b08b3be`. R6a (#84) landed the pure rules; this note is its "Switch-over for R6b" list made concrete.

## 1. Summary and size

R6b makes `mandate/gate-decision` and the sign step run on R6a's rules, and deletes what that orphans. Nothing in the old signoff path (ledger-recorded signoffs, L0 to L3 rungs, role-card reviewers, ledger voids, labels as state) has a place in 5.4 and 5.5: the pin's Approve with its attestation, re-run by `attest.py`, is the whole record.

The honest size is far over 400 changed lines. Rough count: about 1,300 lines added (check service and facts reader 450, merge service 250, models 80, startup 40, rewritten journeys 350, unit tests 130) and about 4,500 deleted. Because `vulture` and the DI guard must show nothing dead at every merge (design 9), everything the new check orphans has to go in the same PR, so the deleted side cannot be split off from the wiring.

**Proposed split (recommendation):**

| PR | Contents |
|---|---|
| R6b (this) | Items 1 to 8 below: check service on the verdict, `sharing_pulls` from `branches.roles`, merge_rules on `AttestRecord`, the sign step, `adr_dir`, startup permission check, the sign_a_gate and work_changes journeys, REQ-63 and REQ-121, the 5.4 correction; and the deletions they orphan (item 9). |
| R6c | What a live caller still holds: `PrdGateService` (deleted with R4's lane change), the role-card path (`RoleCard`, `card_digest`, `role_service`) and the move of the hire_a_role and assignment_watch journeys to onboarding hires, `forge.yaml gates:`, the board (`board_plan.py`, Project 8), the merge window. |

If the challenger prefers a smaller R6b, the cut I would accept is: R6b-1 = the check service, `sharing_pulls`, merge_rules switch, `adr_dir`, startup check and the orphaned old code; R6b-2 = the sign step with its journeys. They share `GateDecisionFacts` and the facts reader, so I advise against it.

## 2. What the old path is, and what replaces it

Old (all to be gone after R6b and R6c): `GateRule` (gate, branch, rung, holders, labels) is the unit everything keys on; the check reads signoffs through `SignoffService` and records them in the ledger; `SignoffVoidingService` records revised, stale and edited voids and removes labels; `ReviewersService` counts approvals and agent decisions with role cards; `MergeService.settle` reads the deciding role's recorded approve and attestation from the ledger and signs it; `merge_rules.decided_attestation` and `void_after_decision` read that record.

New (5.4, 5.5): the gate is a name in `merge_gates`; the check reads the PR, the reviews, the base REVIEWERS, the changed files, `check.py` at the facts head and `attest.py` on H' and passes only if `gate_decision_verdict` has no failed condition. The ledger keeps the decider's decision (who, on which facts head, outcome, quoted accepted risks) as one entry per step, so a restart resumes from the recorded H and H'. A push after the Approve is not a void to record: GitHub dismisses the Approve and the verdict's `gate-approve` condition (Approve on H') fails.

## 3. Item by item

### 3.1 `gate_decision_check_service` on `gate_decision_verdict`

Code changes:
- `GateDecisionCheckService` is rewritten around one method, `evaluate_and_post(github, ref, gate, ...)`. It builds `GateDecisionFacts` (new `GateFactsReader`, a business service in `src/business_services/gates/`, reads only), calls `gate_decision_verdict(pin, facts)`, then posts success, or failure with the verdict's reasons joined (each `GateCondition.reason`, capped to GitHub's 140 characters with the full list in the ledger entry for the evaluation).
- The reader fills the facts: reviews of the gate App with `read_attestation` (in `AttestRecord` form) from the Approve body; `re_attest` by running `PinScripts.attest_record` on a clean checkout of H' with `--facts-ref <facts-head>` (facts head read from the attestation, never from the PR; a missing or malformed attestation leaves `re_attest = None`, which the verdict fails); `head_parent` from the commit; `facts_check` from `check.py <gate> <id> --ref <facts-head>` through `PinScripts.check`; REVIEWERS from the base branch (`read_repository_file(repo, "REVIEWERS", base)`, `read_from` recorded; a PR that edits REVIEWERS is already refused by `edits_reviewers`); `changed` from `list_changed_files` with its completeness flag; `drop` from `check.py`'s `drop` list with symlink flags read from the tree at the facts head (`symlinked_paths`); `labels`; `upstream` for spec (R7 supplies the repo and PR; for the prd gate it is `None`).
- The pre-sign check (`preflight_failure`) is deleted: signing now runs the same verdict on the signed head (see 3.4), and anything that cannot be checked before signing is refused by `sign_refusals`.
- Kept from the old service, rewritten without `GateRule`: the shared-head condition (3.2), `post_refusal`, the fault handling (once the head is known any exception posts failure on that head, fail closed), `recheck_open_gates` (every open PR into a governed branch is re-evaluated; retarget, reopen and shared head are answered without waiting for events), and "after success read again, withdraw if it no longer holds".
- The gate of a PR is found from the PR's own head branch and the pin (`{kind}/{id}` per `branches.work`, node `kind` to the one gate whose item kind matches), never from labels. A PR into a governed branch that matches no gate fails (launchpad #140, 5.5 last paragraph). The old "more than one gate label" ambiguity cannot arise and goes (`more_than_one_gate_label`, `ambiguous_gate`, `no_gate_label`).

Deleted: `signoff_service.py`, `signoff_voiding_service.py`, `artifact_digest_reading.py` (the re-attest replaces recomputing digests), `ReadinessChecker`, `ReadinessRequirement`, `_Scope` and the `links`/`decision_links` arguments, `signoff_rules.py`, `digest_rules.py`, and in `gate_decision_rules.py` `choose_rule`, `refusal_for`, `outcome_after_recording`, `not_recorded_for_recheck`, `readiness_not_wired`, `upstream_not_linked`, `digests_failure`, `withdrawal_for` on the old assessment type. Readiness is not a gate condition any more: `check.py prd` at the facts head already judges it (5.4 step 1), so `readiness_service`/`readiness_facts_service` lose their last gate caller; whether they have another (lane_service is R4's) decides if they go now or in R6c, and I will not delete a file `lane_service` still imports.

Section 10 rows covered: "gate-decision: Approve not from the gate App, re-attest differs, REVIEWERS not met at base, diff outside scope, hold, bad upstream: check fails" (each already a unit test of the verdict in R6a; R6b adds the reading side), "attest.py non-zero, record disagrees: stop" (reader treats a non-zero or unparseable `attest.py` run as `re_attest = None`), "push after the Approve: restart" (journey, 3.7).

Tests: live journeys in `tests/journeys/sign_a_gate` against the sandbox (3.7). Pure parts of the reader (parsing the Approve body into a record, capping reasons) get unit tests through their pure functions; no fakes of GitHub.

### 3.2 `sharing_pulls` reads governed branches from `branches.roles`

`sharing_pulls(candidates, head_sha, own, governed: frozenset[str])`: the caller passes the governed set computed from `pin.contract.branches.roles` (a new helper `governed_branches(contract)` in `merge_gate_rules`, beside `merge_roles`). `GOVERNED_BRANCHES` is deleted from `signoff_models.py`; the service loops over the pin's governed branches instead of `sorted(GOVERNED_BRANCHES)`. A pin whose `branches.roles` has no integration or release role is refused (ER-09), not defaulted. The shared-head condition stays outside `gate_decision_verdict` (it is about other PRs, not this PR's facts) and posts through the same failure path.

Row covered: a commit shared with another open PR into a governed branch fails (existing behaviour, REQ-63). Test: the existing unit tests of `sharing_pulls` move to the new signature plus a case for each governed role; live journey `a_second_open_pull_request_on_the_same_head_fails_the_check` stays.

### 3.3 `merge_rules` on `AttestRecord`

- Deleted: `attestation_stamp`, `attestation_body(Attestation)`, `signoff_problem`, `decided_attestation`, `_is_before_v3`, `void_after_decision`, `merge_decision_record` in its attestation-evidence form, `mandate_merges`, `LEFT_TO_MERGER`, `NO_CALL_STAMP`, `LEGACY_DECISION`, `MANDATE_MERGES_AT`, `CONTRACT_VERSION` (and `Attestation`, `AttestationStamp` in `signoff_models.py`).
- Kept and retyped: `own_new_approves` (take back only the App's own new Approve if signing fails), `APPROVE_CHOICE`.
- New: `approve_body(record: AttestRecord, decider_model: str) -> str`, which sets `stamp.model` to the decider's model (the only field Mandate replaces, 5.4 step 6; `attestation_differences` already ignores it) and renders the record with its aliases as the Approve body in the form `read_attestation` parses back. `signoff_problem` becomes `attestation_differences(signed, re_attest)` called by the sign step before posting (a record that does not equal a fresh re-run is not signed) and by the verdict after.
- The rung model is gone: at L0 and L1 Mandate "leaves the merge to a person" does not exist in rc.7; the gate App signs and merges when the window and the check allow (5.4 step 8). `RungType` stays in the ledger for other uses, but no gate reads it.

Rows covered: "attest.py non-zero, record disagrees: stop" (sign step compares before signing). Tests: unit cases for `approve_body` (model replaced, nothing else changes, round-trips through the parser).

### 3.4 The sign step

`MergeService` becomes `MergeGateService.sign_and_merge(request)`; the request is a typed `GateSigning` (gate, item id, superseded id, repo, PR, base, facts head H, decider role and model, the check result at H, the drop entries with symlink flags, the window). Order, matching 5.4 and recorded one ledger entry per step:

1. `sign_refusals(contract, SignCandidate)`: draft, decider among the authors, `hold` label (rows "draft PR, decider is an author, hold: refuse to sign").
2. `drop_refusals(pin, gate, scope, drop, reviewers)` before anything is committed (row "drop path outside the allow-list, `..`, symlink, protected path: stop").
3. The ledger holds the decider's approve for H (the decision itself is recorded by the caller; R6b only reads it). No decision, or a decision on another head: nothing is signed.
4. The forge commits the drop (`ForgeService.commit_drop`), giving H'; `drop_commit_refusals(DropCommit, drop)` on the PR head, parent, and H..H' diff (row "head not H', parent not H, H..H' not deletions under drop entries: stop"). An empty drop gives H' = H and skips the commit.
5. Re-check: `check.py <gate> <id> --ref H` again; same verdict and findings, else stop.
6. `attest.py` through `PinScripts.attest_record` from a clean checkout of H', `--facts-ref H`, `--profile`, for spec `--upstream`; gate App token. Non-zero or unparseable stops.
7. `approve_pull(ref, H', approve_body(record, decider_model))`, then `labels_after_signing(contract, gate)` applies the add and remove it returns (the label code in `voiding_rules` goes). Then the full check (3.1) runs on H'; if it fails the service takes back only its own new Approve and the labels it added (`own_new_approves`), as today.
8. Merge is the window's job: R6b keeps the existing window code in `PrdGateService` unchanged and calls `merge_pull(ref, H')` pinned to H' only when the check is green on H'. The merge window itself (`merges.window_seconds`, `hold` or person comment during it, written as policy) is restructured in R6c; R6b does not touch its logic.

The new service has no knowledge of a particular gate: gate, item kind, decider, upstream and labels all come from `pin.contract` through R6a's helpers. `merge_roles(contract, gate)` supplies the (decider, source role) pair.

### 3.5 `GateDecisionFacts.adr_dir` from the service repo's profile layout

The pin's `spec_lint.py:253` reads `pm.layout(repo)["adr_dir"]`: `prayog_manifest.layout` (`:284-298`) reads the `profile:` line of the repo's `.harness/profile.yaml`, then takes that profile's layout from `delivery-contract.lock.json` (`profiles.<name>.adr_dir`; `meta-pm` has none, every service profile has `docs/specification/adr`).

Mandate's pin models read `delivery-contract.yaml` and `workflow.yaml` only; the lock is not modelled (fixture `tests/fixtures/lane-rc7` has no lock). R6b therefore adds:
- `PinnedContract` gains `profile_layouts: dict[str, ProfileLayout]` read from the lock at load, with `adr_dir: str | None`, strict, unknown profile fields allowed only as the lock's own `extra` set (to be confirmed against the lock, see question 1); the fixture gains the lock file copied from `7a1dd09`.
- `profile_adr_dir(pin, profile_name) -> str | None`, pure, in `merge_gate_rules`.
- The reader takes the profile name from `.harness/profile.yaml` read at the base branch of the service repo (via `read_repository_file(repo, ".harness/profile.yaml", base)`), parsed with the repeated-key-refusing loader, never from the PR. A missing file, a missing `profile:` key or a profile the lock does not know gives `adr_dir = None` and the verdict then refuses an ADR path (R6a's `_template_match` already treats `None` as "no ADR path allowed").

Row covered: "diff outside scope" (an ADR path counts only under the profile's `adr_dir`). Test: unit tests for `profile_adr_dir` (known, unknown, meta-pm) and a journey case where a PR adds an ADR under a path the profile does not name.

### 3.6 App permission check at startup

`ForgeService.missing_app_permissions(gate_app)` exists (R3). R6b calls it from the API and worker start-up, after the clients are initialised (`src/app.py` lifespan and `src/worker_main.py`), and raises `WiringError` naming every missing permission, so the process does not start. It is not skipped when the Apps are "not configured": an unconfigured gate or forge client already stops a gate route today, and the start-up already says which; the permission check runs only when both are configured. Row covered: "App lacks a permission: stop naming it". Test: the existing live journey in `forge_a_work_item` covers the reading; a unit test of the start-up function with a typed missing-permission tuple (a pure function `startup_permission_problems`) covers the refusal.

### 3.7 Journeys, REQ-63 and REQ-121

Protected path note: `tests/journeys/` is a protected path (PL-16). The PR body will list it under "Protected paths" and the challenger is asked to check that no assertion is weakened (see section 6).

- `test_hold_label_fails_the_next_merge` is rewritten: a signed PR passes; putting `hold` (the pin's `derived_labels.hold`) on it fails the check with the hold condition, and the failure is visible on the head; removing the label passes again (a person's hold, not a ledger no; the old "stands across heads, reviewer withdraws" belongs to the non-merge decision model that is purged). 
- `test_reviewers_blocking_path_needs_its_reviewer` is rewritten: a change under `docs/spec/` (blocking, design-decider) signed by a gate App whose attestation names another decider fails with the reviewers condition; unsigned fails; signed with `stamp.role` the path's decider passes. No hired role agent is needed, so this journey no longer depends on the role-card path.
- `merge_blocked_until_the_signoff_matches_the_head`, `signoff_by_someone_not_holding_the_gate_is_refused`: moved to the new check (Approve from the gate App on H' only; an Approve from another login, or from a person's token, is not a gate Approve).
- `work_changes_after_approval`: `push_after_signoff_voids_it` becomes "a push after the Approve fails the check until the gate restarts"; `upstream_change_marks_the_downstream_signoff_stale` becomes the spec-gate `upstream` condition and moves to R7 (it needs the spec gate), so R6b deletes it with a note in as-built; `recorded_no_fails_the_next_downstream_merge` is deleted: recorded non-merge decisions are purged (design 8) and its behaviour has no counterpart in 5.5.
- `prd_gate_readiness` and `walk_the_pm_lane`: they construct `GateRule` and the old gate driver. Only the construction and cleanup helpers change in R6b (they must still compile and, where they ran live, still run); the walk is rewritten by R8.
- REQ-63: rewritten to the new rule: a merge into a governed branch is allowed only when `mandate/gate-decision` passes on the current head, and the check is the verdict over the pin; rungs, ledger decisions and L0 to L3 are removed from the row. REQ-121: rewritten to what is live (the reviewers condition and own-decider rule; non-merge decisions recorded by `NonMergeDecisionService` deleted, noted as purged). Statuses follow what the journeys prove: `live-verified` only when the journey ran green, else `implemented`.

## 4. The 5.4 step 2 correction (KD, 8 Dec)

Applied to `docs/design/w2-rc7-agent-org.md` in the code commit (not in this note commit):

> 2. **Drop allow-list:** every `drop` entry must resolve under the paths of the contract's `close.drop` artifacts for this gate and for `promote` (...). No `..`, no absolute path, no symlink. `.github/workflows/`, `REVIEWERS` and `CODEOWNERS` are never dropped. A path under a blocking `REVIEWERS` line is dropped only when exactly one decider is bound to that path in `github.reviewers` and it is this gate's own decider (`reviewer_met_by: decider-attestation` then covers it with the gate's own attestation); a line with another decider, or none, protects its paths from the drop. An empty drop is allowed (H' = H).

R6a already implements this (PR #84, "Interpretation to confirm"); the correction makes the spec say it. Test: the existing R6a unit tests `test_a_blocking_path_needs_its_own_deciders_attestation` and the drop cases; R6b adds none.

## 5. Deletions, by when

R6b (orphaned by the above, nothing else reads them after it):
`GateRule`, `GateIdType`, `reviewers_rules._GATE_CLASS` and `gate_class_of`, `HOLD_LABEL`, `GOVERNED_BRANCHES`, `CONTRACT_VERSION`, `Attestation` and `AttestationStamp` (old models), `signoff_rules`, `voiding_rules`, `signoff_service`, `signoff_voiding_service`, `digest_rules`, `artifact_digest_reading`, `reviewers_service`, `reviewers_scope_service`, the dead parts of `reviewers_rules` (`counts_as_reviewer`, `met_by_signing_app`, `missing_approvals`, agent decision keys, `holds_gate`, `decisions_to_record`, `hold_reason`; kept: parsing, `path_matches`, `required_lines`, `edits_reviewers`, `ReviewersRefusal`, which R6a reuses), the dead parts of `gate_decision_rules`, `NonMergeDecisionService` and its models if nothing else imports them, `ReviewersProgramme`/`EnforcementProfileType` if nothing else does, and their unit tests.

Not R6b, because something live still holds them:
- `PrdGateService` is read by `lane_service.py` (R4 owns it). R6b rewrites the body of `PrdGateService` only as far as it must compile on the new `MergeGateService` (same public method, same `GateResult`); its deletion, with the readiness rules, is R6c after R4 merges. If R4 has already merged when R6b starts the code, I will delete it in R6b instead.
- `RoleCard`, `card_digest`, `role_service`, `role_models`: `RoleService` is still used by the hire_a_role and assignment_watch journeys. The lead's decision on #86 (move those journeys to onboarding hires, then delete the card path) is R6c; after the reviewers service goes, the card path has no gate caller left and is only held by those journeys and `role_service`.
- `forge.yaml gates:` is read by `PrdGateService` through `GatePolicy` (promoted, questions, drops_at); it goes with `PrdGateService` in R6c.

## 6. Section 10 fail-closed rows: where each is tested

| Row (design 10) | Rule or code | Test |
|---|---|---|
| drop path outside the allow-list, `..`, symlink, protected path: stop | `drop_refusals` (R6a), called in sign step 2 | R6a unit tests; journey: a sign with a drop entry outside the allow-list is refused and nothing is committed |
| head not H', parent not H, H..H' not deletions under drop entries: stop | `drop_commit_refusals`, sign step 4 | R6a unit tests; journey: a head moved after the drop is refused |
| `attest.py` non-zero, record disagrees: stop | sign step 6 and `attestation_differences`; reader sets `re_attest = None` | unit (parse and compare); journey: a body edited after the Approve fails the check |
| draft PR, decider is an author, `hold`: refuse to sign | `sign_refusals`, sign step 1 | R6a unit tests; journey: draft refused, hold refused (hold journey) |
| push after the Approve: restart at step 1 | verdict `gate-approve` (Approve must be on H') | journey: push after signing fails the check |
| gate-decision: Approve not from the gate App, re-attest differs, REVIEWERS not met at base, diff outside scope, `hold`, bad upstream | `gate_decision_verdict` (R6a), now fed by the reader | R6a unit tests for the rules; journeys for the reading (not-gate-App Approve, REVIEWERS blocking path, hold); `bad upstream` is R7 |
| App lacks a permission: stop naming it | `missing_app_permissions` at start-up (3.6) | start-up unit test, forge journey |
| `check.py` exit 2, non-JSON, mismatched fields; outcome not in outcomes; question with unknown kind; route back into write-prd | step runner | R4 (not here) |

Weakening check, for the challenger: every old journey assertion is either kept in the new form, moved to the verdict's unit tests, or listed in 3.7 as deleted with the reason. No assertion is dropped without a line saying why.

## 7. What stays for R6c

PrdGateService and its deletion, readiness rules and facts, the role-card path and the journey moves, `forge.yaml gates:`, the board (`board_plan.py`, Project 8, sync_board after merge) and the merge window restructure. The board and the window are not argued into R6b.

## 8. Collisions with R4 (step runner, lane_service, envelope)

- `lane_service.py` imports and holds `PrdGateService`. R6b does not edit `lane_service.py`; it keeps `PrdGateService`'s public surface so R4's file still compiles. If R4 changes how `lane_service` constructs or calls the gate driver, one of us has a merge conflict; I will merge develop in and adjust only `prd_gate_service.py` and DI wiring.
- `lane_service` and `prd_gate_service` both import `ReadinessRequirement` (via `gate_decision_check_service`) and the readiness facts service. R6b removes `ReadinessRequirement` from the check service; if `lane_service` imports it, that import breaks. Need the lead to tell the R4 builder: no new imports of `ReadinessRequirement`, `GateRule`, `GateIdType`, `signoff_models.GOVERNED_BRANCHES` in R4.
- `di/wiring.py` and `business_services_module.py` list services; both PRs touch them. Textual conflicts only.
- `tests/journeys/walk_the_pm_lane/assembly.py` builds `PrdGateService` and `GateRule`; R4 will also edit it. Conflict likely and mechanical.

## 9. Open questions

1. **The lock is not modelled.** `adr_dir` lives in `delivery-contract.lock.json` (`profiles.<name>`), which Mandate's pin loader does not read and the `lane-rc7` fixture does not carry. Options: (a) model the lock's `profiles` in `PinnedContract` and add the lock to the fixture (R6b, about 60 lines); (b) read `adr_dir` from `delivery-contract.yaml` `repo_layout`, which has only `folders` and `files`, no `adr_dir`, so not possible; (c) leave `adr_dir = None` and refuse any ADR path at the prd and spec gate. Recommendation (a): it is what the pin's own script reads, and (c) would make the spec gate unable to merge ADRs.
2. **Who produces the decider's decision entry.** 5.4 step 3 has the decider member read the facts and quote every `accepted_risks` line verbatim, but the decision service that writes the ledger entry and the comment is R4/R5 territory. R6b only reads the entry at H. Options: (a) R6b reads the ledger entry only and R6c adds a mechanical containment check that the decision comment quotes each `accepted_risks` line (a comparison, not a judgement); (b) add the check now with a typed `accepted_risks_quoted` input. Recommendation (a), because R6b has no decision comment to read yet.
3. **Gate detection from the PR.** I find the gate from the head branch `{kind}/{id}` and the pin. A person's branch with another name (Cursor push on the same branch is fine) into a governed branch fails as "non-gate PR". Confirm that is the intended reading of "non-gate PRs into a governed branch fail (launchpad #140)", and that housekeeping or hotfix PRs by a person are out of scope for W2.
4. **`readiness_facts_service` and friends.** If `lane_service` (R4) still imports them, they stay until R4 merges. Recommendation: R6b removes only what no file imports once the check service is rewritten.
5. **Journeys under the swarm sandbox.** The new journeys need the sandbox repos to carry the pin's `github.labels` and a REVIEWERS file matching `github.reviewers` (the design's "before R6" list, KD or launchpad). If they are not there, R6b stops at that point and reports; it does not fall back to old labels.
6. **Ledger entry per evaluation.** 3.1 records each gate evaluation's full reason list in the ledger because GitHub's status description is 140 characters. This adds a ledger write per check. Recommendation: keep, it is how a restart and a reviewer see the whole verdict; if the challenger prefers, post only a capped description and log the rest.
