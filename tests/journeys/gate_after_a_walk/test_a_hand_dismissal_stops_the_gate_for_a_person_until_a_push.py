"""Journey: a person dismissing Mandate's Approve by hand is final for that head.

A real work item is walked to the prd gate and signed on H'. A person dismisses the gate App's
Approve. The next sign records `approve-dismissed`, signs nothing and names the dismisser; a
person's comment does not reopen it; no later sign signs that H'. A push to a new head restarts at
step 1 and the new head is signed.
"""

import pytest

from src.models.gate_sign_models import SignOutcomeType
from tests.journeys.gate_after_a_walk.gate_walk import GateWalk

pytestmark = pytest.mark.gate_app_only


@pytest.mark.req("REQ-63")
async def test_a_hand_dismissal_stops_the_gate_for_a_person_until_a_push(
    gate_walk: GateWalk,
) -> None:
    walk, pull = gate_walk, gate_walk.pull
    facts_head = pull.head_sha()
    signed = await walk.sign()
    assert signed.kind is SignOutcomeType.SIGNED and signed.head is not None, signed.reason
    head = signed.head
    dropped = pull.removed_between(facts_head, head)
    approve = pull.gate_approves()
    assert len(approve) == 1
    pull.dismiss_review(approve[0].id)

    stopped = await walk.sign(facts_head)
    assert stopped.kind is SignOutcomeType.STOPPED_FOR_PERSON, (stopped.kind, stopped.reason)
    assert "dismissed" in stopped.reason
    assert "approve-dismissed" in await walk.steps()
    assert pull.gate_approves() == []

    # A person's comment does not reopen the head, and no later sign signs it.
    pull.comment_as_person("I dismissed it on purpose; leave it.")
    again = await walk.sign(facts_head)
    assert again.kind is SignOutcomeType.STOPPED_FOR_PERSON, (again.kind, again.reason)
    assert pull.gate_approves() == []
    assert (await walk.steps()).count("signed") == 1

    # A push to a new head restarts at step 1: the new head is signed.
    pushed = pull.restore(dropped, facts_head)  # a person puts the papers back
    assert pushed != head
    fresh = await walk.sign(pushed)
    assert fresh.kind is SignOutcomeType.SIGNED, (fresh.kind, fresh.reason)
    assert "restarted" in await walk.steps()
    assert (await walk.evaluate())[0] == "success"
    assert (await walk.lane.services.ledger.verify()).is_intact
