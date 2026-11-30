"""The v3 attestation is read from the Approve body exactly as the contract's record defines it."""

import pytest

from src.engine.gates.signoff_rules import read_attestation
from src.models.signoff_models import Attestation, AttestedUpstream
from tests._helpers.gate_factories import OWNER, UPSTREAM_HEAD, attestation, body_of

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
