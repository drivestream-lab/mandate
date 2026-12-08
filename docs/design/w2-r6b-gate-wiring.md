# Design note: W2-R6b, wiring the rc.7 merge gate

Status: revision 2 after challenger review 6233606806 on 0421429 (ten findings, mapped in section 10). KD decided the threshold question and its scope (8 Dec, 3.13). Revision 6 after review 6233900080 (KD: dismissal is final, section 14). Revision 5 after review 6233747743 (section 13). Revision 4 after review 6233718342 (once-key epoch, interrupted sign, GitHub-timed anchor; section 12). Revision 3 after review 6233670429 (five items, section 11). Nothing pending KD (test 28 decided, 3.14). Task W2-R6b of INIT-MANDATE-001, second slice of plan row W2-R6 (prd gate).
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

New (5.4, 5.5): the gate is a name in `merge_gates`; the check reads the PR, the reviews, the base REVIEWERS, the changed files, `check.py` at the facts head and `attest.py` on H' and passes only if `gate_decision_verdict` has no failed condition. The ledger keeps the decider's decision (who, on which facts head, outcome, quoted accepted risks) as one entry per step, so a restart resumes from the recorded H and H'. A push after the Approve is not a void to record, and Mandate does not rely on GitHub dismissing the Approve (the sandbox rulesets do dismiss on push today, but that is a platform setting): the verdict's `approve-revived` and `gate-approve` conditions (3.7) fail on a push event after the Approve or an Approve with no matching ledger sign entry, and a sign restarts at step 1 (3.4 step 0).

## 3. Item by item

### 3.1 `gate_decision_check_service` on `gate_decision_verdict`

Code changes:
- `GateDecisionCheckService` is rewritten around one method, `evaluate_and_post(github, ref, gate, ...)`. It builds `GateDecisionFacts` (new `GateFactsReader`, a business service in `src/business_services/gates/`, reads only), calls `gate_decision_verdict(pin, facts)`, then posts success, or failure with the verdict's reasons joined (each `GateCondition.reason`, capped to GitHub's 140 characters with the full list in the ledger entry for the evaluation).
- The reader fills the facts: reviews of the gate App with the strict Approve-body parser (3.10) giving an `AttestRecord`; `re_attest` by running `PinScripts.attest_record` on a clean checkout of H' with `--facts-ref <facts-head>` and the fixed `--profile mandate` (3.9) (facts head read from the attestation, never from the PR; a missing or malformed attestation leaves `re_attest = None`, which the verdict fails); `head_parent` from the commit; `facts_check` from `check.py <gate> <id> --ref <facts-head>` through `PinScripts.check`; REVIEWERS from the base branch (`read_repository_file(repo, "REVIEWERS", base)`, `read_from` recorded; a PR that edits REVIEWERS is already refused by `edits_reviewers`); `changed` from `list_changed_files` with its completeness flag; `drop` from `check.py`'s `drop` list with symlink flags read from the tree at the facts head (`symlinked_paths`); `labels`; `upstream` for spec (R7 supplies the repo and PR; for the prd gate it is `None`).
- The pre-sign check (`preflight_failure`) is deleted: signing now runs the same verdict on the signed head (see 3.4), and anything that cannot be checked before signing is refused by `sign_refusals`.
- Kept from the old service, rewritten without `GateRule`: the shared-head condition (3.2), `post_refusal`, the fault handling (once the head is known any exception posts failure on that head, fail closed), `recheck_open_gates` (every open PR into a governed branch is re-evaluated; retarget, reopen and shared head are answered without waiting for events), and "after success read again, withdraw if it no longer holds".
- The gate of a PR is found by the rule in 3.8 (pin and the ledger's item, never labels, never PR text). Zero or several matches fail closed. The old "more than one gate label" ambiguity cannot arise and goes (`more_than_one_gate_label`, `ambiguous_gate`, `no_gate_label`).

Deleted: `signoff_service.py`, `signoff_voiding_service.py`, `artifact_digest_reading.py` (the re-attest replaces recomputing digests), `ReadinessChecker`, `ReadinessRequirement`, `_Scope` and the `links`/`decision_links` arguments, `signoff_rules.py` and `digest_rules.py` as modules (their surviving functions move, 3.10), and in `gate_decision_rules.py` `choose_rule`, `refusal_for`, `outcome_after_recording`, `not_recorded_for_recheck`, `readiness_not_wired`, `upstream_not_linked`, `digests_failure`, `withdrawal_for` on the old assessment type. Readiness is not a gate condition any more: `check.py prd` at the facts head already judges it (5.4 step 1), so `readiness_service`/`readiness_facts_service` lose their last gate caller; whether they have another (lane_service is R4's) decides if they go now or in R6c, and I will not delete a file `lane_service` still imports.

Section 10 rows covered: "gate-decision: Approve not from the gate App, re-attest differs, REVIEWERS not met at base, diff outside scope, hold, bad upstream: check fails" (each already a unit test of the verdict in R6a; R6b adds the reading side), "attest.py non-zero, record disagrees: stop" (reader treats a non-zero or unparseable `attest.py` run as `re_attest = None`), "push after the Approve: restart" (journey, 3.7).

Tests: live journeys in `tests/journeys/sign_a_gate` against the sandbox (3.14). Pure parts of the reader (parsing the Approve body into a record, capping reasons) get unit tests through their pure functions; no fakes of GitHub.

### 3.2 `sharing_pulls` reads governed branches from `branches.roles`

`sharing_pulls(candidates, head_sha, own, governed: frozenset[str])`: the caller passes the governed set computed from `pin.contract.branches.roles` (a new helper `governed_branches(contract)` in `merge_gate_rules`, beside `merge_roles`). `GOVERNED_BRANCHES` is deleted from `signoff_models.py`; the service loops over the pin's governed branches instead of `sorted(GOVERNED_BRANCHES)`. A pin whose `branches.roles` has no integration or release role is refused (ER-09), not defaulted. The shared-head condition stays outside `gate_decision_verdict` (it is about other PRs, not this PR's facts) and posts through the same failure path.

Row covered: a commit shared with another open PR into a governed branch fails (existing behaviour, REQ-63). Test: the existing unit tests of `sharing_pulls` move to the new signature plus a case for each governed role; live journey `a_second_open_pull_request_on_the_same_head_fails_the_check` stays.

### 3.3 `merge_rules` on `AttestRecord`

- Deleted: `attestation_stamp`, `attestation_body(Attestation)`, `signoff_problem`, `decided_attestation`, `_is_before_v3`, `void_after_decision`, `merge_decision_record` (replaced by `gate_decision_record`, 3.12), `mandate_merges`, `LEFT_TO_MERGER`, `NO_CALL_STAMP`, `LEGACY_DECISION`, `MANDATE_MERGES_AT`, `CONTRACT_VERSION` (and `Attestation`, `AttestationStamp` in `signoff_models.py`).
- Kept and retyped: `own_new_approves` (take back only the App's own new Approve if signing fails), `APPROVE_CHOICE`.
- New: `approve_body(record: AttestRecord, decider_model: str) -> str`, which sets `stamp.model` to the decider's model (the only field Mandate replaces, 5.4 step 6; `attestation_differences` already ignores it) and renders the record with its aliases as the Approve body in the form `read_attestation` parses back. `signoff_problem` becomes `attestation_differences(signed, re_attest)` called by the sign step before posting (a record that does not equal a fresh re-run is not signed) and by the verdict after.
- The rung model is gone: at L0 and L1 Mandate "leaves the merge to a person" does not exist in rc.7; the gate App signs and merges when the window and the check allow (5.4 step 8). `RungType` stays in the ledger for other uses, but no gate reads it.

Rows covered: "attest.py non-zero, record disagrees: stop" (sign step compares before signing). Tests: unit cases for `approve_body` (model replaced, nothing else changes, round-trips through the parser).

### 3.4 The sign step

`MergeService` becomes `MergeGateService` with two methods, `sign(request)` and `merge(request)`, split so the merge window (kept in `PrdGateService` until R6c) runs between them, as 5.4 steps 7 and 8 order it. The request is a typed `GateSigning`: gate, item id, repo, PR, base, facts head H, the check result at H, and the decision entry. It carries no decider or author values from the caller beyond what 3.6 says is read from the pin and the ledger.

Each step is one ledger entry carrying the PR, gate, and the heads it saw. Order:

0. **Resume or restart.** A pure rule `resume_point(entries, pr_head, pushes_since)` reads the ledger entries for (repo, PR, gate) and the push scan (3.7) of events newer than the **GitHub-timed anchor** stored in the last recorded entry. The anchor is never Mandate's clock: every step entry stores the highest timeline event id, and that event's `created_at`, that the reader saw when the step ran (for an entry written before any Approve exists and with no events yet, the PR's own `created_at`; after an Approve, never later than that Approve's `submitted_at`). The scan is the events with an id above the anchor id, or a `created_at` after the anchor time, so a skew between Mandate's clock and GitHub's cannot hide a force push made just after an entry. It returns the next step only if the PR head equals the last recorded head (H before the drop commit, H' after it) **and** the scan is complete **and** holds no push event. Any push event since the last entry (so a head that went from H' to X and back to H' restarts even though the heads match), an incomplete scan, or a PR head other than the recorded one appends a `restarted` entry naming the old and new head and returns step 1. A sign never resumes onto a different or returned head. With intact entries, a matching head and a complete empty scan, a process restart after the drop commit continues at the next step and does not drop twice (`drop_commit_refusals` sees H' with parent H and nothing left to remove). Mandate's own pushes (the drop commit) are recorded in the ledger by the step that made them, with the anchor advanced past the push event they caused, so they are not "since the last entry". After the resume point is chosen, a `signing` entry that has no review id is handled by the interrupted-sign rule at step 4.
1. Facts at H: `check.py <gate> <id> --ref H --json` through `PinScripts.check` (5.1 rules). FAIL ends the gate with no drop.
2. `sign_refusals(contract, SignCandidate)`: draft, decider among the authors, `hold` label (rows draft, decider is an author, hold). Authors and decider come from 3.6.
   The sign step also refuses when the `superseded_id` it read at H, or check.py's `drop` list at H, differs from the ones the decision entry recorded (3.6), before any drop is committed.
3. `drop_refusals(pin, gate, scope, drop, reviewers)` on check.py's `drop` entries with symlink flags, before anything is committed (row drop path outside allow-list, `..`, symlink, protected path).
4. The ledger holds the decider's approve for H, from the member bound to the gate's decider role (3.6), recording `superseded_id` and check.py's drop list as shown to the decider. None, on another head, from another member, or with a different `superseded_id` or drop list than step 2 read: nothing is signed.
   **Once-key and epoch.** Before posting any Approve (step 8) the service appends the entry `signing` keyed by (repo, PR, gate, H', **epoch**) with a unique-key constraint on that key in the ledger append (the same once-write mechanism `record_decision_once` uses), carrying the sha256 of the Approve body it is about to post (the attestation digest). The epoch is the count of epoch-advancing entries already written for (repo, PR, gate). Exactly these events advance it, each by appending its own entry: (a) `restarted` (step 0: a push, a returned head, an incomplete scan, a different head); (b) `approve-retracted`, written when the service takes back its own Approve after the post-sign check failed (step 8); (c) `approve-dismissed`, written by the sign service (never by the read-only check) when a sign or resume reads the review id recorded in a sign entry and finds it DISMISSED (someone dismissed it by hand, or the ruleset did); the check meanwhile just fails `gate-approve` on a dismissed Approve; (d) `sign-abandoned`, written when the interrupted-sign rule below stops on a differing or several gate App Approves; it closes H' (below). Within one epoch, two concurrent signs hit the same key: the second append is refused and it posts nothing, so exactly one Approve is posted. After any of (a) to (d) the key is new. **(a) and (b) are automatic:** the same H' is signed again (a returned head re-signed on the same H'; a self-retracted Approve replaced). **(c) and (d) close the head for good** (below).
   **Each advance is once-keyed.** Every epoch-advancing entry is written with a unique key on (repo, PR, gate, the epoch it closes): exactly one advance out of epoch N can exist. Two concurrent runs that both see a push, or both find the Approve dismissed, each try to append; the loser's append is refused, it re-reads the epoch, and it joins epoch N+1 (it writes no second advance and posts no second notice). So the epoch moves by exactly one and the `signing` key for N+1 is unique, so one Approve is posted. The epoch is still "the count of epoch-advancing entries", which the once-key keeps equal to one per closed epoch.
   **A dismissal is final (KD, 8 Dec).** `approve-dismissed` (c), `sign-abandoned` (d) and interrupted-sign branch (iii) (a differing or several gate App Approves on H') close that head: the sign service appends the advance and a `head-closed` fact for (repo, PR, gate, H') and the gate **stops for a person with a notice** (`DecisionService.post_notice`, naming the dismisser from the review's dismissal event, or the differing review id), returning a hard stop so the lane waits (`WAITING_FOR_HUMAN`, as `PrdGateService._stopped` does for a person's `hold`). From then on **Mandate never signs that H' again**: every sign refuses on a `head-closed` H' before it appends `signing`, in every epoch. No comment, no reply to the notice, no go, no label and no ledger entry can resume signing on that H'; a person's dismissal can never be overridden by Mandate. There is no person-go mechanism: `human_state` and `record_human` are not read as a go and no entry is read as one. Only a new head can be signed: a push gives `restarted` (a) automatically, step 1 runs on the new head, and the new H' is a different key. This caps the dismiss and re-sign loop at zero re-signs of a dismissed head. A returned head that comes back to a closed H' is refused the same way, with the same notice. (a) `restarted` and (b) `approve-retracted` stay automatic.
   **Interrupted sign.** A `signing` entry in the current epoch with no review id (the process stopped between the append and the read-back) is never answered by a second post. The resuming run (claimed by a once-write on the key plus a resume counter, so only one run resumes at a time) lists the gate App's own reviews on H' and then: (i) exactly one Approve by the gate App on H' whose body digest equals the digest recorded in the entry and whose commit is H': complete the entry with its review id and continue at step 8's labels; (ii) none: post the Approve once, then read it back and complete the entry (the once-key and the claim make this the only post); (iii) any gate App Approve on H' whose digest differs, or more than one: stop with a typed refusal, append `sign-abandoned` and close H' as above (a person's notice, never signed again); it never posts over a differing Approve and never adopts it; (iv) an Approve by any other login is never considered, so it is never adopted. The entry is completed only with an Approve that the gate App's login posted and whose digest matches.
5. The forge commits the drop (`ForgeService.commit_drop`, extended to take check.py's explicit drop paths instead of reading `forge.yaml gates: drops_at`), giving H'; `drop_commit_refusals(DropCommit, drop)` on PR head, parent and the H..H' diff (row head not H', parent not H, diff not deletions under drop entries). An empty drop gives H' = H and no commit.
6. Re-check: `check.py <gate> <id> --ref H` again; same verdict and findings, else stop.
7. `PinScripts.attest_record` from a clean checkout of H', `--facts-ref H`, `--profile mandate` as a fixed value (3.9), gate App token, for spec `--upstream` (R7). Non-zero, unparseable, or a record where `attestation_differences` against a second run is not empty: stop.
8. `approve_pull(ref, H', approve_body(record, decider_model))`, then read the review back (the App's own new Approve on H', matched by body digest) and append the **sign entry** (3.7) with its review id and head. Then `labels_after_signing` applies add and remove. The full check (3.1) runs on H'; if it fails the service takes back only its own new Approve and the labels it added (`own_new_approves`) and appends `approve-retracted` (epoch advances, step 4).
9. `merge(request)`, after the caller's window: re-read PR head, hold label and `mandate/gate-decision`; only if the head is still H' and the check is green, `merge_pull(ref, H')` pinned to H'. Anything else returns a typed refusal and merges nothing.

The service knows no gate by name: gate, item kind, decider, upstream and labels come from `pin.contract` through R6a helpers and 3.6.

### 3.5 `GateDecisionFacts.adr_dir` from the service repo's profile layout

The pin's `spec_lint.py:253` reads `pm.layout(repo)["adr_dir"]`: `prayog_manifest.layout` (`:284-298`) reads the `profile:` line of the repo's `.harness/profile.yaml`, then takes that profile's layout from `delivery-contract.lock.json` (`profiles.<name>`; `meta-pm` has `adr_dir` null, every service profile has `docs/specification/adr`).

Mandate's pin models read `delivery-contract.yaml` and `workflow.yaml` only; the lock is not modelled and the `lane-rc7` fixture has no lock. R6b adds:
- `PinnedLock` model: each profile has about 13 fields in the lock; the model names `adr_dir: str | None` and lists the other fields explicitly (typed, strict, `extra="forbid"`), so a lock that gains or loses a field is refused (ER-09). The lock's `contract` and `generated_from` fields must match the pinned contract's version and commit; a mismatch refuses the pin at load.
- The fixture gains the lock copied from `7a1dd09`.
- `profile_adr_dir(pin, profile_name) -> str | None`, pure, in `merge_gate_rules`.
- The reader takes the profile name from `.harness/profile.yaml` read at the base branch of the service repo (`read_repository_file`), parsed with the repeated-key-refusing loader, never from the PR. A missing file, key or unknown profile gives `adr_dir = None`; R6a's `_template_match` then allows no ADR path.

`adr_dir` is not exercised by any R6b journey: the prd gate is a meta PR and `meta-pm` has none. It is covered by unit tests of `profile_adr_dir` (known profile, `meta-pm`, unknown profile, lock mismatch) and by R7's spec-gate journey, which adds an ADR under the profile's directory and one outside it.

### 3.6 Where the decider, the authors and `superseded_id` come from

- **Decider.** `merge_gates[gate].decider` from the pin (for prd: `intent-decider`). A new pure helper `merge_gate_decider(contract, gate) -> str` in `merge_gate_rules` returns it; `merge_roles` stays what R6a made it (source repo role, target branch role) and is used only by gate detection (3.8). The member is the hired member whose persona `role` equals that contract role, read from the fleet and the ledger (one member per role at a gate; zero or several is a stop). The decision entry read at sign step 4 must be written by that member; an entry by anyone else does not count. `GateSigning` carries no decider; `SignCandidate.decider` is the member's login or id from this lookup and the decider's model (for the stamp) is that member's persona `model`.
- **Authors.** `SignCandidate.authors` is the set `author_set` builds today: the opener, each commit's author and committer, each `Co-authored-by` trailer, **plus the members who produced the change, from the ledger's step assignments for this work item** (the `producers` argument, read as `PrdGateService` reads them today). Commits are authored by the forge App, so commit authors alone would make rule 3 (author-is-decider, sign-gate NN3) never fire; the producers are what it needs. `author_set`, `Authorship` and `AuthorSet` are kept in `reviewers_rules` (3.10). An unresolved author identity refuses the sign (as today: `unresolved`).
- **`superseded_id`.** Read from the PRD at the facts head: the front matter field named by the contract artifact's `supersedes-field` (contract.yaml:369-371, `supersedes`) in `docs/prd/{id}.md` at H, the pin's own mechanism (`prd_gate.py:64` and its drop list), required to match `item_id.pattern`. It is content of the pull request, so it is not trusted alone: R6a limits what it can reach to `docs/prd/{superseded_id}.md` that also exists on the base branch, and it is **bound to the decision**. The decision entry (`gate_decision_record`, 3.12) records `superseded_id` and check.py's `drop` list at H exactly as shown to the decider, and the sign step (3.4 steps 2 and 4) refuses when either differs from what it is about to commit. A PRD that points the drop at another initiative's live PRD is therefore something the decider saw and quoted, and one changed after the decision is refused. Test: unit on the pure comparison (same: allowed; different `superseded_id`: refused; extra drop entry: refused; missing entry: refused), and a journey case where the PRD is edited after the decision.

### 3.7 A revived Approve on a returned head

Today the sandbox rulesets of both sandbox repos (read, not changed, `GET /repos/drivestream-lab/{mandate-sandbox-meta,mandate-sandbox-svc}/rules/branches/develop`, 8 Dec) carry `pull_request` with `dismiss_stale_reviews_on_push: true`, `required_approving_review_count: 0`, `require_last_push_approval: false`, plus `required_status_checks` `policy-branch-name` and `mandate/gate-decision`. So GitHub does dismiss on push today, and the contract asks for it (`rulesets.common.dismiss_stale_reviews: true`). The design does not rely on it: it is a platform setting that can be changed or may not apply to a force push to a previously approved commit, and a dismissal is not something Mandate observed.

Mandate refuses the revived Approve itself, with two independent bindings, both required for `gate-approve`:

1. **Ledger sign entry.** The Approve counts only if its review id equals the `review_id` in the ledger's sign entry for this (repo, PR, gate) whose head is H', and no epoch-advancing entry (`restarted`, `approve-retracted`, `approve-dismissed`, `sign-abandoned`, step 4 of 3.4) for the same PR comes after it, so the Approve belongs to the current epoch. An Approve Mandate did not post (a person's, another login's, or one posted by another process) has no sign entry and fails.
2. **No push since.** The reader lists the PR's issue timeline (`issues/{n}/timeline`, paginated, with a completeness flag like `ChangedFiles`) and compares **GitHub's server time `created_at` of push-class events** with the Approve's `submitted_at`: `head_ref_force_pushed`, `head_ref_deleted`, `head_ref_restored`, `reopened`, `base_ref_changed`, `base_ref_force_pushed`. `committed` events are not used as push times: they carry the commit's author and committer dates, which whoever made the commit sets, not when it reached GitHub. A normal push moves the head, which `head == Approve.commit_id` already catches; this binding exists for H' to X and back to H', and getting from X back to H' is always a force push (H' is an ancestor of X), so a `head_ref_force_pushed` with `created_at` after `submitted_at` is the signal. `head_ref_deleted` then `head_ref_restored` (branch deleted and pushed again at H', then the PR reopened) and `reopened` are covered the same way: any such event after the Approve fails the condition. **Any event type the reader does not understand fails closed**: the reader holds an explicit allow-list of known benign types (such as `labeled`, `unlabeled`, `commented`, `reviewed`, `review_requested`, `assigned`, `committed`); an unknown type is a failure, never skipped.

`GateDecisionFacts` gains `sign_entry: SignEntry | None` and `pushes_after_approve: PushScan` (events newer than the Approve, `complete: bool`); R6a's `_gate_approve` gains the two checks, reported as a **new named condition**, `GateConditionType.APPROVE_REVIVED = "approve-revived"`, separate from `gate-approve`, so "no Approve" and "an Approve that no longer counts" are told apart. An incomplete timeline or an unknown event type fails closed under it. These are small additions to R6a's pure code, tested as pure rules: no sign entry; a sign entry with another review id; `head_ref_force_pushed` after `submitted_at`; `head_ref_deleted`, `head_ref_restored`, `reopened` after it; an unknown event type; an incomplete timeline; and the negative case, a `committed` event with a late commit date and no push event, which does not by itself fail.

The row "push after the Approve: restart at step 1" is covered by step 0 of 3.4 and by this binding.

### 3.8 Gate detection (exact rule)

Inputs: the PR's repo role (`meta` or `service`, from the pin's repo roles for the repo as the programme binds it), the role of the base branch (from `branches.roles`, matching `develop` or `main`), the head branch `{kind}/{id}` (`branches.work`), and the ledger's record of the work item `{id}`.

1. `merge_roles(contract, gate)` gives each gate's (repo role, branch role); the **candidate gates** are those whose pair equals (this repo's role, the base's role). For a meta repo into integration that is `prd` (`meta-into-integration`); for a service repo into integration it is `spec` and `wave` (`service-into-integration`, contract.yaml:306, 311), plus `closure` for `any-into-integration` in either repo; into release `release` and `rollout`.
2. The head branch must parse as `{kind}/{id}` with a `kind` of the pin's `kinds` and an `id` matching `item_id.pattern`; else no gate.
3. The ledger must hold the work item `{id}` and the step that opened this PR (`prd-pr-action` for prd, `spec-pr-action` for spec, `wave-pr-action` for wave: the node whose graph `gate` block names the gate). The gate is that block's `gate`.
4. The gate must be among the candidates of step 1. Exactly one gate must result.

Zero matches (a person's branch, an unknown kind, no ledger item, a gate whose pair does not fit the base) or more than one (spec and wave both fit `service-into-integration`, so step 3 must pick exactly one, and an item that has opened both PRs is two matches for that head) fail closed: `mandate/gate-decision` posts failure with the reason "no single gate for this pull request" and nothing is signed. Test: pure unit cases over the fixture (one match, none, two) and the journey cases in 3.14.

### 3.9 The attest profile is fixed

`attest.py` defaults to `--profile github` (`attest.py:119`). Mandate passes `--profile mandate` as a constant on both runs: the sign (3.4 step 7) and the re-attest in the reader (3.1). The value comes from the pin's profile name for the mandate enforcement (`github.reviewer_met_by.mandate` and `rulesets.mandate` name the profile `mandate`; the loader exposes it as `pin.contract.enforcement.mandate_profile`, refused if absent), never from the attestation. `gate_decision_verdict` also checks `record.stamp.profile == that name` as part of `attestation-fields`. Test: unit, a record with `profile: github` that otherwise equals its re-run fails; a journey case signs with the fixed profile and passes.

### 3.10 Code the new path keeps or moves (finding 1)

| Item | Where it lives after R6b |
|---|---|
| `digest_rules.name_problem` | Moved into `merge_gate_rules.py` (R6a's `_path_problem` imports it; used by `drop_refusals` and the scope check). `digest_rules.py` is deleted. |
| `digest_rules.file_digest` | Stays in `digest_rules.py` until R6c, because `readiness_rules.py:13` imports it; `digest_rules.py` is then not deleted in R6b, only its other functions are. R6c deletes both. |
| `signoff_rules.read_attestation` and its helpers (`_yaml_text`, `_fields`, `attestation_from_document`) | Moved to `src/engine/gates/approve_body_rules.py` and re-typed to return `AttestRecord`. Strictness kept and tested: exactly one YAML document or one fenced yaml block; duplicate keys, anchors, aliases and tags refused; scalars read as text; keys exactly `records.attestation.fields`. Existing unit tests for it move with it (`test_v3_attestation_is_read_from_the_approve_body`). |
| `reviewers_scope_service.DECISION_STEP_PREFIX` and its helper | Moved to `decision_service.py` (its only importer, `lane/decision_service.py:20`); the rest of `reviewers_scope_service` is deleted. |
| `reviewers_rules`: parsing, `path_matches`, `required_lines`, `edits_reviewers`, `ReviewersRefusal`, `author_set` with `Authorship`/`AuthorSet` | Kept in `reviewers_rules.py`. |
| `merge_rules.own_new_approves`, `APPROVE_CHOICE` | Kept in `merge_rules.py`. |
| `gate_decision_rules`: `failure`, `failure_after_fault`, `sharing_pulls` (new signature), `sharing_reason`, `next_page`, `withdrawal_after_fault` | Kept in `gate_decision_rules.py`. |

### 3.11 Start-up permission check (API and worker)

Both processes run this after their clients are initialised, in `src/app.py` lifespan and `src/worker_main.py`, through one shared function:
- **Both Apps configured** (the forge App and the gate App): `ForgeService.missing_app_permissions(gate)` is called. Any returned problem, including "the App permissions cannot be read", stops the process with `WiringError` naming each missing permission and its App. Nothing is skipped.
- **Either App not configured**: the process still starts only as today (an unconfigured client is named at start-up), but every gate and forge route refuses with an error naming the missing App, and the check for the other App still runs on its own permissions. The forge App's permissions are never left unchecked because only the gate App is missing, and the reverse.
Pure function `startup_permission_problems(configured_forge, configured_gate, missing)` returns the tuple of messages; the lifespan raises if it is non-empty for an App that is configured. Tests: unit for that function (both configured with a missing permission, one unconfigured, both fine, unreadable); the live reading stays in the `forge_a_work_item` journey.

### 3.12 The interim `PrdGateService` flow until R6c

Goal: `walk_the_pm_lane` runs at every merge (design 9). Today `PrdGateService` records readiness facts at H1, commits the drop from `forge.yaml gates: drops_at`, has the decider decide on H2 (after the drop), writes the decision with `merge_decision_record`, waits the window, then calls `settle`. After R6b, without changing its public method or `GateResult`:

1. `check.py prd <id> --ref H` through `MergeGateService` (the readiness facts recording is dropped: `check.py prd` judges unanswered blocking questions, unpromoted PRD and promote without readiness, `prd_gate.py` header). FAIL ends with no drop.
2. **One drop only**, check.py's `drop` list, committed by `ForgeService.commit_drop` in sign step 5. The `drops_at` policy path is no longer read at the gate; the earlier promote drop at `write-prd` is unchanged and is not this gate's.
3. **The decision names H**, the head the facts were taken at, before the drop (5.4 step 3). `DecisionService` still asks the intent-decider member as it does now; the stamp check is unchanged.
4. **`PrdGateService` writes the decision entry** until R4/R5's decision flow exists: a new `gate_decision_record(gate, ref, facts_head, member, choice, accepted_risks)` in `merge_rules` (replacing `merge_decision_record`, with no attestation evidence), recorded once with `record_decision_once`. The entry carries the decider member, H, and the accepted risks the decision quoted; `superseded_id` and check.py's drop list at H as shown to the decider (3.6) are recorded in it; it does not carry an attestation any more.
5. `MergeGateService.sign(request)` (3.4 steps 0 to 8), then the window, **after** the sign and before the merge as 5.4 puts it (the old order signed after the window; this is the design's order, and the window still stops on a person's comment or `hold`), then `merge(request)`.
6. `GateResult` states map from the typed sign and merge outcomes; `awaiting_merge` stays for `merges.approval: person`.

`lane_service.py` is untouched. If R4 lands first and has already replaced the call, the shim is deleted instead (section 5).

### 3.13 Blocking REVIEWERS thresholds (KD, 8 Dec)

KD decided (8 Dec): a blocking REVIEWERS line with `threshold` above 1 fails the gate-decision check by name (fail closed). **Scope, confirmed by KD (8 Dec):** a blocking line with threshold above 1 fails only when the PR changes paths that line governs (a REVIEWERS line governs only the paths it matches); a line the PR does not touch does not fail the gate. The pin's mandate profile meets a blocking line with one decider attestation (`github.reviewer_met_by.mandate`), so a threshold of N above 1 cannot be met honestly. R6b adds a `GateConditionType.REVIEWERS` reason for each required blocking line whose threshold is above 1, naming the line and the threshold ("blocking line `<path>` needs threshold N, which the mandate profile cannot meet"), judged in R6a's `_reviewers_problems` over the lines that apply to the PR's changed paths. A threshold of 1 or none is met as before. Lines not touched by the PR are not judged. Test (planned): unit, a blocking line with `threshold=2` that the PR touches fails with the line named; `threshold=1` passes with the decider's attestation; an untouched `threshold=2` line does not fail the gate; a journey case in 3.14 (the reviewers case) asserts the sandbox REVIEWERS has no blocking line above threshold 1 for the paths it touches, so the journey is not made to pass by it.

### 3.14 Journeys, REQ-63 and REQ-121

Protected path note: `tests/journeys/` is a protected path (PL-16). The PR body lists it and the challenger is asked to check that no assertion is weakened.

**Preconditions asserted, not just listed.** Each rewritten journey starts with a check that fails the test, naming the difference, when: the sandbox repos' `REVIEWERS` on develop does not match `github.reviewers` of the pin for the repo role (paths, deciders, modes, thresholds); the pin's `github.labels` are missing from the sandbox repo; the base ruleset lacks `dismiss_stale_reviews_on_push` or the `mandate/gate-decision` required check. Read through the gate App; no ruleset is changed by R6b.

**Every test of the three groups (29 tests) and what happens to it:**

| # | Journey test | Disposition |
|---|---|---|
| 1 | sign_a_gate: `a_recorded_no_holds_the_merge_across_heads_until_the_reviewer_withdraws_it` | Rewrite. Label model: a signed PR passes; `hold` fails the check by name; **a new head while `hold` stays still fails, and signing is refused (the "stands across heads" assertion, kept)**. Removing the label by hand now clears it: a deliberate change (5.5 and design 8: a person's `hold` is the stop, the ledger-recorded no is purged). |
| 2 | `label_ready_and_attested_approve_from_a_non_holder_fails_the_check` | Rewrite: an Approve from a login other than the gate App fails `gate-approve`. |
| 3 | `an_apps_correct_attested_approve_on_an_l0_gate_is_refused` | Delete: rungs L0 to L3 do not exist in rc.7 (5.5: the gate App signs; the person-signs rung is design 8's purged model). Its useful part, "an Approve not from the gate App fails", is test 2. |
| 4 | `an_approve_whose_digest_is_not_the_files_digest_at_the_head_fails_and_records_nothing` | Rewrite: an Approve whose attestation digests differ from the re-run fails `re-attest`; no sign entry is written for it. |
| 5 | `check_fails_until_signed_passes_when_signed_and_fails_after_a_push` | Rewrite: unsigned fails, signed passes, push after fails. |
| 6 | `a_signed_pull_request_retargeted_to_another_branch_fails_the_check` | Keep (wrong-branch condition). |
| 7 | `a_second_open_pull_request_on_the_same_head_fails_the_check` | Keep. |
| 8 | `two_checks_racing_on_one_signoff_write_one_decision` | Rewrite: two concurrent evaluations each write their own evaluation entry (one ledger entry per evaluation, lead decision 6) and agree on the verdict; and two concurrent **signs** for one (repo, PR, gate, H') post exactly one Approve, because the `signing` entry has a unique key (repo, PR, gate, H', epoch) and the second append in the same epoch is refused before it posts (3.4 step 4). |
| 9 | `a_stacked_pull_request_does_not_block_the_signed_parent` | Keep. |
| 10 | `recheck_fails_a_signed_pull_request_retargeted_without_a_new_evaluation` | Keep. |
| 11 | `a_second_gate_label_fails_the_event_check_and_the_recheck` | Delete: gates are not read from labels (3.8). Replaced by the gate-detection cases (none and two matches fail closed). |
| 12 | `the_recheck_never_passes_a_signoff_the_event_check_did_not_record` | Rewrite: the recheck never posts success on a head that has no sign entry in the ledger. |
| 13 | `an_approval_from_an_account_that_is_not_a_team_member_counts_for_nothing` | Rewrite at the prd gate: a person's or another App's approval does not meet a blocking line; only the decider's attestation posted by the gate App does. |
| 14 | `a_change_under_a_blocking_path_needs_a_hired_agent_of_its_team_on_the_head` | Rewrite (finding 10): meta PR at the prd gate. A PR carrying a change under `.github/workflows/` (release-decider, blocking) fails with the reviewers condition named, even when signed by the intent-decider with a valid attestation; a PR changing only `docs/prd/` (intent-decider) passes. No role agent is hired. |
| 15 | work_changes: `a_push_after_signoff_applies_revised_posts_failure_and_records_the_void` | Rewrite: a push after the Approve fails the check and the sign restarts at step 1 (a `restarted` entry). |
| 16 | `a_head_that_returns_to_a_signed_commit_needs_the_holder_to_sign_again` | Rewrite (returned head, 3.7): H' to X and back to H'; the old Approve does not count; a new sign on the same H' (a new epoch after `restarted`) does and posts one Approve. |
| 17 | `the_old_approve_on_a_returned_head_is_named_by_the_void_and_does_not_count` | Rewrite (returned head): the check names the reason (no ledger sign entry for this epoch, or a push after the Approve). |
| 18 | `a_second_holders_earlier_approve_does_not_revive_a_returned_head_but_a_new_one_does` | Rewrite (returned head): an Approve by another login, or the gate App's earlier one, does not revive; a new sign in the new epoch does. |
| 19 | `an_upstream_change_applies_stale_and_the_downstream_is_signed_again_on_its_new_head` | Move to R7 (spec gate `upstream`, 5.5 last bullet). |
| 20 | `an_upstream_pushed_before_the_first_check_still_makes_the_signoff_stale` | Move to R7. |
| 21 | `a_linked_upstream_the_holder_did_not_attest_makes_the_signoff_stale` | Move to R7 (an attested `upstream-heads` that is not the merged PRD's latest valid Approve head). |
| 22 | `an_approve_body_edited_after_signoff_fails_the_check_and_the_edit_is_recorded` | Rewrite: an edited body fails `re-attest`; the evaluation entry records the reason. |
| 23 | `an_approve_edited_before_the_first_check_is_never_pinned_and_a_fresh_one_passes` | Rewrite: an edited Approve fails; a new sign passes. |
| 24 | `a_second_holders_approve_with_a_wrong_digest_does_not_pass_when_the_first_goes_stale` | Delete: the gate has one decider (`merge_gates.decider`), there are no second holders and no stale ledger state; covered by tests 4 and 22. |
| 25 | `a_recorded_no_fails_the_next_downstream_merge_until_decided_again` | Delete: non-merge decisions are purged (design 8) and 5.5 has no counterpart. |
| 26 | `another_holders_approve_does_not_lift_the_no_of_the_decisions_holder` | Delete: same reason as 25. |
| 27 | prd_gate_readiness: `only_the_promoted_prd_with_every_blocking_question_answered_passes` | Rewrite: `check.py prd` at H judges `unpromoted-prd`, `unanswered-blocking-question`, `promote-without-readiness` (`prd_gate.py` header): FAIL ends the gate with no drop and no sign entry; PASS proceeds. |
| 28 | `a_question_record_that_is_malformed_is_refused_and_nothing_is_recorded` | **Delete, KD's decision (8 Dec): accept the pin.** `prd_gate.py:55-58` reads `questions.md` through `prayog_manifest.question_blocks` (`prayog_manifest.py:385-395`), a lenient regex, so `check.py prd` skips a malformed block and passes a missing log. Mandate keeps no strict question-log check at the gate (no declared override): `check.py` judges, the pinned skills are the source of truth, and `ask.py record` is what writes the log. The test is deleted as an accepted lost protection, recorded in as-built with that reason. |
| 29 | `facts_recorded_for_another_initiative_never_satisfy_this_gate` | Rewrite: no ledger facts exist any more; the equivalent is that a `check.py` result whose `id` is not this item's is refused (5.1 mismatch rule), and a gate for item B is never signed by a decision on item A (sign step 4 reads the entry for this item and H). |

New journeys in R6b (finding round 3): after the service takes back its own Approve (post-sign check failed) a new sign on the same H' posts one Approve; after a hand dismissal of the Approve the gate stops for a person (a notice is posted naming the dismisser), no later run signs that H' (including after a person's comment on the notice), and a push after the dismissal restarts at step 1 and signs the new head; two concurrent signs in one epoch post exactly one Approve; a sign process killed between the `signing` append and the read-back is resumed without a second Approve. Also: a returned-head case that also covers the process-restart resume (a sign resumed after a push restarts at step 1, with the `restarted` entry asserted); the gate-detection cases (a person's branch fails with "no single gate"); a prd gate sign with a drop (readiness folder) followed by the merge after the window; a threshold case (3.13) is unit only.

**R7 scope (finding 5).** Tests 19, 20 and 21 above are named in R7's scope: they exercise the 5.5 spec bullet "upstream entry names the meta repo from grounding `prd_source.repo`, that PR is merged into meta develop, and its SHA is the `head` in that PR's latest valid Approve attestation; re-checked at merge time". The R6b PR body adds a "Plan note for R7" section listing them, and the as-built rows for REQ-40 and REQ-63 carry the same list as "moved to R7".

**REQ rows.** REQ-63 is rewritten to the new rule: a merge into a governed branch is allowed only when `mandate/gate-decision` passes on the current head, and the check is the verdict over the pin; rungs, ledger decisions and L0 to L3 are removed from the row. REQ-121 is rewritten to what is live (the reviewers condition with the own-decider rule and the threshold refusal; `NonMergeDecisionService` deleted). Statuses follow what the journeys prove: `live-verified` only when the journey ran green, else `implemented`.

## 4. The 5.4 step 2 correction (KD, 8 Dec)

Applied to `docs/design/w2-rc7-agent-org.md` in the code commit (not in this note commit):

> 2. **Drop allow-list:** every `drop` entry must resolve under the paths of the contract's `close.drop` artifacts for this gate and for `promote` (...). No `..`, no absolute path, no symlink. `.github/workflows/`, `REVIEWERS` and `CODEOWNERS` are never dropped. A path under a blocking `REVIEWERS` line is dropped only when exactly one decider is bound to that path in `github.reviewers` and it is this gate's own decider (`reviewer_met_by: decider-attestation` then covers it with the gate's own attestation); a line with another decider, or none, protects its paths from the drop. An empty drop is allowed (H' = H).

R6a already implements this (PR #84, "Interpretation to confirm"); the correction makes the spec say it. Test: the existing R6a unit tests `test_a_blocking_path_needs_its_own_deciders_attestation` and the drop cases; R6b adds none.

## 5. Deletions, by when

R6b (orphaned by the above; nothing else reads them after it): `GateRule`, `GateIdType`, `reviewers_rules._GATE_CLASS` and `gate_class_of`, `HOLD_LABEL`, `GOVERNED_BRANCHES`, `CONTRACT_VERSION`, `Attestation` and `AttestationStamp` (old models), `signoff_rules`, `voiding_rules` (including the label code, replaced by `labels_after_signing`), `signoff_service`, `signoff_voiding_service`, `artifact_digest_reading`, `reviewers_service`, `reviewers_scope_service` (less `DECISION_STEP_PREFIX`, 3.10), the dead parts of `reviewers_rules` (`counts_as_reviewer`, `met_by_signing_app`, `missing_approvals`, agent decision keys, `holds_gate`, `decisions_to_record`, `hold_reason`), the dead parts of `gate_decision_rules`, `NonMergeDecisionService` and its models if nothing else imports them, `ReviewersProgramme`/`EnforcementProfileType` if nothing else does, and their unit tests. `digest_rules.py` keeps `file_digest` until R6c (3.10).

Not R6b, because something live still holds them:
- `PrdGateService` is read by `lane_service.py` (R4 owns it). R6b adapts its body as 3.12 says; its deletion, with the readiness rules, is R6c after R4 merges. If R4 has already merged when R6b reaches code, I delete it in R6b.
- `RoleCard`, `card_digest`, `role_service`, `role_models`: still used by the hire_a_role and assignment_watch journeys. The lead's decision on #86 (move those journeys to onboarding hires, then delete the card path) is R6c.
- `forge.yaml gates:` is read by `PrdGateService` through `GatePolicy` (`promoted`, `questions`); `drops_at` is no longer read at the gate after R6b. The key goes with `PrdGateService` in R6c.

## 6. Section 10 fail-closed rows: where each is tested

| Row (design 10) | Rule or code | Test |
|---|---|---|
| drop path outside the allow-list, `..`, symlink, protected path: stop | `drop_refusals` (R6a), sign step 3 | R6a unit tests; journey: a drop entry outside the allow-list is refused and nothing is committed |
| head not H', parent not H, H..H' not deletions under drop entries: stop | `drop_commit_refusals`, sign step 5 | R6a unit tests; journey: a head moved after the drop is refused |
| `attest.py` non-zero, record disagrees: stop | sign step 7, `attestation_differences`, fixed profile (3.9) | unit: parse, compare, `profile: github` fails; journey: an edited body fails `re-attest` |
| draft PR, decider is an author, `hold`: refuse to sign | `sign_refusals`, sign step 2, authors from 3.6 | R6a unit tests; unit for author set with a producer who is the decider; journey: draft refused, hold refused |
| push after the Approve: restart at step 1 | `resume_point` (3.4 step 0) and the revived-Approve bindings (3.7) | unit: `resume_point(entries, pr_head, pushes_since)` (same head and empty complete scan resumes; other head restarts; same head with a `head_ref_force_pushed` in the scan restarts, which is the returned head; incomplete scan restarts); unit: `gate-approve` fails without a sign entry or with a push event after the Approve or an incomplete timeline; journeys 15 to 18 and the resume case |
| gate-decision: Approve not from the gate App, re-attest differs, REVIEWERS not met at base, threshold above 1, diff outside scope, `hold`, bad upstream | `gate_decision_verdict`, fed by the reader | R6a unit tests plus threshold unit tests (3.13); journeys 2, 4, 14, 22 and the hold journey; bad upstream is R7 (tests 19 to 21) |
| two runs both advance the epoch, both see a push or both find a dismissal | once-keyed advance on (repo, PR, gate, the epoch it closes) | unit: two concurrent advances from epoch N yield one epoch N+1 and one `signing` key and one Approve; the loser joins and writes no second advance or notice; same for `restarted` and for `approve-dismissed`. Dismissal is final: unit, after `approve-dismissed`, `sign-abandoned` or interrupted-sign branch (iii) a sign on that H' is refused in every epoch, with any ledger content including a person's comment recorded after the notice; a closed H' returned to after a push is refused; a push after the dismissal gives `restarted` and the new head signs; (a) and (b) sign automatically. Journey: dismiss, notice asserted, a person comments, still no sign, push, new head signed |
| two signs, or a resumed sign, post a second or foreign Approve | once-key (repo, PR, gate, H', epoch) and the interrupted-sign rule (3.4 step 4) | unit (pure rule `sign_resume_action(entries, reviews)` over the epoch events: `restarted` and `approve-retracted` advance the epoch and allow a new key; `approve-dismissed` and `sign-abandoned` advance the epoch but the new epoch's key is still refused on the closed H' (assert the refusal explicitly); no event does not advance it); unit for each interrupted-sign branch: (i) one matching App Approve, entry completed with its id and nothing posted; (ii) none, one post; (iii) a differing digest, or two, stop and `sign-abandoned`, no post; (iv) an Approve by another login is never adopted; the entry is never completed with an Approve the App did not post; journeys: returned head re-signed on the same H', retract then re-sign, hand dismissal then no sign on that H' and then a push signs the new head, two concurrent signs in one epoch post one Approve, kill-and-resume |
| push scan anchored on GitHub time | `resume_point` anchor (3.4 step 0) | unit: an event with an id above the anchor id but a `created_at` equal to or before the anchor time still counts; a Mandate-clock value in the entry is ignored; an anchor before any Approve is the PR's `created_at` |
| no single gate for a PR | gate detection (3.8) | unit and journey |
| App lacks a permission: stop naming it | startup check (3.11) | unit for `startup_permission_problems`; forge journey for the live reading |
| `check.py` exit 2, non-JSON, mismatched fields; outcome not in outcomes; question with unknown kind; route back into write-prd | step runner | R4, not here |

## 7. What stays for R6c

`PrdGateService` and its deletion, the readiness rules and facts service, `digest_rules.file_digest`, the role-card path and the journey moves, `forge.yaml gates:`, the board (`board_plan.py`, Project 8, `sync_board` after merge) and the merge window restructure (R6b keeps the window where it is, now between sign and merge). The board and the window are not argued into R6b.

## 8. Collisions with R4 (step runner, lane_service, envelope)

- `lane_service.py` imports and holds `PrdGateService`. R6b does not edit `lane_service.py`; it keeps `PrdGateService`'s public surface so R4's file still compiles. If R4 changes how `lane_service` constructs or calls the gate driver, one of us has a merge conflict; I will merge develop in and adjust only `prd_gate_service.py` and DI wiring.
- `lane_service` and `prd_gate_service` both import `ReadinessRequirement` (via `gate_decision_check_service`) and the readiness facts service. R6b removes `ReadinessRequirement` from the check service; if `lane_service` imports it, that import breaks. Need the lead to tell the R4 builder: no new imports of `ReadinessRequirement`, `GateRule`, `GateIdType`, `signoff_models.GOVERNED_BRANCHES` in R4.
- `di/wiring.py` and `business_services_module.py` list services; both PRs touch them. Textual conflicts only.
- `tests/journeys/walk_the_pm_lane/assembly.py` builds `PrdGateService` and `GateRule`; R4 will also edit it. Conflict likely and mechanical.

## 9. Open questions

1. **The lock model (3.5).** Resolved as option (a) with an explicit field list and a contract match check; the challenger accepted the option, the field list is new. No question left.
2. **Accepted-risks quoting.** Sign-gate rule 11 requires the decision to quote each `accepted_risks` line verbatim. R6b stores the decider's decision entry and the quoted lines it was given; the mechanical containment check on the decision comment lands in R6c where the comment is read.
3. **A person's PR into a governed branch** fails as "no single gate" (3.8). Confirmed by the lead's decision on launchpad #140; housekeeping PRs by a person are out of scope for W2.
4. **Readiness files.** `readiness_facts_service` and `readiness_rules` stay if `lane_service` (R4) still imports them; R6b removes only what no file imports.
5. **Sandbox state.** The journeys assert the sandbox REVIEWERS and labels match the pin and stop if not (3.14); if they do not, R6b stops and reports rather than falling back.
6. **Ledger entry per evaluation.** Kept (the lead's decision): the full reason list goes in the ledger because the status description is 140 characters.
7. **REVIEWERS thresholds: decided by KD, 8 Dec.** A blocking line with `threshold` above 1 fails by name (3.13); the scope (lines the PR touches) is KD's confirmed decision.
8. **Test 28, the strict question log: decided by KD, 8 Dec: accept the pin (option B).** The test is deleted as an accepted lost protection; as-built records the reason (skill beats plan; `ask.py` writes the log; `check.py` judges).

## 10. Review findings of 6233606806, mapped

| Finding | Where addressed |
|---|---|
| 1 kept or moved code | 3.10, section 5 |
| 2 `--profile mandate` pinned and checked | 3.9, 3.1 re-run, 3.4 step 7 |
| 3 returned head, no reliance on GitHub dismissal, resume restarts, sandbox ruleset | 3.4 step 0, 3.7, section 6, 3.14 tests 15 to 18 |
| 4 every journey test | 3.14 table (29 rows), hold journey, deliberate change |
| 5 stale-upstream tests in R7 | 3.14 "R7 scope" |
| 6 decider, authors, `superseded_id` | 3.6 |
| 7 interim `PrdGateService` flow | 3.12 |
| 8 gate detection | 3.8 |
| 9 startup check | 3.11 |
| 10 journey plan and lock model | 3.14 (reviewers case, ADR journey dropped), 3.5, preconditions asserted |
| KD threshold decision | 3.13 |

## 11. Review 6233670429 (round 2), mapped

| Item | Where addressed |
|---|---|
| 1 `resume_point` takes the push scan; returned head restarts | 3.4 step 0, section 6 row "push after the Approve" |
| 2 push times from `created_at` of issue events, not commit dates; deleted, restored, reopened; unknown types fail closed; line 26 corrected | 3.7 binding 2, section 2 last sentence |
| 3 decision entry records `superseded_id` and the drop list; sign refuses on a difference | 3.6, 3.4 steps 2 and 4, 3.12 |
| 4 test 28 strict question log: KD accepted the pin, test deleted | 3.14 row 28, section 9 item 8 |
| 5 test 8 one entry per evaluation; once-key for concurrent signs; named condition `approve-revived` | 3.14 row 8, 3.4 step 4, 3.7 |
| Threshold scope (KD confirmed, 8 Dec) | 3.13, section 9 item 7 |

## 12. Review 6233718342 (round 3), mapped

| Item | Where addressed |
|---|---|
| 1 once-key with epoch; every event that advances it; re-sign on the same H'; concurrent signs in one epoch; after retraction (a hand dismissal is final, section 14) | 3.4 step 4 (epoch events a to d), 3.7 binding 1, 3.14 rows 8, 16, 18 and the new journeys, section 6 |
| 2 interrupted sign: find own Approve by digest and complete, else post once, never post twice, never adopt a foreign or differing one | 3.4 step 4 "Interrupted sign", section 6 |
| 3 step 0 anchored on a GitHub-timed point | 3.4 step 0, section 6 |
| Same class elsewhere: the read-only check never appends `approve-dismissed`; the decision entry stays valid across a restart only if `superseded_id` and the drop list still match (3.4 step 4) | 3.4 step 4 |

## 13. Review 6233747743 (round 4), mapped

| Item | Where addressed |
|---|---|
| 1 each epoch advance once-keyed on (repo, PR, gate, the epoch it closes); loser re-reads and joins; race test | 3.4 step 4 "Each advance is once-keyed", section 6 new row |
| 2 `approve-dismissed` and `sign-abandoned` stop for a person | superseded by round 5: dismissal is final, section 14 |
| Earlier findings not reopened | The revived-Approve bindings (3.7) read the current epoch only and are unchanged; interrupted-sign branches (i) to (iii) unchanged except (iii) now also stops for a person; `restarted` and `approve-retracted` stay automatic so the returned-head and self-retraction re-sign tests of round 3 stand; the check stays read-only |

## 14. Review 6233900080 (round 5), KD's decision

| Item | Where addressed |
|---|---|
| The person's go read any comment by a person as a go; KD: dismissal is final | 3.4 step 4 "A dismissal is final": after `approve-dismissed`, `sign-abandoned` or interrupted-sign branch (iii) Mandate never signs that H' again; no comment, go or ledger entry resumes it; the go mechanism, `human_state`/`record_human` as a go, and its tests are removed; only a new head (push, `restarted`, automatic) is signed |
| Statement that Mandate never overrides a person's dismissal | 3.4 step 4 and 3.14 journey list |
| Once-keyed advances and race tests kept | 3.4 step 4, section 6 |
| Threshold scope confirmed by KD | 3.13, section 9 item 7 |
