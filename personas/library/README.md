# Persona library

This folder holds the job descriptions Mandate hires agent team members from: one file per job,
written as the job really is done by a strong person in it. A member is its persona file. Mandate
reads only the YAML frontmatter (`title`, `discipline`, `level`, `role` as the delivery contract
names it, `stance` as one of builder, judge, owner, decider or coordinator, `reports_to` as
another persona's file name without `.md` or `board`, `model`, and `version`); the prose below it
is for the agent. Every hired persona is sent with `personas/shared/team-practice.md` appended.
KD reviews every change to a persona before any code uses it, and each change bumps `version` and
adds a line to the file's Changelog. `fleet/catalogue.yaml` hires from this folder, and a strict loader refuses a file with an unknown or missing key and a `reports_to` that names no persona or makes a cycle.

## Hired in W2 (ten)

`delivery-coordinator`, `head-of-product`, `senior-product-manager`, `product-manager`,
`product-reviewer`, `architect`, `tech-lead`, `engineer`, `quality-engineer`, `spec-reviewer`.
W2 stops at the spec gate, and the pin can check every lane these members run.

## Library only, not hired in W2 (seven)

These keep the org able to hire later. Each is hired only when the pin can check its work.

| Persona | Role, stance | Waits for |
|---|---|---|
| `software-engineer` | software-engineer, builder | the implement lane (rc.8 replaces it with build and integrate lanes) |
| `code-reviewer` | code-reviewer, judge | the implement lane (rc.8: `review-change`) |
| `platform-engineer` | platform-engineer, builder | the ops lane applied to platform work |
| `sre` | sre, builder | a lane in the pin (the contract lists the role as optional, no lane names it) |
| `security-engineer` | security-engineer, owner | the implement lane (the role is optional) |
| `release-manager` | release-decider, decider | a validator for the wave, release and rollout gates |
| `housekeeping-decider` | housekeeping-decider, decider | a validator for the closure gate and `incident-review` |

The build lane personas name the rc.7 skills and are revised when the pin moves to rc.8.
