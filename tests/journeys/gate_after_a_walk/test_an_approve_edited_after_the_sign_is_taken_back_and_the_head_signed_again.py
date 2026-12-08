"""Journey: an Approve whose body is edited after the sign fails the check at re-attest, Mandate
takes back its own Approve, and the same head is signed again with one new Approve.

A real work item is walked to the prd gate on the sandbox meta repo. The gate App signs (the drop
commit, the Approve, the check). The gate App then edits its own Approve's digests: the check
re-runs attest.py on the head and the digests differ, so it fails naming re-attest and the ledger's
evaluation records why. A second sign finds the edited Approve, takes it back (an
`approve-retracted` entry advances the epoch) and a new sign on the same head posts one Approve
that the check passes.
"""

import pytest
import yaml

from src.models.gate_sign_models import SignOutcomeType
from tests.journeys.gate_after_a_walk.gate_walk import GateWalk

pytestmark = pytest.mark.gate_app_only


def _edited(body: str) -> str:
    document = yaml.safe_load(body)
    digests = document["attestation"]["digests"]
    first = sorted(digests)[0]
    digests[first] = "0" * 64
    return yaml.safe_dump(document, sort_keys=False)


@pytest.mark.req("REQ-63")
async def test_an_approve_edited_after_the_sign_is_taken_back_and_the_head_signed_again(
    gate_walk: GateWalk,
) -> None:
    facts_head = gate_walk.pull.head_sha()
    signed = await gate_walk.sign()
    assert signed.kind is SignOutcomeType.SIGNED, signed.reason
    head = signed.head
    assert head is not None and head != facts_head  # the drop commit moved the head: H'
    assert gate_walk.pull.head_sha() == head
    state, reason = await gate_walk.evaluate()
    assert state == "success", reason
    approves = gate_walk.pull.gate_approves()
    assert len(approves) == 1 and approves[0].commit_id == head
    steps = await gate_walk.steps()
    assert steps.count("signing") == 1 and "signed" in steps and "drop-committed" in steps

    # The edit: the stored attestation no longer matches what attest.py prints at H'.
    first = approves[0]
    assert first.body is not None
    gate_walk.pull.edit_review_body(first.id, _edited(first.body))
    state, reason = await gate_walk.evaluate()
    assert state == "failure" and "re-attest" in reason, (state, reason)
    assert gate_walk.pull.gate_decision("failure") is not None
    assert "re-attest" in (await gate_walk.evaluations())[-1]  # the evaluation records why
    assert "approve-retracted" not in await gate_walk.steps()  # an evaluation takes nothing back

    # A sign on the same head takes back Mandate's own edited Approve and says why.
    again = await gate_walk.sign(facts_head)
    assert again.kind is SignOutcomeType.CHECK_FAILED, (again.kind, again.reason)
    assert "re-attest" in again.reason
    assert (await gate_walk.steps()).count("approve-retracted") == 1
    assert gate_walk.pull.gate_approves() == []  # only Mandate's own Approve was dismissed

    # The next sign, in the new epoch, posts exactly one Approve on the very same head.
    third = await gate_walk.sign(facts_head)
    assert third.kind is SignOutcomeType.SIGNED, (third.kind, third.reason)
    assert third.head == head
    approves = gate_walk.pull.gate_approves()
    assert len(approves) == 1 and approves[0].commit_id == head and approves[0].id != first.id
    state, reason = await gate_walk.evaluate()
    assert state == "success", reason
    assert gate_walk.pull.gate_decision("success") is not None
    assert (await gate_walk.steps()).count("signing") == 2  # once per epoch
    assert (await gate_walk.lane.services.ledger.verify()).is_intact
