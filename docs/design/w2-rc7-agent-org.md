# Design note: the agent delivery org on rc.7 (W2)

Status: revised after one challenger review (21 findings) and KD's decisions, 7 Dec 2026. For KD.
Initiative INIT-MANDATE-001, wave W2. Pin: prayog-skills `v3.0.0-rc.7` (`7a1dd09`), launchpad `v0.5.40-rc.7`.
Pin paths below are relative to the pinned prayog-skills tree.

## 1. Goal

Mandate replaces a human delivery team with agent team members, hired per programme. Each member works as a person in that job would: it knows its job, uses the pinned skills, talks to teammates on the work, decides what it owns, and escalates what it cannot settle to its superior, until the org's ceiling brings in a person. The org grows by hiring, not by code.

W2 proves the walk is possible and interactive: a brief in Paperclip becomes an outline, a PRD merged into `mandate-sandbox-meta` develop, and a spec merged into `mandate-sandbox-svc` develop, with members asking and answering each other on Paperclip issues. Paper quality, prompts and models are polish for later (KD).

## 2. How Mandate uses the pin

The product is the org (members, personas, policy, Mandate). prayog-skills is the org's toolkit, leveraged, not relied on (KD, 7 Dec 2026): skills are the members' playbook, the scripts are ready-made judges, the YAML is the map of the walk. Where the pin is silent, awkward or blocking, Mandate decides and builds its own as a declared override; upstream issues are optional contributions, never blockers.

1. **The "person walking" in the skills is us.** Where the pin stops for a person (`dispatch: manual` on 12 of 15 dispatch points; `authorization: explicit` on `prd-pr-action`), `policy/delivery-authority.yaml` says which member takes the call.
2. **Skills are used, not obeyed blindly.** Members follow `SKILL.md` ("Agents: read this file and follow it", every skill, lines 12 to 16). Where Mandate departs from a skill on purpose, it is a **declared override** in the policy file, recorded in the ledger each time it applies, and listed in section 7.
3. **Mandate judges no content.** Where a pin script fits (`check.py`, `attest.py`, `board_plan.py`), Mandate uses it, run with `python3 -I` in the desk, rather than rebuilding it. Where none fits, Mandate's own typed rules decide (section 7).
4. **No pin value in `src/`.** Nodes, kinds, gates, roles, paths, labels, outcomes and protected paths are read from `delivery-contract.yaml` and `workflow.yaml`; the baseline stays at zero. This protects the org when the toolkit changes; unknown input stops (ER-09).

## 3. The org

### 3.1 The persona is the agent

A member is its persona file: a job description plus how the job is done. Mandate reads only the frontmatter; the prose is for the agent.

```yaml
---
title: Senior Product Manager
discipline: product
level: senior
role: product-manager        # contract role: lanes, decision kinds
stance: owner                # builder | judge | owner | decider | coordinator
reports_to: delivery-coordinator
model: claude-opus-5-5       # Haiku, Sonnet or Opus (KD, 7 Dec 2026)
version: 0.1.0
---
## Who you are / Your work / What to do / How to do it / Decisions you own /
## Working with others / When you are stuck / When a person steps in / Never / Changelog
```

`personas/shared/team-practice.md` is appended to every member. The catalogue becomes a hiring list (which personas, which repo). Role cards are derived from frontmatter plus the contract.

| Stance | Does | Source |
|---|---|---|
| builder | runs the lane's writing skills | `lanes.<lane>.skills` |
| judge | runs the lane's judge skill in a fresh context, never on its own work | `lanes.<lane>.judge`; review-spec line 18 |
| owner | answers the decision kinds its role owns | `decision_kinds.<kind>.owner` |
| decider | signs its gate; never the author | `merge_gates.<gate>.decider`; sign-gate NON-NEGOTIABLE 3, 8 |
| coordinator | assigns work, operational calls on failed runs | policy `coordinator` |

### 3.2 W2 hires (ten)

| Member | Role, stance | Skills | Owns, asks | Reports to | Model |
|---|---|---|---|---|---|
| Delivery Coordinator | coordinator | none | `coordinator.decides` | board | Haiku |
| Head of Product | intent-decider | `sign-gate` | outline decision, prd gate | DC | Haiku |
| Senior PM | product-manager, owner | none | pm kinds (contract.yaml:179-190); authorises `prd-pr-action` | DC | Opus |
| Product Manager | product-manager, builder | `write-outline`, `write-prd` | asks the Senior PM | Senior PM | Sonnet |
| Product Reviewer | product-manager, judge | `run-readiness` | asks the Senior PM | Senior PM | Opus |
| Architect | design-decider | `sign-gate` | spec gate | DC | Haiku |
| Tech Lead | tech-lead, owner | none | spec kinds (contract.yaml:189-197) | DC | Opus |
| Engineer | tech-lead, builder | `ground-prd`, `write-spec` | asks the Tech Lead, and the Senior PM for product items (ground-prd steps 6 to 8) | Tech Lead | Sonnet |
| Quality Engineer | quality-engineer, builder | `write-tests` | none in the spec lane | Tech Lead | Sonnet |
| Spec Reviewer | tech-lead, judge | `review-spec` | asks the Tech Lead | Tech Lead | Opus |

Ground-prd `route: domain` items (contract.yaml:249) need a business owner no W2 hire is: they go to a person (person floor).

The persona library also holds, unhired in W2: Software Engineer, Code Reviewer, Platform Engineer, SRE, Security Engineer, Release Manager, Housekeeping decider. They are hired when the pin can check their lanes.

### 3.3 Escalation ladder and the org ceiling

1. The member tries, within its skill and policy.
2. A question it does not own goes to the owner of its kind, on the issue thread (5.2).
3. Review rounds run to the node's `loop.max-rounds` (5 on `run-readiness` and `review-spec`, workflow.yaml:542, 633) plus one extension. At the cap the judge asks the loop's owner the escalation question (`references/escalation.md`: accept, extend once, upstream, stop; recommendation from facts). **Declared override (KD decision 1):** the pin says a capped loop "waits for its owner in person" (`question-message.md:134-136`); Mandate's owner agent (Senior PM, Tech Lead) answers it instead, recorded as an override, and raised upstream.
4. `upstream` restarts the round count (escalation.md:37), so each loop gets one upstream; a second counts against the DC's `max_calls_per_item`.
5. The DC takes operational calls on failed runs (`coordinator.decides: [rerun, back]`, `max_calls_per_item: 3`).
6. **Ceiling: a person is brought in only when** an owner chooses `stop`; a loop reaches its cap again after its extension; the upstream budget and the DC's calls are used up; a `route: domain` item comes up; or a `person_floor` item comes up.

A person may step in anywhere (comment, answer, `hold`, ask the DC to push the branch, push a fix from Cursor). Members honour it at once, and Mandate re-checks with the same scripts.

## 4. The walk on rc.7

Branch `{kind}/{id}` (`branches.work`). Desks: the node's `profile` picks the desk (`meta-pm` for the pm lane, `app` for the spec lane). The svc desk has a meta clone beside it on develop at or after the merged PRD, and `.harness/profile.yaml`, because `spec_gate.py:56-64` and `tree_at` (`prayog_manifest.py:542-564`) read `../<meta>/docs/prd/{id}.md`, and `ground_lint` reads the profile.

| # | Node | Who | Judged by | Routes |
|---|---|---|---|---|
| 1 | (initiative) | DC opens the initiative issue, assigns | none | |
| 2 | `write-outline` | Product Manager; asks the Senior PM | `check.py write-outline` | pass, needs-input and failed stop |
| 3 | `outline` (advisory gate) | Head of Product reviews on the thread | Mandate's outline decision (5.6) | pass or skipped to write-prd |
| 4 | `write-prd` | Product Manager | `check.py write-prd` | pass to run-readiness, findings to itself, promoted to prd-pr-action |
| 5 | `run-readiness` | Product Reviewer; asks the Senior PM (promote, red-team-skip and the escalation questions too) | `check.py run-readiness` | needs-input, reshape (to write-outline), findings, pass (incl. draft-rival) per workflow.yaml:543-548 |
| 6 | `prd-pr-action` | Senior PM authorises on the thread (KD decision 2); forge App opens the ready PR | open-pr NN1 to 5 | pass to prd |
| 7 | `prd` | Head of Product decides; Mandate drops, attests, merges | `check.py prd`, `attest.py prd` (5.4) | pass to ground-prd |
| 8 | `ground-prd` | Engineer; asks the Tech Lead and Senior PM | `check.py ground-prd` | out to stop, findings to write-prd (stop, see below), needs-input loops |
| 9 | `write-spec` | Engineer; asks the Tech Lead | `check.py write-spec` | |
| 10 | `write-tests` | Quality Engineer | `check.py write-tests` | |
| 11 | `review-spec` | Spec Reviewer; asks the Tech Lead; cap as in 3.3 | `check.py review-spec` | findings to write-spec, product to write-prd (stop), pass |
| 12 | `spec-pr-action` | forge App opens the ready PR, comment from `review.md` (`authorization: automated`) | open-pr | pass to spec |
| 13 | `spec` | Architect decides; Mandate drops, attests with `--upstream`, merges | `check.py spec`, `attest.py spec` | pass ends W2 |

The likely W2 PM path: one candidate, readiness, red team skipped, promote question, promote.

**Stops with a person in W2:** any route back into `write-prd` after the prd gate merged (ground-prd `findings`, review-spec `product`, revise-live). The prd gate would refuse it (readiness was dropped) and its PR would be a non-gate PR into develop (launchpad #140).

Wave, release, rollout and closure have no validator in rc.7 (`attest.py` `KEEP` has only prd and spec). W2 ends at step 13.

## 5. Mechanisms

### 5.1 Step runner

When a member's turn ends, Mandate first classifies it:

- **Question turn:** the last comment carries a `**Decision:**` line and a `Q{n} of {total}` heading. Skills forbid writing the artifact in a question turn (`question-message.md:69-70`), so no check runs and no attempt is counted. It goes to the question router (5.2).
- **Step end:** the forge stages and commits (5.3), giving head H, then runs `check.py <node> <id> --repo <desk> --ref H --json`.

Rules on `check.py`'s result: `outcome` is trusted only when `verdict` is PASS with exit 0; FAIL must come with exit 1. Any other pairing, exit 2, non-JSON, `schema_version` not 1, or `node`, `id`, `kind` or `validator` not what the node declares: stop (ER-09). `outcome` must be a key of the node's `outcomes`. On FAIL the findings go back to the member as untrusted text (capped, quoted as data) within the step's attempt limit. A step with no `validator:` is refused.

`max-attempts` is read as the number of runs in all, the stricter reading of "retried at most max-attempts times" (workflow.yaml:12-14): the step escalates when its third run fails. A message with two or more `Q{n}` headings is "a failed run" (`question-message.md` rule 2) and goes back to the member as a failed attempt.

### 5.2 Questions

The pin's question protocol is a conversation (`question-message.md` § Asking): the full body in the reply, then end the turn; one question per turn; the answer comes back in chat.

1. The asker's turn posts the question as an issue comment. Mandate reads the `**Decision:** {kind}` line; an unknown kind, or an owner role the contract does not give that kind (downstream lanes may ask pm kinds, `prayog_manifest.py:567-575`), sends it back.
2. Mandate wakes the owner member for the kind on the same thread. It answers with reasons, the skill's recommendation as input. The question window (policy, separate from the merge window) lets a person answer first.
3. The answer wakes the asker, which records it itself, as the skill says: it writes the meta block (`raiser`, `blocks`, `round`, `applies-to`, `answer`) and pipes it to `ask.py record <log>` (stdin, `ask.py:11-23`). Logs: `docs/readiness/{id}/questions.md` (run-readiness), `docs/grounding/{id}/questions.md` (ground-prd), `docs/spec/{id}/questions.md` (write-spec). write-outline has no `ask.py`: its answers go into the outline manifest's `questions[]` once all are answered. Escalation answers are recorded the same way (`check_escalation`, `prayog_manifest.py:217-218`).
4. A person's answer always wins and is recorded the same way. Mandate does not write question logs; `check.py` at the step end checks them.

### 5.3 Forge

The forge skills are the "human-walker equivalent of Gateflow `ForgeClient`" (commit-workspace line 15, open-pr line 14): Mandate's forge is the orchestrator's path.

- **Commit:** stage only `handoff.forge.includable`, else the stage's contract artifact paths; never `git add -A` (commit-workspace NN9).
- **Baton:** read `handoff.forge` (`title`, `body-from`, `comment-from`, `includable`) from the manifest at `check.py`'s `handoff.path`, at H only. Baton in the manifest, never printed as a block.
- **Open PR:** ready, never draft; pin wins on labels; never `*-lgtm`; `*/revised` only when the PR already exists (open-pr NN1 to 5).
- **Identities:** commits and PRs by the forge App `mandate-test-2`; decisions, labels and merges by the gate App `mandate-test`. Members hold no credentials. A person's "push the branch" makes the forge push the desk as is.

App permissions (R3 checks them live and names any missing):

| App | Permissions |
|---|---|
| forge `mandate-test-2` | Contents rw, Pull requests rw, Issues rw, Metadata r |
| gate `mandate-test` | Pull requests rw, Contents rw, Commit statuses rw, Issues rw, Organization projects rw, Members r |

### 5.4 Merge gate (prd and spec)

Every step is a ledger entry, so a restart resumes from the recorded H and H′.

1. **Facts at H:** `check.py <gate> <id> --ref H --json` (5.1 rules). FAIL ends the gate with no drop.
2. **Drop allow-list:** every `drop` entry must resolve under the paths of the contract's `close.drop` artifacts for this gate and for `promote` (prd gate: readiness-report, question-log, superseded-prd, plus leftover outline and prd-candidate; contract.yaml:495-509). No `..`, no absolute path, no symlink. `.github/workflows/`, `REVIEWERS` and `CODEOWNERS` are never dropped. A path under a blocking `REVIEWERS` line is dropped only when exactly one decider is bound to that path in `github.reviewers` and it is this gate's own decider (`reviewer_met_by: decider-attestation` then covers it with the gate's own attestation); a line with another decider, or none, protects its paths from the drop. An empty drop is allowed (H′ = H).
3. **Decision:** the decider member reads the facts and quotes every `accepted_risks` line verbatim in its decision comment (sign-gate rule 11). Refused before signing: a draft PR, the decider among the change's authors (rule 3), a `hold` label.
4. **Drop:** the forge commits the drop as one commit, H′. The PR head must be H′, `parent(H′) = H`, and the H..H′ diff only deletions, every deleted file under a drop entry.
5. **Re-check:** `check.py <gate> <id> --ref H` again; same verdict and findings.
6. **Attest:** from a clean checkout of H′, `python3 -I attest.py <gate> <id> --pr N --facts-ref H --profile mandate`, with `gh` authenticated as the gate App; for spec, `--upstream <meta>#<prd PR>@<prd attestation head H′>`. Mandate checks the record against what it knows and replaces the placeholder model with the decider's model.
7. **Sign:** the gate App posts the Approve with the attestation, then rule 13 labels (`{gate}/approved`, remove revised and stale). Nothing is pushed after this.
8. **Merge:** `merges.approval: window` (KD decision 3): after the merge window (policy `merges.window_seconds`, 6 in the sandbox) with no `hold` or person comment, and `mandate/gate-decision` green on H′, merge with the sha pinned to H′. Then `sync_board` (5.5).

A push after the Approve dismisses it; the gate restarts at step 1.

### 5.5 Gate-decision check and the board

`mandate/gate-decision` on head H′ passes only when all hold:

- an Approve from the gate App, not dismissed, on H′, carrying an attestation;
- re-running `attest.py <gate> <id> --facts-ref <facts-head> --profile mandate` on a clean checkout of H′ gives the same record byte for byte, except `stamp.model` (pins `artifact-paths` and digests to the pin's `KEEP`, not to the attestation's own list);
- `parent(H′) = facts-head`; `check.py <gate> --ref <facts-head>` passes;
- REVIEWERS read from the base branch (sign-gate NN2); a blocking line met per `github.reviewer_met_by.mandate` (`decider-attestation`): the decider's attestation posted by the gate App (contract.yaml:615-618);
- the whole PR diff stays within the gate's includable and drop paths;
- no `hold` label;
- spec only: the upstream entry names the meta repo from grounding `prd_source.repo`, that PR is merged into meta develop, and its SHA is the `head` in that PR's latest valid Approve attestation; re-checked at merge time.

Gates come from `merge_gates`, governed branches from `branches.roles`, attestation fields from `records.attestation.fields`, labels from `github.labels`. Non-gate PRs into a governed branch fail (launchpad #140); journeys no longer open cleanup PRs into develop.

**Board:** at `prd` and `spec` (`forge.sync_board: required`), the gate App runs `board_plan.py --reached <gate>` and writes the issues it plans, keyed `<!-- prayog-board: KEY -->`, on the bound Project (sync-board SKILL.md:78-80, 99). Needs Project 8 bound and Issues enabled on the sandbox repos.

### 5.6 The outline decision (Mandate's own, KD decision 5)

The pin has an advisory `outline` gate (workflow.yaml:506-514; `recorded_decisions.outline`, contract.yaml:337) but no record format, and no PR exists at that point. Mandate implements it as its own improvement:

1. When `write-outline` passes, Mandate asks the Head of Product on the initiative issue.
2. The Head of Product replies: approve, approve with comments, or skip, with reasons, against sign-gate's outline standard (SKILL.md:99).
3. Mandate records the `outline` decision in the ledger (who, outline commit, outcome) and moves to `write-prd`. Advisory: a refusal becomes a comment for the PM, never a stop.

## 6. Policy v0.5.0

| Key | Value | Why |
|---|---|---|
| `questions.answer_with` | `owner_judgement` | owners answer (KD) |
| `questions.window_seconds` | 6 (sandbox) | a person may answer first; configurable |
| `escalation.on_round_limit` | `owner` (declared override) | KD decision 1 |
| `escalation.upstream_per_loop` | 1 | escalation.md:37 restarts the count |
| `merges.approval` | `window` | KD decision 3 |
| `merges.window_seconds` | 6 (sandbox) | configurable, separate from questions |
| `authorizations.prd-pr-action` | the product owner member | KD decision 2 |
| `ceiling` | `owner_stop`, `cap_after_extension`, `budget_used`, `domain_item`, `person_floor` | 3.3 |
| `overrides` | list of every declared override, each with the pin rule it departs from | 2.2 |
| `reports_to` | removed; from persona frontmatter | persona-first |

## 7. Declared overrides and Mandate's own rules

| Item | Pin says | Mandate does |
|---|---|---|
| Escalation at the cap | owner "in person" (question-message.md:134) | owner agent answers; ledger marks the override |
| Manual dispatch, explicit authorisation | a person | the member the policy names |
| Outline decision | advisory gate, no format | 5.6 |

## 8. Architecture: keep, adapt, purge

| Verdict | Code |
|---|---|
| Keep | ledger, outbox, inbound events, kernel, DB base, auth, logging, telemetry, Paperclip and GitHub clients, Temporal client, assignment watch, programme from meta and readiness, untrusted and outside-content rules, summary and run rules |
| Adapt | fleet onboarding and plan, persona, reconcile, rights, hire rules (persona-first); pin service and contract rules (rc.7); `LaneWorkflow` (stays generic); `decision_service` (policy engine); forge and desk services; gate-decision check, digest, reviewers, signoff, voiding, merge rules (rewired to the pin) |
| Rewrite | `lane_service.py` and `lane_rules.py` into step runner, question router, escalation ladder; `turn_rules`, `escalation_rules` |
| Purge, replaced by the pin | `PrdGateService`, readiness rules, facts and models, handoff envelope and `.mandate/handoff.yaml`, `policy/forge.yaml gates:`, W1 gate enum, `ADVISORY_GATE`, `GOVERNED_BRANCHES`, `CONTRACT_VERSION`, `ReadinessRequirement`, rc.5/rc.6 models and fixtures, Mandate-run answer recording |
| Purge, model gone | sealed call, gate opening and brief, non-merge decisions, role service and role cards, GitHub issue copies (now `sync_board`), old personas |
| Purge, no rc.7 gate | release evidence verification, Sigstore attestation service, evidence models and settings |
| Purge, unused or KD | context level 0 service and `context_main`; unguarded-merge sweep (KD decision 4); Redis if only health uses it |

The `met_by_signing_app` class goes, but its rule stays in 5.5 (the decider's attestation counts only when posted by the gate App).

## 9. Build order (W2-R tasks)

Each task is one PR with one challenger; its purge rides in the same PR as its replacement; journeys stay runnable at every merge; `vulture` and the DI guard show nothing dead.

| Task | Delivers | Purges | After |
|---|---|---|---|
| R0 Dead code out | | the "model gone", "no rc.7 gate" and "unused or KD" rows | |
| R1 Pin on rc.7 | every rc.7 field, `lane-rc7` fixture from `7a1dd09`, PinScripts port (`-I`) | rc.5/rc.6 models, fixtures | R0 |
| R2 The org | persona frontmatter, ten personas (KD reviews text), hiring list, onboarding on the probe | old personas, role cards | R1 |
| R3 Desks and forge | meta desk, svc desk with meta sibling, includable staging, baton reader, `{kind}/{id}`, open PR, labels, App permission check | handoff envelope, forge.yaml gates | R1 |
| R4 Step runner | turn classification, `check.py` routing, every pm and spec route, W2 stops | envelope routing, most of `lane_service` | R2, R3 |
| R5 Conversation | question router, asker records, escalation ladder with override, ceiling, outline decision, policy v0.5.0 | old answer recording, escalation rules | R4 |
| R6 prd gate | prd-pr-action, merge gate, gate-decision check, labels, board, merge window | `PrdGateService`, readiness, gate enum, `GOVERNED_BRANCHES`, `CONTRACT_VERSION` | R5 |
| R7 spec gate | spec-pr-action, upstream verification | | R6 |
| R8 The walk | rc.7 journeys and KD's live walk | old journeys | R7 |

Before R6 (KD or launchpad): sandbox labels from `github.labels`, Project 8 bound with Issues enabled, App permissions.

## 10. Fail-closed cases

| Case | Result |
|---|---|
| `check.py` exit 2, non-JSON, schema not 1, mismatched node/id/kind/validator, verdict and exit disagree | stop |
| outcome not in the node's outcomes | stop |
| question with unknown kind or wrong owner | back to the asker |
| drop path outside the allow-list, `..`, symlink, protected path | stop |
| head not H′, parent not H, H..H′ not deletions under drop entries | stop |
| `attest.py` non-zero, record disagrees | stop |
| draft PR, decider is an author, `hold` | refuse to sign |
| push after the Approve | restart at step 1 |
| gate-decision: Approve not from the gate App, re-attest differs, REVIEWERS not met at base, diff outside scope, `hold`, bad upstream | check fails |
| route back into write-prd after the prd gate | stop with a person |
| App lacks a permission | stop naming it |

## 11. Verification

Unit tests per fail-closed row as pure rules. rc.7 journeys: the full walk to a merged spec; a person's comment, a `hold` and a Cursor push each recovered; an escalation answered by the owner agent; the ceiling bringing in a person on `stop`. Then KD walks it live in Paperclip.
