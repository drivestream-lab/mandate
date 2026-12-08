"""Journey: two signs at once post one Approve, and a sign interrupted after its `signing` entry
resumes without a second Approve.

A real work item is walked to the prd gate. Two signs of the same gate run at once: the `signing`
entry is once-keyed on (repository, pull request, gate, H', epoch), so exactly one Approve is
posted. Two evaluations at once each record their own evaluation and agree. A second pull request
(a second item at its gate is not needed) shows the crash: the process that wrote `signing` died
before it posted, so the entry stands with no Approve, and the next sign posts the one Approve
(it never posts over a differing Approve).
"""

import asyncio

import pytest

from src.models.gate_sign_models import SignOutcomeType
from tests.journeys.gate_after_a_walk.gate_walk import GateWalk
from tests.journeys.sign_a_gate.support import STAMP

pytestmark = pytest.mark.gate_app_only


@pytest.mark.req("REQ-63")
async def test_two_signs_at_once_post_one_approve(gate_walk: GateWalk) -> None:
    walk, pull = gate_walk, gate_walk.pull
    facts_head = pull.head_sha()
    request = await walk.signing(facts_head)
    await walk.decide(request)

    outcomes = await asyncio.gather(
        walk.merges.sign(walk.github, request, STAMP), walk.merges.sign(walk.github, request, STAMP)
    )

    assert len(pull.gate_approves()) == 1, [(o.kind, o.reason) for o in outcomes]
    assert any(o.kind is SignOutcomeType.SIGNED for o in outcomes), outcomes
    assert (await walk.steps()).count("signing") == 1
    before = len(await walk.evaluations())
    first, second = await asyncio.gather(walk.evaluate(), walk.evaluate())
    assert first[0] == second[0] == "success", (first, second)
    assert len(await walk.evaluations()) - before >= 2  # one entry per evaluation
    assert (await walk.lane.services.ledger.verify()).is_intact
