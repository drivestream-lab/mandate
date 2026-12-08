# Questions — @ID@

## Q1 of 1 — Waiting bound

- question: When does waiting become failure?
- scenario: The visitor submits and no reply arrives.
- example: After 10 seconds the page shows the failure notice.
- recommendation: B — a bound the visitor can see beats an undefined end.
- options:
  - A: No bound. Pros: simple. Cons: spec invents the end.
  - B: 10 seconds then failure. Pros: one shared bound. Cons: a slow success shows as failure.
- raiser: product-manager
- blocks: true
- kind: scope
- answer: B — 10 seconds then failure
- round: 1
- applies-to: 1
