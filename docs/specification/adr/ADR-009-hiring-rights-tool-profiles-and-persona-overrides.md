# ADR-009: Hiring, rights, effective tool profiles and persona overrides

- Date: 9 Dec 2026
- Plan: D3, D5, D7, D21, D23; component C1; risks 2 and 6
- Learnings: C1 to C4, F1 to F3, I1

## Context

Each persona in the pin is an agent, hired per programme. In G0 every persona that asks needed an override to ask through a child issue (F1), confirmations and holds needed the same (F2), and a decision-only step could not finish without a declared deliverable (F3). Tool access is part of hiring, and it drifts: the access preview reported `allowed` for an agent that had no tool (C2), a catalog refresh put a new tool straight into an existing profile (C3), and failed connects left hidden drafts (C4).

## Decision

**A hiring manifest per pin.** Mandate keeps, per pin version, a declared and versioned file that lists for each persona: its model (D7), the pin's skills it syncs, its Paperclip rights, its tool profile on each connection (ADR-004), and its override layer. The pin has roles, not personas, so each persona's job description (prose) is a file beside the manifest (`config/pins/<pin>/personas/`), ported from the persona library. It is validated by Pydantic at load, and every hire records the manifest's hash in the ledger.

**The pin at runtime** (KD, 9 Dec 2026). The pin's `workflow.yaml` and `delivery-contract.yaml` are vendored byte-exact from prayog-skills at the pinned commit into `config/pins/<pin>/`, with their sha256 in `pin.lock` beside them; there is one copy, which the unit tests read too. At start-up both processes load them with the pin reader (known tag and commit, schema, refusals) and check the hiring manifest against the pin: a persona's contract role must be a role of the contract and each of its skills a lane skill. A file that does not match its lock, an unknown pin, or a manifest that does not fit stops the start (ER-09); `/health` reports the pin as a dependency. Roles, skills, lanes, steps, outcomes, forge policy and gates are read from this pin only (ER-14); the router walks its nodes (ADR-007).

**Hiring is a programme workflow** (ADR-003) that:

1. takes the programme's existing Paperclip company, named in the deployment's settings, and creates one agent per persona in the manifest, superiors first, or puts an existing one back to the manifest in place (G3, 9 Dec 2026: a company's AI connection is a person's subscription login, so Mandate does not create companies; the company is infrastructure, like the database);
2. syncs the persona's skills from the pin;
3. applies the override layer;
4. grants rights by skill: personas that ask get the rights asking needs, nothing more;
5. registers the Mandate and GitHub read connections and binds the declared profile per role, default deny, with installs;
6. checks every agent's **effective** profile (never the access preview) against the manifest;
7. runs a model check per persona by a test-open (D7);
8. checks the Apps are installed on the programme's repos with the permissions their role needs.

**Readiness** means all of these have been verified. Each failure is shown with its cause, and no initiative starts on a programme that is not ready.

**Drift.** After every catalog refresh and every install, Mandate re-checks every agent's effective profile. A tool entry that is not in the manifest is removed from the profile and recorded, and the programme is not ready until the profiles match (C3). Hidden draft connections left by failed connects are reported, not worked around (C4).

**The persona override layer** (D5) is declared per pin and owned by Mandate. It sets:

- the turn contract: every step ends with `handoff`, Paperclip's finish, or a block;
- questions and confirmations through Mandate's `ask` tool to the owner, for every persona that asks (F1, F2);
- the handoff call and the answer format;
- the declared deliverable kind per step (a file, a decision comment, or none), so a decision-only step can finish (F3);
- tool use specific to a role, such as the decider's `sign_gate` and the authoriser's `authorise` (ADR-007).

- in the PRD lane (KD, 9 Dec 2026, after the first G4-07 walk): the product-manager's write-prd outcome follows the latest readiness report's recommendation (`promote` gives `promoted`; a rival only on the owner's choice), and the product-reviewer records a candidate decision its owner has not made as a finding in the manifest's top-level `pending_decisions` and hands off `findings`, instead of blocking. Both stay within the pin's outcomes (`overrides/prd-writer.md`, `overrides/readiness-reviewer.md`).

Overrides are applied through Paperclip's instruction-bundle API with a base hash, so a concurrent edit is refused. Each applied override is recorded with the persona's hash before and after. The pin itself is never edited.

**Settled (KD, 9 Dec 2026).** The hiring manifest is a YAML file per pin version in the `mandate` repo (`config/pins/v3.0.0-rc.7/hiring.yaml`), loaded at start-up. It belongs to the pin version, not to a programme, and programme overrides stay out of the meta repo. No persona holds `canAssignTasks` or `interactions.canAssignTasksToAgents`: the G3 proof (9 Dec 2026, `tests/integration/native/test_nested_ask.py`) showed an asker without them nests a question at depth 4 through `ask` and blocks its step on it. Askers hold the `ask` tool instead.

## Consequences

- A persona change is a manifest change in a pull request, re-applied by the hiring workflow and recorded.
- Readiness catches a widened or missing tool before a run does.
- Risk 2 (askers holding wide assign rights) is closed by the G3 proof: askers ask through `ask` and hold no assign rights.

## Out of scope

- Several programmes sharing a specialist (G11); earned trust per agent setup (G10).
- Skill evals (G12).
