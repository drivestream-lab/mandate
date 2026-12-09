# Specification

The rules' truth hierarchy for this repo (`.cursor/rules/spec-driven-development.mdc`):

| Order | Where | Answers |
| --- | --- | --- |
| 1 | `.cursor/rules/` | How we build (constitution, never edited here) |
| 2 | `product/` | What this repo builds |
| 3 | `adr/` | Why it is built this way (removed in G-1; the ADRs are being rewritten in G1) |
| 4 | `as-built/` | What is live, per requirement |

Programme-level documents: `product/INIT-MANDATE-001.md` (product PRD), `product/INIT-MANDATE-001-engineering.md` (engineering-ready PRD), `../vision.md` (product vision) and `../plan/implementation-plan.md` (waves and the WorkManifest).

Every pull request updates spec, tests and as-built together.
