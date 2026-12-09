# ADR-009: Hiring, rights, effective tool profiles and persona overrides

- Date: 9 Dec 2026
- Plan: D3, D5, D7, D21, D23; component C1; risks 2 and 6
- Learnings: C1 to C4, F1 to F3, I1

## Context

Each persona in the pin is an agent, hired per programme. In G0 every persona that asks needed an override to ask through a child issue (F1), confirmations and holds needed the same (F2), and a decision-only step could not finish without a declared deliverable (F3). Tool access is part of hiring, and it drifts: the access preview reported `allowed` for an agent that had no tool (C2), a catalog refresh put a new tool straight into an existing profile (C3), and failed connects left hidden drafts (C4).

## Decision

**A hiring manifest per pin.** Mandate keeps, per pin version, a declared and versioned file that lists for each persona: its model (D7), the pin's skills it syncs, its Paperclip rights, its tool profile on each connection (ADR-004), and its override layer. It is validated by Pydantic at load, and every hire records the manifest's hash in the ledger.

**Hiring is a programme workflow** (ADR-003) that:

1. creates the Paperclip company for the programme and one agent per persona in the manifest;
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

Overrides are applied through Paperclip's instruction-bundle API with a base hash, so a concurrent edit is refused. Each applied override is recorded with the persona's hash before and after. The pin itself is never edited.

## Consequences

- A persona change is a manifest change in a pull request, re-applied by the hiring workflow and recorded.
- Readiness catches a widened or missing tool before a run does.
- Risk 2 (askers holding wide assign rights) is tested in G3: with `ask`, askers may no longer need `canAssignTasks`. Until then the ledger flags any assignment outside the pin's roles.

## Out of scope

- Several programmes sharing a specialist (G11); earned trust per agent setup (G10).
- Skill evals (G12).

## Open questions

1. **Where the hiring manifest lives.** Options: (a) a YAML file per pin version in the `mandate` repo (for example `config/pins/v3.0.0-rc.7/hiring.yaml`), loaded at start-up; (b) the policy file (ADR-010); (c) the programme's meta repo. Recommendation: (a). The manifest belongs to the pin version, not to a programme, and the earlier rule keeps programme overrides out of the meta repo.
2. **Askers' assign rights.** Options: (a) drop `canAssignTasks` and `interactions.canAssignTasksToAgents` from askers once `ask` works (proved in G3); (b) keep them. Recommendation: (a) if the G3 proof holds.
