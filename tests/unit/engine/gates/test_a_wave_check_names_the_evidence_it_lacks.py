"""A wave's check fails with the evidence's own reason, and a pass names the run it relied on."""

import pytest

from src.engine.gates.gate_decision_rules import (
    evidence_failure,
    evidence_repository_failure,
    wave_without_evidence,
    with_evidence,
)
from src.models.signoff_models import GateDecisionOutcome, GateDecisionStateType, GateIdType
from tests._helpers.gate_factories import rule

_HEAD = "a" * 40


@pytest.mark.req("REQ-63")
def test_a_refusal_is_a_failure_on_that_head_with_its_reason() -> None:
    outcome = evidence_failure(_HEAD, "the evidence is for another commit")
    assert outcome.state is GateDecisionStateType.FAILURE and outcome.head_sha == _HEAD
    assert "another commit" in outcome.reason


@pytest.mark.req("REQ-63")
def test_evidence_for_another_repository_fails_and_the_right_one_passes_on() -> None:
    assert evidence_repository_failure(_HEAD, "o/svc", "o/svc") is None
    assert evidence_repository_failure(_HEAD, "Drivestream-Lab/Svc", "drivestream-lab/svc") is None
    other = evidence_repository_failure(_HEAD, "o/svc", "o/meta")
    assert evidence_repository_failure(_HEAD, "o/svc", "x/svc") is not None
    assert other is not None and other.state is GateDecisionStateType.FAILURE


@pytest.mark.req("REQ-63")
def test_a_pass_names_the_run_of_the_evidence() -> None:
    passed = GateDecisionOutcome(
        state=GateDecisionStateType.SUCCESS, head_sha=_HEAD, reason="signed", signer="s"
    )
    named = with_evidence(passed, 12, 99, 2)
    assert named.state is GateDecisionStateType.SUCCESS
    assert "run 99.2" in named.reason and "12 tests" in named.reason


@pytest.mark.req("REQ-63")
@pytest.mark.parametrize("gate", [GateIdType.WAVE, GateIdType.RELEASE])
def test_a_gate_the_contract_requires_evidence_for_fails_without_evidence_settings(
    gate: GateIdType,
) -> None:
    outcome = wave_without_evidence(_HEAD, rule(gate))
    assert outcome.state is GateDecisionStateType.FAILURE
    assert gate.value in outcome.reason and "none is configured" in outcome.reason


@pytest.mark.req("REQ-63")
def test_wave_and_release_need_evidence_and_the_other_gates_do_not() -> None:
    needing = {gate for gate in GateIdType if rule(gate).needs_evidence}
    assert needing == {GateIdType.WAVE, GateIdType.RELEASE}
