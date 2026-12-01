"""What voids a signoff, from plain values: the conditions the journeys cannot reach live.

Void label names come with the gate (the wave gate has its own), the stale baseline is what the
holder attested, a void needs a later signoff, and a no belongs to its decision and its holder.
"""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import re

import pytest
from pydantic import ValidationError

from src.engine.gates.non_merge_rules import decision_role
from src.engine.gates.voiding_rules import (
    approves_on_head,
    attestation_edited_role,
    attestation_evidence,
    attestation_role,
    attested_upstream_heads,
    body_digest,
    changed_upstreams,
    edited_roles,
    legacy_labels,
    pinned_digest,
    review_evidence,
    revised_role,
    revised_roles,
    signoff_is_voided,
    signoff_role,
    stale_approves_on_head,
    stale_role,
    stale_roles,
    unresolved_no,
    voided_review_ids,
)
from src.engine.gates.signoff_rules import assess_signoff
from src.models.gate_models import GateClassType, PullRequestRef
from src.models.ledger_models import RungType
from src.models.signoff_models import (
    MANDATE_ACTOR,
    AttestedUpstream,
    GateIdType,
    GateRule,
    PullRequestSnapshot,
    PullReview,
    ReviewerKindType,
    ReviewStateType,
    UpstreamHead,
)
from tests._helpers.gate_factories import OWNER, attestation, body_of, rule

_HEAD_A = "a" * 40
_HEAD_B = "b" * 40
_UPSTREAM = PullRequestRef(repo="mandate-sandbox-meta", number=7)
_NOW = datetime(2026, 11, 28, 9, 0, 0, tzinfo=UTC)
_UP_ID = f"{OWNER}/{_UPSTREAM.repo}"


def _upstream_head(head: str) -> UpstreamHead:
    return UpstreamHead(owner=OWNER, upstream=_UPSTREAM, head_sha=head)


@pytest.mark.req("REQ-42")
@pytest.mark.parametrize("gate", list(GateIdType))
def test_the_void_labels_are_the_contracts_for_every_gate(gate: GateIdType) -> None:
    gate_rule = rule(gate)
    assert gate_rule.approved_label == f"{gate.value}/approved"
    assert gate_rule.revised_label == f"{gate.value}/revised"
    assert gate_rule.stale_label == f"{gate.value}/stale"


@pytest.mark.req("REQ-121")
def test_an_upstream_missing_from_the_attestation_or_attested_at_another_head_is_changed() -> None:
    attested = attested_upstream_heads(
        attestation(
            upstream=(
                AttestedUpstream(repo=_UP_ID.upper(), pull_request=_UPSTREAM.number, head=_HEAD_A),
            )
        )
    )
    now_a = [_upstream_head(_HEAD_A)]
    now_b = [_upstream_head(_HEAD_B)]
    assert changed_upstreams(attested, now_a) == ()
    assert changed_upstreams(attested, now_b) == tuple(now_b)
    assert changed_upstreams(attested_upstream_heads(attestation()), now_a) == tuple(now_a)
    elsewhere = UpstreamHead(owner="other-org", upstream=_UPSTREAM, head_sha=_HEAD_A)
    assert changed_upstreams(attested, [elsewhere]) == (elsewhere,)


@pytest.mark.req("REQ-121")
def test_an_attested_upstream_with_an_extra_field_is_refused() -> None:
    with pytest.raises(ValidationError):
        AttestedUpstream.model_validate(
            {"repo": "o/r", "pull_request": 1, "head": _HEAD_A, "note": "x"}
        )


@pytest.mark.req("REQ-42")
def test_an_approve_named_by_a_void_does_not_count_and_a_new_one_does() -> None:
    voided = voided_review_ids(review_evidence((11, 12)))
    assert voided == frozenset({11, 12})
    assert signoff_is_voided(11, voided) is True
    assert signoff_is_voided(13, voided) is False
    assert voided_review_ids(()) == frozenset()


@pytest.mark.req("REQ-42")
def test_roles_follow_the_gate_id_and_cannot_equal_a_decisions_role() -> None:
    spec = rule(GateIdType.SPEC)
    assert signoff_role(spec) == "signoff:spec"
    assert revised_role(spec) == "void:spec:revised"
    assert stale_role(spec) == "void:spec:stale"
    assert attestation_edited_role(spec) == "edit:spec"
    assert attestation_role(spec) == "pin:spec"
    mandate = {
        role
        for gate in GateIdType
        for role in (
            signoff_role(rule(gate)),
            revised_role(rule(gate)),
            stale_role(rule(gate)),
            attestation_edited_role(rule(gate)),
            attestation_role(rule(gate)),
        )
    }
    for gate_class in GateClassType:
        assert decision_role(gate_class, uuid4()) not in mandate
    assert len(mandate) == 5 * len(GateIdType)


@pytest.mark.req("REQ-42")
def test_a_void_or_an_edit_recorded_under_the_old_label_role_is_still_read() -> None:
    spec = rule(GateIdType.SPEC)
    assert revised_roles(spec) == ("void:spec:revised", "spec-lgtm revised")
    assert stale_roles(spec) == ("void:spec:stale", "spec-lgtm stale")
    assert edited_roles(spec)[1] == "spec-lgtm attestation edited"
    assert "wave-accepted revised" in revised_roles(rule(GateIdType.WAVE))
    assert "impact-map-lgtm stale" in stale_roles(rule(GateIdType.PRD))


@pytest.mark.req("REQ-42")
@pytest.mark.parametrize("gate", [GateIdType.RELEASE, GateIdType.ROLLOUT, GateIdType.CLOSURE])
def test_a_gate_that_never_had_a_v2_label_has_no_old_role_to_read(gate: GateIdType) -> None:
    assert legacy_labels(rule(gate)) == ()
    assert len(revised_roles(rule(gate))) == len(stale_roles(rule(gate))) == 1


@pytest.mark.req("REQ-42")
def test_no_github_login_can_be_taken_for_mandate() -> None:
    login = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})(?:\[bot\])?$")
    assert login.fullmatch(MANDATE_ACTOR) is None
    for account in ("mandate", "Mandate", "mandate[bot]", "mandate-app"):
        assert account != MANDATE_ACTOR


def _review(review_id: int, who: str, head: str, state: ReviewStateType) -> PullReview:
    return PullReview(
        review_id=review_id,
        reviewer=who,
        reviewer_kind=ReviewerKindType.USER,
        state=state,
        commit_id=head,
        body="b",
        submitted_at=_NOW + timedelta(seconds=review_id),
        edited=False,
    )


def _snapshot(reviews: tuple[PullReview, ...]) -> PullRequestSnapshot:
    return PullRequestSnapshot(
        owner=OWNER,
        ref=PullRequestRef(repo="r", number=1),
        base_ref="develop",
        head_sha=_HEAD_A,
        labels=("closure/approved",),
        is_draft=False,
        reviews=reviews,
    )


@pytest.mark.req("REQ-42")
def test_a_void_names_every_approve_on_the_head_by_any_reviewer() -> None:
    snapshot = _snapshot(
        (
            _review(1, "holder-a", _HEAD_A, ReviewStateType.DISMISSED),
            _review(2, "holder-b", _HEAD_A, ReviewStateType.APPROVED),
            _review(3, "holder-b", _HEAD_B, ReviewStateType.APPROVED),
            _review(4, "holder-c", _HEAD_A, ReviewStateType.COMMENTED),
        )
    )
    assert approves_on_head(snapshot, _HEAD_A) == (1, 2)


@pytest.mark.req("REQ-40")
def test_the_pinned_digest_is_the_hash_of_the_exact_body() -> None:
    body = "attestation:\n  head: x\n"
    evidence = attestation_evidence(7, body_digest(body))
    assert pinned_digest(evidence) == body_digest(body)
    assert pinned_digest(attestation_evidence(7, body_digest(body + " "))) != body_digest(body)
    assert pinned_digest(()) is None


@pytest.mark.req("REQ-121")
def test_the_newest_recorded_decision_on_the_artifact_decides_whether_a_no_stands() -> None:
    assert unresolved_no([None, "request_changes", "approve"]) is True
    assert unresolved_no(["approve", "request_changes"]) is False
    assert unresolved_no([None, None]) is False


@pytest.mark.req("REQ-121")
def test_a_decision_is_recorded_under_a_role_that_names_its_own_gate() -> None:
    first, second = uuid4(), uuid4()
    assert decision_role(GateClassType.VERIFICATION, first) != decision_role(
        GateClassType.VERIFICATION, second
    )
    assert decision_role(GateClassType.VERIFICATION, first).startswith("verification decision ")


def _attesting(review_id: int, upstream_head: str) -> PullReview:
    built = attestation(
        head=_HEAD_A,
        upstream=(
            AttestedUpstream(repo=_UP_ID, pull_request=_UPSTREAM.number, head=upstream_head),
        ),
    )
    return _review(review_id, "holder", _HEAD_A, ReviewStateType.APPROVED).model_copy(
        update={"body": body_of(built)}
    )


@pytest.mark.req("REQ-121")
def test_a_stale_void_names_only_approves_not_given_against_the_current_upstream() -> None:
    snapshot = _snapshot(
        (
            _attesting(1, _HEAD_A),
            _attesting(2, _HEAD_B),
            _review(3, "holder-c", _HEAD_A, ReviewStateType.APPROVED),
        )
    )
    now = [_upstream_head(_HEAD_B)]
    # 1 attests the old head, 2 the current one, 3 is not a readable attestation.
    assert stale_approves_on_head(snapshot, now) == (1, 3)


def _holder_rule() -> GateRule:
    return rule(GateIdType.CLOSURE, RungType.L2, ("holder",))


def _signed_body() -> str:
    return body_of(attestation(head=_HEAD_A, repo=f"{OWNER}/r"))


@pytest.mark.req("REQ-40")
@pytest.mark.parametrize("later", [ReviewStateType.CHANGES_REQUESTED, ReviewStateType.DISMISSED])
def test_an_edited_later_review_leaves_no_signoff_and_never_reaches_the_older_approve(
    later: ReviewStateType,
) -> None:
    approve = _review(1, "holder", _HEAD_A, ReviewStateType.APPROVED).model_copy(
        update={"body": _signed_body()}
    )
    verdict = _review(2, "holder", _HEAD_A, later).model_copy(update={"edited": True})
    snapshot = _snapshot((approve, verdict))
    assert assess_signoff(snapshot, _holder_rule()).signoff is None
    assert assess_signoff(snapshot, _holder_rule(), frozenset({2})).signoff is None
    # With nothing later, the Approve stands.
    assert assess_signoff(_snapshot((approve,)), _holder_rule()).signoff is not None
    # The excluded review is the standing one, so the older Approve is not reached.
    assert (
        assess_signoff(_snapshot((approve, verdict)), _holder_rule(), frozenset({1})).signoff
        is None
    )
