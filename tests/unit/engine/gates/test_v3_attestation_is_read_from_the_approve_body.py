"""The v3 attestation is read from the Approve body exactly as the contract's record defines it."""

from datetime import UTC, datetime

import pytest

from src.engine.gates.signoff_rules import assess_signoff, read_attestation
from src.engine.gates.voiding_rules import stale_approves_on_head
from src.models.gate_models import PullRequestRef
from src.models.ledger_models import RungType
from src.models.signoff_models import (
    Attestation,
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


def _body(head: str = _HEAD, gate: str = "closure", number: int = 1, repo: str = "r") -> str:
    return body_of(
        attestation(head=head, gate=gate, number=number, repo=f"{OWNER}/{repo}", paths=("spec.md",))
    )


@pytest.mark.req("REQ-40")
def test_an_attestation_missing_a_field_names_it() -> None:
    reason = read_attestation("attestation:\n  initiative: INIT-X\n  head: " + _HEAD + "\n")
    assert isinstance(reason, str)
    for name in ("digests", "artifact-paths", "repo", "pull-request", "stamp", "upstream-heads"):
        assert f"attestation.{name} is missing" in reason


@pytest.mark.req("REQ-40")
def test_a_missing_stamp_field_is_named() -> None:
    reason = read_attestation(_body().replace("  model: m1\n", ""))
    assert isinstance(reason, str) and "attestation.stamp.model is missing" in reason


@pytest.mark.req("REQ-40")
def test_an_attestation_with_an_extra_field_is_refused_at_every_level() -> None:
    top = read_attestation(_body() + "  note: extra\n")
    assert isinstance(top, str) and "attestation.note" in top
    inner = read_attestation(_body().replace("    model: m1\n", "    model: m1\n    note: x\n"))
    assert isinstance(inner, str) and "attestation.stamp.note" in inner
    assert isinstance(read_attestation(_body()), Attestation)


@pytest.mark.req("REQ-40")
def test_a_snake_case_or_v2_body_is_refused() -> None:
    snake = read_attestation(_body().replace("pull-request", "pull_request"))
    assert isinstance(snake, str) and "pull_request" in snake
    assert isinstance(read_attestation(_body().replace("artifact-paths", "artifact_paths")), str)


@pytest.mark.req("REQ-40")
def test_an_unquoted_contract_version_and_text_scalars_are_read_as_text() -> None:
    text = _body().replace("'3'", "3").replace("3.0.0-rc.1", "3.0").replace("m1", "5")
    read = read_attestation(text)
    assert isinstance(read, Attestation)
    assert (read.stamp.contract_version, read.stamp.skill_version, read.stamp.model) == (
        "3",
        "3.0",
        "5",
    )
    other = read_attestation(_body().replace("'3'", "2"))
    assert isinstance(other, str) and "attestation.stamp.contract-version" in other


@pytest.mark.req("REQ-40")
def test_an_all_digit_head_and_a_text_pull_request_are_typed_after_reading() -> None:
    digits = "1" * 40
    assert isinstance(read_attestation(_body(head=digits)), Attestation)
    bad = read_attestation(_body().replace("pull-request: 1", "pull-request: '+1'"))
    assert isinstance(bad, str) and "pull-request" in bad
    upper = read_attestation(_body().replace("a" * 40, "A" * 40))
    assert isinstance(upper, str) and "attestation.head" in upper


@pytest.mark.req("REQ-40")
def test_the_body_is_one_document_or_exactly_one_fenced_yaml_block() -> None:
    plain = _body()
    assert isinstance(read_attestation("```yaml\n" + plain + "```\n"), Attestation)
    assert isinstance(read_attestation("  \n```yaml\n" + plain.rstrip() + "\n```  \n"), Attestation)
    for refused in (
        "Looks good.\n" + plain,
        plain + "\nThanks",
        "```yaml\n" + plain + "```\n```yaml\n" + plain + "```\n",
        "```\n" + plain + "```\n",
        "```yaml\n" + plain + "```\ntrailing",
        "---\n" + plain + "---\n" + plain,
    ):
        assert isinstance(read_attestation(refused), str)


@pytest.mark.req("REQ-40")
def test_duplicate_keys_anchors_aliases_and_tags_are_refused() -> None:
    for refused in (
        _body().replace("  head:", "  head: " + _OLD + "\n  head:", 1),
        _body().replace("initiative: INIT-X", "initiative: &a INIT-X"),
        _body().replace("initiative: INIT-X", "initiative: !!str INIT-X"),
        _body() + "extra: *a\n",
    ):
        assert isinstance(read_attestation(refused), str)


@pytest.mark.req("REQ-40")
def test_the_attestation_round_trips_through_its_hyphenated_form() -> None:
    built = attestation(
        gate="spec",
        upstream=(AttestedUpstream(repo=f"{OWNER}/meta", pull_request=4, head=UPSTREAM_HEAD),),
    )
    assert read_attestation(body_of(built)) == built
    dumped = built.model_dump(mode="json", by_alias=True)
    assert list(dumped)[:4] == ["initiative", "gate", "repo", "pull-request"]
    assert "contract-version" in dumped["stamp"]


@pytest.mark.req("REQ-40")
@pytest.mark.parametrize(
    "refused",
    [
        "attestation:\n  ? [a]\n  : b\n",
        "? [a]\n: b\n",
        "attestation:\n  ? {a: b}\n  : c\n",
        "attestation: [unclosed\n",
        "attestation: {a: b\n",
        "\t\tattestation:\n",
        "attestation: \x00\n",
        "[" * 5000,
        "",
        "   ",
        "- attestation\n",
        "attestation: x\n",
        "attestation:\n  - a\n",
    ],
)
def test_a_malformed_body_is_refused_and_never_raises(refused: str) -> None:
    assert isinstance(read_attestation(refused), str)


@pytest.mark.req("REQ-40")
def test_a_junk_approve_from_a_non_holder_does_not_block_a_valid_holders_signoff() -> None:
    junk = _review_by("stranger", 2, "attestation:\n  ? [a]\n  : b\n")
    valid = _review_by("holder", 1, _body())
    snapshot = _snapshot_of((junk, valid))
    result = assess_signoff(
        snapshot, rule(GateIdType.CLOSURE, RungType.L0, ("holder",), ("spec.md",))
    )
    assert result.signoff is not None and result.signoff.signer == "holder"
    assert stale_approves_on_head(snapshot, []) == (2,)


def _review_by(who: str, review_id: int, text: str) -> PullReview:
    return PullReview(
        review_id=review_id,
        reviewer=who,
        reviewer_kind=ReviewerKindType.USER,
        state=ReviewStateType.APPROVED,
        commit_id=_HEAD,
        body=text,
        submitted_at=datetime(2026, 11, 27, 12, review_id, tzinfo=UTC),
        edited=False,
    )


def _snapshot_of(reviews: tuple[PullReview, ...]) -> PullRequestSnapshot:
    return PullRequestSnapshot(
        owner=OWNER,
        ref=PullRequestRef(repo="r", number=1),
        base_ref="develop",
        head_sha=_HEAD,
        labels=("closure/approved",),
        is_draft=False,
        reviews=reviews,
    )
