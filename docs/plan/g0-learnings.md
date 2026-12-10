# G0 learnings: what the proofs on 3190 taught us (9 Dec 2026)

This is the durable record of wave G0. The scratch code and its evidence files under `poc/g0/` were deleted in G2-12 (recoverable from git history before that commit); this file is what G1 (ADRs, PRDs, plan detail) and the build waves read. Evidence ids (MAN-nnn, PR numbers, commits) point at the probe Paperclip on 3190 and at `drivestream-lab/mandate-sandbox-meta`.

## 1. Headline

The PM lane walked natively on rc.7, with real persona agents on Haiku, from a brief to a PRD pull request opened by Mandate's forge App (INIT-MANDATE-902, PR #1874, opened by `mandate-test-2`, authorised by the Senior PM agent on MAN-438). On the way:

- **Agents collaborate natively.** Questions went as child issues to their owner (PM, Senior PM, Tech Lead, Product Reviewer, Head of Product), 8 on 902 alone. Owners answered with reasons.
- **Agents call Mandate as a tool.** `handoff` is an MCP tool through Paperclip's connector gateway, answered in the same turn by a Temporal Update that runs `check.py` (PASS in 556 ms).
- **Mandate acts outside, with its Apps only.** Forge commits after every accepted handoff, a person-authorised revert, and the PR at `prd-pr-action`, all as `mandate-test-2`. No agent held a GitHub credential.
- **People govern the ceiling.** A gateway `require_approval` tool raised an Action Request card; KD approved it in Paperclip, and Paperclip executed the call.
- **Paperclip watches.** Its native task watchdog caught a stalled step and restored a live path.
- **Agents read GitHub safely.** The official `github-mcp-server --read-only`, fronted by Mandate under `mandate-test-3`; writes are refused by the server and by the gateway.
- **The method holds people and agents honest.** Two kill assumptions fired on real code evidence (901 and 902); the owners held the line, no PR opened on a failing PRD, and no gate signed a failing head.

Not proved in G0, moved to G5 (KD, 9 Dec 2026): the gate App's drop, attestation and signature, the decider's `sign_gate`, dismissal and re-review, and merge.

## 2. Learnings

### A. Architecture: MCP-first, no plugin

| # | Learning | Evidence |
| --- | --- | --- |
| A1 | **Mandate is an MCP server behind Paperclip's connector gateway.** The gateway gives the tool, access per agent (installs and tool profiles), the caller's identity (forwarded headers) and an audit row per call. No Paperclip plugin is needed for W1 and W2. | 6a-1, MAN-395 |
| A2 | A plugin cannot reach a private Mandate: `ctx.http.fetch` blocks loopback and private ranges with no setting. The gateway allows private endpoints when exposure is not `public`. | 6a finding 1 |
| A3 | The live-events socket refuses a board key, so Mandate does not subscribe to a Paperclip event stream. Mandate reacts to tool calls, GitHub events and its own timers. | 6a finding 2 |
| A4 | The handoff is a Temporal **Update** (update-with-start), answered within the gateway's tool timeout: 10 s default, 60 s at most, set by the caller. Fast work (check) answers inline; slow work (forge, gate visit) is queued and reports on the caller's issue. The workflow must take its input in `@workflow.init`. | 6a findings 6; PoC 6 finding 4 |
| A5 | A tool with no MCP annotations is rated `read` and passes without review. Every Mandate tool needs an explicit policy. | 6a finding 4 |

### B. Identities and GitHub

| # | Learning | Evidence |
| --- | --- | --- |
| B1 | Paperclip's managed GitHub connection is ruled out: it uses Paperclip's Cloud App and puts `GH_TOKEN` into agent processes. | PoC 6 finding 1 |
| B2 | **App roles in use:** `mandate-test-2` forge (commits, revert, PR), `mandate-test-3` read (fronting `github-mcp-server --read-only`), `mandate-test` gate (G5), `mandate-test-4` held. | PoC 6 |
| B3 | The front for `github-mcp-server` must forward every `mcp-*` header (MCP 2026-07-28 needs `Mcp-Method`). `search_code` is incomplete with an installation token; agents read files directly. | PoC 6 findings 2, 6 |

### C. Tool access is part of hiring, and it drifts

| # | Learning | Evidence |
| --- | --- | --- |
| C1 | Tool access per role, as walked: PM `handoff`, `override_cap` and GitHub reads; decider `sign_gate` and GitHub reads; Product Reviewer `handoff`; Tech Lead GitHub reads; Senior PM none. | PoC 6 |
| C2 | **The access preview is not the effective profile.** It said `allowed` for an agent that had no tool. Readiness checks the effective profile. | 6a finding 8 |
| C3 | **A catalog refresh widened access.** Adding `sign_gate` put it straight into the PM's profile (link connections do not quarantine new entries). Mandate re-checks every agent's effective profile after each refresh and install. | PoC 6 finding 3 |
| C4 | Failed connects leave hidden draft connections that cannot be deleted through the API. | PoC 6 finding 5 |

### D. The org ceiling

| # | Learning | Evidence |
| --- | --- | --- |
| D1 | **A gateway approval is the ceiling.** An ask-first tool opens an Action Request card; on approve, Paperclip executes the call itself (`executionOnApprove`) and forwards `approved-action:<id>`, which Mandate records. The agent does not retry. | 6a-2, MAN-401 |
| D2 | "Remember this action" creates a standing trust rule: a hole in the ceiling. Mandate must detect or block a trust rule on a ceiling tool. | 6a finding 10 |
| D3 | The card has no expiry. Deadlines are Mandate's Temporal timers. | 6a finding 11 |
| D4 | Agents respect decision ownership as the pin defines it: the Head of Product declined to answer a shape question because the pin makes it the PM's (MAN-409). | PoC 6 part 1 |
| D5 | **Mandate must check a person's instruction against the pin before relaying it.** A person's answer (ours, 09:06) broke the pin's evidence rule; the PM bent an evidence value to pass lint. Mandate runs the answer against the pin and sends a conflict back to the person with the rule quoted. | PoC 6 findings 16, 18 |
| D6 | A person can authorise a forge action the pin has no step for (the un-promote revert, `a2b7c11`). Mandate models it as a declared, person-authorised action with the authoriser recorded. | PoC 6 finding 17 |

### E. Watching and waking

| # | Learning | Evidence |
| --- | --- | --- |
| E1 | **Paperclip's task watchdog re-wakes natively** when a subtree is at rest, and it judges against the evidence. Mandate configures a watchdog on each step it opens and needs no stuck-step classifier. | 6a-3, MAN-402 |
| E2 | The watchdog fires on rest, not time, and cannot assign a person. Mandate still owns durable timers per step and escalation to a person. | 6a-3 |
| E3 | The watchdog's reassign tool was refused and its fallback PATCH dropped the version guard (not compare-and-set). Mandate does not rely on it (the upstream report was dropped, KD 9 Dec 2026). | 6a finding 13 |
| E4 | Mandate must sync the desk **before** waking an agent: the PM ran a moment before the revert reached its desk and reported a stale state. | MAN-433 |

### F. Personas and the turn contract (D5 overrides)

| # | Learning | Evidence |
| --- | --- | --- |
| F1 | **Every persona that asks questions needs the questions override** (a child issue to the owner, then block). The Product Reviewer's chat-only question never reached the Senior PM until it had it. | PoC 6 finding 12 |
| F2 | The same holds for **confirmations and holds**: the Senior PM closed its authorise step as done with "hold" instead of opening the confirmation to the owner. Steps need a native way to say "held, waiting on X". | MAN-431 |
| F3 | **A decision-only step cannot finish**: `paperclip_finish` demands a registered deliverable. The step definition declares its deliverable kind (a file, a decision comment, or none). | PoC 6 finding 10, MAN-416 |

### G. The forge and the pin

| # | Learning | Evidence |
| --- | --- | --- |
| G1 | **Desks are per initiative**: one git worktree per initiative at `/desk/<programme>/<id>` on `initiative/<id>`. One shared checkout broke as soon as two initiatives ran. | PoC 6 finding 8 |
| G2 | **A step's forge paths come from the pin**, never from a hand-written table. Two refusals came from Mandate's own table (the outline drop at promote; the PM's answers in `questions.md`). | PoC 6 finding 13 |
| G3 | Parse git porcelain with `-z`, unstripped. A stripped line cut a path's first letter and the forge refused accepted steps. Both refusals failed closed. | PoC 6 finding 9 |
| G4 | After the drop, a gated PRD can only be re-read at the facts head. Mandate re-signs after a push only if every gated artifact is byte-identical; otherwise it refuses. | PoC 6 finding 7 |
| G5 | **Pin gap:** no path for a new candidate after promote; `check.py write-prd` resolves to the live PRD. | PoC 6 finding 15 |
| G6 | `prd-pr-action` needs an authoriser: the Senior PM agent authorised on MAN-438, recorded in the workflow and the PR body. | MAN-438, PR #1874 |

### H. The router is real work

| # | Learning | Evidence |
| --- | --- | --- |
| H1 | Without a router nothing moves after an accepted handoff. A scratch script (`walk.py`) opened each next step from the handoff log; in Mandate this is the initiative workflow reading the pin's `Next:` line. | PoC 6 finding 11 |
| H2 | Outcomes are more than pass or fail: accepted, refused with findings, held on a named condition, sent back to an earlier step by the pin's own rule (`kills_shape`). | MAN-431, MAN-433 |

### I. Cost and pace

| # | Learning | Evidence |
| --- | --- | --- |
| I1 | A readiness round takes about 10 minutes; 902 needed 4 rounds and 8 questions. Budget and caps matter. | MAN-419 to MAN-435 |
| I2 | Journey briefs must have assumptions that the sandbox can actually confirm, or every journey stops at a kill assumption (both 901 and 902 did). | 901, 902 |

### J. Tracing: one issue tree per initiative (KD, 9 Dec 2026, after the walk)

| # | Learning | Evidence |
| --- | --- | --- |
| J1 | On 902 the trail was flat: 15 of 29 issues from MAN-410 on were top-level, so nothing in Paperclip tied them to the initiative or the lane. | 3190 issues |
| J2 | Paperclip has the tree natively: children (`POST /issues/:id/children`), listing a whole subtree (`descendantOf`), subtree diagnostics, and tree holds that pause, resume, cancel or restore a subtree. | Paperclip source on 3190 |
| J3 | **Agents may nest only 2 levels** (`MAX_AGENT_TASK_HIERARCHY_DEPTH = 2`); deeper tasks are silently moved up. The board may nest to any depth. So Mandate creates the tree, and questions go through Mandate's `ask` tool. | `issue-hierarchy.ts` |

### K. Found while building G2 and G3 (9 Dec 2026, on 3190)

| # | Learning | Evidence |
| --- | --- | --- |
| K1 | **A watchdog per step, not per lane.** A step's watchdog does not fire while the step's run is live; it fires once when the step stalls at rest (one review issue per stop fingerprint); and it also fires when the issue goes done (a completion review). So Mandate sets it as it opens a step and ends it as it finishes the step, before the step is done. A lane watchdog would fire between steps. | `tests/integration/native/test_native_behaviour.py`; `task-watchdogs.ts` |
| K2 | An ask-first call ends the agent's turn: the run yields ("waiting for approve tool action") and resumes on the person's decision. The board key may approve and decline an Action Request through the API (200); on approve Paperclip executes the call and forwards the gateway session `approved-action:<id>`, which Mandate records; a declined call never reaches Mandate. | `tests/integration/native/test_gateway.py` |
| K3 | A handoff on a paused initiative waits in the workflow (patch `tool-call-waits-while-paused`), so the gateway caller is answered `queued` inside its 10 s timeout and the call goes on after resume. | `tests/integration/native/test_gateway.py` |
| K4 | An asker with no `canAssignTasks` nests a question at depth 4 through `ask` and blocks its step on it; no persona needs assign rights. | `tests/integration/native/test_nested_ask.py` |
| K5 | AI connections are company-scoped and need a person's login, so hiring converges the configured company; it does not create one. A model check is a real run (about 30 s for ten agents in parallel). | G3-03, G3-06 |
| K6 | A tree hold can answer 500 while a run in the tree is closing; a retry a few seconds later succeeds. | native check cleanup |
| K7 | **The pin's readiness check and handoff deadlock on unasked rival decisions.** The run-readiness skill's manifest example puts `pending_decisions` inside a candidate, but `readiness_lint.py` reads it only at the top level, so a rival's owner decisions stay "unasked" however they are asked; the reviewer cannot hand off, and only write-prd (after a handoff) can fold them in. The lint also requires a rival whenever one candidate is handover yes and the red team was not skipped. Mandate's declared overrides break the circle within the pin's outcomes: top-level `pending_decisions`, recommend `revise`, hand off `findings`; the rival-or-promote choice is asked of the owner, and write-prd hands off `promoted` on a `promote` recommendation (KD, 9 Dec 2026). | INIT-MANDATE-3C180C, MAN-674; `readiness_lint.py` at 7a1dd09; worth an upstream issue |
| K8 | **A runnerd crash leaves a step blocked with nothing to wake it.** On the second G4-07 walk (awake, 10 Dec 2026) run-readiness round 3 (MAN-776) crashed: run 2c1e311c ended at 22:56:12 IST with `native_runner_process_exited: paperclip-runnerd: redacted display activity exceeds its schema bounds`. The watchdog review (MAN-778) declined to wake the step while Paperclip was recovering; the continuation 7f9f742d failed with `runner_state_identity_mismatch`; Paperclip then set MAN-776 blocked (`native_continuation_requires_reconciliation`) with no open question and no live run, and the watchdog had already reviewed that stop fingerprint. Nothing woke the step; the initiative stayed running. Mandate now keeps a durable timer per open step and wakes a stuck step once, then escalates it (ADR-010, WCH-02). Worth an upstream Paperclip issue (the runnerd schema bound, and a crash that leaves a task blocked with no unblock path). | INIT-MANDATE-DA33A5; MAN-776, MAN-778; runs 2c1e311c, 7f9f742d; `scratchpad/verify.log`, `timeline.log` of nikd10x's verify at 4ee80a4 |
| K9 | **A turn that ends without finishing or blocking its issue ends as a failed run.** On the pinned build an agent turn that ends with the issue still open and no reported disposition fails with `native_session_interrupted` (retry reason `semantic_result_missing`) and gets a continuation; Mandate's close then cancels that continuation (`continuation_task_ownership_changed`). Seven runs of the second walk ended so after an accepted handoff. A board comment on a live run is also steered into it and interrupts it, and closing an issue under a live run interrupts the run too (probed on 3190, 10 Dec 2026). Mandate now lets the run end (bounded) and closes the step with its status and comment in one change; the failed run record stays, as expected while agents never finish their own steps. A cleaner end would be a disposition the agent may report without finishing (for example `needs_review`), to be proved before use. | MAN-763, MAN-767, MAN-772; `native-session-runtime.ts` (no semantic result); probe scripts in the builder's scratchpad |

## 3. Impact on the plan

| Plan item | Change |
| --- | --- |
| D3 | The Mandate plugin is replaced by **Mandate as an MCP server** behind the connector gateway (A1 to A5). |
| D5 | The override layer gains: questions for every asker, confirmations and holds, and a declared deliverable per step (F1 to F3). |
| D21 | App roles confirmed as in B2. |
| New D23 | GitHub reads through `github-mcp-server --read-only`, fronted by Mandate under `mandate-test-3`. |
| New D24 | The ceiling is gateway approval; no trust rules on ceiling tools; deadlines are Temporal timers (D1 to D3). |
| New D25 | Mandate checks a person's instruction against the pin before relaying it; person-authorised forge actions are declared and recorded (D5, D6). |
| New D26 | One issue tree per initiative: programme, initiative, lanes (`pm-lane`, `spec-lane`), steps and gate visits, questions; Mandate builds it, and questions go through `ask` (J1 to J3). |
| C1 Hiring | Tool profiles per role, effective-profile checks after every refresh and install. |
| C2 Intake | A desk (worktree) per initiative, the initiative root issue and its `pm-lane`. |
| C3 Handoff and ask | `ask` creates questions under the asking step. `handoff` is an MCP tool and an Update; forge paths from the pin; async forge after accept; authoriser recorded at PR nodes. |
| C4 Router | Next step from the pin, hold outcomes, desk sync before wake, a declared deliverable per step. |
| C6 Ceiling | The gateway approval card, trust-rule guard, timers, the pin check on a person's answer. |
| C7 Watcher | A native watchdog per step (G4; per lane until K1) plus Temporal timers (G5); no event stream; no stuck-step classifier. |
| ADR-004 | Retitled: Mandate as an MCP server, and agent tool access. |
| G2 | No plugin repo. The MCP interface and the read-only GitHub front instead. |
| G5 | Takes the gate items G0 did not prove, plus timers and escalation. |
| Waves | The separate watcher wave is removed: its watchdog goes to G4, its timers and escalation to G5. The spec lane and W2 acceptance become G6; later waves are renumbered G7 to G13. |
| Upstream | New Paperclip and prayog items (plan section 12). |
