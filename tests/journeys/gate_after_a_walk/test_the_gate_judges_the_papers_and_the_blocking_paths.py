"""Journey: check.py judges the papers at the gate, and a change under a blocking path needs its
own decider.

Each test walks its own work item to the prd gate. A change under `.github/workflows/` (the
release-decider's blocking line) is pushed before the intent-decider signs with a valid
attestation: the check fails with the reviewers condition named and the sign takes its Approve
back. With the promoted PRD taken off the branch, check.py prd at the new head fails: the gate
ends with no drop and no sign entry. A pull request that changes only the PRD and its drop is the
signed one of the other journeys, and it passes.
"""

import pytest

from src.models.gate_sign_models import SignOutcomeType
from tests.journeys.gate_after_a_walk.gate_walk import GateWalk

pytestmark = pytest.mark.gate_app_only


@pytest.mark.req("REQ-63")
@pytest.mark.req("REQ-121")
async def test_a_pull_request_with_a_change_under_a_blocking_path_fails_the_reviewers_condition(
    gate_walk: GateWalk,
) -> None:
    walk, pull = gate_walk, gate_walk.pull
    pushed = pull.push_file(
        ".github/workflows/journey.yml", "name: journey\non: workflow_dispatch\n"
    )

    outcome = await walk.sign(pushed)

    assert outcome.kind is SignOutcomeType.CHECK_FAILED, (outcome.kind, outcome.reason)
    assert "reviewers" in outcome.reason, outcome.reason
    assert pull.gate_approves() == []  # Mandate took its own Approve back
    state, reason = await walk.evaluate()
    assert state == "failure" and "reviewers" in reason, (state, reason)
    assert "approve-retracted" in await walk.steps()


@pytest.mark.req("REQ-63")
async def test_a_gate_whose_papers_fail_check_py_ends_with_no_drop_and_no_sign_entry(
    gate_walk: GateWalk,
) -> None:
    walk, pull = gate_walk, gate_walk.pull
    prd = f"docs/prd/{walk.state.initiative_id}.md"
    broken = pull.delete_file(prd)  # the promoted PRD is gone: unpromoted-prd

    outcome = await walk.merges.check_facts(walk.github, await walk.signing(broken))

    assert isinstance(outcome, str) and outcome, outcome  # check.py failed: the gate ends here
    steps = await walk.steps()
    assert "drop-committed" not in steps and "signing" not in steps and "signed" not in steps
    assert pull.head_sha() == broken  # nothing was committed on top
