# ADR-010: Policy, escalation and the org ceiling

- Date: 9 Dec 2026
- Plan: D7, D20, D22, D24, D25; components C6, C7; risks 3 and 7
- Learnings: D1 to D6, E2, I1

## Context

In G0 a gateway `require_approval` tool raised an Action Request card; KD approved it and Paperclip executed the call itself, forwarding `approved-action:<id>` (D1). "Remember this action" creates a standing trust rule, a hole in the ceiling (D2). Cards have no expiry (D3). A person's answer broke the pin's evidence rule and the PM bent a value to pass lint (D5). A person authorised a forge action the pin has no step for (D6). The pin's loops escalate at their cap to the loop's owner with four choices: accept, extend, upstream, stop (`references/escalation.md`).

## Decision

**Policy is typed data.** Until G9 moves it into the database, policy is a versioned file in the `mandate` repo, loaded at start-up, validated by Pydantic, and cited by its version on every ledger entry. It holds: the ceiling person per programme; the holder per gate (agent or person; agent in the sandbox, D22); timer durations per step kind and per approval wait; budget per initiative; caps beyond the pin's loop caps; the list of ceiling tools; the declared person-authorised actions.

**The ceiling is a gateway approval** (D24). A ceiling tool carries a `require_approval` policy (ADR-004). The person approves on the Action Request card and Paperclip executes the call; the agent does not retry. Mandate:

- refuses a ceiling tool call that does not carry an approval id, and records the id with the approver;
- refuses a ceiling tool run under a standing trust rule, and at readiness and on each call checks that no trust rule covers a ceiling tool (D2);
- bounds the wait with its own timer (D3); on expiry it escalates further and never treats silence as a yes (CEL-03).

**What reaches the ceiling** (D20): the accept and extend choices on a capped loop, gate overrides, budget, an escalation no agent could resolve, and person-authorised actions.

**Capped loops.** At a loop's cap the pin's judge asks the loop's owner (an agent, as the pin defines) the escalation question. The owner chooses. `upstream` and `stop` follow the pin. `accept` and `extend` change what the method allows, so the owner carries them out with a ceiling tool (`override_cap`) and a person approves (D20, D24).

**Escalation to a person.** A timer or a refusal that needs a person creates a child issue under the step, assigned to the programme's ceiling person, or a Paperclip approval where a formal yes or no is needed. Escalation goes first to the step's owner (an agent), then to the ceiling person (E2). An escalation is never dropped silently and never answered by an agent on a person's behalf.

**A stuck step, first part** (KD, 10 Dec 2026, pulled into G4 from G5-06 after the G4-07 walk INIT-MANDATE-DA33A5). The initiative workflow keeps one durable Temporal timer on the open step (`PROGRAMME_STEP_RECOVERY_SECONDS`; 240 s for verify, 600 s for a walk). When it runs out and the step is stuck, Mandate acts by a typed rule over Paperclip's own facts, with no judgement: stuck means the step is not closed, no run of it is live, queued or due for Paperclip's own retry, and no question it asked through `ask` is open. The first stuck look wakes the step's assignee once, natively: a comment on the step naming the cause (the last failed run and its error code), with a blocked step set back to todo in the same change, and Paperclip wakes the assignee on it. The second escalates to the lane's owner by the contract's escalation decision kind (`prd-escalation` for the pm lane, so the senior-product-manager), as an issue under the step. Then the timer stops for that step. Each wake and escalation is a ledger entry (`step-woken`, `step-escalated`). Mandate never accepts work or closes a step on a timeout. The ceiling person's tier, policy-driven durations, calendars and approval waits remain G5-06.

**A person's answer is checked against the pin before it is relayed** (D25). Mandate applies the pin's typed rules that the answer touches (decision ownership, the allowed values of the field, the evidence rule) as mechanical checks. On a conflict it sends the answer back to the person with the rule quoted and relays nothing. Where no typed rule applies, the answer is relayed as given; Mandate does not judge it (ER-04).

**Person-authorised actions** (D25). An action the pin has no step for, such as un-promoting a PRD, is declared in policy, runs only through a ceiling tool approved by a person, and records the authoriser in the commit and the ledger (ADR-007).

**Capped loops** (KD, 9 Dec 2026). The loop's owner agent answers the pin's escalation question; `accept` and `extend` need the ceiling person's approval through `override_cap` (as walked in G0). This is how D20 applies: the person decides only what changes the method's limits.

**Rejections and people's answers** (KD, 9 Dec 2026). Mandate's wait timer reads the card's state through the Paperclip API, so a rejection is seen without an agent's report. People answer escalations through a Paperclip approval or interaction with options, which Mandate reads on its timer and checks against the pin before relaying. Both are proved on 3190 before the G5 code.

## Consequences

- Every way past a rule has a named person on the record.
- Budgets and caps bound the readiness loop (I1, risk 3).
- The ceiling cannot be widened by a trust rule or a removed policy, since Mandate itself requires the approval id.

## Out of scope

- The control tower and policy edits in the database (G9); earned autonomy (G10).
- How a gate is signed (ADR-008).
