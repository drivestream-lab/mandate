# Journeys

Journeys run against the real sandbox repos and a real ephemeral stack. Run them with
`make journeys ARGS="tests/journeys/<folder>"`, always without KD's token.

## Signing a gate (tests/journeys/sign_a_gate)

Three identities, all GitHub Apps: Mandate's own test App (reads and posts the check), the
author `mandate-builder` (opens the pull requests) and the signer `mandate-challenger` (holds the
sandbox gates at L0 in the test gate configuration). The author and signer tokens come from the
environment; the test never reads a private key under `~/.mandate/secrets/build`. Mint them with
the swarm script and run:

```bash
R='["mandate-sandbox-meta","mandate-sandbox-svc"]'
MANDATE_JOURNEY_SIGNER_TOKEN="$(MANDATE_SWARM_REPOS_JSON=$R scripts/swarm/app_token.sh challenger)" \
MANDATE_JOURNEY_AUTHOR_TOKEN="$(MANDATE_SWARM_REPOS_JSON=$R scripts/swarm/app_token.sh builder)" \
env -u GITHUB_TOKEN -u GH_TOKEN make journeys ARGS="tests/journeys/sign_a_gate"
```

A missing token fails the run at once. Installation tokens last one hour.

## Choosing the test App (parallel runs)

Every journey's sandbox work acts as a test App, and GitHub's hourly quota is per installation.
To run journeys in parallel, give each run its own App with `MANDATE_JOURNEY_TEST_APP`:

| Value | App | Folder |
| --- | --- | --- |
| `test` (default) | mandate-test (5832609) | `~/.mandate/secrets/test/` |
| `test-2` | pool App 6004109 | `~/.mandate/secrets/test-2/` |
| `test-3` | pool App 6004140 | `~/.mandate/secrets/test-3/` |
| `test-4` | pool App 6004159 | `~/.mandate/secrets/test-4/` |

```bash
MANDATE_JOURNEY_TEST_APP=test-2 env -u GITHUB_TOKEN -u GH_TOKEN \
  make journeys ARGS="tests/journeys/hostile_bug_report"
```

Rules:

- Only one run per App at a time. Two runs on the same App share one quota, and the sandbox
  repos have one installation per App, so run at most four journeys at once (one per App).
- Pool Apps (`test-2` to `test-4`) are installed on `mandate-sandbox-meta` and `mandate-sandbox-svc`
  and do branch, pull request, issue, comment and file work only. No journey calls a ruleset or
  repository-settings endpoint as a pool App: the only journey that reads rulesets
  (`release_a_wave`) is a gate journey.
- Gate journeys always run as mandate-test. The sandbox ruleset accepts `mandate/gate-decision` only
  from App 5832609. Every journey that posts it or relies on it counting (`sign_a_gate`,
  `work_changes_after_approval`, `release_a_wave`) carries `pytestmark = pytest.mark.gate_app_only`.
  Selecting any of them with a pool App stops the run at collection with a message, before the
  stack starts. Mark a new journey `gate_app_only` if it posts or relies on that check, or merges
  through a gate.
- An unknown value of `MANDATE_JOURNEY_TEST_APP` fails the run. `MANDATE_TEST_SECRETS_DIR` still
  overrides the folder, but a gate journey also checks that the App id is 5832609.
