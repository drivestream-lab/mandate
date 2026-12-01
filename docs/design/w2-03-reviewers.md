# W2-03: REVIEWERS enforcement (design note)

Status: design only, no code. Trust-critical. Builds on W2-01 (merged). Contract: prayog-skills `v3.0.0-rc.1` (`39ed681`), sign-gate profile `mandate`: REVIEWERS enforced in full (blocking, advisory, thresholds). Format: Launchpad `v0.5.40-rc.1` `launchpad/v3/reviewers.py`.

## 1. Where it sits

One required check, `mandate/gate-decision`. REVIEWERS adds a second condition inside `GateDecisionCheckService._decide`, after the W2-01 signoff, digests, stale and recorded-no conditions and before labels are cleared and success is returned. There is no second status. All logic that can be pure is pure, in `src/engine/gates/reviewers_rules.py` (parse, refuse, match, decide); the service only reads and posts. The re-check after success (`_confirm_still_holds`) also re-runs the REVIEWERS decision, so a team change or a later review withdraws a success posted on the same head.

## 2. Reading REVIEWERS

- Always the file `REVIEWERS` at the repo root on `develop`, fetched by commit: resolve the tip of `develop` to a sha, read the blob at that sha. Never the PR head, never the merge result, never a branch the PR can change. For a PR into `main` it is still `develop` (the contract says develop). A change to REVIEWERS in the PR under review therefore takes effect only after it merges.
- The sha of `develop` and the blob sha are recorded in the ledger entries of section 7 and named in every failure reason, so a decision can be replayed.
- Missing file, not found, API error, empty file, non UTF-8, or more than 64 KiB: failure. A repo with a missing REVIEWERS is not "no reviewers". (An existing file with only advisory lines is valid and imposes nothing.)

## 3. Parsing (exact Launchpad format)

Each non comment, non blank line must fully match `PATH OWNER blocking|advisory [threshold=N]` (the Launchpad `ENTRY_RE`). One owner per line; several lines may repeat a path for several owners. Refusals, each failing the whole file with the line number:

- Any line that does not match; `threshold=0` or above 100; the same path and owner twice; the same path with both modes.
- Catch-all blocking: Launchpad rejects `*` only. Mandate also refuses any blocking pattern that matches every path (`*`, `**`, `/**`, `**/*`, `/*` is root files only and is allowed). Advisory catch-all is allowed (the sandbox files use it).
- Patterns outside the supported gitignore subset: `!`, `[...]`, backslash. Supported: leading `/` (anchored), trailing `/` (directory), `*` and `?` within one segment, `**`. Refusing is safer than guessing what a blocking line meant.
- Owners: only `@{org}/{team}` where `{org}` is the programme org of the repo (a team of another org is refused), or `@{login}`. Unbound portable owners (`@product-manager`, no org) are refused: a Launchpad template that was never bound is a misconfiguration, not a pass.
- `threshold` on an advisory line is accepted and ignored.

## 4. Matching changed paths

Changed paths come from the PR files API for the head (filename and, for renames, `previous_filename`; deleted files count). CODEOWNERS semantics: for each path the last matching line wins; the winning pattern string selects all lines with that same pattern string (its owners). Path with no match, or winning mode advisory: no requirement. If the listing is truncated (the API caps at 3000 files, or a page fails), the check fails closed on the conservative reading: every blocking pattern is treated as touched, so every blocking owner must be satisfied (open question 1). The path `REVIEWERS` itself is matched like any other path against develop's file (open question 2).

## 5. Satisfying a blocking pattern

For the winning pattern, the pattern is satisfied when at least one of its owner lines is satisfied (CODEOWNERS "any owner"; open question 3). An owner line is satisfied when `threshold` (default 1) distinct qualifying approvals exist for the current head. A qualifying approval is:

1. A review whose `commit_id` is the current head and whose latest state for that reviewer is `APPROVED` (a later `CHANGES_REQUESTED` or `DISMISSED` supersedes; one reviewer counts once across all lines).
2. By an account of kind `User` who is a member of the owner: for a team, `GET /orgs/{org}/teams/{slug}/members` (paginated, `role=all`, includes child teams); for `@login`, equality.
3. Not an author (section 6).
4. At L2 the signer is Mandate's App (kind `Bot`, never a team member, never counted by itself). It counts only through the ledger: the deciding role's decision recorded on this head whose holder login resolves, by programme holders, to a `User` who is a member of the owner. The App's Approve is the carrier, the holder is the decider. At L0 and L1 the person's own Approve is the review.
5. The same review may serve as the gate signoff and as the scoped approval.

Threshold meaning: the number of distinct people, not reviews. A threshold above the resolvable member count (minus authors) can never pass; the failure names it so it is read as a configuration fault, not waited on.

Advisory entries: the matching reviews are recorded (section 7) and never decide the check. An advisory `CHANGES_REQUESTED` records a no that does not hold (section 8).

## 6. The author never decides

The author set is the PR opener plus the login of the author and committer of every commit on the PR (commits API; a truncated listing fails closed, open question 4). Any approval by a login in that set is ignored for REVIEWERS, and the gate signer in that set fails the check with `author-is-decider` (the contract's profile `mandate` rule). Logins are compared case-insensitively; a Bot opener is in the set, so a bot opened PR excludes only the bot, which never counts anyway.

## 7. Ledger

Reuse W1's `record_decision_once` (one entry per holder, role and head; a changed verdict is a correction naming the earlier entry). Roles are namespaced: `reviewers blocking {pattern}` and `reviewers advisory {pattern}`. Each entry carries the reviewer, verdict (approve or no), pattern, owner, threshold, the develop sha and REVIEWERS blob sha, and the head. The check's pass or fail is not recorded again (the gate decision entry already is). Nothing is recorded when REVIEWERS could not be read: there is nothing true to record. Entries are written only on the recording path, never on the read-only re-check (`may_record` false), as in W2-01.

## 8. The hold label

- `hold` is derived and display only, like the gate labels. Mandate's App is the only applier. The check decides from the ledger, never from the label.
- A recorded blocking no: a `CHANGES_REQUESTED` review (or a W1 non merge `no` decision) by a person who is a member of a blocking owner of a touched pattern, or by the gate holder, is recorded on its head. Advisory no's, authors and non members record but never hold.
- While that reviewer's newest recorded decision on this PR across its heads is `no`, the check fails with the reviewer and pattern named, and `hold` is applied. A new head does not clear it (same rule as REQ-121 for linked decisions): the same reviewer must later approve, or withdraw (a recorded withdrawal through the W1 decision route). Then the next evaluation removes `hold` if no other blocking no remains.
- Downstream: the existing W1 `DecisionLink` already fails the next merge downstream of an artifact while its holder's newest decision is a no; REVIEWERS no's use it, so the hold reaches the next merge gate, not only this PR.
- A `hold` label with no recorded no behind it fails closed ("hold without a recorded no"); resolving it is removing the label. Removing the label while the no stands changes nothing.

## 9. Failure modes (all fail closed, reason names the cause)

REVIEWERS unreadable or invalid (section 2, 3); an owner that cannot be resolved (team 404, missing App permission, API error, rate limit, org mismatch); a pattern that needs a threshold larger than the people available; truncated files or commits; head moved while reading (compare the head again after reading, as `_confirm_still_holds` does); any unexpected exception once the head is known (the existing `failure_after_fault` path). A GitHub error is never read as "no reviewers" or "zero members". Unknown REVIEWERS syntax stops, never defaults (ER-09). No resolved result is cached across evaluations, so a removed team member stops counting at the next check.

## 10. Scope

The task lists `reviewers_rules.py`, `gate_decision_check_service.py` and two journeys. The code also needs: pydantic models for entries, reviewer findings and the REVIEWERS read (models belong in `src/models/reviewers_models.py`), new methods on the GitHub client Protocol (`read_file_at`, `list_changed_files`, `list_pull_commits`, `list_team_members`, `apply_label`/`remove_label` already exist) implemented in the existing infra GitHub client, the as-built rows, and a unit test file. Request: allow `src/models/reviewers_models.py`, the infra GitHub client and unit tests (open question 5).

## 11. Test plan

- Unit, pure (conditions not producible live): parser refusals (each in section 3), catch-all variants, last-match-wins and rename and deleted paths, threshold arithmetic, author exclusion, latest-review-wins, hold from the ledger view, truncation and unresolvable-team reasons.
- Journeys on mandate-sandbox (`tests/journeys/sign_a_gate`), run only when the lead gives a journey turn: (a) a change under `docs/prd/` fails until a platform-engineer member approves the head, passes after; a push after approval fails again; a PR that edits REVIEWERS to drop the requirement still fails (read from develop); an advisory path never blocks and its review is recorded. (b) a recorded no applies `hold` and fails the merge, a new head does not clear it, the same reviewer's later approve does and `hold` is removed.
- Journey need: a real `User` who is a member of `platform-engineer` and is not `nikd10x` or `0xbeefdead` (open question 6).

## 12. Open questions for the lead and challengers

1. Truncated changed-file list: proposed that every blocking owner must approve (conservative). Alternative: fail permanently.
2. A PR that edits `REVIEWERS` or `CODEOWNERS`: proposed to match as any path against develop's file. The sandbox files have no blocking entry for them, so such a change needs only the gate. Alternative: always require every blocking owner for a change to REVIEWERS.
3. Several owner lines on one pattern: any one suffices (CODEOWNERS), alternative all.
4. A PR with more than 250 commits (a wave PR) cannot list authors; proposed fail closed, wave PR then needs the author set from a bounded source.
5. Scope widening in section 10.
6. The sandbox has no non-KD human team member. Options: KD adds a machine `User` to `platform-engineer` for journeys (recommended); or journeys use a L2 hired decider whose programme holder login is such a user. The swarm will not use a person's account.

## 13. Decisions after review

Both design reviews of PR 53 (first and second) and the lead's decisions follow. Where this section and sections 1 to 12 differ, this section wins; section 12 is closed by it.

1. **Precedence.** For a path, the winning line is the last matching blocking line only. Advisory lines are matched separately, recorded and never override a blocking line (the sandbox files end with an advisory `*`). A unit test uses the sandbox file verbatim.
2. **What "every blocking owner" means.** Normally, per changed path, the last matching blocking line (that exact line, not other lines with the same pattern), satisfied by any one of its owners (a line has one owner in this format). In the fail-safe cases, every blocking line in develop's file must be satisfied, each at its threshold. The fail-safe cases are: the changed-file listing may be incomplete, and the change touches `REVIEWERS`, `CODEOWNERS`, `.github/CODEOWNERS` or `docs/CODEOWNERS` (case-insensitive, filename and previous filename). If develop's file has no blocking line the rule is vacuously true. A wave PR (develop into main) has more than 250 commits and so always falls in the fail-safe case and cannot clear a blocking path unless its authors are listed completely; that is a stated consequence.
3. **Truncation and paging.** The listed file count must equal the pull request's `changed_files` and be below 3000, else the listing is incomplete. Reviews are paged to exhaustion by the existing reader; team members are paged to exhaustion and more than 50 pages is an error; any unreadable page raises and fails the check.
4. **Agent path.** An agent decision counts only when all hold, each with a negative unit test: the gate is at L2; the entry is the agent's own `approve`, recorded by the agent through the sealed route (the check never writes it) on one ledger key that fixes programme, repository, pull request, head, gate and pattern; the agent is currently hired into that role on that programme (`RoleService.assignments` replay at check time, so a revoked hire stops counting); the card its hire was decided on (exact digest) holds the gate class; the role-to-team binding is the caller's `ReviewersScope.role_teams`, which the caller reads from the harness config (`delivery_roles`) at the programme's pinned meta commit, never from the PR; two roles on one team is refused; the owner is a team; each agent counts once; agents and people are distinct deciders; Mandate's App never counts. The scope is supplied by the caller; until the runner passes one, only the person path is live (as-built row).
5. **Author never decides.** By identity, not carrier login: the PR opener, each commit author and committer and each `Co-authored-by` trailer (compared by account id; a trailer must be an `ID+login@users.noreply.github.com` address), plus the role agents the caller names as producers. The deciding holder must not be in it: a gate signer who is a person by account id, or the deciding role's agent by id (`author-is-decider`). App carriers (Bot accounts) are excluded from both sides. The check runs only under the `mandate` profile (the repo's pin), never reading a profile from the attestation body. The pusher of each push is not in the set (residual).
6. **Author source.** The PR commits listing, which stops at 250; a listing shorter than the pull request's commit count, a commit author or committer with no resolvable non-App account, or a non-noreply trailer is `unresolved` and fails any blocking path closed.
7. **Review state.** Only APPROVED, CHANGES_REQUESTED and DISMISSED count, ordered by review id, latest per account id wins; a later CHANGES_REQUESTED on any commit cancels the approval; COMMENTED and PENDING never count; only `User` accounts with an id count for the person path. A ghost reviewer makes the existing review reader refuse the pull request, so it fails the check (stricter than ignoring it).
8. **REVIEWERS edited by the PR.** The PR head's file is also parsed, for validation only; an invalid result fails the gate. Recovery from an invalid file on develop: the repair PR is read against develop's (invalid) file and so fails; KD resolves through the recorded bypass actor, as for any unguarded merge, and the sweep records it.
9. **Parsing.** ASCII bytes only, no BOM, no control character (tab and a bare CR included; CRLF is allowed), split on LF, at most 64 KiB; the file must be a regular file (a symlink, directory or submodule is refused). A file Launchpad produced with a tab separator therefore fails here, closed. Supported patterns: letters, digits, `. _ - / * ?`, leading `/` anchors, a slash inside anchors, otherwise any depth, trailing `/` names directories only, a named directory covers everything below it, `*` and `?` stop at `/`, `**` only as a whole segment; `!`, `[ ]`, backslash and `**` inside a segment are refused. Matching is NFC and case-insensitive (fail-closed direction, case-sensitive in GitHub), and over-matches GitHub in one place: `docs/*` also covers files below a matched directory. The golden table is in `test_reviewers_paths_match_like_codeowners.py`. Catch-all blocking is detected by probing a path set (root file, dotfile, dotted names, depth 1 to 6); `*/`, `**/` and `.*` match no root file and are allowed. A path with whitespace cannot be named; its parent directory covers it.
10. **Freshness.** Recorded: develop sha and REVIEWERS blob sha in every failure reason; team ids are read (and a team answering under another slug is an error) but not yet stored in the ledger. develop's tip is read before and after the file and a difference fails. Merge control: at L2 and L3 `MergeService.settle` runs the check, now including REVIEWERS, on the pinned head immediately before `merge_pull`; the check re-reads everything, which is stronger than comparing recorded shas. At L0 and L1 the person merges on the runner's status and `recheck_open_gates` is the only re-evaluation; it is not yet scheduled (dependency for the lead). Child-team members count for the parent. A 403 or 404 fails with GitHub's status and path in the reason.
11. **Recorded no.** Mandate records a CHANGES_REQUESTED as a `no` (and a later APPROVED as `approve`) whenever it sees it, in the check or the recheck (the sweep is not wired for this). Only that reviewer's later APPROVED, their recorded `withdrawn`, clears it; a dismissal by someone else does not. A reviewer who has left the owning team no longer counts, so their no no longer holds. Residual: a no dismissed before Mandate ever saw it is never recorded. The hold label is applied and removed by Mandate; the ledger decides; a hold with no recorded no behind it fails.
12. **Ledger.** The holder of a non-holder reviewer's entry is `github:{account id}`; the role is `reviewers:{mode}:{16 hex of the pattern and owner}`, bounded and distinct from any hired role; the target is `reviewers:{repo}#{pr}` across heads. Each entry cites the review id. A refusal by the ledger fails the check (nothing is skipped).
13. **Scope.** Widened as allowed: `reviewers_models.py`, client methods on the GitHub service, `PullReview.reviewer_id`, the `MergeService` pass-through, unit tests, as-built rows.

## 14. Decisions after the second review round

1. **Fail closed in production.** `GateDecisionCheckService` takes an optional `ReviewersService` and an `EnforcementProfileType` (default `mandate`, not injected). Production DI always builds it with the service. Without the service under the mandate profile the check posts failure ("REVIEWERS cannot be enforced"); only the `github` profile, used by direct test constructions that are not about REVIEWERS, passes. Existing constructions in `tests/journeys/sign_a_gate/support.py` (when no service is given) and `tests/verify/verify_walking_skeleton.py` therefore name the `github` profile: both are protected paths and are listed in the PR.
2. **No release route.** A recorded no clears only by that reviewer's later APPROVED or recorded `withdrawn`. For an agent the standing word is one ledger key per programme, repository, pull request, gate and pattern, across heads; its newest choice `no` holds, any other choice clears. The "role binding is ambiguous" refusal is now a duplicate key in the harness file (the plain YAML reader refuses it), because several roles may share a team; what stops a wrong role counting is that its card, at the digest its hire was decided on, must hold the gate's class.
3. **Agent path wired.** The caller passes a `ReviewersProgramme` (meta repo, pinned meta commit, programme slug, work item id, hire holders); the check, inside its failure handling, builds the scope: `delivery_roles` from `config/harness-{org}.yaml` at that commit (org from `config/programme.yaml`), cards from `config/roles/{role}.yaml` at that commit (a role with no card file has none; any other fault fails the check), holders as given, producing agents from the ledger (`step-assignment` entries of the work item) and the work item's artifact authors, all through the production `RepositoryAccess`. The gate class comes from the gate (prd intent, spec design, wave, release and rollout verification, closure housekeeping). `WalkingSkeletonRunnerService` passes the work item's optional `programme`.
4. **Team ids.** Every entry Mandate records for a team owner's reviewer cites `team {id} {slug}` and the digest of the member ids, beside the review id.
5. **Journeys.** `test_reviewers_blocking_path_needs_its_reviewer.py` and `test_hold_label_fails_the_next_merge.py` run on the sandbox as gate journeys: hired agents record their own decisions through the real ledger (the sealed route is the W1 and W2-04 machinery that produced the hires; the journeys write the approve and no entries the way an agent would, as the agent's own actor), the cards are committed on a branch of the sandbox meta repository and its commit is the pin. A person's positive approval stays unit-tested because no usable human account exists.
