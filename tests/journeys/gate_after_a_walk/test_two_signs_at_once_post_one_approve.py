"""Journey: two signs at once post one Approve.

A real work item is walked to the prd gate. Two signs of the same gate run at once: both try the
drop commit, the branch moves under one of them (it is refused, nothing signed), and the
`signing` entry is once-keyed on (repository, pull request, gate, H', epoch), so exactly one
Approve is posted. Two evaluations at once each record their own evaluation and agree. (A sign
killed after its `signing` entry resumes without a second Approve: the restart journey of the
walk, which kills a real worker.)
"""

import asyncio

import pytest

from src.models.gate_sign_models import SignOutcome, SignOutcomeType
from tests.journeys.gate_after_a_walk.gate_walk import GateWalk
from tests.journeys.sign_a_gate.support import STAMP

pytestmark = pytest.mark.gate_app_only


@pytest.mark.req("REQ-63")
async def test_two_signs_at_once_post_one_approve(gate_walk: GateWalk) -> None:
    walk, pull = gate_walk, gate_walk.pull
    facts_head = pull.head_sha()
    request = await walk.signing(facts_head)
    await walk.decide(request)

    # Two signs at once. Both try the drop commit first: the branch moves under the loser, or
    # under both, and a refused sign signs nothing. The pair runs again on the drop commit (as the
    # lane's next try would) until an Approve stands: then both race for the once-keyed `signing`.
    outcomes: list[SignOutcome] = []
    for _ in range(3):
        outcomes += await asyncio.gather(
            walk.merges.sign(walk.github, request, STAMP),
            walk.merges.sign(walk.github, request, STAMP),
        )
        if pull.gate_approves():
            break

    reasons = [(o.kind, o.reason) for o in outcomes]
    assert len(pull.gate_approves()) == 1, reasons
    assert any(o.kind is SignOutcomeType.SIGNED for o in outcomes), reasons
    assert all(o.kind in (SignOutcomeType.SIGNED, SignOutcomeType.REFUSED) for o in outcomes)
    assert (await walk.steps()).count("signing") == 1
    before = len(await walk.evaluations())
    first, second = await asyncio.gather(walk.evaluate(), walk.evaluate())
    assert first[0] == second[0] == "success", (first, second)
    assert len(await walk.evaluations()) - before >= 2  # one entry per evaluation
    assert (await walk.lane.services.ledger.verify()).is_intact
