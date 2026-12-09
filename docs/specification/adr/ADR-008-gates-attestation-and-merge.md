# ADR-008: Gates, attestation and merge

- Date: 9 Dec 2026
- Plan: D1, D20, D21, D22; component C5
- Learnings: section 1 (not proved in G0), G4, I2

## Context

A gate is a merge into `develop`, or from `develop` into `main` (the pin's `merge_gates`). In the pin's `mandate` enforcement profile a blocking reviewer line is met by "the decider's signed attestation at the gate, posted by the programme's merge App and enforced by `mandate/gate-decision` (the decider may be an agent)", and the ruleset requires that check with no required approvals. The pin's `sign-gate` skill says: drop, then sign; one approval per gate, never dismissed; the attestation is a YAML block in a GitHub Approve review on the attested head; labels follow (`{gate}/approved`, removing `{gate}/revised` and `{gate}/stale`). G0 did not prove the drop, the attestation, `sign_gate`, dismissal or merge; they are G5's. After the drop, a gated PRD can only be re-read at the facts head (G4).

## Decision

**A gate visit is a child workflow** of the initiative workflow (ADR-003), started by the router when the pin reaches a gate node (for W2, `prd` and `spec`). It opens a gate-visit issue under the lane, assigned to the gate's holder.

**The holder.** The pin names the decider persona (`intent-decider` at `prd`, `design-decider` at `spec`). Policy says whether the holder is that agent or a person. In the sandbox the holder is the agent (D22).

**The decision.** The holder reads the pull request through the read-only GitHub connection and calls `sign_gate` (`initiative`, `gate`, `decision` approve or refuse, `reasons`). A person holder decides on the pull request under their own GitHub identity instead, and Mandate reads that decision.

**On approve, Mandate runs the pin's "drop, then sign" with the gate App** (`mandate-test`):

1. Reads the facts at the pull request's head H with `check.py <gate> <id>`; anything but PASS refuses the signature with the findings.
2. Commits every `drop:` path the gate script prints as the next commit H′ of the same pull request.
3. Re-checks the facts at H with `check.py <gate> <id> --ref H`.
4. Builds the attestation with the pin's `attest.py <gate> <id> --pr <n> --facts-ref H` (every digest computed, never by hand) and submits it as the body of an Approve review on H′, with the decider named in the stamp.
5. Applies the gate labels as the pin says.
6. Posts `mandate/gate-decision` as success on H′.
7. Merges into the target branch with the merge method the pin's ruleset allows, pinned to H′.

Nothing is pushed between the attestation and the merge. Every step is written to the ledger (ADR-011).

**On refuse,** Mandate records the reasons, posts them on the gate-visit issue and the pull request, and the router follows the gate's `failed` outcome in the pin.

**A push after the approval** dismisses it. Mandate re-signs only when every gated artifact at the new head is byte-identical to the facts head H; otherwise it refuses, marks the visit stale, and the work goes back through the lane (G4).

**Accepted risks are the second key.** Where a loop's owner accepted failing rows (ADR-010), the gate script prints them and the holder sees every one before signing.

**After the merge** the router opens the next lane (`spec-lane` after `prd`) and closes the finished one (ADR-006).

## Consequences

- No agent and no App decides: the holder decides, and the App carries out the recorded decision.
- The required check ties the signature to one head; any later push voids it.
- The gate App is the only identity that merges into a governed `develop` or `main`.

## Out of scope

- Wave, release, rollout and closure gates and their run-signed evidence (G7 onwards). The earlier design's `mandate-verify` repo is deleted; how wave evidence is produced and signed is decided when G7 is planned.
- Earned autonomy (rungs, blind-first sealed calls, promotion and demotion): G10.
- Detecting merges made around the gate (the earlier design's bypass sweep): later wave.

## Open questions

1. **The required check on sandbox repos in G5.** KD paused branch rules while building (9 Dec 2026). That pause is written for Mandate's own repos; the pin's `mandate` profile asks Launchpad for a ruleset requiring `mandate/gate-decision` on programme repos. Options: (a) apply the `mandate` profile ruleset on the sandbox repos in G5, so a journey proves a merge without the check is refused; (b) no rulesets anywhere until after the lane walks. Recommendation: (a), for the sandbox programme only.
2. **How Mandate sees a push or a person's review on a gate pull request.** Options: (a) a durable timer per open gate visit reads the head and reviews (only Mandate's Apps push to initiative branches, so a foreign push is rare); (b) GitHub webhooks, which need an endpoint GitHub can reach. Recommendation: (a) for W2, with webhook ingress later.
3. **Which App commits the drop.** The plan says the gate App; the forge App makes every other commit. Chosen: the gate App, as the plan says, so the drop and the attestation share one identity.
