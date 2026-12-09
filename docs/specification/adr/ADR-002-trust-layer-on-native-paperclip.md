# ADR-002: The trust layer on native Paperclip

- Date: 9 Dec 2026
- Plan: section 2 (first principles), D0, D3, D5, D6, D20, D26; components C1 to C9
- Learnings: section 1, A1 to A3, D4, E1, H1, J2

## Context

The earlier design rebuilt parts of Paperclip (a relay agent, run classification, retries, an event subscriber) and kept its own copy of step logic. G0 showed that the team walks the rc.7 PM lane natively: agents ask their owners through child issues, Paperclip wakes and watches them (E1), owners hold decisions as the pin defines them (D4), and Mandate is reached as a tool (A1). Mandate cannot subscribe to Paperclip events (A2, A3). Without a router nothing moves (H1).

## Decision

Mandate is the trust layer between a team of agents working in Paperclip, the method in the pin and the record in GitHub. Each system owns one thing:

| Owner | Owns | Mandate's relation to it |
| --- | --- | --- |
| **Paperclip** (pinned build per environment, D6) | Agents and their runs, issues and the issue tree, assignment, blockers and wakes, the task watchdog, comments, interaction cards and approvals, the connector gateway with its audit rows | Uses it natively through its API and the gateway. Never reads run rows, classifies turns, retries runs, resets sessions or relays answers |
| **The pin** (prayog-skills `v3.0.0-rc.7`, `7a1dd09`, with launchpad `v0.5.40-rc.7`, D0) | What each step does and produces, its validator, its outcomes and `Next:`, forge policy and paths, authorisation at external actions, gates and their deciders, decision ownership, loop caps | Reads it and never invents step logic. Gaps are filled by Mandate's declared override layer (D5, ADR-009), recorded against the pin; the pin is never edited |
| **GitHub** | The work itself: branches, commits, pull requests, reviews, checks, merges | Only Mandate's Apps write to programme repos (ADR-005) |
| **Mandate** | Judging the work with `check.py` at a committed head; publishing through the Apps; moving work to the step the pin names; gates, attestation and merge; policy and the org ceiling; the append-only ledger; hiring and equipping the team | These are its components C1 to C9 |

**Mandate reacts; it does not watch.** Every Mandate action follows one of four events: an agent's tool call (including a call Paperclip executes after a person approves it), a GitHub event, a durable timer, or an operator call (C9). Temporal makes each reaction durable and exactly-once (ADR-003). Before acting, Mandate reads current state from the source (ER-03).

**Mandate never judges** (ER-04). Its code applies the pin's validators, typed policy rules, schema checks and comparisons. A judgement is a role agent's call or a person's decision, recorded with who made it.

**Unknown means stop** (ER-09). An unrecognised Paperclip build, pin version, tool caller, signature or validator result stops that work and escalates to a person (ADR-010); Mandate never falls back to a default.

**People come in only at the org ceiling** (D20, D24): caps, overrides, budget, escalations no agent could resolve, and person-authorised actions (ADR-010). Everything else is the agents' work, owned as the pin assigns it.

## Consequences

- Mandate's code is small where Paperclip is strong (collaboration, waking, watching) and strict where trust is needed (judging, publishing, merging, recording).
- A Paperclip behaviour Mandate relies on is listed in the native-behaviour check suite and re-proved on every upgrade (D6, ADR-012).
- A pin gap (for example G5 or F3) becomes a declared override or a person-authorised action, plus an upstream report (plan section 12).

## Out of scope

- How each ownership is implemented: Temporal (ADR-003), tools (ADR-004), identities (ADR-005), the tree (ADR-006), handoff (ADR-007), gates (ADR-008), hiring (ADR-009), ceiling (ADR-010), ledger (ADR-011).
- Programme two, in which Mandate governs its own development.

## Open questions

None. The ownership split is set by the plan's first principles.
