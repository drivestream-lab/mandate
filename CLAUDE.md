# Mandate: guide for Claude Code

@AGENTS.md

## Load the constitution first

`AGENTS.md` (managed by Launchpad, never edit its harness block) points at the shared rules. Claude Code does not load `.mdc` files on its own, so before any change read:

1. `.cursor/rules/code-guidelines-index.mdc`, then every rule it lists that applies to the change (at minimum `architecture.mdc`, `strong-typing.mdc`, `python-imports.mdc`, `dependency-injection.mdc`, `repository-pattern.mdc`, `pydantic-schemas.mdc`, `testing-verify-flows.mdc`, `database-migrations.mdc`, `spec-driven-development.mdc`).
2. `docs/specification/README.md`, then `docs/specification/product/mandate-core.md`.
3. Your task in the WorkManifest section (section 14) of the plan, `docs/plan/implementation-plan.md`.

Never edit `.cursor/rules/` or `prayog-skills/` here. Rule changes go upstream as pull requests.

## Greenfield (since 8 Dec 2026)

The code tree is greenfield per the re-plan in `docs/plan/implementation-plan.md` (wave G-1). `src/` is an empty package; the old code, the old ADR set, journeys, policy and design notes are deleted. Ports come from the `pre-greenfield` tag (develop 46046c9) and `pre-greenfield-r6b`: read old code there, port it task by task, never restore it wholesale. ADRs are renumbered from ADR-001 in G1 (plan section 10); the numbers below refer to that new set, which is written in G1-01. Modules and journeys named below are read from the tags until the plan replaces them. `make deploy` and `make verify` run nothing until G2.

## Build mode: two people, two accounts, local verification

Until Mandate governs its own development (programme two), Mandate is built by Claude Code with human accounts (KD, 9 Dec 2026). There are no build Apps, no external runner and no challenger. The flow replaces the prayog wave workflow described in `AGENTS.md`:

1. **Builder (`0xbeefdead`).** Builds a whole phase (one phase of `docs/plan/todo.md`) by following the plan, on one branch in its own local worktree, task by task, with one local commit per task. `make check` and `make test` run on every commit through pre-commit. It shows all unit tests passing (the test count in the commit or the hand-over), then tells the verifier the head sha. It does not push yet.
2. **Verifier (`nikd10x`), once per phase, not per task** (KD, 9 Dec 2026). Works in the builder's own worktree path (no clone), after confirming the tree is clean (`git status` empty) and HEAD is the sha it was given. It runs `make deploy` and then `make verify` as a **black box**: it judges only by what the deployed system does, not by reading the code. It edits nothing.
3. **Monitor loop.** While verify runs, the verifier posts progress on whether the work is running in Paperclip (the step issues and agent runs of the `tests/verify/` scenarios) until it is done or an error occurs. On an error it sends the builder an error report: the first real error, where it was seen (issue, run or log) and the exit criterion involved. The builder fixes and commits locally, and the loop repeats until verify passes.
4. **Pull request, one per phase.** Only after verify passes the builder pushes and opens the phase's PR into `develop`. The other user (not the author) merges it **before** the next phase's work starts. Nothing merges into `main` until KD says so.
5. **No ruleset while building** (KD, 9 Dec 2026): `develop` and `main` have no branch rules; the verify step is the control. Branch rules are discussed again after the PM lane and spec lane walks. The PR's `ci` job runs `make setup` plus the pre-commit hooks. Verification is local, as in the abhilekh project.

The verifier's black-box verify and monitor loop start in G2, when `make deploy` and `make verify` first run something. Phases before G2 (G-1, G0, G1) close on `make check`, `make test` and KD's review, with no verifier step.

| `AGENTS.md` (prayog v2) says | Here, instead |
| --- | --- |
| One Draft PR per wave, opened after `/loop-spec` | **One PR per phase** of `docs/plan/todo.md`, one commit per task inside it, opened only after the phase verify passes |
| Human applies `wave-accepted`; merges at signoff nodes | The other user merges the PR; there is no label flow |
| Work tracked on the org Project board | No board. The WorkManifest and `docs/specification/as-built/` are the record |
| Forge skills do branch, commit, push, PR | Do them directly with `git` and `gh` as your own account, run with `env -u GITHUB_TOKEN -u GH_TOKEN` |

Roles live in `.claude/agents/`: `builder` and `verifier`. Models are chosen per task: Sonnet by default, Haiku for mechanical work, Opus where the task needs it.

The prayog content skills (`/spec-draft`, `/loop-spec` and the like) are not used for this build.

## Every phase and task

- **Branch:** one per phase, `feature/INIT-MANDATE-001-g<n>-<phase-slug>` from `origin/develop`, in its own worktree. Use `fix/` or `chore/` for fixes and housekeeping.
- **Commit per task:** each WorkManifest task is one local commit (fix-round commits on top). If a task needs more than its scope, stop and say so; do not widen it.
- **Same commit:** code, tests, the spec if behaviour changes, and the task's rows in `docs/specification/as-built/requirements.md`.
- **Checks** (the PR's `ci` job runs `make setup` and the pre-commit hooks):
  - by the builder on every commit: `make check` (Black, Ruff, pyright strict, import-linter) and `make test` (`tests/unit/` only: pure rules, properties, simulation)
  - by the verifier at the end of the phase, as a black box in the same clean worktree: `make deploy`, then `make verify`, which runs `tests/integration/` (each seam live) and then `tests/verify/` (black-box scenarios, including the end-to-end flows the phase touches, that trigger Mandate only through the operator API ingress and never import `src/`) against the local ephemeral stack; they run nothing until G2
- **PR body:** initiative `INIT-MANDATE-001`, the phase and its task ids, spec paths, verify command, and the verifier's result.
- **Tracker:** tick each task's item in `docs/plan/todo.md` in the task's commit; the phase PR adds its number to the phase.

## Non-negotiables

- **No fakes** (ADR-012). Test against the real Paperclip (ephemeral pinned instance) and real GitHub sandbox repos. Where a condition cannot be produced live, unit-test the pure function that handles it.
- **Purpose names in code** (ADR-001). No requirement ids (such as `GTE-03`), CTR, AD or PL ids in module, file, function, test or fixture names. Ids appear in code only as `@pytest.mark.req("GTE-03")` traceability markers.
- **Typing** per the rules: pyright strict, Pydantic v2 at every boundary, `StrEnum` with a `Type` suffix, no `Any`, no `# type: ignore`, no `TYPE_CHECKING` imports.
- **Layers** per ADR-001: pure rules in `engine/` import no IO; only `infra_services/` talk to Paperclip, GitHub, Temporal or LiteLLM; extension points are `Protocol`s with a `StrEnum` registry bound in `di/modules/`.
- **Database** per ADR-011: a schema per capability; `mandate_app` may only insert and select on `ledger.entries`; migrations are created with `scripts/create_postgres_migration.sh` and applied only by a human.
- **Secrets** never in the repo, logs, ledger or test output (ADR-005). Settings read file paths under `~/.mandate/secrets/<env>/`.
- **Mandate never judges** (ER-04). Its code applies typed rules, schema checks and comparisons; judgement is a role agent's call or a human's decision.
- **Unknown means stop** (ER-09). An unrecognised Paperclip release, contract block version or signature stops the work and escalates; never fall back to a default.
- **Avoid em dashes** in docs, comments and PR text.

## When unsure

Ask KD in the chat or the PR. Do not guess intent from code that is not there yet.
