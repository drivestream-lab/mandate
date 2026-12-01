"""Mandate signs and merges only at L2 and L3, and only for the head the attestation names.

The pure rules that decide it: at L0 and L1 a person signs and the merger merges, so Mandate
applies nothing; at L2 and L3 the attestation must name this head, gate, repository and pull
request, and the Approve body Mandate writes is read back by the check as a complete attestation.
The merge itself is exercised against GitHub in the journeys (a sha-pinned merge cannot be
produced without a real head).
"""

import hashlib

import pytest

from datetime import UTC, datetime

from src.engine.gates.merge_rules import (
    LEFT_TO_MERGER,
    REQUEST_CHANGES_CHOICE,
    APPROVE_CHOICE,
    attestation_body,
    decided_attestation,
    mandate_merges,
    merge_decision_record,
    signoff_problem,
    void_after_decision,
)
from src.engine.gates.signoff_rules import read_attestation
from src.models.gate_models import PullRequestRef
from src.models.ledger_models import DecisionRecord, RungType
from src.models.signoff_models import (
    Attestation,
    AttestedUpstream,
    GateIdType,
    GateRule,
    PullRequestSnapshot,
)
from tests._helpers.gate_factories import OWNER, UPSTREAM_HEAD, attestation, rule

_HEAD = "a" * 40
_OTHER = "b" * 40
_UP = AttestedUpstream(repo=f"{OWNER}/prd-repo", pull_request=2, head=UPSTREAM_HEAD)


def _rule(rung: RungType, deciding_role: str | None = None) -> GateRule:
    return rule(GateIdType.WAVE, rung, ("app[bot]",), ("wave.md",), deciding_role)


def _attestation(
    head: str = _HEAD, gate: str = "wave", repo: str = "svc", pull: int = 7
) -> Attestation:
    return attestation(
        head=head,
        gate=gate,
        repo=f"{OWNER}/{repo}",
        number=pull,
        paths=("wave.md",),
        upstream=(_UP,),
    )


def _snapshot(head: str = _HEAD, base: str = "develop") -> PullRequestSnapshot:
    return PullRequestSnapshot(
        owner=OWNER,
        ref=PullRequestRef(repo="svc", number=7),
        base_ref=base,
        head_sha=head,
        labels=(),
        is_draft=True,
        reviews=(),
    )


@pytest.mark.req("REQ-63")
@pytest.mark.parametrize("rung", [RungType.L0, RungType.L1])
def test_a_person_signs_and_the_merger_merges_below_l2(rung: RungType) -> None:
    assert mandate_merges(rung) is False
    assert signoff_problem(_snapshot(), _rule(rung), _attestation()) == LEFT_TO_MERGER


@pytest.mark.req("REQ-63")
@pytest.mark.parametrize("rung", [RungType.L2, RungType.L3])
def test_mandate_applies_a_matching_signoff_at_l2_and_l3(rung: RungType) -> None:
    assert mandate_merges(rung) is True
    assert signoff_problem(_snapshot(), _rule(rung), _attestation()) is None


@pytest.mark.req("REQ-63")
@pytest.mark.parametrize(
    ("snapshot", "attestation", "fragment"),
    [
        (_snapshot(head=_OTHER), _attestation(), "another head"),
        (_snapshot(), _attestation(gate="spec"), "gate spec"),
        (_snapshot(), _attestation(repo="other"), "another repository"),
        (_snapshot(), _attestation(pull=8), "another repository or pull request"),
        (
            _snapshot(),
            attestation(gate="wave", repo=f"{OWNER}/svc", number=7, paths=("wave.md",)),
            "upstream-heads",
        ),
        (_snapshot(base="main"), _attestation(), "merges into main"),
    ],
)
def test_an_attestation_for_anything_else_is_not_applied(
    snapshot: PullRequestSnapshot, attestation: Attestation, fragment: str
) -> None:
    problem = signoff_problem(snapshot, _rule(RungType.L2), attestation)
    assert problem is not None and fragment in problem


@pytest.mark.req("REQ-63")
def test_the_approve_body_is_read_back_as_the_same_attestation() -> None:
    attestation = _attestation()
    assert read_attestation(attestation_body(attestation)) == attestation


def _decided(choice: str) -> DecisionRecord:
    ref = PullRequestRef(repo="svc", number=7)
    return merge_decision_record(
        _rule(RungType.L2, "deciding-role"),
        ref,
        _attestation(),
        choice,
        datetime(2026, 11, 28, tzinfo=UTC),
    )


@pytest.mark.req("REQ-63")
def test_the_app_signs_only_with_the_deciding_roles_recorded_approve() -> None:
    none = decided_attestation(None)
    assert isinstance(none, str) and "no decision" in none
    assert decided_attestation(_decided(APPROVE_CHOICE)) == _attestation()
    refused = decided_attestation(_decided(REQUEST_CHANGES_CHOICE))
    assert isinstance(refused, str) and "request_changes" in refused


@pytest.mark.req("REQ-63")
def test_an_attestation_that_does_not_match_its_digest_is_not_signed() -> None:
    record = _decided(APPROVE_CHOICE)
    swapped = record.evidence[0].model_copy(update={"digest": "0" * 64})
    refused = decided_attestation(record.model_copy(update={"evidence": (swapped,)}))
    assert isinstance(refused, str) and "digest" in refused


@pytest.mark.req("REQ-63")
def test_a_void_later_in_the_ledger_than_the_decision_ends_it_and_an_earlier_one_does_not() -> None:
    assert void_after_decision(10, [None, None]) is None
    assert void_after_decision(10, [4, None]) is None
    reason = void_after_decision(10, [None, 11])
    assert reason is not None and "decide again" in reason
    # Only the ledger's order counts: a decision appended again after the void stands.
    assert void_after_decision(12, [None, 11]) is None


@pytest.mark.req("REQ-63")
def test_the_ledgers_copy_is_the_hyphenated_attestation_and_reads_back_whole() -> None:
    record = _decided(APPROVE_CHOICE)
    text = record.evidence[0].reference
    assert '"pull-request":7' in text.replace(" ", "") and "pull_request" not in text
    assert '"contract-version"' in text
    assert record.model_version == "m1"


@pytest.mark.req("REQ-63")
def test_a_decision_recorded_before_v3_is_not_applied_and_says_to_decide_again() -> None:
    legacy = (
        '{"initiative":"I","head":"' + _HEAD + '","gate":"wave-accepted","repo":"svc",'
        '"pull_request":7,"digests":["'
        + "c" * 64
        + '"],"artifact_paths":["wave.md"],"upstream":[]}'
    )
    record = _decided(APPROVE_CHOICE)
    old = record.evidence[0].model_copy(
        update={"reference": legacy, "digest": hashlib.sha256(legacy.encode()).hexdigest()}
    )
    refused = decided_attestation(record.model_copy(update={"evidence": (old,)}))
    assert isinstance(refused, str) and "decide again on v3" in refused
