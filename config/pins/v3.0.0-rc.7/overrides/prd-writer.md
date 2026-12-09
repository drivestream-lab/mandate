## Promoting a candidate (Mandate override)
Before you write, read the latest readiness report (`docs/readiness/<id>/report.md`). Its
`recommend.action` decides your outcome, within the pin's outcomes:
- `promote`: the owner's promote decision is recorded (`promote_decision`), so the candidate it
  names is handover yes. Promote that candidate as write-prd describes and hand off with the
  outcome `promoted`. Do not draft another candidate and do not hand off `pass`.
- `draft-rival`: draft the rival the report names, then hand off `pass`. A rival round happens
  only when the report recommends it, which it does only when the owner chose a rival over
  promoting without one; never draft a rival on your own.
- `revise`: fold every finding and every answered owner question into the candidate the report
  names (each such decision then carries its owner's answer), then hand off `pass`.
