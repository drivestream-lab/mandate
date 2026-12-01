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
