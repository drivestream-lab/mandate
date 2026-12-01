# W2-01: signoff on contract v3 (design note)

Status: design only, no code. Contract: prayog-skills `v3.0.0-rc.1` (the tag, never HEAD). Trust-critical.

## 1. Approach

Replace Mandate's own attestation shape with the contract's `records.attestation`, read from the Approve review body, and move gate labels to `{gate}/approved|revised|stale`. The check stays pure (`signoff_rules`, `voiding_rules`, new `digest_rules`); IO stays in the runner and `attestation_service`. Nothing is defaulted: every unknown or missing thing is a refusal that names the field.

## 2. The attestation model (`signoff_models.py`)

`Attestation` becomes the v3 record, frozen, `extra="forbid"`, strict types (no coercion of `"12"` to 12, no bool as int):

- `initiative`, `gate`, `repo` (`owner/name`), `pull-request` (int > 0), `head` (40 lowercase hex), `artifact-paths` (non-empty, unique), `digests` (map path to lowercase hex SHA-256), `upstream-heads` (list of `{repo, pull-request, head}`, may be empty), `stamp`.
- `Stamp`: exactly the eight fields (contract-version, skill, skill-version, profile, kind, repo, role, model), all strict non-blank strings. Mandate refuses `contract-version != "3"` (ER-09: unknown means stop, no fallback) and `stamp.repo != repo`. It does not judge `role`, `model` or `skill-version` beyond non-blank; the signer is bound by the holder check, not by what the stamp claims.
- Python names stay snake_case with hyphenated aliases; `populate_by_name=False`, so a snake_case body is refused as an unknown key. `digests` keys must equal `artifact-paths` as a set; any difference is refused.
- The body must be one YAML mapping whose only key is `attestation`. Parsing uses a loader that refuses duplicate keys and anchors/aliases (`safe_load` silently keeps the last duplicate, which would let a body show two values). A `contract-version: 3` written as an int is refused, not normalised; the sign-gate skill quotes it.
- Missing or extra field: refusal text lists each offending dotted path (`attestation.stamp.model`, `attestation.upstream_heads`), as the current code does.

## 3. Gate id, GateRule and labels

`GateRule.label` (a label name) is replaced by `gate: GateIdType`, a `StrEnum` of the contract's six merge gates (prd, spec, wave, release, rollout, closure). Labels are derived, not stored: `approved_label = f"{gate}/approved"`, `revised_label = f"{gate}/revised"`, `stale_label = f"{gate}/stale"`. The `revised_label`/`stale_label` overrides, `-lgtm` suffix logic, `WAVE_GATE_LABEL` and `_stem` are deleted. `is_wave` is `gate is wave`.

`attestation.gate` must equal `rule.gate` (the id, not a label). The check needs the label `{gate}/approved` on the PR, as today. A gate id outside the six fails model validation, so an unknown gate fails closed. `rollout` is accepted as a gate id (the contract lists it); whether Mandate has a rule for it is not this task.

Ledger roles that were keyed on `rule.label` (`"{label} revised"`, `"{label} attestation"`, merge decision role) are keyed on `rule.gate` instead, so they are stable if a label is ever renamed. Runner: PRD uses `prd`, wave uses `wave`; the wave evidence spec map is keyed by gate id.

## 4. Digests (`digest_rules.py`, pure)

Input: the commit's tree as `{path: (mode, blob bytes provider)}` already produced by `attestation_service.tree_blobs/blob` (GitHub Git Data API at the attested commit sha). Content is read from the commit's tree only; no working tree, no checkout, no filesystem read, no branch name.

- File digest: `sha256(blob bytes).hexdigest()`. A blob that is not valid UTF-8 is refused (contract: text-encoding utf-8); bytes are hashed as stored, never re-encoded or newline-normalised.
- Directory digest: every blob whose path starts with `dir/`, as `"{repo-root path} {file-digest}"`, sorted by path (code point order, equal to UTF-8 byte order), joined with `\n`, one trailing `\n`, then SHA-256 hex. A path is a directory when it is not a blob and has blob descendants.
- Refused with the path named: empty or absolute path, `..` or `.` segments, backslash, trailing `/`, duplicate path, path absent from the tree, empty directory, symlink (mode 120000) or submodule (160000) anywhere under a digested path, truncated tree listing (already raises).
- The contract worked example (`tests/fixtures/attestation-digest`, `hello.txt` = `hello\n`, `nested/world.txt` = `world\n`) must give `53b59f46...53cb`; I confirmed locally that this algorithm yields it. The unit test embeds the two files' bytes and the expected hex.

Where digests are verified: unchanged from W1. The pure signoff check validates shape and binding (head, gate, repo, PR, digest map keys). The runner recomputes the artifact digests from the commit tree when it builds an attestation and when it checks the PRD against the wave (`_wave_spec`); a mismatch raises. I do not add a new IO call to the pure check.

## 5. W1 guarantees on v3

- Edited Approve never counts: unchanged `edited` flag path (`edited_approves`, pinned body digest of the exact body text). The body digest is over body bytes, so it is independent of attestation format.
- Voided Approve never counts, no revival: `voided_review_ids` and the ledger-over-labels rule are untouched; only role keys change (sec. 3). A void recorded for a review id keeps that review dead even if the head returns.
- Upstream heads attested: `attested_upstream_heads` reads `upstream-heads`; `changed_upstreams` and `stale_approves_on_head` treat an unlisted or different head as stale; an unreadable body is stale (fail closed).
- L0 refuses an App signer: `reviewer_kind` check unchanged and ordered before the signoff is returned.
- Label + attested Approve + ready all required, and base branch equals the rule's branch: unchanged; only the label string differs. A v2 label name on a PR counts for nothing.
- Holder, head, repo, PR binding: unchanged, plus the stamp check above.

## 6. Failure modes (all fail closed, reason names the cause)

Unreadable YAML, duplicate key, alias, non-mapping, extra top-level key, missing key, extra key at any level, wrong type, `contract-version` not `"3"`, stamp repo mismatch, gate not equal to the rule's gate, digest map not matching artifact paths, bad SHA, upstream item missing a field. Digest IO: path missing, tree truncated, blob not UTF-8, symlink, submodule: the runner raises, no signoff is applied. Several Approves on a head: each is read, the first problem is reported only when none matches (as today); a malformed one never masks a valid holder Approve and never counts itself.

## 7. Ledger impact

No schema, migration or evidence-kind change. The deciding role's decision still stores the attestation as JSON evidence with a SHA-256 digest of that text; new records store the v3 form (hyphenated keys, `model_dump(by_alias=True)`), and the Approve body written by `attestation_body` is the YAML of the same. Existing W1 entries stay readable: ledger rows are append-only and never rewritten. `decided_attestation` tries the v3 model, then a frozen read-only `LegacyAttestation` (the W1 shape) only to produce the reason "decided on contract v2; decide again on v3". A legacy attestation can never be returned as something to apply or count. Legacy role strings (`impact-map-lgtm revised` and so on) are simply never queried by v3 rules, so no old void or pin can leak onto a v3 head.

## 8. Test plan

Unit (pure functions only, ADR-017): `test_v3_attestation_is_read_from_the_approve_body` (valid body; each missing field named; each extra key at top, stamp, upstream item; snake_case keys; int contract-version; duplicate key; alias; wrong gate id; map keys differing from paths; stamp repo mismatch; label derivation for all six gates; a v2 label never satisfies the gate) and `test_folder_digest_matches_the_contract_example` (53b59f46...; order independence; file digest; directory of one file differs from the file digest; the refusal list in sec. 4). Existing W1 unit tests (`test_signoff_needs_label_attested_approve_and_ready_from_a_holder`, `test_voiding_rules_read_the_ledger_not_the_labels`, gate decision tests) are updated to the new shape and keep every case. Proof: `make journeys -- tests/journeys/sign_a_gate tests/journeys/work_changes_after_approval tests/journeys/release_a_wave` against mandate-sandbox on v3, with `make check` and `make test`.

## 9. Scope questions for the lead

1. `Attestation` is also used by `src/engine/gates/merge_rules.py` (`attestation_body`, `merge_decision_record`, `decided_attestation`), `src/business_services/release/merge_service.py` and existing unit tests; none is in the task's file list. Emitting hyphenated YAML and the legacy fallback require a small edit in `merge_rules.py` (and test updates). I plan to include them as the minimum needed; say if this should be split.
2. Should Mandate bind `stamp.role` to the gate's decider and `stamp.skill` to `sign-gate`? The contract defines them as the signer's claim; I propose recording them but not judging them (ER-04), unless the challengers want a check.

## 10. Decisions after review

The lead's decisions on both design reviews. They override sections 2 to 9 where they differ.

Must fix (fail-open):
1. Repo identity is owner/name everywhere. The snapshot carries the programme's `owner` (read from the App's settings by the client); `PullRequestRef.qualified(owner)` and `key(owner)` give the case-folded `owner/name` and `owner/name#n`. Attestation `repo`, `stamp.repo` and `upstream-heads[].repo` are compared as owner/name, case-insensitively, both sides normalised. An upstream pull request is in the programme's org (the downstream's owner).
2. Digests are verified at the gate. The gate-decision service recomputes every attested digest from the commit tree at the attested head, one directory listing at a time (a cut-off listing raises), before it records a signoff or can post success. The pure `digest_mismatch` takes the recomputed digests as input.
3. `GateRule.artifact_paths` carries the paths the gate covers; the attestation must name exactly that set. W2-02 will feed them from the contract; for now they come from the rule configuration (the skeleton: the PRD path, the wave paths).
4. A gate whose contract entry has an upstream (spec, wave, release, rollout) needs a non-empty `upstream-heads` and at least one linked upstream pull request; an empty list or a repeated `(repo, pull-request)` is refused.
5. Evidence is required for wave and for release (`GateRule.needs_evidence`); `wave_without_evidence` names the gate.
6. Ledger roles are namespaced: `signoff:{gate}`, `void:{gate}:revised`, `void:{gate}:stale`, `edit:{gate}`, `pin:{gate}`, `merge:{gate} {repo}#{n}`. No decision role (`{class} decision {uuid}`) can equal them (tested). Void and edit lookups also read the old label-keyed role strings, which live only in `voiding_rules.legacy_labels`, so no earlier void is hidden and no Approve revives (tested).
7. `gate_decision_rules` names a gate only by `{gate}/approved`; revised, stale, hold and any v2 label are never read as a gate label (tested).
8. At L2 and L3 the stamp Mandate writes is the deciding role's own: `DecidingRoleCall` gains an optional `stamp` (role, skill, skill-version, profile, kind, model). A call without one signs nothing ("Mandate does not write one"); `contract-version` and `repo` are the two values Mandate knows. `call_digest` leaves out a missing stamp, so earlier sealed calls keep their digests. `merge_decision_record` takes `model_version` from the stamp.

Relaxed to the contract:
9. A file digest is the SHA-256 of the stored bytes; there is no UTF-8 requirement on content. Paths must be UTF-8 text with no control character and no empty, `.` or `..` segment, and compare as exact bytes (no case folding, no normalisation).
10. One trailing `/` names a directory; the attestation and the digests map keep it as written.
11. The contract's non-file artifacts (`pull-request`, `mandate-verify-bundle`, `github-deployment`) are refused with "non-file artifact not supported until W3". Symlinks and submodules stay refused: stricter than the contract, for safety.
12. The body is read with a loader in which every scalar is text and is typed afterwards: an unquoted `contract-version: 3` is accepted as "3", `skill-version` and `model` are text, `head` must be 40 lowercase hex, `pull-request` a positive whole number.
13. The body is the whole Approve body as YAML, or exactly one fenced `yaml` block with only whitespace around it. Anything else is refused, as are duplicate keys, anchors, aliases, tags and several documents (stricter than the contract on purpose).

Other:
14. `outline` is refused with its own reason (advisory, not a merge gate). The ledger copy and the Approve body are written with `by_alias=True` and round-trip (tested). A decision recorded before v3 (snake_case keys) is read only to say "decide again on v3"; there is no `LegacyAttestation` model.
15. Scope: all files that carry the label or the attestation are in this PR (gate_decision_rules, gate_decision_check_service, signoff_service, signoff_voiding_service, merge_service, merge_rules, gate_models, gate_opening_service needs no change). `stamp.role`, `stamp.skill` and `stamp.profile` are recorded and not judged.
16. Tests named by the reviewers are in the PR: binary content, owner/name repo, int contract-version, trailing-slash path, void under the old role, `prd/stale` without `prd/approved`, duplicate upstream, empty upstream at spec, release without evidence, and a wrong digest refused at the check (live, in the sign-a-gate journeys).

Protected paths touched, as the journeys and the verify flow construct gates and attestations: `tests/journeys/**` (v3 gates, labels, roles, real digests, a new `tests/journeys/v3_signoff.py`) and `tests/verify/verify_walking_skeleton.py`.

## 11. Fix round 1 (after the code reviews on 87eb811)

- Digests are recomputed for whichever signoff is about to be recorded, at the top of the signoff loop, so a replacement holder's Approve after a stale void is verified too (live journey: holder A stale, holder B with a wrong digest, no success).
- A body that cannot be read is refused for that one Approve and never raises: a non-text key (`? [a]`) is a refusal and every parse failure is caught, so a stray Approve from any account cannot block a valid holder's signoff (unit tests, including a junk Approve from a non-holder next to a valid one).
- A directory written without a trailing slash is read as a folder when the commit holds a tree there (the contract's own worked example writes it so); a trailing slash on something that is not a directory is refused; a file is never read as a folder (`digest_rules.directory_problem`, tested). The attested paths must still equal the gate's paths exactly.
- Evidence repositories compare as owner/name without case. The L0 refusal probe stamp claims role `l0-refusal-probe`, not the deciding role.
- The v2 label names W1 used (impact-map-lgtm, spec-lgtm, wave-accepted) are spelled whole in one constant, `voiding_rules.LEGACY_LABELS`, and only for reading old void and edit records; the other gates never had a v2 label. A test allows exactly those three names, only inside that constant.
- Decision 8 is tested: `merge_rules.attestation_stamp` gives the reason when a call has no stamp (the runner stops on it), and the digest of an unstamped call equals its value before the stamp existed.

## 12. The sweep journey merges as mandate-lab

The sandbox rulesets (`sdd-governed`) now have mandate-lab (App 5832212) as their only bypass actor, so the sweep journey can play the admin override the sweep exists to catch. `scripts/swarm/app_token.sh lab` mints its token from `~/.mandate/secrets/lab/` only (never `build/`), finds the drivestream-lab installation through the App JWT (it must be exactly one), and scopes the token to the two sandbox repositories. The token goes to `MANDATE_JOURNEY_BYPASS_TOKEN`, read by one fixture (`bypass_token`, release_a_wave) that fails the run when it is missing, and used only by the sweep journey's unguarded merges through `SandboxPull.author_merges(sha, token)`. The named emergency login in that journey is `mandate-lab[bot]`. Every other journey keeps proving merges are blocked.
