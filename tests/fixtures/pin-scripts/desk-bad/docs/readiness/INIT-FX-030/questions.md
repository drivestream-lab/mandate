# Questions — INIT-FX-030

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

## Q2 of 2 — Which candidate do you promote

- question: Which candidate do you promote?
- scenario: Both candidates are handover yes; the PM names the one that ships.
- example: Promote candidate 1; it keeps nothing on load.
- recommendation: A — candidate 1 has fewer exposures and no new store.
- options:
  - A: Promote candidate 1. Pros: fewer exposures. Cons: slower to use.
  - B: Promote candidate 2. Pros: quicker. Cons: a new store.
  - C: Neither; revise. Pros: more time. Cons: delay.
- raiser: product-manager
- blocks: true
- kind: promote
- answer: A — candidate 1, because the shared screen must stay clean
- round: 2
- applies-to: 1, 2
