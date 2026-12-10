"""The question Mandate opens for `ask` (HND-05): the full body, who asked at which step, the
options; it goes only to the owner the pin names; a step that asked twice blocks on both."""

import pytest

from src.engine.handoff.ask_rules import (
    OwnerRefusedError,
    block_lines,
    in_initiative,
    question_body,
    question_owner,
    question_title,
)
from src.engine.hiring.manifest_rules import MANIFEST_FILE, parse_manifest
from src.engine.pin.pin_reader import read_pin
from src.models.tool_models import MANDATE_TOOLS, GatewayPolicyType
from tests._helpers.pin_content import PIN_COMMIT, PIN_DIR, PIN_TAG, pin_file


@pytest.mark.req("HND-05")
def test_the_question_names_the_asker_the_step_and_the_options() -> None:
    body = question_body(
        "Ship the outline as is?\nDetails follow.", ["yes", "no"], "pm", "write-outline", "shape"
    )
    assert body.startswith("Ship the outline as is?\nDetails follow.")
    assert "Asked by pm at step write-outline" in body
    assert "Decision kind: shape" in body
    assert "- yes\n- no" in body
    assert question_title("MAN-7", "Ship it?\nmore") == "Question from MAN-7: Ship it?"


@pytest.mark.req("HND-05")
def test_a_question_goes_only_to_the_owner_the_pin_names() -> None:
    pin = read_pin(
        PIN_TAG, PIN_COMMIT, pin_file("workflow.yaml"), pin_file("delivery-contract.yaml")
    )
    manifest = parse_manifest((PIN_DIR / MANIFEST_FILE).read_text(encoding="utf-8"))
    assert question_owner(pin, manifest, "shape") == "senior-product-manager"
    assert question_owner(pin, manifest, "promote") == "senior-product-manager"
    assert question_owner(pin, manifest, "interface") == "tech-lead"
    assert question_owner(pin, manifest, "head-of-product") == "head-of-product"
    assert question_owner(pin, manifest, "senior-product-manager") == "senior-product-manager"
    for nobody in ("product-reviewer", "product-manager", "delivery-coordinator", "the-ceo"):
        with pytest.raises(OwnerRefusedError):
            question_owner(pin, manifest, nobody)


@pytest.mark.req("HND-02")
def test_a_question_is_asked_only_inside_its_initiative() -> None:
    assert in_initiative("INIT-MANDATE-ABC123", "INIT-MANDATE-ABC123: a brief")
    assert not in_initiative("INIT-MANDATE-ABC123", "INIT-MANDATE-ABC1234: another")
    assert not in_initiative("INIT-MANDATE-ABC123", "some other tree")


@pytest.mark.req("HND-05")
def test_a_step_that_asked_twice_blocks_on_both_questions() -> None:
    line = block_lines([("q1", "MAN-1"), ("q2", "MAN-2")])[0]
    assert "blockedByIssueIds [q1, q2]" in line and "MAN-1, MAN-2" in line


def test_ask_is_a_working_tool_allowed_by_the_gateway() -> None:
    ask = next(t for t in MANDATE_TOOLS if t.name == "ask")
    assert ask.gateway_policy is GatewayPolicyType.ALLOW and not ask.read_only
