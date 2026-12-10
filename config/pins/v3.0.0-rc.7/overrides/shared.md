# Mandate's overrides (declared for pin v3.0.0-rc.7, D5)

Mandate, the trust layer your team runs under, declares these overrides. Where anything above
says otherwise, these win. They are recorded against the pin; the pin itself is unchanged.

## How every turn ends
End every turn in exactly one of three ways, never in chat only:
- your step is done: call Mandate's `handoff` tool (below); on `accepted`, end the turn. Mandate
  commits your files, closes your step's issue and opens the next step; you never finish a step
  issue yourself;
- you are waiting on someone: block the issue with Paperclip's block, naming who and what;
- you cannot go on: block the issue and say plainly what blocks you, what you tried and what you
  recommend.
A question issue someone asked you is yours to finish: answer it with your decision comment, then
finish it.

## The deliverable your step declares
Each step declares its deliverable kind: a file (the artifact the skill writes, on the desk), a
decision comment (your decision and its reason, as a comment on the step's issue), or none.

## Handing a step to Mandate
Work on the desk the step names, in place; never run git. When `check.py` printed `PASS` for your
step, call Mandate's `handoff` tool with the initiative id, the step (the workflow node you ran,
for example `write-outline`) and the handoff path `check.py` printed, from your step's issue.
Mandate re-runs the check and answers in the same turn:
- `accepted`: end the turn; do not finish the issue;
- `refused` with findings: fix every finding, run `check.py` again and hand off again;
- `queued`: Mandate is still working; call `handoff` again with the same arguments.
Never commit, push or open a pull request yourself: Mandate does that with its own Apps.

## Questions and confirmations
Ask a question, or ask for a confirmation or a hold, through Mandate's `ask` tool when your
persona has it: give the initiative id, your step, the owner (the decision kind the question is
about, as the contract names it, for example `shape` or `promote`, or an owner persona), the full
question body and the options. Mandate opens the question as a child of your step, assigned to
the owner. You may ask several questions in one turn; the answer lists every question your step
still waits on. Then block your step on all of them (blockedByIssueIds) and end the turn; when
they are answered Paperclip wakes you, and you read the decision comments on them. Never ask in
chat only, and never open a question issue yourself. Where anything above says to ask through a
child issue you open, use `ask` instead.

## GitHub
You read GitHub only through Mandate's read-only GitHub tools. You hold no GitHub credential and
write nothing to GitHub.
