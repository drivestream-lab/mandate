# Design note: the agent delivery org on rc.7 (W2)

Status: draft for one challenger review, then KD. No code before it is cleared.
Initiative INIT-MANDATE-001, wave W2. Pin: prayog-skills `v3.0.0-rc.7` (`7a1dd09`), launchpad `v0.5.40-rc.7`.
Replaces the rc.7 drafts for T3, T4/T6 and T5. Decisions: KD, 7 Dec 2026, unless marked.

## 1. Goal

Mandate replaces a human delivery team with agent team members, hired per programme. Each member works as a person in that job would: it knows its job, uses the pinned skills, talks to its teammates on the work, decides what it owns, and escalates what it cannot settle to its superior, until the org's ceiling is reached and a person is brought in. The org grows by hiring, not by code.

W2 proves the walk is possible and interactive on rc.7: a brief in Paperclip becomes an outline, a PRD merged into `mandate-sandbox-meta` develop, and a spec merged into `mandate-sandbox-svc` develop, with members asking and answering each other on Paperclip issues. Quality of the papers, prompts and model choice are polish for later (KD).

## 2. How Mandate reads the pin

1. **The "person walking" in the skills is us.** A skill written for a person in Cursor is walked by our members; where the pin stops for a person (`dispatch: manual`, 12 of 15 dispatch points; `prd-pr-action` `authorization: explicit`), our policy (`policy/delivery-authority.yaml`) says who in the org takes the call.
2. **Skills are used, not obeyed blindly.** Members follow `SKILL.md` as the procedure ("Agents: read this file and follow it", every skill, line 12 to 16) and may override as a person would; the pin's scripts still judge the result.
3. **Mandate judges nothing itself.** Steps and gates are judged by the pin's scripts only: `check.py`, `attest.py`, `ask.py`. A pin gap is raised upstream as an issue (prayog-skills #143 to #146, launchpad #140); Mandate only refuses where a skill rule has no script.
4. **No pin value in `src/`.** Nodes, kinds, gates, roles, paths and outcomes are read from `delivery-contract.yaml` and `workflow.yaml`; the baseline stays at zero.

## 3. The org

### 3.1 The persona is the agent

A member is defined by its persona file, like a job description plus how the job is done. Mandate reads only the frontmatter; the prose is for the agent.

```yaml
---
title: Senior Product Manager
discipline: product
level: senior
role: product-manager        # contract role: lane, skills, decision kinds (contract roles, lanes, decision_kinds)
stance: owner                # builder | judge | owner | decider | coordinator
reports_to: delivery-coordinator
model: claude-opus-5-5       # Haiku, Sonnet or Opus allowed (KD, 7 Dec 2026)
version: 0.1.0
---
## Who you are / Your work / What to do / How to do it / Decisions you own /
## Working with others / When you are stuck / When a person steps in / Never / Changelog
```

`personas/shared/team-practice.md` stays appended to every member (asking, answering, reporting, honouring a person). The catalogue becomes a hiring list: which personas this programme hires, for which repo. Role cards are derived from the persona frontmatter plus the contract.

Stance rules, each from the pin:

| Stance | Does | Source |
|---|---|---|
| builder | runs the lane's writing skills | `lanes.<lane>.skills` |
| judge | runs the lane's judge skill in a fresh context; never judges its own work | `lanes.<lane>.judge`; review-spec line 18 "a tech lead who did not write this spec" |
| owner | answers the decision kinds its role owns | `decision_kinds.<kind>.owner` |
| decider | runs `sign-gate` for its gate; never the author | `merge_gates.<gate>.decider`; sign-gate NON-NEGOTIABLE 3 and 8 |
| coordinator | assigns work, operational calls on failed runs | policy `coordinator` (not a contract role) |

### 3.2 W2 hires (ten, KD agreed)

| Member | Role, stance | Skills | Owns | Reports to | Model |
|---|---|---|---|---|---|
| Delivery Coordinator | none, coordinator | none (Mandate's forge acts for it) | operational calls (`coordinator.decides`) | board | Haiku (relay runs no model) |
| Head of Product | intent-decider, decider | `sign-gate` | outline record, prd gate | DC | Haiku |
| Senior PM | product-manager, owner | none | pm kinds: `shape`, `exposure`, `data-flow`, `adjacent-change`, `success`, `promote`, `red-team-skip`, `prd-escalation`; `user-visible`, `scope` on-fail | DC | Opus |
| Product Manager | product-manager, builder | `write-outline`, `write-prd` | none; asks | Senior PM | Sonnet |
| Product Reviewer | product-manager, judge | `run-readiness` | none; asks | Senior PM | Opus |
| Architect | design-decider, decider | `sign-gate` | spec gate | DC | Haiku |
| Tech Lead | tech-lead, owner | none | spec kinds: `adr`, `spec-escalation`; `interface`, `data-model`, `module-boundary`, `test-policy`, `wave-split` on-fail | DC | Opus |
| Engineer | tech-lead, builder | `ground-prd`, `write-spec` | none; asks | Tech Lead | Sonnet |
| Quality Engineer | quality-engineer, builder | `write-tests` | none in the spec lane | Tech Lead | Sonnet |
| Spec Reviewer | tech-lead, judge | `review-spec` | none; asks | Tech Lead | Opus |

The persona library also gets, unhired in W2: Software Engineer, Code Reviewer, Platform Engineer, SRE, Security Engineer, Release Manager (release-decider), Housekeeping decider. They are hired when the pin can check their lanes (rc.8 to rc.10).

### 3.3 Escalation ladder and the org ceiling

1. The member tries, within its skill and policy.
2. A question it does not own goes to the owner of its kind, on the issue thread.
3. Review rounds run to the node's `loop.max-rounds` (5 on `run-readiness` and `review-spec`) plus one extension; at the cap the judge asks the loop's owner the escalation question (`references/escalation.md` "The cap and the way out": accept, extend once, upstream, stop; the recommendation comes from facts). The owner here is the Senior PM or Tech Lead agent. "Never answered by policy" (`question-message.md:134`) rules out a recorded auto-answer, not the owner.
4. The DC takes operational calls on failed runs (`coordinator.decides: [rerun, back]`, `max_calls_per_item: 3`).
5. **The ceiling (KD agreed): a person is brought in only when** an owner chooses `stop` at an escalation; a loop reaches its cap again after its one extension; the DC has used `max_calls_per_item` on the item; or a `person_floor` item comes up. The person answers on the issue, and the walk goes on.

A person may step in anywhere (comment, answer, `hold`, tell the DC to push the branch so they can check it out, push a fix from Cursor); members honour it at once (AGENTS.md and team-practice), and Mandate re-checks the result with the same scripts.

## 4. The walk on rc.7

Branch per item `{kind}/{id}` (`branches.work`). Desk per repo: the node's `profile` picks it (`meta-pm` for the pm lane, `app` for the spec lane).

| # | Who | What | Judged by |
|---|---|---|---|
| 1 | DC | opens the initiative issue, assigns `write-outline` | none |
| 2 | Product Manager | runs `/write-outline`; asks the Senior PM its questions | `check.py write-outline` |
| 3 | Head of Product | records the outline decision (`intent-decider`, workflow `write-outline.decider`) | per skill |
| 4 | Product Manager | `/write-prd` draft | `check.py write-prd` |
| 5 | Product Reviewer | `/run-readiness`; asks the Senior PM; rounds to the cap, then the escalation question | `check.py run-readiness` |
| 6 | Product Manager | revise or promote, per `readiness_lint`'s next step | `check.py write-prd` |
| 7 | Mandate forge | open the ready PR from the baton (`handoff.forge`) | open-pr NON-NEGOTIABLE 1 to 4 |
| 8 | Head of Product, Mandate | prd gate: drop, then sign (section 5.4) | `check.py prd`, `attest.py prd` |
| 9 | Engineer | `/ground-prd`, `/write-spec` in the svc desk; asks the Tech Lead | `check.py ground-prd`, `write-spec` |
| 10 | Quality Engineer | `/write-tests` | `check.py write-tests` |
| 11 | Spec Reviewer | `/review-spec`; asks the Tech Lead; cap as in 5 | `check.py review-spec` |
| 12 | Architect, Mandate | spec gate with `--upstream` the prd PR | `check.py spec`, `attest.py spec` |

Wave, release, rollout and closure gates have no validator in rc.7 (`attest.py` `KEEP` has only prd and spec). W2 ends at step 12; nothing is built for later gates.

## 5. Mechanisms

### 5.1 Step check (was T3)

After a member's turn ends and the forge commits the desk (head H, `forge.commit_workspace`), Mandate runs `python3 -I <pin>/scripts/check.py <node> <id> --repo <desk> --ref H --json`.

- The step's outcome is `check.py`'s `outcome`, trusted only when `verdict` is PASS and the exit code is 0; FAIL must come with exit 1. Any other pairing, exit 2, non-JSON, `schema_version` not 1, or `node`, `id`, `kind` or `validator` not what the node declares: stop (ER-09).
- `outcome` must be a key of the node's `outcomes`; `handoff.artifact` must be what `handoff_from` names for it.
- On FAIL the findings go back to the member as untrusted text (each message capped, quoted as data) on the same step, within its attempt limit.
- A skill step with no `validator:` is refused, not guessed.

### 5.2 Questions (was T5)

The pin's question protocol is a conversation (run-readiness steps 4 and 5; the same in write-outline, ground-prd, write-spec): the asker writes the full question body as its reply and ends its turn; the answer comes "in chat"; one question per turn; no question tool. In Paperclip:

1. The asker's turn posts the question as an issue comment and ends. Mandate reads its `**Decision:** {kind}` line; an unknown kind or the wrong owner role sends it back to the asker.
2. Mandate wakes the owner member for that kind (the hire holding `decision_kinds[kind].owner` with stance owner) on the same thread. It answers with reasons, the skill's recommendation as input. The policy window still lets a person answer first.
3. The answer comment wakes the asker, which **records it itself** with `ask.py record` (skill step 5: "On each answer: recap it ... pipe ... to `ask.py record`"). Mandate does not run `ask.py` (this reverses the earlier challenger proposal: it departed from the skill). Mandate checks the question log with `check.py` at the step's end.
4. A person's answer always wins and is recorded the same way.

### 5.3 Forge

Mandate's forge is the pin's orchestrator path: the forge skills call themselves the "Human-walker equivalent of Gateflow `ForgeClient`" (commit-workspace line 15, open-pr line 14). Rules kept from open-pr: a complete `handoff.forge` baton or block; pin wins on labels; never a draft; never `*-lgtm`. Commits and PRs are made by the forge App `mandate-test-2`; gate decisions, labels and merges by the gate App `mandate-test`. Members hold no credentials. When a person asks the DC to push the branch, the forge pushes the desk as is.

App permissions needed (checked live by the first journey, which stops naming the missing one):

| App | Permissions |
|---|---|
| forge `mandate-test-2` | Contents rw, Pull requests rw, Issues rw (`{gate}/revised` labels), Metadata r |
| gate `mandate-test` | Pull requests rw, Contents rw, Commit statuses rw, Issues rw (`{gate}/approved`, remove revised/stale), Organization projects rw (`sync_board`), Members r |

### 5.4 Merge gate (was T4)

One service for the gates `attest.py` supports, nothing named in code. Ledger entry per step, so a restart resumes idempotently from the last recorded H and H′:

1. **Facts at H:** `check.py <gate> <id> --ref H --json` (rules of 5.1). FAIL ends the gate with no drop. Drop paths are validated against the contract's artifact paths for the gate: no `..`, no absolute paths, no symlinks (mode 120000), nothing under `.github/`, `REVIEWERS` or `CODEOWNERS`.
2. **Decision:** the decider member reads the facts and every `accepted_risks` entry (sign-gate rule 11) and signs or refuses on the PR thread.
3. **Refusals before signing** (skill rules without a script, upstream #145): a draft PR, or the decider among the change's authors (rule 3, at App and member level), or a `hold` label.
4. **Drop:** the forge commits exactly the drop list as one commit: H′. Mandate requires the PR head to be H′, `parent(H′) == H`, and the H..H′ diff to be exactly the drop list.
5. **Re-check:** `check.py <gate> <id> --ref H` again; same verdict and findings.
6. **Attest:** from a clean checkout of H′, `python3 -I attest.py <gate> <id> --pr N --facts-ref H --profile mandate [--upstream o/n#PR@SHA]`. Mandate checks the printed record against what it knows (head, facts-head, repo, PR, gate, initiative, `stamp.role` is the decider) and the stamp's fields against the contract's stamp list; the placeholder model is replaced by the decider's recorded model, never left.
7. **Sign and label:** the gate App posts the Approve with the attestation, then rule 13 labels. Nothing is pushed after this.
8. **Merge:** per `merges` policy, after `mandate/gate-decision` on H′, sha pinned to H′. `sync_board` per rule 14.

### 5.5 Gate-decision check (was T6)

Reads from the pin: gates from `merge_gates`, governed branches from `branches.roles`, attestation fields from `records.attestation.fields`, REVIEWERS lines met per `github.reviewer_met_by.mandate` (`decider-attestation`). Digests are recomputed from git blobs at H′ for `artifact-paths` (mode 120000 refused); facts re-read with `check.py --ref <facts-head>` must PASS; `parent(head) == facts-head`. Non-gate PRs into a governed branch (pin moves) cannot pass: that is launchpad #140, and journeys no longer open cleanup PRs into develop.

## 6. Policy v0.5.0

| Key | Change | Why |
|---|---|---|
| `questions.answer_with` | `owner_judgement` | owners answer (KD agreed); the skill recommendation is their input |
| `questions.window_seconds` | read from policy (6 in the sandbox) | KD |
| `escalation.on_round_limit` | `owner` | escalation.md: the loop's owner is asked |
| `ceiling` | new list: `owner_stop`, `cap_after_extension`, `coordinator_calls_used`, `person_floor` | KD agreed |
| `reports_to` | removed; read from persona frontmatter | persona-first |

## 7. Purge (greenfield, KD)

rc.5/rc.6 pin models and fixtures (`tests/fixtures/lane-rc6`), the handoff envelope parser and `.mandate/handoff.yaml`, `PrdGateService`, `readiness_rules`, `readiness_facts_service`, `policy/forge.yaml gates:`, `commit_before_removal`, the W1 gate enum, `ADVISORY_GATE`, `GOVERNED_BRANCHES` and its users, `CONTRACT_VERSION`, `ReadinessRequirement`, `met_by_signing_app`, Mandate-run answer recording, the `**Decision:**` owner check beyond kind and role, wave/release/closure code, old personas (`product-manager.builder`, `.challenger`, `intent-decider`) replaced by the new library, and their tests. `vulture` and the DI-consumer guard prove nothing is left.

## 8. Build order (W2-R tasks, each one PR, one challenger)

1. **R1 Pin models and purge:** every rc.7 field (stamp, facts-head, `loop`, `escalation_choice`, `validator`, `handoff_from`), the `lane-rc7` fixture from `7a1dd09`, the purge.
2. **R2 Persona library and catalogue:** frontmatter model, ten W2 personas (KD reviews the text), hiring list, onboarding hires on the probe.
3. **R3 Step check** (5.1).
4. **R4 Questions and escalation** (5.2, 3.3), policy v0.5.0.
5. **R5 Forge** (5.3): `{kind}/{id}`, baton, labels, App permission check.
6. **R6 Merge gate and gate-decision check** (5.4, 5.5). Trust-critical.
7. **R7 Spec lane:** svc desk, upstream prd link.
8. **R8 Journeys and the live walk** on the probe for KD.

## 9. Fail-closed cases

| Case | Result |
|---|---|
| `check.py` exit 2, non-JSON, schema not 1, node/id/kind/validator mismatch, verdict and exit disagree | stop |
| `outcome` not in the node's `outcomes`; handoff artifact not `handoff_from`'s | stop |
| question with unknown kind or wrong owner | back to the asker |
| drop path outside the gate's artifacts, `..`, symlink, protected path | stop |
| PR head not H′, parent not H, H..H′ not exactly the drop list | stop |
| `attest.py` non-zero, record disagrees, placeholder model | stop |
| draft PR, decider is an author, `hold` | refuse to sign |
| push after the Approve | gate restarts at step 1 |
| a gate with no validator, a skill step with no validator | refused |
| App lacks a needed permission | journey stops naming it |

## 10. Verification

Unit tests per fail-closed row as pure rules. Journeys on rc.7: the full walk to a merged spec; a person comment, a `hold`, and a Cursor push each recovered; an escalation answered by the owner agent; the ceiling bringing in a person on `stop`. Then KD walks it live in Paperclip.
