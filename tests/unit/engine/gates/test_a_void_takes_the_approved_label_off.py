"""A void removes the gate's approved label and only that one: the label set matches a standing
signoff, and another gate's label is never touched."""

import pytest

from src.engine.gates.voiding_rules import approved_label_to_remove
from src.models.ledger_models import RungType
from src.models.signoff_models import GateIdType, GateRule


def _rule(gate: GateIdType) -> GateRule:
    return GateRule(
        gate=gate,
        branch="develop",
        rung=RungType.L2,
        holders=frozenset({"holder"}),
        artifact_paths=("a.md",),
    )


@pytest.mark.req("REQ-42")
def test_the_gates_own_approved_label_is_the_one_removed() -> None:
    labels = ["closure/approved", "closure/revised", "wave/approved"]
    assert approved_label_to_remove(labels, _rule(GateIdType.CLOSURE)) == "closure/approved"


@pytest.mark.req("REQ-42")
def test_nothing_is_removed_when_the_label_is_not_there() -> None:
    assert (
        approved_label_to_remove(["wave/approved", "closure/revised"], _rule(GateIdType.CLOSURE))
        is None
    )
    assert approved_label_to_remove([], _rule(GateIdType.CLOSURE)) is None
