"""A skill node with `commit_workspace: required` publishes its durable output even when the baton
names no `includable` (write-outline has none); the set stays inside `produces`, never the rest of
the tree, and what the agent can fix is said in words it can act on."""

from pathlib import Path

import pytest

from src.engine.lane.forge_rules import staging_plan, unsafe_path
from src.engine.lane.lane_rules import AgentFixableRefusalError, LaneRefusedError, document_key
from src.engine.workflows.contract_rules import parse_contract, parse_workflow
from src.models.lane_models import ForgeBaton

pytestmark = pytest.mark.req("REQ-23")

_FIXTURES = Path(__file__).parents[3] / "fixtures" / "lane-rc7"
_CONTRACT = parse_contract((_FIXTURES / "delivery-contract.yaml").read_text())
_WORKFLOW = parse_workflow((_FIXTURES / "workflow.yaml").read_text())
_OUTLINE = "docs/outline/sandbox-users-f531.md"


def _plan(includable: list[str] | None, files: dict[str, str], node: str = "write-outline"):
    also = ("prd-candidate",) if node == "write-prd" else ()  # the forge policy's extra artifact
    baton = None if includable is None else ForgeBaton(includable=tuple(includable))
    return staging_plan(_CONTRACT, _WORKFLOW, node, "sandbox-users-f531", baton, files, also)


def test_the_stages_artifact_paths_are_published_when_the_baton_names_no_includable() -> None:
    assert _plan(None, {_OUTLINE: "# outline"}) == ({_OUTLINE: "# outline"}, ())
    assert _plan(None, {_OUTLINE: "o", "docs/other.md": "x"}) == ({_OUTLINE: "o"}, ())


def test_nothing_outside_produces_is_ever_published() -> None:
    files, refusals = _plan(["docs/other.md"], {"docs/other.md": "x", _OUTLINE: "o"})
    assert files == {} and refusals == ("docs/other.md is not includable for write-outline",)
    files, refusals = _plan(None, {"docs/other.md": "x"})
    assert files == {} and "requires files to publish" in refusals[0]


def test_unsafe_paths_are_refused_even_inside_an_allowed_folder() -> None:
    for bad in (
        "docs/outline/../../REVIEWERS",
        "/etc/passwd",
        "docs\\outline\\x.md",
        "docs/outline/./x.md",
    ):
        files, refusals = _plan([bad], {bad: "x"})
        assert files == {} and refusals == (f"{bad} is not includable for write-outline",)


def test_a_named_includable_is_still_intersected_with_produces() -> None:
    candidate, promoted = "docs/prd/sandbox-users-f531/1.md", "docs/prd/sandbox-users-f531.md"
    both = {candidate: "c", promoted: "p", "docs/x.md": "x"}
    files, _ = _plan([candidate], both, "write-prd")
    assert files == {candidate: "c"}  # only what was named, not every attached produced path
    files, refusals = _plan([candidate, "docs/x.md"], both, "write-prd")
    assert files == {} and refusals == ("docs/x.md is not includable for write-prd",)


def test_a_paper_outside_produces_is_staged_only_when_the_policy_names_it() -> None:
    promoted, report = (
        "docs/prd/sandbox-users-f531.md",
        "docs/readiness/sandbox-users-f531/report.md",
    )
    both = {promoted: "p", report: "r"}
    baton = ForgeBaton(includable=(promoted, report))
    named = staging_plan(
        _CONTRACT, _WORKFLOW, "write-prd", "sandbox-users-f531", baton, both, ("readiness-report",)
    )
    assert named == ({promoted: "p", report: "r"}, ())
    files, refusals = staging_plan(
        _CONTRACT, _WORKFLOW, "write-prd", "sandbox-users-f531", baton, both, ()
    )
    assert files == {} and refusals == (f"{report} is not includable for write-prd",)


def test_the_key_the_reader_looks_for_is_the_one_the_agent_used_and_a_miss_says_where() -> None:
    assert document_key(_OUTLINE) == "docs--outline--sandbox-users-f531_md"
    files, refusals = _plan([_OUTLINE], {})
    assert files == {}
    assert refusals == (
        f"no file at {_OUTLINE} was found: write it at that path in your working folder (with "
        "no working folder, save it as the issue document `docs--outline--sandbox-users-f531_md`)",
    )


def test_a_plan_refusal_is_the_kind_the_agent_is_told_about() -> None:
    assert issubclass(AgentFixableRefusalError, LaneRefusedError)
    assert AgentFixableRefusalError is not LaneRefusedError


@pytest.mark.parametrize(
    "bad",
    [
        "docs/outline/x\x00.md",
        "docs/outline/x\t.md",
        "docs/outline/x\n.md",
        "docs/outline/x\x1b[0m.md",
        " docs/outline/x.md",
        "docs/outline/x.md ",
    ],
)
def test_a_path_with_a_control_character_or_a_blank_at_either_end_is_unsafe(bad: str) -> None:
    assert unsafe_path(bad) is not None
    assert unsafe_path("docs/outline/x.md") is None
    # Even inside an allowed folder (a directory entry allows anything under it) it is refused.
    files, refusals = _plan(["docs/prd/sandbox-users-f531/" + bad.strip("/")], {}, "write-prd")
    assert files == {} and refusals
