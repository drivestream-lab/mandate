"""A signoff is the gate's label, an attested Approve on the head and a ready pull request."""

from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from src.engine.gates.signoff_rules import assess_signoff
from src.models.gate_models import PullRequestRef
from src.models.ledger_models import RungType
from src.models.signoff_models import (
    AttestedUpstream,
    GateIdType,
    PullRequestSnapshot,
    PullReview,
    ReviewerKindType,
    ReviewStateType,
)
from tests._helpers.gate_factories import OWNER, UPSTREAM_HEAD, attestation, body_of, rule

_HEAD = "a" * 40
_OLD = "b" * 40
_T0 = datetime(2026, 11, 27, 12, 0, tzinfo=UTC)
_PERSON = "holder"
_BOT = "holder[bot]"
_L0 = rule(GateIdType.CLOSURE, RungType.L0, (_PERSON,), ("spec.md",))
_L2 = rule(GateIdType.CLOSURE, RungType.L2, (_BOT,), ("spec.md",))


def _body(head: str = _HEAD, gate: str = "closure", number: int = 1, repo: str = "r") -> str:
    return body_of(
        attestation(head=head, gate=gate, number=number, repo=f"{OWNER}/{repo}", paths=("spec.md",))
    )


def _review(
    who: str = _PERSON,
    kind: ReviewerKindType = ReviewerKindType.USER,
    state: ReviewStateType = ReviewStateType.APPROVED,
    commit: str = _HEAD,
    body: str | None = None,
    at: datetime = _T0,
) -> PullReview:
    return PullReview(
        review_id=1,
        reviewer=who,
        reviewer_kind=kind,
        state=state,
        commit_id=commit,
        body=_body(commit) if body is None else body,
        submitted_at=at,
        edited=False,
    )


def _snapshot(
    reviews: tuple[PullReview, ...] = (),
    labels: tuple[str, ...] = ("closure/approved",),
    draft: bool = False,
    base: str = "develop",
) -> PullRequestSnapshot:
    return PullRequestSnapshot(
        owner=OWNER,
        ref=PullRequestRef(repo="r", number=1),
        base_ref=base,
        head_sha=_HEAD,
        labels=labels,
        is_draft=draft,
        reviews=reviews,
    )


@pytest.mark.req("REQ-40")
def test_label_attested_approve_and_ready_from_the_holder_is_a_signoff() -> None:
    result = assess_signoff(_snapshot((_review(),)), _L0)
    assert result.signoff is not None and result.signoff.signer == _PERSON
    assert result.reason is None


@pytest.mark.req("REQ-40")
@pytest.mark.parametrize(
    ("snapshot", "fragment"),
    [
        (_snapshot((_review(),), labels=()), "label"),
        (
            _snapshot((_review(),), labels=("closure-lgtm", "closure/revised", "closure/stale")),
            "label",
        ),
        (_snapshot((_review(),), draft=True), "not marked ready"),
        (_snapshot((_review(),), base="main"), "merges into main"),
        (_snapshot(()), "no Approve"),
        (_snapshot((_review(commit=_OLD),)), "no Approve"),
        (_snapshot((_review(body="looks good"),)), "no attestation"),
        (_snapshot((_review(body=_body(_OLD)),)), "another head"),
        (_snapshot((_review(body=_body(gate="wave")),)), "for gate wave, not closure"),
        (
            _snapshot((_review(body=_body().replace("gate: closure", "gate: outline")),)),
            "outline is advisory",
        ),
        (_snapshot((_review(body=_body(number=2)),)), "pull request"),
        (_snapshot((_review(body=_body(repo="other")),)), "repository"),
        (_snapshot((_review(body=body_of(attestation(paths=("other.md",)))),)), "covers"),
        (_snapshot((_review(who="someone"),)), "does not hold"),
    ],
)
def test_any_missing_or_mismatched_part_is_refused_with_its_reason(
    snapshot: PullRequestSnapshot, fragment: str
) -> None:
    result = assess_signoff(snapshot, _L0)
    assert result.signoff is None
    assert result.reason is not None and fragment in result.reason


@pytest.mark.req("REQ-40")
def test_repositories_compare_as_owner_and_name_without_case() -> None:
    upper = body_of(attestation(repo=f"{OWNER.upper()}/R", paths=("spec.md",)))
    assert assess_signoff(_snapshot((_review(body=upper),)), _L0).signoff is not None
    assert assess_signoff(_snapshot((_review(body=_body(repo="r")),)), _L0).signoff is not None
    elsewhere = body_of(attestation(repo="someone-else/r"))
    refused = assess_signoff(_snapshot((_review(body=elsewhere),)), _L0)
    assert refused.signoff is None and "another repository" in (refused.reason or "")


@pytest.mark.req("REQ-40")
def test_a_gate_with_an_upstream_needs_attested_upstream_heads_and_no_duplicates() -> None:
    spec = rule(GateIdType.SPEC, RungType.L0, (_PERSON,), ("spec.md",))
    empty = body_of(attestation(gate="spec", paths=("spec.md",)))
    refused = assess_signoff(_snapshot((_review(body=empty),), labels=("spec/approved",)), spec)
    assert refused.signoff is None and "upstream-heads must not be empty" in (refused.reason or "")
    upstream = AttestedUpstream(repo=f"{OWNER}/meta", pull_request=4, head=UPSTREAM_HEAD)
    full = body_of(attestation(gate="spec", paths=("spec.md",), upstream=(upstream,)))
    assert (
        assess_signoff(_snapshot((_review(body=full),), labels=("spec/approved",)), spec).signoff
        is not None
    )
    with pytest.raises(ValidationError, match="twice"):
        attestation(
            gate="spec",
            upstream=(
                upstream,
                AttestedUpstream(repo=f"{OWNER.upper()}/META", pull_request=4, head=_OLD),
            ),
        )


@pytest.mark.req("REQ-40")
def test_the_stamp_repo_must_be_the_attested_repo() -> None:
    skewed = _body().replace("    repo: drivestream-lab/r", "    repo: drivestream-lab/elsewhere")
    result = assess_signoff(_snapshot((_review(body=skewed),)), _L0)
    assert result.signoff is None and "stamp" in (result.reason or "")


@pytest.mark.req("REQ-40")
def test_an_app_cannot_decide_an_l0_gate_but_can_at_l2() -> None:
    app_review = _review(who=_BOT, kind=ReviewerKindType.BOT)
    l0_rule = rule(GateIdType.CLOSURE, RungType.L0, (_BOT,), ("spec.md",))
    refused = assess_signoff(_snapshot((app_review,)), l0_rule)
    assert refused.signoff is None
    assert refused.reason is not None and "decided by a person" in refused.reason
    assert assess_signoff(_snapshot((app_review,)), _L2).signoff is not None


@pytest.mark.req("REQ-40")
def test_the_authors_label_and_ready_with_the_holders_approve_pass_and_without_it_fail() -> None:
    # Whoever applied the label or marked ready is not part of the decision.
    assert assess_signoff(_snapshot((_review(),)), _L0).signoff is not None
    assert assess_signoff(_snapshot(()), _L0).signoff is None


@pytest.mark.req("REQ-43")
def test_a_gate_nobody_signed_never_passes_however_long_it_waits() -> None:
    later = _snapshot((_review(state=ReviewStateType.COMMENTED, at=_T0 + timedelta(days=30)),))
    assert assess_signoff(later, _L0).signoff is None


@pytest.mark.req("REQ-43")
def test_a_later_changes_request_or_dismissal_withdraws_the_approve() -> None:
    for state in (ReviewStateType.CHANGES_REQUESTED, ReviewStateType.DISMISSED):
        later = _review(state=state, at=_T0 + timedelta(minutes=1))
        assert assess_signoff(_snapshot((_review(), later)), _L0).signoff is None
