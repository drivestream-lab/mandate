# ADR-005: Secrets and identities

- Date: 9 Dec 2026
- Plan: section 2 (principle 3), D21, D22, D23, D26; components C1, C3, C5
- Learnings: B1, B2, B3, D1, D6, G6

## Context

Only Mandate's GitHub Apps may write to programme repos, and no agent may hold a GitHub credential (plan principle 3, B1). G0 used the four existing Apps in fixed roles (B2) and showed that every act must name who did or authorised it: the Senior PM agent authorised PR #1874 (G6), KD authorised the un-promote revert (D6), KD approved the ceiling card (D1). An earlier incident showed that an empty token must never fall back to a person's login (ER-13).

## Decision

**Identities.**

| Identity | Kind | Used for |
| --- | --- | --- |
| `mandate-test-2` | GitHub App, forge | Commits after accepted handoffs, person-authorised forge actions such as a revert, opening and updating pull requests (ADR-007) |
| `mandate-test` | GitHub App, gate | The drop commit, the attestation review, gate labels, the `mandate/gate-decision` check and the merge (ADR-008) |
| `mandate-test-3` | GitHub App, read | Fronting agents' GitHub reads through `github-mcp-server --read-only` (ADR-004); later review and verify reads |
| `mandate-test-4` | GitHub App, held | Journeys that need an independent identity |
| Mandate's Paperclip board key | Paperclip API key | Mandate's REST calls: the issue tree (it creates initiative and lane issues as the board, ADR-006), hiring, profiles, watchdogs, reading state |
| Connector bearer tokens | Shared secret per connection | Paperclip's gateway calling `/mcp` and `/github/mcp`; caller headers are trusted only with a valid token |
| GitHub webhook secret | Shared secret per App | Verifying GitHub event signatures (if webhooks are used, ADR-008) |
| Postgres roles `mandate_owner`, `mandate_app` | Database | ADR-011 |

No new App is created (D21). Each environment has its own installations and keys; the sandbox installations reach only the sandbox repos.

**Who acts.** An agent acts under its own Paperclip identity. A person acts under their own Paperclip or GitHub identity. Mandate's Apps act only for a mechanical step the pin or a recorded decision requires, and every App act records the agent or person who caused it: the role agent behind a commit, the authoriser behind a pull request, the decider behind a signature, the approver behind a ceiling action. Mandate never calls GitHub with a person's credentials or a CLI that can fall back to a stored login; an empty or failed token stops the work (ER-13). Agents never run the prayog forge skills (`commit-workspace`, `open-pr`, `sync-board`).

**Secrets.** Secret values live outside every repo in `~/.mandate/secrets/<env>/` and reach containers as Docker secrets. Settings read file paths, never values, and fail at startup if a file is missing. Secrets never appear in the repo, artifacts, the ledger, logs, tool answers, test output or pull request text (ER-08). Agent workspaces and desks never mount the secrets directory. Installation tokens are minted in the Mandate process and never leave it.

## Consequences

- A leaked agent workspace yields no GitHub write path.
- Every write in GitHub traces to an App, and every App act traces through the ledger to an agent or person (ADR-011).
- Rotating a key is a file change and a restart; automated rotation is G13.

## Out of scope

- How the gate's holder is chosen (ADR-008, ADR-010); sandbox autonomy is agent for the signer, reviewer and verifier (D22).
- Credential rotation (G13).

## Open questions

None. The App roles are D21 as used in G0.
