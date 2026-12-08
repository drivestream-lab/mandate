"""Journey: a person dismissing Mandate's Approve by hand is final for that head.

A real work item is walked to the prd gate and signed on H'. A person dismisses the gate App's
Approve. The next sign records `approve-dismissed`, signs nothing and names the dismisser; a
person's comment does not reopen it; no later sign signs that H'. A push to a new head restarts at
step 1 and the new head is signed.
"""

import pytest

from src.models.gate_sign_models import SignOutcomeType
from src.models.lane_models import LaneStatusType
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

    # A person puts the papers back (a push to a new head) and resumes the item. The lane runs
    # the gate again (the next visit), restarts at step 1 on the new head, the decider signs it,
    # a new drop commit is made, and the pull request merges after the window.
    pushed = pull.restore(dropped, facts_head)
    assert pushed != head
    done = await walk.resume_the_walk()
    assert done.status is LaneStatusType.COMPLETE, (done.waiting_reason, done.history)
    steps = await walk.steps()
    assert "restarted" in steps and steps.count("signed") == 2, steps
    merged = pull.merged()
    assert merged and (await walk.lane.services.ledger.verify()).is_intact
