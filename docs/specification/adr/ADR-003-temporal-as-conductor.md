# ADR-003: Temporal as conductor

- Date: 9 Dec 2026
- Plan: D1, D20, D24, D26; components C3 to C7
- Learnings: A3, A4, D3, E2, E4, G1, H1, H2

## Context

Mandate reacts to tool calls, GitHub events and timers (ADR-002), and some reactions run for minutes (a forge commit, a gate visit) or weeks (an initiative). A tool call through Paperclip's connector gateway must be answered within the gateway's tool timeout: 10 s by default, 60 s at most, set by the caller (A4). G0 answered `handoff` in the same turn with a Temporal Update that ran `check.py` (PASS in 556 ms); the workflow had to take its input in `@workflow.init` (A4). Approval cards have no expiry (D3) and the watchdog fires on rest, not time (E2), so deadlines are Mandate's.

## Decision

**One workflow per initiative.** Its id is derived from the programme and initiative id. It tracks the initiative's path through the pin's `workflow.yaml` (lanes, steps, gates, outcomes), owns the initiative's desk (one writer per desk, ADR-006), and keeps the lane facts it writes to the lane issues (ADR-006). It takes its input in `@workflow.init`.

**A tool call is an Update.** The MCP tool handler (ADR-004) sends an Update to the initiative's running workflow; only intake starts an initiative (G4), so a call for an initiative that does not run is refused `unknown-initiative` and never starts one. The Update validator rejects malformed calls before anything is recorded; the handler then ties the call to the open step (its node, its issue and its assignee) and refuses and records any other caller (HND-02). Then:

- **Fast work answers inline.** The check (`check.py` on the desk) runs as an activity and its result (accepted, or a typed refusal with findings) is the Update's answer, inside the gateway timeout.
- **Slow work is queued.** The forge commit, the re-check at the new head, opening a pull request and a gate visit run after the answer. Their result is posted as a comment on the caller's step issue, and the next step is opened by the router (C4).
- If inline work cannot finish inside the timeout budget, the Update answers `queued` and reports on the issue; it never leaves the caller without an answer.

**Outcomes are typed** (H2): accepted, refused with findings, held on a named condition, or sent back to an earlier step by the pin's own rule. The router takes the next step from the pin's `Next:` line and outcomes (H1), never from a table in Mandate. The router (G4) reads the node the pin's `workflow.yaml` names for the step's outcome, after the manifest's `next` is held equal to it: a skill node of the lane opens a step (its next round when it ran before; a node with `loop.max-rounds` at its cap escalates to its owner instead), a non-blocking gate whose outcomes all lead to one node is passed on the way (its visit is ADR-008's), a blocking gate holds the lane, an explicit external action opens an authorise step for the lane's owner, `stop` closes the lane and the root, and a skill node of another lane holds the lane until that lane's wave. Before a step wakes, its desk follows the branch head.

**Each gate visit is a child workflow** (ADR-008).

**Deadlines are durable timers.** Each open step and each wait on an approval has a timer from policy (ADR-010). A timer escalates to the step's owner, then to the programme's ceiling person (D20). A timer never accepts, approves or skips anything (WCH-02).

**The desk is synced before a wake** (E4): the workflow brings the desk to the branch head before it opens or wakes the next step.

**Programme workflows** handle hiring and readiness re-checks, and schedules (ADR-009).

**Exactly-once.** Every activity that writes outside Mandate carries an idempotency key derived from programme, initiative, step and attempt (ER-01), and every ledger write is idempotent on that key (ADR-011).

**What Temporal never does:** poll Paperclip runs, read agent turns, recover or retry agents, or classify a stalled step. Paperclip's watchdog does that natively (ADR-006).

**Deployment.** Self-hosted Temporal persisting to Postgres in its own database; one namespace per environment; workflow versioning (patching) is used from the first workflow in G2.

**No outbox table** (KD, 9 Dec 2026). Every action that leaves Mandate runs in an idempotent Temporal activity, and every ledger write is unique on its idempotency key. The API process only sends Updates, starts workflows and reads.

**Working state** (KD, 9 Dec 2026). Temporal, persisting to backed-up Postgres, holds an initiative's working state; the ledger is its record. Mandate keeps no mirror of the position in its own tables; recovery drills in G13 revisit this.

## Consequences

- The initiative workflow is the working state of an initiative; the ledger is its record (ADR-011). There is no separate work-item table in W2.
- History is bounded with continue-as-new at lane boundaries.
- A Mandate restart loses nothing: the worker resumes workflows; idempotency keys make repeated activities harmless.
- The gateway timeout is a hard design limit: anything that can exceed it is queued.

## Out of scope

- Multi-programme namespaces and task queues (G11); full versioning practice (G13).
- The implement lane's task fan-out (G7).
