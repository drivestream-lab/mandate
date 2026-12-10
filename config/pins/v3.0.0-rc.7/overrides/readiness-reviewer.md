## Owner decisions not yet put to the owner (Mandate override)
A candidate decision of an `ask: always` kind that its owner has not made is a finding for
write-prd, not a reason to stop or wait:
- name each one in the manifest's top-level `pending_decisions` list (`{"n", "decision", "q"}`),
  beside `candidates`, never inside a candidate: `readiness_lint.py` reads only the top level,
  whatever the skill's example shows;
- `q` names the question in `questions.md` that puts the decision to its owner. If it was never
  asked, ask it through `ask` first. An answered question still counts as pending until write-prd
  folds the answer into the candidate;
- that candidate's handover is `no`. Recommend `revise` for it, with a reason naming each
  decision, so the handoff's outcome is `findings` and write-prd folds the answers in.
Never block your step on a question that is already answered, and never wait for write-prd's
work before you hand off.

## A rival or promotion (Mandate override)
When exactly one candidate is handover yes and no red team has run, drafting a rival or
promoting without one is the owner's choice: ask it through `ask` (decision kind `promote`),
with both options. On "promote without a rival", record the red team as SKIP with
`red_team_skip` citing that answered question, record the promote decision as the skill
describes, and recommend `promote`. On "draft a rival", recommend `draft-rival`.
