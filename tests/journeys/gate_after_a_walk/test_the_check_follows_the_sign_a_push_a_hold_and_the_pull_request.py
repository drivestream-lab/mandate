"""Journey: mandate/gate-decision follows the pin across a sign, a push, a hold and the pull
request itself.

A real work item is walked to the prd gate on the sandbox meta repo. The check fails until the gate
App has signed (another login's Approve counts for nothing), passes on the signed head, fails after
a push, and the sign restarts on the new head. A `hold` label fails the check by name, stands
across a new head, and makes the sign refuse until a person takes it off. A retargeted pull
request and a second open pull request on the same head fail the check; a stacked pull request
does not block its signed parent.
"""

import pytest

from src.models.gate_sign_models import SignOutcomeType
from tests.journeys.gate_after_a_walk.gate_walk import GateWalk

pytestmark = pytest.mark.gate_app_only


@pytest.mark.req("REQ-63")
@pytest.mark.req("REQ-121")
async def test_the_check_follows_the_sign_a_push_a_hold_and_the_pull_request(
    gate_walk: GateWalk,
) -> None:
    walk, pull = gate_walk, gate_walk.pull
    hold = (await walk.signing()).pin.contract.derived_labels.hold
    facts_head = pull.head_sha()

    # Nobody has signed: the check fails, and another login's Approve counts for nothing.
    state, reason = await walk.evaluate()
    assert state == "failure" and "no Approve from the gate App" in reason, (state, reason)
    assert pull.gate_decision("failure") is not None
    pull.approve_as_other(f"Head: {facts_head}")
    state, reason = await walk.evaluate()
    assert state == "failure" and "no Approve from the gate App" in reason, (state, reason)
    assert "signed" not in await walk.steps()  # no success without a sign entry in the ledger

    # The gate App signs: the check passes on the new head H'.
    signed = await walk.sign()
    assert signed.kind is SignOutcomeType.SIGNED, signed.reason
    state, reason = await walk.evaluate()
    assert state == "success", reason
    assert pull.gate_decision("success") is not None
    assert (await walk.steps()).count("signed") == 1
    assert signed.head is not None
    dropped = pull.removed_between(facts_head, signed.head)  # the papers the drop took off
    assert dropped

    # A person's push after the Approve: the check fails; the sign restarts on the new head.
    pushed = pull.restore(dropped, facts_head)  # a person puts the papers back
    state, reason = await walk.evaluate()
    assert state == "failure" and pull.gate_decision("failure") is not None, (state, reason)
    resigned = await walk.sign(pushed)
    assert resigned.kind is SignOutcomeType.SIGNED, (resigned.kind, resigned.reason)
    assert "restarted" in await walk.steps()
    assert (await walk.evaluate())[0] == "success"

    # A person's `hold` fails the check by name and stands across a new head; the sign refuses.
    pull.add_label(hold)
    state, reason = await walk.evaluate()
    assert state == "failure" and hold in reason, (state, reason)
    held_head = pull.restore(dropped, facts_head)
    state, reason = await walk.evaluate()
    assert state == "failure", (state, reason)
    refused = await walk.sign(held_head)
    assert refused.kind is SignOutcomeType.REFUSED and hold in refused.reason, refused
    pull.remove_label(hold)  # a person takes it off: the sign goes on
    signed = await walk.sign(held_head)
    assert signed.kind is SignOutcomeType.SIGNED, (signed.kind, signed.reason)
    assert (await walk.evaluate())[0] == "success"

    # A stacked pull request on this branch does not block its signed parent.
    stacked = pull.open_stacked("stacked-on-the-parent")
    state, reason = await walk.evaluate()
    assert state == "success", (stacked, reason)

    # A second open pull request on the same head fails the check, naming it.
    twin = pull.open_twin("twin")
    state, reason = await walk.evaluate()
    assert state == "failure" and f"#{twin}" in reason, (state, reason)

    # A retargeted pull request fails at its next evaluation, without a new sign.
    pull.close_extra()
    assert (await walk.evaluate())[0] == "success"
    pull.retarget("main")
    state, reason = await walk.evaluate()
    assert state == "failure" and "does not merge into main" in reason, (state, reason)
    assert (await walk.lane.services.ledger.verify()).is_intact
