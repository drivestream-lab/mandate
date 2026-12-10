# ADR-006: Repos, branches, desks, the issue tree, and what Mandate governs

- Date: 9 Dec 2026
- Plan: section 5, D26; components C2, C4, C7
- Learnings: E1, E2, E3, G1, J1 to J3

## Context

G-1 removed `mandate-control-tower`, `mandate-verify` and `mandate-meta`; the documents now live in `mandate`. One shared checkout broke as soon as two initiatives ran (G1). On INIT-MANDATE-902 the Paperclip trail was flat: 15 of 29 issues were top-level (J1). Paperclip has a native issue tree with subtree listing and tree holds (J2), but agents may nest only 2 levels (J3). The native task watchdog re-wakes a subtree at rest (E1) but cannot assign a person or fire on time (E2).

## Decision

**Repos.**

| Repo | Holds | Governed by Mandate |
| --- | --- | --- |
| `mandate` | The service, its specification, plan and vision | No, until programme two. Built by two human accounts, one PR per phase, merged by the other user; no branch rules while building (plan section 5) |
| Programme repos (for the sandbox, `mandate-sandbox-meta` and `mandate-sandbox-svc`) | The programme's work, created through Launchpad | Yes |

**Branches.** The pin's branch roles apply unchanged: `develop` is the integration branch and `main` the release branch; work branches are `{kind}/{id}`, so an initiative works on `initiative/<id>`. On a governed repo every merge into `develop` or `main` is a gate (ADR-008); nothing else blocks.

**Desks.** Each initiative has a desk: a git worktree per programme repo it touches, at `/desk/<programme>/<id>/<repo>`, on `initiative/<id>`. The initiative workflow is the only writer to its desk (ADR-003). A desk is never reset while a step issue under the initiative is open. Agents' workspaces mount the desk to read and write files; only Mandate's forge commits (ADR-007). The desks live on Paperclip's own desk volume, mounted at `/desk` in Paperclip and in Mandate's containers, and Mandate's containers run as the agents' user, so the path an agent is given is the path Mandate prepared and both may write it (G4-01, `DESK_VOLUME`, `DESK_OWNER`).

**One issue tree per initiative** (D26), built natively in Paperclip:

```
programme (the Paperclip company)
  initiative root issue                  Mandate creates and closes; unassigned
    lane issue (pm-lane, spec-lane, ...)  Mandate creates and closes; unassigned; names its owner persona; holds the lane facts
      step issue / gate-visit issue      Mandate opens, assigned to the persona the pin names
        question / confirmation          created by Mandate's ask tool under the asking step, assigned to the owner
```

- Mandate creates the tree as the board, which may nest to any depth; agents never create or close initiative, lane or step issues.
- The lane facts (desk, branch, current step, pull request and gate links) are a block in the lane issue's description that Mandate rewrites on each move.
- Questions and confirmations go through `ask` (ADR-007), because an agent cannot nest deeper than 2 levels.
- Paperclip's `descendantOf` listing shows a whole initiative or lane; a tree hold pauses, resumes or cancels one.
- Mandate closes a lane at its merge and the initiative after its last lane.

**Watching: a watchdog per step** (KD, 9 Dec 2026). Mandate configures Paperclip's native task watchdog on each step issue as it opens the step, and ends it when the step's handoff is accepted, before the step goes done. A stop ends the watchdogs of open steps before the cancel hold, because a watchdog reviews a step as it is cancelled and Paperclip opens that review as a new child of the step after the hold (MAN-835); anything still open under the root after the hold is cancelled. The watchdog is held by the coordinator persona; the lane issue has none. The watchdog does not fire while a turn of the step's run is in progress; it fires once when the step stalls at rest and re-wakes it. **At rest** (MAN-611, 9 Dec 2026, from the pinned build's behaviour): no agent turn in progress on the step. A run whose provider turn completed without the agent finishing or blocking the step stays open while Paperclip runs its same-run disposition recovery, and the watchdog may fire in that window, as it did on MAN-611 (turn completed 13:24:03, fired 13:24:20 with the run still open, the same run resumed 13:24:35). Mandate accepts this as Paperclip's definition: a quiet open run is at rest. The native check asserts that no turn was in progress at the trigger and allows the run record to be open. A lane watchdog would watch steps that are already finished and fire between steps; and Paperclip's watchdog also reviews an issue that goes done, so a watchdog left on a finished step costs a review run. Mandate adds no stuck-step judgement: a step the watchdog cannot move (a crashed run Paperclip leaves blocked, as on MAN-776) is woken once and then escalated by Mandate's durable timer and a typed rule over Paperclip's facts (ADR-010). Time-based escalation is Mandate's timers (ADR-003, ADR-010).

**Intake (G4-01).** A brief sent to `POST /api/v1/initiatives` names its initiative by the programme's prefix and the brief's digest, so the same brief is the same initiative. The workflow then creates the branch with the forge App, prepares the desk, creates the root issue (Paperclip's idempotency key), the lane issue (unassigned, with the facts block) and the pin entrypoint's first step, assigned to the persona that holds its skill. Child issues are found by title before they are made. Stopping the initiative cancels the tree with Paperclip's cancel hold.

**Settled (KD, 9 Dec 2026).** One worktree per repo under the initiative's desk, `/desk/<programme>/<id>/<repo>`, because the spec lane touches the service repo. The lane facts are a block in the lane issue's description, checked in the G2 native-behaviour suite.

## Consequences

- The whole trail of an initiative is one subtree; the ledger keys every entry to its initiative and lane (ADR-011).
- The native-behaviour suite (ADR-012) proves on the pinned build that `ask` nests a question, a tree hold pauses and resumes a lane, an unassigned lane issue stays quiet, and a step watchdog does not fire while a turn of the step's run is in progress, fires once when the step stalls at rest, and ends with the step.
- The watchdog's reassign tool is refused and its fallback drops the version guard (E3); Mandate does not rely on watchdog reassignment.

## Out of scope

- Gate mechanics (ADR-008); multi-programme work (G11); repo onboarding through Launchpad (G8).
