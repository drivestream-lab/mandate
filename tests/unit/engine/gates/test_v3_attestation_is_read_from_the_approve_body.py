"""The attestation is read from the Approve body exactly as the pin's record defines it, and
written back with only the decider's model set."""

import pytest

from src.engine.gates.approve_body_rules import approve_body, read_approve_record
from src.models.pin_script_models import AttestRecord
from tests.unit.engine.gates.merge_gate_support import H_PRIME, record


def _body() -> str:
    return approve_body(record(), "m1")


@pytest.mark.req("REQ-40")
def test_the_record_round_trips_with_only_the_model_set() -> None:
    read = read_approve_record(_body())
    assert isinstance(read, AttestRecord)
    assert read.stamp.model == "m1"
    assert read.model_copy(update={"stamp": record().stamp}) == record()
    assert list(_body().splitlines()[1:5]) == [
        "  initiative: INIT-7",
        "  gate: prd",
        "  repo: drivestream-lab/mandate-sandbox-meta",
        "  pull-request: 5",
    ]


@pytest.mark.req("REQ-40")
def test_a_missing_field_is_named() -> None:
    reason = read_approve_record("attestation:\n  initiative: INIT-7\n  head: " + H_PRIME + "\n")
    assert isinstance(reason, str)
    for name in ("digests", "artifact-paths", "repo", "pull-request", "stamp", "facts-head"):
        assert f"attestation.{name} is missing" in reason


@pytest.mark.req("REQ-40")
def test_an_extra_field_is_refused_at_every_level() -> None:
    top = read_approve_record(_body() + "  note: extra\n")
    assert isinstance(top, str) and "attestation.note" in top
    inner = read_approve_record(_body().replace("    model: m1\n", "    model: m1\n    note: x\n"))
    assert isinstance(inner, str) and "attestation.stamp.note" in inner


@pytest.mark.req("REQ-40")
def test_a_snake_case_body_is_refused() -> None:
    assert isinstance(read_approve_record(_body().replace("pull-request", "pull_request")), str)
    assert isinstance(read_approve_record(_body().replace("artifact-paths", "artifact_paths")), str)


@pytest.mark.req("REQ-40")
def test_a_text_pull_request_is_refused() -> None:
    bad = read_approve_record(_body().replace("pull-request: 5", "pull-request: '+5'"))
    assert isinstance(bad, str) and "pull-request" in bad


@pytest.mark.req("REQ-40")
def test_the_body_is_one_document_or_exactly_one_fenced_yaml_block() -> None:
    plain = _body()
    assert isinstance(read_approve_record("```yaml\n" + plain + "```\n"), AttestRecord)
    for refused in (
        "Looks good.\n" + plain,
        plain + "\nThanks",
        "```yaml\n" + plain + "```\n```yaml\n" + plain + "```\n",
        "```\n" + plain + "```\n",
        "---\n" + plain + "---\n" + plain,
    ):
        assert isinstance(read_approve_record(refused), str)


@pytest.mark.req("REQ-40")
def test_duplicate_keys_anchors_aliases_and_tags_are_refused() -> None:
    for refused in (
        _body().replace("  head:", "  head: " + "b" * 40 + "\n  head:", 1),
        _body().replace("initiative: INIT-7", "initiative: &a INIT-7"),
        _body().replace("initiative: INIT-7", "initiative: !!str INIT-7"),
        _body() + "extra: *a\n",
    ):
        assert isinstance(read_approve_record(refused), str)


@pytest.mark.req("REQ-40")
@pytest.mark.parametrize(
    "refused",
    [
        "attestation:\n  ? [a]\n  : b\n",
        "attestation: [unclosed\n",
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
    assert isinstance(read_approve_record(refused), str)
