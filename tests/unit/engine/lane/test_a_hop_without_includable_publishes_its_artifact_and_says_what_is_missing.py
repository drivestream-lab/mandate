"""A skill node with `commit_workspace: required` publishes its durable output even when the
handoff names no `forge.includable` (write-outline has none); the set stays inside `produces`, and
what the agent can fix is said in words it can act on."""

from pathlib import Path

import pytest

from src.engine.lane.lane_rules import (
    AgentFixableRefusalError,
    LaneRefusedError,
    document_key,
    parse_handoff,
    workspace_commit_plan,
)
from src.engine.workflows.contract_rules import parse_contract, parse_workflow
from src.models.lane_models import Handoff

pytestmark = pytest.mark.req("REQ-23")

_FIXTURES = Path(__file__).parents[3] / "fixtures" / "lane-rc7"
_CONTRACT = parse_contract((_FIXTURES / "delivery-contract.yaml").read_text())
_WORKFLOW = parse_workflow((_FIXTURES / "workflow.yaml").read_text())
_OUTLINE = "docs/outline/sandbox-users-f531.md"


def _handoff(path: str | None, includable: list[str] | None = None) -> Handoff:
    forge = "" if includable is None else f"  forge: {{includable: {includable!r}}}\n"
    parsed = parse_handoff(
        "handoff:\n  contract: sdd-delivery/v3\n  stage: write-outline\n  outcome: pass\n"
        f"  artifact: {{path: {path or 'null'}}}\n  blockers: []\n  signals: {{}}\n"
        "  next_candidates: [outline]\n  human_checkpoint: false\n  external_action: false\n"
        + forge
    )
    assert isinstance(parsed, Handoff)
    return parsed


def _plan(handoff: Handoff, files: dict[str, str], node: str = "write-outline"):
    also = ("prd-candidate",) if node == "write-prd" else ()  # the forge policy's extra artifact
    return workspace_commit_plan(
        _CONTRACT, _WORKFLOW, node, "sandbox-users-f531", handoff, files, also
    )


def test_the_artifact_path_is_published_when_the_handoff_names_no_includable() -> None:
    assert _plan(_handoff(_OUTLINE), {_OUTLINE: "# outline"}) == ({_OUTLINE: "# outline"}, ())


def test_an_attached_produced_path_is_published_even_if_the_artifact_path_is_null() -> None:
    assert _plan(_handoff(None), {_OUTLINE: "# o"}) == ({_OUTLINE: "# o"}, ())


def test_nothing_outside_produces_is_ever_published() -> None:
    files, refusals = _plan(_handoff("docs/other.md"), {"docs/other.md": "x", _OUTLINE: "o"})
    assert files == {} and refusals == ("docs/other.md is not includable for write-outline",)
    files, refusals = _plan(_handoff(None), {"docs/other.md": "x"})
    assert files == {} and "requires files to publish" in refusals[0]


def test_a_named_includable_is_still_intersected_with_produces() -> None:
    candidate, promoted = "docs/prd/sandbox-users-f531/1.md", "docs/prd/sandbox-users-f531.md"
    both = {candidate: "c", promoted: "p", "docs/x.md": "x"}
    files, _ = _plan(_handoff(candidate, [candidate]), both, "write-prd")
    assert files == {candidate: "c"}  # only what was named, not every attached produced path
    files, refusals = _plan(_handoff(candidate, [candidate, "docs/x.md"]), both, "write-prd")
    assert files == {} and refusals == ("docs/x.md is not includable for write-prd",)


def test_the_key_the_reader_looks_for_is_the_one_the_agent_used_and_a_miss_says_where() -> None:
    assert document_key(_OUTLINE) == "docs--outline--sandbox-users-f531_md"
    files, refusals = _plan(_handoff(_OUTLINE), {})
    assert files == {}
    assert refusals == (
        f"no file at {_OUTLINE} was found: write it at that path in your working folder (with "
        "no working folder, save it as the issue document `docs--outline--sandbox-users-f531_md`)",
    )


def test_a_plan_refusal_is_the_kind_the_agent_is_told_about() -> None:
    assert issubclass(AgentFixableRefusalError, LaneRefusedError)
    assert AgentFixableRefusalError is not LaneRefusedError
