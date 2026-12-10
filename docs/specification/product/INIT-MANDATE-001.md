# Mandate: product PRD

> **Source of truth.** This file says what Mandate must do and why. Change it by pull request, together with the engineering-ready PRD (`INIT-MANDATE-001-engineering.md`, beside this file) and every ADR the change touches. Rewritten from scratch on 9 Dec 2026 (G1b) to Mandate's jobs after the greenfield re-plan; git keeps the earlier version.

| Field | Value |
| --- | --- |
| Product | Mandate |
| Document | Product PRD, scope W1 and W2 (greenfield waves G2 to G6) |
| Status | 9 Dec 2026, aligned with the plan's decisions D0 to D26 and components C1 to C9 (`docs/plan/implementation-plan.md`), the G0 learnings (`docs/plan/g0-learnings.md`) and ADR-001 to ADR-012 (`../adr/`) |
| Owner | PM (KD during bootstrap) |
| Vision | `../../vision.md` |
| Ids | One prefix per component (section 6), numbered from 01; later waves add rows under the same prefixes or a new prefix |

## 1. Problem

A company wants a team of agents to deliver its software programmes the way a mature engineering team would: work moves from a brief to merged, reviewed artifacts without anyone pushing it, every consequential act is made by someone entitled to make it, and a person is asked only where a person must decide.

Paperclip already gives the team a workplace: it runs the agents, holds the issues and their tree, wakes and watches them, carries approvals and offers a tool gateway. The pinned prayog-skills release (the pin, `v3.0.0-rc.7`) already gives the method: what each step does, its validator, what comes next, who owns each decision, when to publish and which gate follows. GitHub holds the work.

What is missing is the trust layer between them. Without it, agents need GitHub credentials to publish, nothing moves an accepted step on to the next one, nobody can show that a merge was signed by its holder on the exact head, a person's yes cannot be told from an agent's, and there is no record of who did, checked, approved or merged what.

## 2. Users and actors

| Actor | Who | What they need from Mandate |
| --- | --- | --- |
| Persona agents | The pin's personas, one agent each, hired per programme (product-manager, tech-lead, quality-engineer, the deciders and the rest) | Tools to hand off a step, ask an owner, authorise a pull request and sign a gate, answered in the same turn; their work published under Mandate's Apps; the next step opened for them |
| Ceiling person | A named person per programme (KD during bootstrap) | Approve or reject, in Paperclip, only what changes the method's limits: capped loops, overrides, budget, an escalation no agent could resolve, an action the pin has no step for |
| Operator | Whoever runs Mandate (KD during bootstrap), and the verifier's black-box scenarios | Start an initiative, see where it stands, pause, resume or stop it, and see Mandate's health, all through the operator API ingress |

People come in only at the org ceiling. Owners answer inside the team, as the pin assigns decisions. On the sandbox programme the deciders sign their gates as agents (D22); escalations still go to a person.

## 3. Outcome

On the sandbox programme, a brief becomes a merged PRD and then a merged spec, walked by persona agents in Paperclip under one issue tree per initiative, published and merged only by Mandate's GitHub Apps, with every act in Mandate's ledger and a person involved only at the org ceiling.

## 4. Scope

**In scope (W1 and W2, built as G2 to G6).**

- Hiring and equipping the team from the pin (C1).
- Turning a brief into an initiative with its desk, branch, workflow and issue tree (C2).
- The `handoff`, `ask` and `authorise` tools, and publishing through the forge App (C3).
- Routing each initiative through the pin's PM and spec lanes (C4).
- Gates at the `prd` and `spec` merges: the holder's `sign_gate`, then drop, attestation and merge by the gate App (C5).
- Typed policy and the org ceiling (C6).
- Watching lanes and escalating stale work (C7).
- The append-only ledger (C8).
- A minimal operator API (C9): the authenticated ingress through which people and the black-box verify scenarios trigger and observe Mandate, built in G2.

**Out of scope, because Paperclip, the pin or GitHub does it natively.** Running, waking, retrying and recovering agents; classifying a stalled step; relaying answers between agents; the board, inbox, threads and cards; step logic, validators, decision ownership, loop caps and the readiness and review loops; the question record; branch roles and merge rules.

**Out of scope, for Mandate at all.** Judging in its own name (a judgement is a role agent's call or a person's decision); giving agents GitHub credentials; a Paperclip plugin or event stream; deploying; GitHub issue copies or a project board; editing the pin.

## 5. Success measures

| Measure | Target |
| --- | --- |
| Human steps between brief and merged spec, outside the org ceiling | Zero |
| Merges into a governed `develop` or `main` without `mandate/gate-decision` on the attested head | Zero |
| Agents holding a GitHub credential | Zero |
| Acts in the walk (check, commit, pull request, question, answer, authorisation, signature, merge, approval, escalation) with a ledger entry naming the actor | 100% |
| Issues of an initiative outside its tree | Zero |
| Requirements with a passing acceptance test at the wave's close | 100% |
| Time and cost per lane | Baseline on KD's G6 walk |

## 6. Requirements

Each requirement is a "shall" statement and its acceptance. Prefixes follow the components:

| Prefix | Component | Wave |
| --- | --- | --- |
| `HIR` | C1 Hiring | G3 |
| `INT` | C2 Intake | G4 |
| `HND` | C3 Handoff and ask | G4 |
| `RTE` | C4 Router | G2, G4 to G6 |
| `GTE` | C5 Gates | G5 |
| `CEL` | C6 Policy and ceiling | G5 |
| `WCH` | C7 Watcher | G4, G5 |
| `LED` | C8 Ledger | G2, G5 |
| `OPS` | C9 Operator API | G2, growing to G4 |

### HIR: hiring (C1)

| Id | Requirement | Acceptance | Wave |
| --- | --- | --- | --- |
| HIR-01 | Mandate shall create a programme's Paperclip company and one agent per persona in the hiring manifest of the pinned version, sync each persona's skills from the pin and grant rights by skill | On a fresh programme every manifest persona exists as an agent with its skills and rights, and each hire's ledger entry carries the manifest hash | G3 |
| HIR-02 | Mandate shall apply its declared persona override layer through the instruction bundle with a base hash, record the persona's hash before and after, and never edit the pin | Hire entries show both hashes, and an override sent with a stale base hash is refused | G3 |
| HIR-03 | Mandate shall give each agent only the tools its role declares on each connection (default deny), and every Mandate tool shall carry risk annotations and an explicit gateway policy | A call to a tool outside the caller's role is refused by the gateway, and every Mandate tool lists its annotations and policy | G3 |
| HIR-04 | Mandate shall keep GitHub credentials out of every agent and give agents GitHub reads only through its read-only front under the read App | A write tool called through the GitHub connection is refused by the server and by the gateway, and no agent process holds a GitHub token | G3 |
| HIR-05 | After every catalog refresh and install, Mandate shall compare each agent's effective tool profile, never the access preview, with the manifest, remove and record any extra entry, and fail readiness on a missing one | A tool added to the catalog reaches no agent whose role does not declare it, and its removal is in the ledger | G3 |
| HIR-06 | Mandate shall mark a programme ready only when hires, effective profiles, a model test-open per persona and the Apps' installations and permissions on the programme repos are verified, and shall start no initiative on a programme that is not ready | Readiness is recorded; a missing App installation fails readiness naming its cause, and intake on that programme is refused | G3 |

### INT: intake (C2)

| Id | Requirement | Acceptance | Wave |
| --- | --- | --- | --- |
| INT-01 | Mandate shall turn a brief into exactly one initiative: an id by the pin's convention, the branch `initiative/<id>`, a desk per repo, the initiative workflow on the pin version in force at intake, the root issue, the `pm-lane` issue and the first step under it, assigned to the product manager | After intake all of these exist and are linked; the same brief sent twice yields one initiative; the initiative runs on its starting pin version to the end | G4 |
| INT-02 | Mandate shall keep every issue of an initiative in one tree (root, lanes, steps and gate visits, questions) and alone create, open and close the initiative, lane and step issues | `descendantOf` on the root lists every issue of the walk, none is top-level, and no agent created or closed an initiative, lane or step issue | G4 |

### HND: handoff and ask (C3)

| Id | Requirement | Acceptance | Wave |
| --- | --- | --- | --- |
| HND-01 | Mandate shall answer `handoff` inside the gateway's tool timeout with the pin's validator result on the desk, accepted or refused with findings, and answer `queued` for work that cannot finish in time, reporting it on the caller's issue | A failing artifact is refused with the validator's findings in the same tool call, and no call is left without an answer | G4 |
| HND-02 | Mandate shall refuse and record a tool call without the connector's bearer token, or from a caller not entitled to it: `handoff` only from the step's assignee, `ask` only from the asking step's assignee, `authorise` only from the pin's authoriser at that node | A call from another agent, or without the token, is refused with a typed answer and a ledger entry | G4 |
| HND-03 | After an accepted handoff, Mandate shall commit with the forge App exactly the paths the pin's forge policy and the manifest handoff name, naming the role agent, and refuse the commit when the desk holds any other change | The commit holds only the resolved paths and names the agent; an extra changed path refuses the commit and nothing is pushed | G4 |
| HND-04 | Mandate shall open a pull request at an `open_pr` node at once where the pin says `automated`, and only after the pin's authoriser calls `authorise` where it says `explicit`, with the title from the handoff and a body naming the authoriser | No pull request exists at an `explicit` node before `authorise`; the opened pull request is by the forge App and names its authoriser | G4 |
| HND-05 | Mandate shall create each `ask` as a child of the asking step, assigned to the persona the pin names as owner of that decision kind, and record who asked whom and the answer | In the PM lane verify scenario every question and confirmation is a child of its step, assigned to its owner, with ask and answer in the ledger | G4 |

### RTE: router (C4)

| Id | Requirement | Acceptance | Wave |
| --- | --- | --- | --- |
| RTE-01 | Mandate shall take steps, lanes, outcomes, next steps, forge paths, authorisers, gates and deciders from the pin at its pinned commit, keep no table of its own for them, and refuse a pin version it does not know | The pin reader resolves the PM and spec lanes from rc.7 content, and an unknown pin version is refused | G2 |
| RTE-02 | After an accepted handoff, Mandate shall, without human action, sync the desk, update the lane facts and open the next step under its lane for the persona the pin's `Next:` line names, with its declared deliverable kind, or start a gate visit | The PM lane verify scenario walks from brief to PRD pull request with no person touching a step, and the lane issue shows the current step, branch and pull request | G4 |
| RTE-03 | Mandate shall route the refused, held and sent-back outcomes as the pin defines and make no transition the pin does not define | Each outcome routes per the pin in unit tests over rc.7's workflow, and an undefined transition is refused | G4 |
| RTE-04 | Mandate shall close a lane at its gate merge, open the next lane the pin names (`spec-lane` after `prd`), and close the initiative after its last lane | In KD's walk the `spec-lane` issue opens at the PRD merge and the `pm-lane` issue closes | G6 |
| RTE-05 | While Paperclip or GitHub is unreachable, Mandate shall advance nothing from stale state and decide no gate, and resume when they return | The pure rule refuses to advance on an unreachable source in unit tests, and a step resumes after the source returns | G5 |

### GTE: gates (C5)

| Id | Requirement | Acceptance | Wave |
| --- | --- | --- | --- |
| GTE-01 | Mandate shall treat only a merge into `develop` or `main` of a governed repo as a gate, open a gate-visit issue under the lane assigned to the holder the pin and policy name, and let no other decision stop work | At the `prd` node a gate-visit issue under `pm-lane` is assigned to the intent decider | G5 |
| GTE-02 | Mandate shall accept `sign_gate` only from the gate's holder, never decide a gate itself or through an App, and never move a gate a person holds without that person's decision | `sign_gate` from another agent is refused and recorded; a refusal follows the gate's `failed` outcome | G5 |
| GTE-03 | On approval, Mandate shall check the facts at the head H, commit the drop as H′, re-check at H, post the attestation from the pin's `attest.py` as an Approve review on H′ naming the decider, apply the gate labels, post `mandate/gate-decision` on H′ and merge pinned to H′, all with the gate App | The PRD merges into sandbox-meta `develop` with the attestation on H′ and each step in the ledger | G5 |
| GTE-04 | Mandate shall void a signature when a push follows it, re-sign only when every gated artifact is byte-identical to the facts head, and otherwise mark the visit stale and send the work back | A push that changes a gated artifact after approval leads to no merge, and the work returns to its lane | G5 |
| GTE-05 | On governed repos Mandate shall rely on the pin's `mandate` ruleset requiring `mandate/gate-decision`, so a merge without it is refused | A merge attempted on a sandbox repo without the check is refused by GitHub | G5 |

### CEL: policy and the org ceiling (C6)

| Id | Requirement | Acceptance | Wave |
| --- | --- | --- | --- |
| CEL-01 | Mandate shall read policy (ceiling person, holders, timers, budget, caps, ceiling tools, person-authorised actions) from a versioned typed file, refuse an invalid one at start-up, and cite its version on every ledger entry | An invalid policy file stops start-up, and entries carry the policy version | G5 |
| CEL-02 | Mandate shall run a ceiling action (accepting or extending a capped loop, an override, budget, a person-authorised action) only with a named person's approval id from Paperclip, recorded with the approver, and refuse a ceiling tool run under a standing trust rule | `override_cap` without an approval id is refused; KD approves one in Paperclip and it runs with KD recorded; a trust rule on a ceiling tool is refused at readiness and on the call | G5 |
| CEL-03 | Mandate shall read a rejected approval from the card and follow the reject branch, and bound every wait on a person with a timer that escalates and never turns into a yes | KD rejects an override and the work takes the reject branch; an unanswered card escalates at its timer and nothing is approved | G5 |
| CEL-04 | Mandate shall check a person's answer against the pin's typed rules it touches before relaying it into a step, and on a conflict send it back with the rule quoted and relay nothing | An answer that breaks the pin's evidence rule comes back to the person quoting the rule | G5 |
| CEL-05 | Mandate shall run an action the pin has no step for only as an action declared in policy, through the ceiling, with the authorising person recorded in the commit and the ledger | Un-promoting a PRD runs only after a person's approval and names that person | G5 |

### WCH: watcher (C7)

| Id | Requirement | Acceptance | Wave |
| --- | --- | --- | --- |
| WCH-01 | Mandate shall configure Paperclip's native task watchdog on each step issue while the step is open, ending it when the step's handoff is accepted, and add no stuck-step judgement of its own beyond WCH-02's typed rule | A step left at rest is re-woken once by Paperclip; the watchdog does not fire while the step's run is live, and a finished step's watchdog is ended | G4 |
| WCH-02 | Mandate shall give each open step and each wait a timer from policy that, for a step nothing will move, wakes its assignee once, then escalates first to the persona that owns it, then to the ceiling person, and never accepts, approves or skips anything or lets an agent answer for a person | A stuck step is woken once, then escalates to its owner and then to the ceiling person, with each wake and escalation in the ledger | G4 (wake and owner), G5 |

### LED: ledger (C8)

| Id | Requirement | Acceptance | Wave |
| --- | --- | --- | --- |
| LED-01 | Mandate shall keep an append-only, hash-chained ledger that its runtime role can only insert into and read, where a correction is a new entry referencing the original | The database refuses update and delete, and property tests show the chain detects any edit or deletion | G2 |
| LED-02 | Mandate shall record every act (check, commit, pull request, ask and answer, authorisation, signature, attestation, merge, approval, escalation, override, hire) keyed to programme, initiative, lane and step, with its actor, any authoriser or approver and approval id, and the version stamp | After the G5 verify scenarios, the ledger for the initiative holds an entry per act, each naming its actor | G5 |
| LED-03 | Mandate shall give every outward write and ledger entry an idempotency key, so a repeated tool call or activity, or a restart of the worker, has one effect and loses or skips nothing | A repeated `handoff` yields one commit and one entry, and a step in flight completes once after a worker restart | G2 |

### OPS: operator API (C9)

| Id | Requirement | Acceptance | Wave |
| --- | --- | --- | --- |
| OPS-01 | Mandate shall offer an operator API ingress that refuses any call without the operator token (read from a secret file) and answers `GET /health` | A call without the token is refused; `/health` answers on the deployed stack | G2 |
| OPS-02 | Mandate shall answer, through the ingress, each initiative's and lane's position read from Temporal queries and the ledger | In G2 the position of a started initiative workflow is read; in KD's walk it shows the current lane, step and pull request | G2 |
| OPS-03 | Mandate shall accept triggers through the ingress to hire a programme and to start, pause, resume or stop an initiative, recording each with its reason; in G2 they act on the initiative workflow skeleton, hiring is real from G3, and intake and the tree hold from G4 | A verify scenario starts an initiative through the ingress only; a stopped initiative's tree is held, no step wakes, and the stop and its reason are in the ledger | G4 |

## 7. Later

Planned when G6 closes; no requirement ids until then.

- The implement lane: build waves, code review, close-wave, and run-signed wave evidence (G7).
- Triage, bugs, enhancements and the other kinds, untrusted outside content, and repos joining through Launchpad (G8).
- The control tower, policy in the database, measures, the audit export and detecting merges made around the gate (G9).
- Earned autonomy: rungs, blind-first sealed calls, shadow, promotion and demotion (G10).
- Several programmes and shared specialists (G11).
- Process evolution and codebase context: skill evals, replay, review-learnings (G12).
- Operational hardening: recovery targets, restore, upgrades, credential rotation (G13).
- Mandate governing its own development as programme two.
