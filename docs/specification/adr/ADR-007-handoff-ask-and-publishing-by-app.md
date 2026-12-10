# ADR-007: The handoff, ask, and publishing by App

- Date: 9 Dec 2026
- Plan: D1, D5, D25, D26; components C3, C4
- Learnings: A4, D5, D6, F1 to F3, G2, G3, G5, G6, H1, H2, J3

## Context

In G0 the `handoff` tool ran `check.py` in the same turn (A4), and the forge committed after every accepted handoff. Two forge refusals came from Mandate's own hand-written path table, never from the pin (G2); one came from a stripped porcelain line (G3). Every persona that asks needed a native way to ask its owner (F1), and the same for confirmations and holds (F2). `prd-pr-action` needed an authoriser (G6). A person authorised a revert the pin has no step for (D6).

## Decision

**`ask` (`initiative`, `step`, `owner`, `question`, `options`).** Mandate creates the question or confirmation as a child of the asking step issue, assigned to the owner the pin names: `owner` is a decision kind of the contract (its owner role's owner-stance persona answers) or a persona that owns or decides; builders, judges and the coordinator are refused. Only the asking issue's assignee may ask, and only from inside the initiative's tree. Mandate creates the child with Paperclip's `blockParentUntilDone`, so each question joins the step's blockers, and records who asked whom. A step may ask several times: each answer lists every question the step still waits on, and the asker blocks on all of them natively; Paperclip wakes it when they are done. Asking an open question again returns it. A confirmation or hold ("held, waiting on X") is an `ask` too (F2).

**`handoff` (`initiative`, `step`, `handoff path`)** is a Temporal Update on the initiative workflow (ADR-003). The workflow:

1. **Checks** with `check.py <step> <id>` on the desk at the current state and answers in the same turn: `accepted`, or a typed refusal with the validator's findings.
2. **Reads** the manifest `handoff` (`stage`, `outcome`, `next`, and at a pull-request step `forge`) from the artifact the pin's `handoff_from` names.
3. **Resolves forge paths from the pin**: the artifacts the step `produces` (by the contract's path templates), and the manifest's `handoff.forge.includable` where they are the initiative's contract artifacts; a deletion only of an artifact with `drop-at`. Mandate holds no path table (G2). Git status is read with porcelain `-z`, unstripped (G3). A path outside the resolved set refuses the handoff (`path-not-in-pin`) before it is accepted, so an accepted handoff always commits. The manifest's `outcome` and `next` must be the pin's for that node, or the handoff is refused (`manifest-refused`).

Only the open step's assignee, from that step's issue and for that step's node, may hand it off; any other call is refused (`not-entitled`) and recorded. An accepted answer tells the agent to end its turn: Mandate, not the agent, closes the step.
4. **Commits** the resolved paths with the forge App after the answer (queued work) through the Git Data API (blobs, a tree on the parent's, the commit, a fast-forward of the branch, never a force), naming the role agent in the commit. The desk then follows the branch (fetch and a mixed reset). The step's watchdog is removed when the handoff is accepted, not as the step goes done, so it cannot review the seconds between the agent's turn and the close (MAN-763, MAN-767, MAN-772). Mandate closes the step once the agent's run has ended (at most `PROGRAMME_STEP_SETTLE_SECONDS`), with its status and comment in one change: a separate board comment on a live run is steered into it and interrupts it. A turn that ends without the agent finishing or blocking its issue ends, on the pinned build, as a failed run (`native_session_interrupted`) with a continuation that the close cancels (`continuation_task_ownership_changed`); this is expected while agents never finish their own steps (finding K9).
5. **Re-checks** at the new head H.
6. **Opens the pull request** at an `open_pr` node only after the pin's authoriser has authorised (`authorization: explicit`), or at once where the pin says `automated`. The title comes from the manifest's `handoff.forge`; the body is composed from the live artifact, the changes, the check result and the authoriser. Labels and draft state are the pin's.
7. **Writes the ledger** for each of the above (ADR-011).

The router (C4) then opens the next step under the lane for the persona the pin's `Next:` line names, with the step's declared deliverable kind (a file, a decision comment, or none; D5, F3), or starts a gate visit (ADR-008). It handles every outcome: accepted, refused, held on a named condition, or sent back by the pin's own rule (H2).

**Authorisation at an `open_pr` node** is given by the pin's authoriser with a Mandate tool call (`authorise`, with `initiative`, `step`, `decision` authorise or hold, and a reason), offered only to that persona (the lane's owner, which holds the tool in the hiring manifest). The router opens the external action as a step under the lane, assigned to the authoriser, whose brief says what the pull request would carry; that step is the confirmation. Only its assignee, from its issue, may authorise; the gateway's forwarded caller is recorded as the authoriser. On `authorise` the forge App opens the pull request (an open one for the branch is reused), the step closes and the lane moves on by the action's `pass`; on `hold` the lane is held at the action.

**Person-authorised forge actions** (D25). A forge action the pin has no step for (for example un-promoting a PRD after promote, the pin gap G5) runs only as a declared action in Mandate's override layer, through the org ceiling (ADR-010), with the authorising person recorded in the commit and the ledger.

**Recording answers** (KD, 9 Dec 2026). The authorisation is a dedicated `authorise` tool, because it triggers an external action and the gateway records the caller. There is no `answer` tool: an owner's answer to `ask` is recorded by reading the question issue's resolution when the asker next calls a tool, or on a timer (ADR-004).

## Consequences

- A forge refusal can come only from the pin or from a desk that does not match it, and it always fails closed.
- No agent commits, pushes or opens a pull request; the forge skills stay with human walkers.
- The persona override layer (ADR-009) tells every asker to use `ask` and every step to end with `handoff`, finish, or block.

## Out of scope

- Gate visits, attestation and merge (ADR-008); the pin check on a person's answer (ADR-010).
- `sync_board`: Mandate does not keep a GitHub project board for its programmes.
