# Mandate: engineering-ready PRD

> **Source of truth.** This file is the source of truth for how Mandate is built; change it by pull request, together with every ADR the change touches. Rewritten on 9 Dec 2026 (G1-02) to the greenfield re-plan and the G0 proofs, and re-pointed the same day (G1b) to the product PRD's renumbered requirements; git keeps the earlier version.

| Field | Value |
| --- | --- |
| Status | Engineering-ready, 9 Dec 2026, aligned with the plan's decisions D0 to D26 and components C1 to C9 (`docs/plan/implementation-plan.md`) and ADR-001 to ADR-012 (`../adr/`) |
| Owner | Principal engineer (KD during bootstrap); the PM confirms product intent survived |
| Product intent | `INIT-MANDATE-001.md` (product PRD) and `../../vision.md` |
| Grounding baseline | prayog-skills `v3.0.0-rc.7` (`7a1dd09`) with launchpad `v0.5.40-rc.7` (D0); the Paperclip build pinned on the probe instance (127.0.0.1:3190) in G0; GitHub's `github-mcp-server` v2.3.0 by image digest; the G0 learnings (`docs/plan/g0-learnings.md`) |
| Ids | Reuses the product PRD's requirement ids (`HIR-`, `INT-`, `HND-`, `RTE-`, `GTE-`, `CEL-`, `WCH-`, `LED-`, `OPS-`); the plan's `D*` and `C*`; adds `CTR-*` (seams), `ER-*` (engineering rules) and `EOQ-*` (engineering questions, decided in section 11) |

**What this document is for.** It tells the builder what to build and how: the components, the seams, the data, the flows and the rules every component follows. It adds no product behaviour; every requirement it serves is in the product PRD, and section 7 maps each requirement prefix to its component. Why each choice was made is in the ADRs.

## 1. Architecture at a glance

Mandate is the trust layer between a team of agents working natively in Paperclip, the method in the pin and the record in GitHub (ADR-002). It is one Python service in one image with two processes: the API (with Mandate's MCP interface and the read-only GitHub front) and the Temporal worker (ADR-001). Agents reach Mandate only as tools through Paperclip's connector gateway (ADR-004). Temporal conducts every reaction (ADR-003). Only Mandate's GitHub Apps write to programme repos (ADR-005).

| Area | Decision | ADR | Plan |
| --- | --- | --- | --- |
| Code structure | `python-services-rules` v0.5.12 unchanged; `main.py` and `worker_main.py`; `workflows/` and `activities/` layered by import-linter; purpose names | ADR-001 | D2 |
| Ownership | Paperclip runs the team, the pin is the method, GitHub is the record, Mandate is the trust layer; Mandate reacts to tool calls, GitHub events, timers and operator calls | ADR-002 | Section 2, D3, D5, D6 |
| Conductor | A workflow per initiative; tool calls as Updates inside the gateway timeout; gate visits as child workflows; durable timers | ADR-003 | D1 |
| Agent access | Two MCP connections (Mandate, GitHub read-only); a policy per tool; profiles per role; no plugin, no event stream | ADR-004 | D3, D23, D24 |
| Identities | Apps by role: forge `mandate-test-2`, gate `mandate-test`, read `mandate-test-3`, held `mandate-test-4`; secrets as files | ADR-005 | D21 |
| Work layout | Desks per initiative; one issue tree per initiative; a watchdog per step; merges into `develop` and `main` are the only gates | ADR-006 | D26 |
| Publishing | `handoff` and `ask`; forge paths from the pin; authorisation at `open_pr` nodes; person-authorised actions | ADR-007 | D5, D25 |
| Gates | Drop, then sign, with the gate App; re-sign only on byte-identical artifacts | ADR-008 | D20 to D22 |
| Hiring | A hiring manifest per pin; effective-profile checks after every change; the persona override layer | ADR-009 | D5, D7 |
| Ceiling | Typed policy; gateway approvals; trust-rule guard; timers; the pin check on a person's answer | ADR-010 | D20, D24, D25 |
| Ledger | Append-only, hash-chained, keyed to initiative and lane; a schema per capability; migrations by script, applied by a human | ADR-011 | D26 |
| Testing | Nothing faked; real agents on Haiku 5.5; confirmable scenario briefs; `tests/unit/`, `tests/integration/` and black-box `tests/verify/` through the operator ingress | ADR-012 | D4, D6 |

## 2. System context and components

```
 people (KD, ceiling person)          agents (the pin's personas)
        |  approve cards, answer             |  work issues, call tools
        v                                     v
 +-------------------- Paperclip (pinned build) --------------------+
 | issues and the tree | wakes, watchdog | approvals | tool gateway |
 +------------------------------------------------------|-----------+
        ^  REST (board key)                             |  MCP (bearer token, caller headers)
        |                                               v
 +---------------------------- Mandate ------------------------------+
 | API process: /mcp (Mandate tools), /github/mcp (read-only front), |
 |              operator API                                         |
 | Worker process: Temporal workflows and activities                 |
 | Postgres: ledger and capability schemas | Temporal on Postgres    |
 +-------|---------------------------|-------------------|-----------+
         | Apps: forge, gate          | App: read          | desks (git worktrees), check.py, attest.py
         v                            v                    v
      GitHub programme repos   github-mcp-server --read-only   the pin (prayog-skills rc.7)
```

| # | Component | Job | Packages (ADR-001) | ADR | Wave |
| --- | --- | --- | --- | --- | --- |
| C1 | Hiring | Creates the Paperclip company and agents from the hiring manifest (the pin's personas plus overrides), syncs skills, grants rights by skill, registers both connections and binds a profile per role, checks every agent's effective profile after each catalog refresh and install (new entries removed and recorded), runs a model check by test-open, checks the Apps' installations. Readiness means all of this is verified | `business_services/hiring/`, `workflows/` (programme workflow), `engine/hiring/` (profile comparison) | ADR-009 | G3 |
| C2 | Intake | A brief becomes an initiative: the id, the branch `initiative/<id>`, the desk, the initiative workflow, the initiative root issue, its `pm-lane` issue and the first step under it | `business_services/intake/`, `workflows/` | ADR-006 | G4 |
| C3 | Handoff and ask | `ask` creates a question or confirmation under the asking step, assigned to the owner. `handoff` is an Update: check in the same turn, read the manifest handoff, resolve forge paths from the pin, commit with the forge App after the answer, re-check at H, open the PR at `open_pr` nodes once authorised (`authorise`), write the ledger | `api/mcp/`, `business_services/handoff/`, `engine/pin/`, `infra_services/` (desk, check runner, GitHub App) | ADR-004, ADR-007 | G4 |
| C4 | Router | Opens the next step under its lane for the persona the pin's `Next:` line names, with its declared deliverable kind, or starts a gate visit; handles accepted, refused, held and sent-back outcomes; updates the lane facts; syncs the desk before a wake; opens and closes lanes and closes the initiative | `workflows/`, `engine/routing/` | ADR-003, ADR-006 | G4 |
| C5 | Gates | A child workflow per gate visit: the holder's `sign_gate`, the gate App's drop, attestation, labels, `mandate/gate-decision`, merge; dismissal and re-review on push | `workflows/`, `business_services/gates/` | ADR-008 | G5 |
| C6 | Policy and ceiling | Typed policy; ceiling tools under gateway approval with the approval id required; trust-rule guard; waits bounded by timers; the pin check on a person's answer; person-authorised actions | `engine/policy/`, `business_services/ceiling/` | ADR-010 | G5 |
| C7 | Watcher | Paperclip's native task watchdog on each open step issue (G4); durable timers per step that escalate to the owner, then to the ceiling person (G5) | `workflows/`, `infra_services/paperclip_service.py` | ADR-006, ADR-003, ADR-010 | G4, G5 |
| C8 | Ledger | Append-only, hash-chained, every entry keyed to programme, initiative and lane, with actor, authoriser or approver, approval id and version stamp | `database/postgres/`, `business_services/ledger/`, `engine/ledger/` | ADR-011 | G2 |
| C9 | Operator API | The ingress through which the operator and the black-box verify scenarios trigger and observe Mandate: authenticated with the operator token; `GET /health`; initiative and lane position read from Temporal queries and the ledger; triggers to hire a programme and to start, pause, resume and stop an initiative, which grow as the waves deliver them | `api/v1/`, `business_services/operator/` | ADR-002, ADR-012 | G2, growing to G6 |

The foundation (G2) builds the skeleton, the clients in `infra_services/` (Paperclip, the GitHub Apps, Temporal, the desk, the check runner), the pin reader, the MCP interface, the read-only GitHub front, the initiative workflow skeleton and the native-behaviour suite.

## 3. Seams and contracts

Every seam has contract tests against the real system (ADR-012). Field-level schemas belong to the code's Pydantic models.

| Id | Seam | What crosses it | Guarantees |
| --- | --- | --- | --- |
| CTR-01 | Mandate to Paperclip (REST, board key) | Create, update, list and hold issues and the tree (`children`, `descendantOf`, tree holds); comments; watchdog configuration; companies, agents, instruction bundles (with base hash), skills, rights; connections, catalog, tool profiles, installs, effective profiles, trust rules; approval and interaction state | Every write carries an idempotency key (ER-01); an unrecognised Paperclip build stops the work (ER-09) |
| CTR-02 | Paperclip's gateway to Mandate (`/mcp`) | Tool calls `handoff`, `ask`, `authorise`, `sign_gate` and the ceiling tools; forwarded caller headers (company, agent, issue, run, gateway session); `approved-action:<id>` on approved ceiling calls | Answered inside the caller's tool timeout (10 s default, 60 s at most); a typed answer: accepted, refused with findings, held, queued; calls without the bearer token or from a caller not entitled are refused and recorded |
| CTR-03 | Paperclip's gateway to the GitHub front (`/github/mcp`) | GitHub's read tools, unchanged, with every `mcp-*` header forwarded; Mandate swaps in a `mandate-test-3` installation token | Read-only by the server's mode and by a gateway `block` policy on write risk; the token never leaves Mandate |
| CTR-04 | Mandate to GitHub (Apps) | Forge: commits, person-authorised reverts, pull requests (title, body, labels as the pin says). Gate: the drop commit, the Approve review carrying the attestation, gate labels, the `mandate/gate-decision` check, the merge pinned to the head. Reads of heads and reviews for open gate visits | Every write names the agent or person who caused it; an empty token stops the work (ER-13); merges pinned to the attested head |
| CTR-05 | Mandate to the pin | `workflow.yaml` (nodes, lanes, outcomes, forge policy, authorisation, gates), `delivery-contract.yaml` (roles, decision kinds, reviewers, rulesets), `check.py` results and `Next:` lines, the manifest `handoff`, `attest.py` output | Read only, at the pinned commit; a pin version Mandate does not know stops the work |
| CTR-06 | Mandate's API and Temporal | Update-with-start to the initiative workflow; child workflows per gate visit; timers; programme workflows; queries for status | A tool call has one effect however often it is repeated (idempotency key per programme, initiative, step and attempt) |
| CTR-07 | Mandate and Postgres | Ledger inserts and selects (`mandate_app`); capability schemas | The ledger cannot be updated or deleted at runtime; one ledger entry per idempotency key |
| CTR-08 | Launchpad configuration to Mandate | The programme's meta repo configuration (repos, stacks) at a commit | Read only; used by hiring and repo checks (G3); repo onboarding is G8 |
| CTR-09 | The operator and the verify scenarios to Mandate's ingress (HTTP, operator token) | `GET /health`; the position read; the hire, start, pause, resume and stop triggers with a reason | A call without the operator token is refused and recorded; every trigger is a recorded act with its reason; the scenarios use nothing else of Mandate |

## 4. Conceptual data model

| Entity | Holds | Where |
| --- | --- | --- |
| Programme | Paperclip company, repos, ceiling person, pin version, policy version | Policy file and the ledger (hire entries) |
| Hiring manifest | Per pin version: persona, model, skills, rights, tool profile per connection, overrides | Versioned file in `mandate` (ADR-009, EOQ-05) |
| Hire | Agent id, persona, manifest hash, persona hash before and after overrides, effective profile at readiness | Ledger |
| Initiative | Id, branch, desk path, root issue, lanes, current position | Initiative workflow state (Temporal); the ledger records each move |
| Lane | Lane issue, owner persona, facts (desk, branch, current step, PR and gate links) | Lane issue description, written by Mandate |
| Step and gate visit | Issue, persona, declared deliverable kind, outcome, timers | Issue tree; workflow state; ledger |
| Question or confirmation | Asker, owner, decision kind, options, answer | Issue under the step; ledger |
| Ledger entry | Sequence, previous hash, own hash, type, typed payload, programme, initiative, lane, step, actor, authoriser or approver, approval id, version stamp, idempotency key | `ledger.entries` (ADR-011) |
| Policy version | Typed values (ceiling person, holders, timers, budget, caps, ceiling tools, declared person-authorised actions) | Versioned file in `mandate` until G9 |

## 5. Key flows

### Hiring and readiness (C1, G3)

1. The programme workflow reads the hiring manifest for the programme's pin.
2. It creates the company and one agent per persona, syncs skills, applies the overrides with a base hash, and grants rights by skill.
3. It registers both connections, binds the declared profile per role (default deny) with installs, and sets each tool's policy (ADR-004).
4. It reads every agent's effective profile and compares it with the manifest; any extra entry is removed and recorded; any missing entry fails readiness with its cause.
5. It test-opens each persona's model and checks the Apps' installations on the programme repos.
6. Readiness is recorded. A catalog refresh or install later re-runs step 4.

### Intake (C2, G4)

The start trigger on the operator ingress (C9), carrying the lead's brief, starts an intake: the initiative id, the branch, the desk, the initiative workflow, the root issue, the `pm-lane` issue, and the first step (`write-outline`) under the lane, assigned to the product manager, with its watchdog.

### A step and its handoff (C3, C4, G4)

1. The agent works the step on its desk; it asks owners through `ask` and blocks on the answer.
2. It calls `handoff`. The Update checks with `check.py` and answers in the same turn: accepted, or refused with findings (the agent fixes and calls again).
3. After the answer: forge commit of the pin's paths with the forge App, re-check at H, ledger.
4. At an `open_pr` node with `authorization: explicit`, the router opens a confirmation for the pin's authoriser; the authoriser calls `authorise`; the forge App opens the pull request.
5. The router syncs the desk, updates the lane facts, and opens the next step the pin names, or starts a gate visit.

### A gate visit (C5, G5)

The router starts the child workflow at the gate node; the gate-visit issue goes to the holder; the holder calls `sign_gate`; on approve the gate App runs drop, then sign (ADR-008) and merges; on refuse the router follows the gate's `failed` outcome. After a merge the router closes the lane and opens the next one (`spec-lane` after `prd`).

### The ceiling (C6, G5)

An owner reaches a cap or needs an override; it calls a ceiling tool (for example `override_cap`); the gateway raises an Action Request card; the ceiling person approves; Paperclip executes the call with `approved-action:<id>`; Mandate checks the approval and the absence of a trust rule, records both, and carries on. A wait past its timer escalates further; a rejection is read from the card's state (EOQ-03).

### A stale step (C7, G4 and G5)

A step's watchdog re-wakes it once when it stalls at rest, and ends as the step finishes. A step's timer escalates to its owner and then to the ceiling person, as a child issue or an approval.

### Recovery

The worker resumes workflows from Temporal; repeated activities have one effect through their idempotency keys; nothing advances while Paperclip or GitHub is unreachable, and no gate is decided.

## 6. Engineering rules

Every component follows these; each has a check in the build or a test.

| Id | Rule | Why |
| --- | --- | --- |
| ER-01 | Every write to Paperclip or GitHub and every ledger entry carries an idempotency key derived from programme, initiative, step and attempt | Nothing runs twice (LED-03) |
| ER-02 | Every action that leaves Mandate runs in a Temporal activity; the API process only sends Updates, starts workflows and reads; there is no outbox table (EOQ-02) | One delivery path, durable and exactly-once (ADR-003) |
| ER-03 | Mandate reads current state from the source before acting on any tool call, timer or GitHub event | Events and calls can repeat or arrive late |
| ER-04 | Mandate's code applies the pin's validators, typed policy rules, schema checks and comparisons only. Any judgement is a role agent's call or a person's decision | Mandate never judges in its own name |
| ER-05 | Every ledger entry carries the version stamp: pin, Paperclip build, hiring manifest hash, policy version, model, Mandate release | Every act traced to its versions (LED-02) |
| ER-06 | Content from outside the programme never sits where an agent reads instructions (step issues, questions, lane facts); Mandate copies no outside text into them. Marking it at intake comes with triage (G8) | Untrusted content never instructs an agent (the WorkManifest's stop conditions) |
| ER-07 | Times are stored in UTC; every window is computed on the programme's calendar and time zone | Timers escalate on the programme's working days (WCH-02) |
| ER-08 | Secrets live only as files under `~/.mandate/secrets/<env>/`; they never appear in artifacts, the ledger, logs, tool answers or exports; no agent holds a GitHub credential | ADR-005 |
| ER-09 | When something is unknown or unverifiable (a Paperclip build, a pin version, a caller, a signature, a validator result), Mandate stops that work and escalates; it never falls back to a default | Fail closed |
| ER-10 | Every action records its actor; Mandate's Apps perform only mechanical steps the pin or a recorded decision requires, and record who caused them | The holder decides and the App carries out (GTE-02, HND-03) |
| ER-11 | Personal data never enters the ledger; an entry names an actor by its agent id or GitHub or Paperclip identity only | The ledger keeps acts, not people's data (LED-02, ADR-011) |
| ER-12 | Layers talk only through their public interfaces; import-linter fails the build otherwise (ADR-001) | One capability can change safely |
| ER-13 | Mandate never calls GitHub with a person's credentials or a CLI that can fall back to a stored login; every GitHub write goes through an App token, and an empty or failed token stops the work | Nobody acts for anyone else |
| ER-14 | Forge paths, next steps, authorisers, gates and deciders come from the pin; Mandate keeps no table of its own for them | G2, H1 |
| ER-15 | Every Mandate tool declares its risk in MCP annotations and carries an explicit gateway policy | A5 |
| ER-16 | Readiness and every drift check use the effective tool profile, never the access preview | C2, C3 |

## 7. Requirements to components, with negative paths

Scope is W1 and W2 (greenfield waves G2 to G6). Requirement text and acceptance are in the product PRD, section 6; the WorkManifest (plan section 14) names the task that delivers each.

| Requirements | Component | Negative paths that must be impossible |
| --- | --- | --- |
| HIR-01 to HIR-06 | C1 Hiring | Work starting on a programme that is not ready; an agent with a tool its role does not declare; readiness passed on the access preview; a widened profile after a catalog refresh going unnoticed; an agent holding a GitHub credential |
| INT-01, INT-02 | C2 Intake | A second initiative from the same brief; a trail outside the initiative's tree; an agent creating or closing an initiative, lane or step issue |
| HND-01 to HND-05 | C3 Handoff and ask | A tool call left unanswered past the gateway timeout; a call accepted from a caller not entitled to it; a commit of a path the pin does not name; a pull request opened at an `explicit` node without its authoriser; a question outside its step or to anyone but its owner persona |
| RTE-01 to RTE-05 | C4 Router | A transition the pin does not define; a next step chosen by Mandate rather than the pin; a step woken on a stale desk; work advanced while Paperclip or GitHub is unreachable |
| GTE-01 to GTE-05 | C5 Gates | A merge without `mandate/gate-decision` on the attested head; a signature by anyone but the holder; an App deciding; a re-signature after a push that changed a gated artifact |
| CEL-01 to CEL-05 | C6 Policy and ceiling | A ceiling action without a person's approval id; a ceiling tool run under a standing trust rule; a wait that turns into a yes on timeout; a person's answer relayed against the pin's rules |
| WCH-01, WCH-02 | C7 Watcher | An escalation dropped silently; an agent answering for the ceiling person; a stuck-step classifier of Mandate's own |
| LED-01 to LED-03 | C8 Ledger | An entry changed or deleted at runtime; an act without its actor; two entries for one idempotency key; a step lost, repeated or skipped across a restart |
| OPS-01 to OPS-03 | C9 Operator API | A call accepted without the operator token; a status read from anything but Temporal and the ledger; a trigger left unrecorded; a stop that leaves a step able to wake |

## 8. Quality attributes: how the design meets them

| Attribute | Design that delivers it |
| --- | --- |
| Autonomous execution | The router moves work on tool calls; Paperclip's watchdog re-wakes; timers escalate (C4, C7) |
| Integrity | Temporal plus idempotency keys (ER-01, ER-02); read before act (ER-03) |
| Auditability | Hash-chained ledger keyed to initiative and lane (C8); one issue tree per initiative |
| Authority | The holder signs, the App carries out; every App act records who caused it (ER-10) |
| Security | Only Mandate's Apps write; agents read through a read-only front; secrets as files (ER-08); ceiling tools need a person's approval id |
| Platform independence | REST and the tool gateway only; no plugin; the native-behaviour suite on every Paperclip upgrade (D6); unknown builds stop (ER-09) |
| Responsiveness | A tool call is answered inside the gateway timeout; slow work reports on the caller's issue |
| Buildability | Layers enforced by import-linter; pure rules in `engine/`; tests per ADR-012 |

## 9. Test strategy

ADR-012: nothing faked. `make test` runs `tests/unit/` only: pure rules, properties and simulation with an injected clock. `make verify` runs, against the verify deployment `make deploy` started on the existing infrastructure (EOQ-09), `tests/integration/` (each seam live: the pinned Paperclip with the native-behaviour checks, the GitHub sandbox repos with the Apps, Temporal and Postgres) and then `tests/verify/`: black-box scenarios, the end-to-end ones by real agents on Haiku 5.5, that trigger Mandate only through the operator ingress (C9, CTR-09) and judge only by the API's answers, the Paperclip issue tree and agent runs, GitHub pull requests and checks, and the ledger as the API shows it. They never import `src/`. The verifier runs them as a black box from G2 and watches Paperclip while they run. Every test carries its requirement marker (`@pytest.mark.req("<id>")`) with a product PRD requirement id, such as `GTE-03`.

## 10. Impact per repo

| Repo | Change |
| --- | --- |
| `mandate` | The service (ADR-001), its Compose stack (Postgres, Temporal, the `github-mcp-server` sidecar, a pinned Paperclip for the verify scenarios), the hiring manifest and policy files, the specification, plan and vision |
| `mandate-sandbox-meta`, `mandate-sandbox-svc` | The sandbox programme: the PM lane in G4 and G5, the spec lane in G6 |
| prayog-skills, launchpad | No change; pinned at rc.7. Gaps are Mandate's declared overrides and upstream reports (plan section 12) |
| Paperclip fork | No code change; a pinned build per environment |

## 11. Engineering decisions (KD, 9 Dec 2026)

The questions raised in G1 were settled by KD on 9 Dec 2026; each answer is written into its ADR's decision. The ids stay for traceability.

| Id | Question | Decision | ADR |
| --- | --- | --- | --- |
| EOQ-01 | `workflows/` at the top level or inside `engine/` | Top level, with `activities/`; the MCP interface lives in the API process | ADR-001 |
| EOQ-02 | Keep an outbox table | No outbox; every outward action is an idempotent activity and every ledger entry is unique on its idempotency key | ADR-003, ADR-011 |
| EOQ-03 | How answers, authorisations and rejected approvals reach Mandate without an event stream | Tools for anything that triggers an action (`authorise`, `sign_gate`, approved ceiling calls); state read on the next call or timer for answers that are only recorded; rejections and people's answers read from the card on the wait timer; each proved on 3190 before its code | ADR-004, ADR-007, ADR-010 |
| EOQ-04 | A desk per initiative per repo | `/desk/<programme>/<id>/<repo>` | ADR-006 |
| EOQ-05 | Where the hiring manifest lives | A YAML file per pin version in `mandate` (`config/pins/<pin>/hiring.yaml`) | ADR-009 |
| EOQ-06 | Capped loops: owner agent or person | The owner agent decides; `accept` and `extend` need the ceiling person's approval through `override_cap` | ADR-010 |
| EOQ-07 | The required check on programme repos in G5 | The pin's `mandate` ruleset on the sandbox repos only; Mandate's own repos stay without branch rules until after the lane walks | ADR-008 |
| EOQ-08 | How Mandate sees pushes and reviews on gate pull requests | A durable timer per open gate visit; webhooks later | ADR-008 |
| EOQ-09 | Where the verify scenarios run | On the existing infrastructure, named in `.env.verify` (KD, 9 Dec 2026): lab-postgres database `mandate_verify_<label>`, Temporal namespace `mandate`, Paperclip 3190 company "Mandate Sandbox"; `make deploy` starts only Mandate's containers; KD's walks use `.env.walk` and `mandate_walk_<label>` | ADR-012 |
| EOQ-10 | The ledger checkpoint repo | Deferred to the audit export wave; W2 keeps the hash chain only | ADR-011 |

Also settled: lane facts are a block in the lane issue's description (ADR-006); Temporal holds an initiative's working state with no mirror table (ADR-003); the gate App commits the drop (ADR-008); askers drop assign rights if the G3 proof holds (ADR-009).
