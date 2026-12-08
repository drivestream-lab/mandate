"""Journey: a head that returns to a signed commit needs a new sign; the old Approve counts for
nothing, no other login's Approve revives it, and the sign restarts with a `restarted` entry.

A real work item is walked to the prd gate and signed on H'. The branch moves to another commit
and back to H' (a force push). GitHub shows the old Approve on H' again, but its timeline shows the
pushes after it: the check fails naming them, an Approve by another login or by the gate App's old
review does not revive it, and a new sign on the same H' (a new epoch after `restarted`) posts one
new Approve that the check passes.
"""

import pytest

from src.models.gate_sign_models import SignOutcomeType
from tests.journeys.gate_after_a_walk.gate_walk import GateWalk

pytestmark = pytest.mark.gate_app_only


@pytest.mark.req("REQ-63")
@pytest.mark.req("REQ-121")
async def test_a_head_that_returns_to_a_signed_commit_is_signed_again(gate_walk: GateWalk) -> None:
    walk, pull = gate_walk, gate_walk.pull
    facts_head = pull.head_sha()
    signed = await walk.sign()
    assert signed.kind is SignOutcomeType.SIGNED and signed.head is not None, signed.reason
    head = signed.head
    assert (await walk.evaluate())[0] == "success"
    old = pull.gate_approves()
    assert len(old) == 1
    old_id, old_body = old[0].id, old[0].body or ""

    pull.push("away")
    pull.force_push_to(head)  # the head is H' again, as it was when the Approve was posted
    assert pull.head_sha() == head
    # (The sandbox ruleset dismisses a stale Approve on a push, so GitHub may show the old one as
    # dismissed; the gate does not rely on that: the ledger's epoch and the push scan decide.)

    # The old Approve does not count: the check fails at gate-approve.
    state, reason = await walk.evaluate()
    assert state == "failure" and "gate-approve" in reason, (state, reason)
    assert pull.gate_decision("failure") is not None

    # Another login's Approve on the returned head, carrying the same attestation, does not
    # revive it either.
    pull.approve_as_other(old_body)
    state, reason = await walk.evaluate()
    assert state == "failure" and "gate-approve" in reason, (state, reason)

    # A new sign on the same H' restarts at step 1 (a `restarted` entry) and posts one Approve.
    again = await walk.sign(facts_head)
    assert again.kind is SignOutcomeType.SIGNED and again.head == head, (again.kind, again.reason)
    assert "restarted" in await walk.steps()
    standing = pull.gate_approves()
    assert len(standing) == 1 and standing[0].id != old_id and standing[0].commit_id == head
    state, reason = await walk.evaluate()
    assert state == "success", reason
    assert (await walk.lane.services.ledger.verify()).is_intact
