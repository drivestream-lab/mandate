"""The question Mandate opens for `ask` carries the full body, who asked at which step, and the
options (HND-05)."""

import pytest

from src.engine.handoff.ask_rules import question_body
from src.models.tool_models import MANDATE_TOOLS, GatewayPolicyType


@pytest.mark.req("HND-05")
def test_the_question_names_the_asker_the_step_and_the_options() -> None:
    body = question_body(
        "Ship the outline as is?\nDetails follow.", ["yes", "no"], "pm", "write-outline"
    )
    assert body.startswith("Ship the outline as is?\nDetails follow.")
    assert "Asked by pm at step write-outline" in body
    assert "- yes\n- no" in body


def test_ask_is_a_working_tool_allowed_by_the_gateway() -> None:
    ask = next(t for t in MANDATE_TOOLS if t.name == "ask")
    assert ask.gateway_policy is GatewayPolicyType.ALLOW and not ask.read_only
