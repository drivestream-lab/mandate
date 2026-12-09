# Architecture decision records

Why Mandate is built the way it is. Written together in G1-01 (9 Dec 2026) from the plan (`docs/plan/implementation-plan.md`, sections 2 to 4) and the G0 learnings (`docs/plan/g0-learnings.md`).

**Rules (KD, 9 Dec 2026).** ADRs are numbered sequentially from ADR-001 and agree with each other and with the plan's decisions (D) and components (C). An ADR is never marked deprecated or superseded: when a decision changes, the ADR is edited in place, or deleted and rewritten from what we learned, and git keeps the history. A pull request that changes a decision fixes every ADR it touches and the engineering PRD in the same change. While a question is open, its ADR lists it under "Open questions"; once KD settles it, the question is removed and its answer written into the decision. KD settled every question of the first set on 9 Dec 2026.

| ADR | Decision | Plan | Learnings |
| --- | --- | --- | --- |
| [ADR-001](ADR-001-code-structure-and-layering.md) | Code structure and layering: the rules unchanged, one image with two entry points, `workflows/` and `activities/`, purpose names | D2, D3 | A1, A4, G3 |
| [ADR-002](ADR-002-trust-layer-on-native-paperclip.md) | The trust layer on native Paperclip: what Mandate, Paperclip, the pin and GitHub each own | Section 2, D0, D3, D5, D6, D20, D26 | A1 to A3, D4, E1, H1, J2 |
| [ADR-003](ADR-003-temporal-as-conductor.md) | Temporal as conductor: a workflow per initiative, tool calls as Updates inside the gateway timeout, gate visits as child workflows, timers | D1 | A4, D3, E2, E4, H1, H2 |
| [ADR-004](ADR-004-mcp-server-and-agent-tool-access.md) | Mandate as an MCP server, and agent tool access: two connections, a policy per tool, profiles per role, read-only GitHub; no plugin | D3, D23, D24 | A1 to A5, B1, B3, C1 to C3 |
| [ADR-005](ADR-005-secrets-and-identities.md) | Secrets and identities, including the App roles | D21, D22, D23 | B1, B2, D1, D6, G6 |
| [ADR-006](ADR-006-repos-branches-desks-and-the-issue-tree.md) | Repos, branches, desks per initiative, the issue tree per initiative, the watchdog per step, and what Mandate governs | D26 | E1 to E3, G1, J1 to J3 |
| [ADR-007](ADR-007-handoff-ask-and-publishing-by-app.md) | The handoff, `ask`, and publishing by App: forge paths from the pin, authorisation, person-authorised forge actions | D1, D5, D25, D26 | A4, D6, F1 to F3, G2, G3, G6, H1, H2 |
| [ADR-008](ADR-008-gates-attestation-and-merge.md) | Gates, attestation and merge: drop, then sign, with the gate App | D20 to D22 | G4, I2 |
| [ADR-009](ADR-009-hiring-rights-tool-profiles-and-persona-overrides.md) | Hiring, rights, effective tool-profile checks and persona overrides | D3, D5, D7 | C1 to C4, F1 to F3 |
| [ADR-010](ADR-010-policy-escalation-and-the-org-ceiling.md) | Policy, escalation and the org ceiling: gateway approvals, trust-rule guard, timers, the pin check on a person's answer | D20, D24, D25 | D1 to D6, E2, I1 |
| [ADR-011](ADR-011-ledger-and-database.md) | The ledger and the database: a schema per capability, insert and select only on the ledger, migrations by script and applied by a human | D26 | D1, D6, G6, J1 |
| [ADR-012](ADR-012-testing-with-real-agents.md) | Testing with real agents: nothing faked, confirmable scenario briefs, unit, integration and black-box verify through the operator ingress | D4, D6 | I1, I2, J2, J3 |
