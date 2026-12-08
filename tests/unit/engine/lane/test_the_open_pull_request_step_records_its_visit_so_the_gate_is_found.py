"""The step that opens the pull request leaves its visit in the lane state: the gate is found from
the ledger's record that a step opened the pull request (design w2-r6b-gate-wiring 3.8)."""

import pytest

from src.engine.gates.merge_gate_rules import detect_gates
from src.engine.lane.lane_rules import with_pull_opened
from src.models.lane_models import LaneState
from tests.unit.engine.gates.merge_gate_support import ITEM, PIN

pytestmark = pytest.mark.req("REQ-63")


def _state(visits: dict[str, int]) -> LaneState:
    return LaneState(
        work_item_id="w1", programme="p", kind="initiative", initiative_id=ITEM,
        branch=f"initiative/{ITEM}", item_issue_id="i1", node="prd-pr-action", visits=visits,
    )  # fmt: skip


def test_the_visit_and_the_number_are_recorded_and_the_gate_is_then_found() -> None:
    before = _state({"write-prd": 3})
    assert detect_gates(PIN, "develop", before.branch, before.visits) == ()

    after = with_pull_opened(before, 17)

    assert after.pr_number == 17
    assert after.visits == {"write-prd": 3, "prd-pr-action": 1}
    assert detect_gates(PIN, "develop", after.branch, after.visits) == ("prd",)


def test_a_second_opening_counts_a_second_visit() -> None:
    again = with_pull_opened(with_pull_opened(_state({}), 17), 18)
    assert again.visits == {"prd-pr-action": 2} and again.pr_number == 18
