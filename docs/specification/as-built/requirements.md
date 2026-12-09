# As-built: requirements status

One row per requirement. Each pull request that changes a requirement's status updates its row in the same PR (same-PR discipline). Statuses: `not started`, `implemented`, `unit-tested`, `live-verified`; a row past `not started` needs a test carrying its `@pytest.mark.req("<id>")` marker, or `make test` fails.

Requirement text and acceptance live in `product/INIT-MANDATE-001.md` (section 6); this table tracks status only. Reset on 9 Dec 2026 (G1b) to the renumbered requirements; nothing is built yet.

| Requirement | Wave | Status | Evidence (PR, test, run) |
| --- | --- | --- | --- |
| HIR-01 | G3 | implemented | G3-01, G3-03: tests/unit/test_hiring_manifest.py, tests/unit/test_agent_rules.py; tests/integration/hiring/test_hiring.py (run on 3190, 9 Dec 2026: ten agents put back to the manifest, a second hire changes nothing, a missing persona created) |
| HIR-02 | G3 | implemented | G3-02: tests/unit/test_persona_overrides.py; tests/integration/hiring/test_persona_overrides.py (run on 3190, 9 Dec 2026: applied to the product-manager with a base hash, a stale base hash refused) |
| HIR-03 | G3 | implemented | G3-04: tests/unit/test_tool_access_rules.py; tests/integration/hiring/test_tool_access.py (run on 3190, 9 Dec 2026: every agent's effective tools are exactly its role's; an explicit policy per Mandate tool) |
| HIR-04 | G3 | implemented | G2-10, G3-04: tests/integration/test_github_front.py; tests/integration/hiring/test_tool_access.py (the GitHub connection holds read tools only, and a block policy refuses every write) |
| HIR-05 | G3 | implemented | G3-05: tests/unit/test_profile_rules.py; tests/integration/hiring/test_profile_checks.py (run on 3190, 9 Dec 2026: a foreign profile bound to the coordinator found in its effective profile, unbound and recorded) |
| HIR-06 | G3 | implemented | G3-06: tests/unit/test_app_check_rules.py; tests/integration/hiring/test_readiness.py (run on 3190 with agent runs, 9 Dec 2026: a model-check run succeeded for each of the ten agents; the four Apps installed on both sandbox repos with their roles' permissions; a passed check is kept in the ledger). G3-08: tests/verify/hiring/test_hiring_scenario.py (black box through the ingress, judged by the API and Paperclip; passed on 3190, 9 Dec 2026) |
| INT-01 | G4 | live-verified | G4-01: tests/verify/test_operator_ingress_scenario.py (a brief through POST /api/v1/initiatives opens the root, the unassigned lane issue with its facts and write-outline for the product-manager; the same brief names the same initiative; stop cancels the tree; make verify with agent runs, 9 Dec 2026) |
| INT-02 | G4 | live-verified | G4-01: tests/verify/test_operator_ingress_scenario.py (a brief through POST /api/v1/initiatives opens the root, the unassigned lane issue with its facts and write-outline for the product-manager; the same brief names the same initiative; stop cancels the tree; make verify with agent runs, 9 Dec 2026) |
| HND-01 | G4 | live-verified | G4-03: check.py in the same turn as the handoff, the manifest's handoff read and its next node held against the pin; a call for an initiative that does not run is refused (tests/integration/test_mcp_interface.py, tests/integration/test_initiative_workflow.py); live walk on 3190, 9 Dec 2026, INIT-MANDATE-2FAB32: the product-manager (Haiku) asked the senior-product-manager three questions through `ask`, wrote the outline, handed off once and was accepted; the forge App (mandate-test-2[bot]) committed docs/outline to initiative/INIT-MANDATE-2FAB32 (542835e1), the desk followed, check.py passed again at that head, and Mandate closed MAN-648 |
| HND-02 | G4 | implemented | G4-02 (ask): only the asking issue's assignee, inside the initiative's tree, to an owner the pin names (tests/unit/test_ask_question.py). G4-03 (handoff): only the open step's assignee, from its issue, for its node; any other call refused and recorded (tests/unit/test_handoff_commit.py, tests/integration/test_initiative_workflow.py). G4-04 (authorise): only the open external action's assignee, from its issue; refusals recorded (tests/unit/test_authorise.py) |
| HND-03 | G4 | live-verified | G4-03: forge paths from the pin only (tests/unit/test_handoff_commit.py), the Git Data API commit and desk follow (tests/integration/test_forge_commit.py); live walk on 3190, 9 Dec 2026, INIT-MANDATE-2FAB32: the product-manager (Haiku) asked the senior-product-manager three questions through `ask`, wrote the outline, handed off once and was accepted; the forge App (mandate-test-2[bot]) committed docs/outline to initiative/INIT-MANDATE-2FAB32 (542835e1), the desk followed, check.py passed again at that head, and Mandate closed MAN-648 |
| HND-04 | G4 | implemented | G4-04: `authorise` (initiative, step, authorise or hold, reason) only from the open external action's assignee and issue (tests/unit/test_authorise.py); on authorise the forge App opens the pull request with the handoff's title and Mandate's body (artifact, changes, check, authoriser), draft as the pin says; recorded as authorisation (authoriser = the gateway's caller) and pull-request-opened |
| HND-05 | G4 | live-verified | G4-02: tests/unit/test_ask_question.py; tests/integration/native/test_nested_ask.py (run on 3190 with an agent run, 9 Dec 2026: the product-manager, with no assign rights, asked twice from a step at depth 3, once by decision kind `shape` (to the senior-product-manager) and once the head-of-product; Mandate added each question to the step's blockers and the step blocked on both; question-asked recorded under the initiative with root_issue_id and decision kind). Answers are recorded as question-answered (comment id and digest) when the asker next asks or hands off |
| RTE-01 | G2 | live-verified | G2-07: tests/unit/test_pin_reader.py. G4-05a: the pin read at runtime from the vendored files and pin.lock, the hiring manifest checked against it at start (tests/unit/test_pin_at_start.py); a worker with a tampered pin file refuses to start (tests/integration/test_pin_at_start.py, run against the verify deployment's settings, 9 Dec 2026) |
| RTE-02 | G4 | implemented | G4-05: the router walks workflow.yaml's nodes from the step's outcome: a skill node opens a step (its next round when it ran before) for the persona holding the skill, a non-blocking gate with one lead is passed, a blocking gate holds the lane, an explicit external action opens an authorise step for the lane's owner (tests/unit/test_router.py); lane facts rewritten on every move |
| RTE-03 | G4 | implemented | G4-05: an outcome or node the pin does not define is refused; `stop` closes the lane and the root; a loop at `max-rounds` escalates instead of looping (tests/unit/test_router.py) |
| RTE-04 | G6 | not started | |
| RTE-05 | G5 | implemented | G4-05 (part): before a step wakes, its desk follows the branch head and a desk with changes no step handed off stops the step. The rest of RTE-05 is G5 |
| GTE-01 | G5 | not started | |
| GTE-02 | G5 | not started | |
| GTE-03 | G5 | not started | |
| GTE-04 | G5 | not started | |
| GTE-05 | G5 | not started | |
| CEL-01 | G5 | not started | |
| CEL-02 | G5 | unit-tested | G3-05 (part): a trust rule on a ceiling tool fails readiness (tests/unit/test_profile_rules.py); the ceiling tools come in G5 |
| CEL-03 | G5 | not started | |
| CEL-04 | G5 | not started | |
| CEL-05 | G5 | not started | |
| WCH-01 | G4 | live-verified | G4-06: Mandate sets the coordinator's task watchdog on each step as it opens it (never on the lane issue) and removes it before the step goes done; at rest means no turn in progress, a quiet open run included (MAN-611; tests/unit/test_watch_rules.py); tests/integration/native/test_native_behaviour.py run on 3190 with an agent run, 9 Dec 2026: fired once at rest with no turn in progress at the trigger, a turn completed before it, removed before done |
| WCH-02 | G5 | not started | |
| LED-01 | G2 | live-verified | G2-02: tests/unit/test_ledger_chain.py (property tests); tests/integration/test_ledger_database.py (make verify, 9 Dec 2026) |
| LED-02 | G5 | implemented | G4-03 (part): every handoff answer, forge commit and step close is a ledger entry under the pin's version stamp with payload.root_issue_id (live walk on 3190, 9 Dec 2026, INIT-MANDATE-2FAB32: the product-manager (Haiku) asked the senior-product-manager three questions through `ask`, wrote the outline, handed off once and was accepted; the forge App (mandate-test-2[bot]) committed docs/outline to initiative/INIT-MANDATE-2FAB32 (542835e1), the desk followed, check.py passed again at that head, and Mandate closed MAN-648). The rest of LED-02 is G5 |
| LED-03 | G2 | live-verified | G2-02: tests/unit/test_ledger_chain.py; tests/integration/test_ledger_database.py and test_initiative_workflow.py (make verify, 9 Dec 2026) |
| OPS-01 | G2 | live-verified | G2-13: tests/unit/test_operator_ingress.py; tests/verify/test_operator_ingress_scenario.py (make verify, 9 Dec 2026) |
| OPS-02 | G2 | live-verified | G2-13: tests/verify/test_operator_ingress_scenario.py (the workflow position and its ledger entries, make verify, 9 Dec 2026) |
| OPS-03 | G4 | live-verified | G4-01: tests/verify/test_operator_ingress_scenario.py (a brief through POST /api/v1/initiatives opens the root, the unassigned lane issue with its facts and write-outline for the product-manager; the same brief names the same initiative; stop cancels the tree; make verify with agent runs, 9 Dec 2026) |

## Native-behaviour checks (G2-11, ADR-012)

Run on the pinned build on 3190 (9 Dec 2026), with agent runs where a check needs one:

- The gateway timeout: a handoff on a paused initiative is answered `queued` inside the gateway's tool timeout and goes on after resume (`tests/integration/native/test_gateway.py`).
- Ask-first: an Action Request per call; approved, Paperclip executes the call and Mandate records `approved-action:<id>`; declined, nothing runs. The board key may approve and decline through the API (same test).
- Effective profiles include every profile bound to the agent (`test_native_behaviour.py`; G3-05 checks them per role).
- A question nested at depth 4 through `ask` by an asker without assign rights (`test_nested_ask.py`).
- A tree hold pauses and resumes a lane; an unassigned lane issue stays quiet (`test_native_behaviour.py`).
- A step watchdog does not fire while the step's run is live, fires once when the step stalls at rest, and ends with the step (`test_native_behaviour.py`; the design moved from a lane watchdog to a watchdog per step, ADR-006).
