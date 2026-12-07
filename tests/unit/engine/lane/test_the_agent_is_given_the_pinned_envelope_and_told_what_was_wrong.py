"""The handoff an agent must write is built from the pinned envelope document and workflow, only
the fence around it is forgiven, and a refusal is quoted back to the agent word for word."""

from pathlib import Path

import pytest
import yaml

from src.business_services.lane.step_service import instructions_for
from src.engine.lane.lane_rules import (
    LaneRefusedError,
    handoff_guide,
    handoff_problems,
    parse_handoff,
)
from src.engine.workflows.contract_rules import parse_contract, parse_workflow
from src.models.lane_models import Handoff

pytestmark = pytest.mark.req("REQ-23")

_FIXTURES = Path(__file__).parents[3] / "fixtures" / "lane-rc7"
_CONTRACT = parse_contract((_FIXTURES / "delivery-contract.yaml").read_text())
_WORKFLOW = parse_workflow((_FIXTURES / "workflow.yaml").read_text())
_DOC = (_FIXTURES.parent / "handoff-envelope.md").read_text()
_PATH = "docs/outline/ab-12.md"


def _guide(node: str = "write-outline", path: str | None = _PATH) -> str:
    return handoff_guide(_DOC, node, _WORKFLOW, _CONTRACT.reference, "v3.0.0-rc.5", path)


def _template(guide: str) -> dict[str, object]:
    block = guide.split("```yaml\n", 1)[1].split("```", 1)[0]
    return yaml.safe_load(block)["handoff"]


def test_the_template_is_filled_for_the_node_from_the_pin() -> None:
    guide = _guide()
    template = _template(guide)
    assert template["contract"] == _CONTRACT.reference
    assert template["stage"] == "write-outline"
    assert template["artifact"] == {"path": _PATH}
    # The outcomes and edges are the pin's, and the keys are the ones the pin's example carries.
    edges = _WORKFLOW.nodes["write-outline"].outcomes
    first = next(iter(edges))
    assert str(template["outcome"]).startswith(first)
    for outcome, target in edges.items():
        assert f"- {outcome}: next_candidates" in guide
        assert target in guide or target == "stop"
    assert set(template) == {
        "contract", "stage", "outcome", "artifact", "blockers", "signals",
        "next_candidates", "human_checkpoint", "external_action",
    }  # fmt: skip
    # The required-fields table is the pin's own text, and the release is named.
    assert "| `artifact.path` |" in guide and "v3.0.0-rc.5" in guide
    assert "ONLY one fenced yaml block whose top-level key is `handoff:`" in guide


def test_the_filled_template_is_accepted_by_the_reader_for_each_outcome() -> None:
    for node in ("write-outline", "write-prd"):
        template = _template(_guide(node))
        for outcome in _WORKFLOW.nodes[node].outcomes:
            # An outcome that leads to opening the pull request also carries the forge slots.
            slots = {"forge": {"title": "t", "body-from": _PATH}}
            body = yaml.safe_dump({"handoff": {**template, "outcome": outcome, **slots}})
            parsed = parse_handoff(f"```yaml\n{body}```\n")
            assert isinstance(parsed, Handoff)
            assert handoff_problems(parsed, node, _WORKFLOW, _CONTRACT.reference) == ()


def test_a_pin_without_an_example_or_the_fields_table_is_refused() -> None:
    with pytest.raises(LaneRefusedError):
        handoff_guide("# nothing", "write-outline", _WORKFLOW, _CONTRACT.reference, "v", None)
    with pytest.raises(LaneRefusedError):
        handoff_guide(
            "```yaml\nhandoff:\n  stage: x\n```\n",
            "write-outline", _WORKFLOW, _CONTRACT.reference, "v", None,
        )  # fmt: skip


_PLAIN = yaml.safe_dump({"handoff": _template(_guide())})


def test_a_raw_or_one_fenced_block_is_read_and_a_second_block_is_not() -> None:
    assert isinstance(parse_handoff(_PLAIN), Handoff)
    assert isinstance(parse_handoff(f"```yaml\n{_PLAIN}```\n"), Handoff)
    assert isinstance(parse_handoff(f"```\n{_PLAIN}```"), Handoff)
    assert isinstance(parse_handoff(f"Here it is:\n```yml\n{_PLAIN}```\nDone.\n"), Handoff)
    twice = f"```yaml\n{_PLAIN}```\n```yaml\n{_PLAIN}```\n"
    assert "more than one fenced block" in str(parse_handoff(twice))


def test_the_fields_are_still_checked_strictly_inside_the_fence() -> None:
    free_form = "```yaml\nhandoff:\n  initiative: ab-12\n  status: done\n```"
    reason = str(parse_handoff(free_form))
    assert reason.startswith("the handoff fails its required fields: ")
    assert "contract (Field required)" in reason and "artifact (Field required)" in reason
    wrong_type = _PLAIN.replace("human_checkpoint: false", "human_checkpoint: maybe")
    assert "human_checkpoint" in str(parse_handoff(wrong_type))


def test_the_reasons_name_the_place_and_never_repeat_the_agents_text() -> None:
    broken = "handoff:\n  visit: 3 (no prior documents: here)\n  secret: sk-live-123\n"
    reason = str(parse_handoff(broken))
    assert reason.startswith("the handoff is not valid YAML at line ")
    assert "sk-live-123" not in reason and "no prior documents" not in reason
    missing = str(parse_handoff("initiative: ab-12\n"))
    assert "no top-level handoff key" in missing and "starts with `handoff:`" in missing


def _step(problem: str | None, guide: str | None = "GUIDE-TEXT") -> str:
    return instructions_for(
        "write-outline", "ab-12", "lane/ab-12", "meta", [], [_PATH], None, guide, problem
    )


def test_the_step_text_carries_the_guide_and_a_retry_quotes_the_refusal() -> None:
    first = _step(None)
    assert "GUIDE-TEXT" in first and "REFUSED" not in first
    reason = "the handoff has no top-level handoff key; the document must be one fenced yaml block"
    retry = _step(reason)
    assert (
        f"Mandate could not accept your handoff: {reason}. Fix that, and finish the step" in retry
    )
    assert retry.index("REFUSED") < retry.index("GUIDE-TEXT")
    assert "REFUSED" not in _step(None, None) and "GUIDE-TEXT" not in _step(None, None)
