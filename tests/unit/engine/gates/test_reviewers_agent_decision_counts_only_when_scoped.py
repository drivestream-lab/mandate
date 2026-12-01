"""A hired role agent's recorded decision stands for a team's reviewer only when every
condition holds; each missing one is refused."""

from datetime import UTC, datetime

import pytest

from src.engine.gates.reviewers_rules import (
    agent_decision_key,
    agent_hold_key,
    gate_class_of,
    counts_as_reviewer,
)
from src.models.gate_models import GateClassType
from src.models.ledger_models import DecisionOption, DecisionRecord, RungType
from src.models.role_models import RoleAssignment, RoleBudget, RoleCard
from src.models.signoff_models import GateIdType
from tests.unit.engine.gates.reviewers_support import HEAD, OLD_HEAD

_CARD = RoleCard(
    role="tech-lead",
    version=1,
    responsibilities=("r",),
    gates_held=(GateClassType.DESIGN,),
    skills=("s",),
    tools=("t",),
    environments=("e",),
    budget=RoleBudget(monthly_limit_cents=100),
)
_OTHER_VERSION = _CARD.model_copy(update={"version": 2})
_NO_GATE = _CARD.model_copy(update={"gates_held": (GateClassType.INTENT,)})


def _key(head: str = HEAD, gate: str = "spec", pattern: str = "docs/spec/") -> str:
    return agent_decision_key("prog", "r", 1, head, gate, pattern)


def _record(
    choice: str = "approve", actor: str = "agent", role: str = "tech-lead", key: str = ""
) -> DecisionRecord:
    return DecisionRecord(
        actor=actor,
        role=role,
        rung=RungType.L2,
        options_offered=(DecisionOption(option_id=choice, description=choice),),
        choice=choice,
        reasons=("r",),
        evidence=(),
        target_version=key or _key(),
        workflow_version="w",
        model_version="m",
        decided_at=datetime(2026, 12, 1, tzinfo=UTC),
    )


def _hire(
    role: str = "tech-lead", programme: str = "prog", card: RoleCard = _CARD
) -> RoleAssignment:
    return RoleAssignment(
        agent_id="agent", programme=programme, role=role, card_digest=card.digest()
    )


def _counts(
    record: DecisionRecord | None = None,
    hire: RoleAssignment | None = None,
    cards: tuple[RoleCard, ...] = (_CARD,),
    key: str = "",
    rung: RungType = RungType.L2,
    programme: str = "prog",
) -> bool:
    return counts_as_reviewer(
        record or _record(),
        hire or _hire(),
        key or _key(),
        cards,
        GateClassType.DESIGN,
        programme,
        rung,
    )


@pytest.mark.req("REQ-09")
def test_a_scoped_approve_by_a_hired_agent_whose_card_holds_the_gate_counts() -> None:
    assert _counts()


@pytest.mark.req("REQ-09")
def test_each_missing_condition_refuses() -> None:
    assert not counts_as_reviewer(
        None, _hire(), _key(), (_CARD,), GateClassType.DESIGN, "prog", RungType.L2
    )
    assert not _counts(rung=RungType.L1)
    assert not _counts(rung=RungType.L0)
    assert not _counts(record=_record(key=_key(OLD_HEAD)))
    assert not _counts(record=_record(key=_key(gate="prd")))
    assert not _counts(record=_record(key=_key(pattern="docs/prd/")))
    assert not _counts(
        record=_record(key=agent_decision_key("other", "r", 1, HEAD, "spec", "docs/spec/"))
    )
    assert not _counts(
        record=_record(key=agent_decision_key("prog", "r2", 1, HEAD, "spec", "docs/spec/"))
    )
    assert not _counts(record=_record(role="product-manager"))
    assert not _counts(record=_record(actor="someone-else"))
    assert not _counts(record=_record(choice="no"))
    assert not _counts(hire=_hire(programme="other"))
    assert not _counts(hire=_hire(card=_OTHER_VERSION))
    assert not _counts(hire=_hire(card=_NO_GATE), cards=(_NO_GATE,))
    assert not _counts(cards=())


@pytest.mark.req("REQ-09")
def test_a_standing_word_is_kept_across_heads_but_not_across_gates_or_patterns() -> None:
    first = agent_hold_key("prog", "r", 1, "spec", "docs/spec/")
    assert first == agent_hold_key("prog", "r", 1, "spec", "docs/spec/")
    assert first != agent_hold_key("prog", "r", 1, "prd", "docs/spec/")
    assert first != agent_hold_key("prog", "r", 1, "spec", "docs/prd/")
    assert first != agent_hold_key("prog", "r", 2, "spec", "docs/spec/")


@pytest.mark.req("REQ-09")
def test_each_gate_has_the_class_the_contract_gives_it() -> None:
    assert [gate_class_of(g).value for g in GateIdType] == [
        "intent",
        "design",
        "verification",
        "verification",
        "verification",
        "housekeeping",
    ]
