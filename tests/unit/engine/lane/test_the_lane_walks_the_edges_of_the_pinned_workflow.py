"""Routing, the envelope, the includable allowlist and the limits come from the pinned files."""

from pathlib import Path

import pytest

from src.engine.lane.lane_rules import (
    LaneRefusedError,
    allowed_paths,
    drop_paths,
    handoff_discrepancies,
    handoff_problems,
    initiative_id_problem,
    next_node_id,
    parse_handoff,
    pin_forge_problems,
    split_includable,
    visit_cap,
)
from src.engine.workflows.contract_rules import parse_contract, parse_workflow
from src.models.lane_models import Handoff, HandoffForge

pytestmark = pytest.mark.req("REQ-23")

_FIXTURES = Path(__file__).parents[3] / "fixtures" / "lane-rc7"
_CONTRACT = parse_contract((_FIXTURES / "delivery-contract.yaml").read_text())
_WORKFLOW = parse_workflow((_FIXTURES / "workflow.yaml").read_text())
_ENVELOPE = """
handoff:
  contract: sdd-delivery/v3
  stage: write-prd
  outcome: pass
  artifact: {path: docs/prd/ab.md}
  blockers: []
  signals: {}
  next_candidates: [run-readiness]
  human_checkpoint: false
  external_action: false
"""


def _handoff(text: str = _ENVELOPE) -> Handoff:
    parsed = parse_handoff(text)
    assert isinstance(parsed, Handoff)
    return parsed


def test_edges_come_from_the_nodes_and_an_unknown_outcome_is_refused() -> None:
    assert next_node_id(_WORKFLOW, "run-readiness", "needs-input") == "run-readiness"
    assert next_node_id(_WORKFLOW, "prd", "pass") == "ground-prd"
    assert next_node_id(_WORKFLOW, "write-outline", "needs-input") == "stop"
    with pytest.raises(LaneRefusedError):
        next_node_id(_WORKFLOW, "write-prd", "needs-input")
    with pytest.raises(LaneRefusedError):
        next_node_id(_WORKFLOW, "nowhere", "pass")


def test_a_fenced_or_plain_envelope_is_read_and_a_broken_one_is_named() -> None:
    assert _handoff().stage == "write-prd"
    assert _handoff("```yaml\n" + _ENVELOPE + "```\n").outcome == "pass"
    assert "required fields" in str(parse_handoff("handoff:\n  stage: x\n"))
    assert "no top-level" in str(parse_handoff("stage: x"))
    assert "more than one" in str(parse_handoff("```yaml\na: 1\n```\n```yaml\nb: 2\n```"))


def test_a_wrong_stage_contract_or_outcome_makes_the_envelope_unusable() -> None:
    handoff = _handoff()
    assert handoff_problems(handoff, "write-prd", _WORKFLOW, "sdd-delivery/v3") == ()
    assert len(handoff_problems(handoff, "run-readiness", _WORKFLOW, "sdd-delivery/v3")) == 1
    assert handoff_problems(handoff, "write-prd", _WORKFLOW, "sdd-delivery/v9")
    assert handoff_problems(
        handoff.model_copy(update={"outcome": "needs-input"}),
        "write-prd",
        _WORKFLOW,
        "sdd-delivery/v3",
    )


def test_advisory_fields_that_disagree_with_the_pin_are_recorded_not_followed() -> None:
    wrong = _handoff().model_copy(update={"next_candidates": ("prd-pr-action",)})
    assert handoff_discrepancies(wrong, "write-prd", _WORKFLOW)
    assert handoff_discrepancies(_handoff(), "write-prd", _WORKFLOW) == ()


def test_only_the_paths_a_node_produces_are_includable() -> None:
    allowed = allowed_paths(_CONTRACT, _WORKFLOW.nodes["write-prd"], "ab")
    assert "docs/prd/ab.md" in allowed and "docs/prd/ab/4.md" in allowed
    # Without the forge policy's extra artifact, only the node's own `produces` is includable.
    assert "docs/readiness/ab/report.md" not in allowed
    also = allowed_paths(_CONTRACT, _WORKFLOW.nodes["write-prd"], "ab", ("readiness-report",))
    assert "docs/readiness/ab/report.md" in also
    assert "docs/prd/ab/5.md" not in allowed
    accepted, refused = split_includable(
        [
            "docs/prd/ab.md",
            "REVIEWERS",
            "CODEOWNERS",
            ".github/x.yml",
            "docs/prd/ab/../x.md",
            "/etc/x",
        ],
        allowed,
    )
    assert accepted == ("docs/prd/ab.md",)
    assert len(refused) == 5
    readiness = allowed_paths(_CONTRACT, _WORKFLOW.nodes["run-readiness"], "ab")
    assert readiness == {"docs/readiness/ab/report.md", "docs/readiness/ab/questions.md"}


def test_the_pin_wins_on_labels_draft_and_required_slots() -> None:
    pin = _WORKFLOW.nodes["prd-pr-action"].forge
    assert pin is not None
    ok = HandoffForge(action="open_pr", draft=False, apply_labels=("prd/revised",), title="t")
    assert pin_forge_problems(pin, ok, pin.requires) == ()
    bad = HandoffForge(apply_labels=("prd/revised", "prd-lgtm"), draft=True)
    problems = pin_forge_problems(pin, bad, pin.requires)
    assert len(problems) >= 3
    assert pin_forge_problems(pin, None, pin.requires)


def test_drops_follow_the_contract_and_never_touch_the_promoted_prd() -> None:
    files = [
        "docs/prd/ab/1.md",
        "docs/prd/ab.md",
        "docs/readiness/ab/report.md",
        "docs/outline/ab.md",
    ]
    assert drop_paths(_CONTRACT, "promote", "ab", files) == (
        "docs/outline/ab.md",
        "docs/prd/ab/1.md",
    )
    assert drop_paths(_CONTRACT, "prd-gate", "ab", files) == ("docs/readiness/ab/report.md",)
    assert drop_paths(_CONTRACT, "write-prd", "ab", files) == ()


def test_the_initiative_id_follows_the_contract_naming_rule() -> None:
    assert initiative_id_problem(_CONTRACT, "pay-links") is None
    assert initiative_id_problem(_CONTRACT, "Pay") is not None
    assert initiative_id_problem(_CONTRACT, "a" * 21) is not None


def test_the_visit_cap_is_derived_from_the_contract_maxima() -> None:
    cap = visit_cap(_CONTRACT, _WORKFLOW, 5)
    # nodes of the lane x n-max x (1 + the largest loop max-rounds) + attempts
    assert cap == 5 * 4 * (1 + 5) + 3
    assert cap > 3 * 4 * 2  # room for every round of every candidate


def test_the_promoted_prd_is_dropped_only_where_the_contract_drops_it() -> None:
    assert drop_paths(_CONTRACT, "promote", "ab", ["docs/prd/ab.md"]) == ()
    assert drop_paths(_CONTRACT, "closure", "ab", ["docs/prd/ab.md"]) == ("docs/prd/ab.md",)


def _hop(paths: list[str]) -> Handoff:
    forge = ", ".join(f'"{p}"' for p in paths)
    parsed = parse_handoff(
        "handoff:\n  contract: sdd-delivery/v3\n  stage: write-prd\n  outcome: pass\n"
        "  artifact: {path: null}\n  blockers: []\n  signals: {}\n  next_candidates: []\n"
        f"  human_checkpoint: false\n  external_action: false\n  forge: {{includable: [{forge}]}}\n"
    )
    assert isinstance(parsed, Handoff)
    return parsed


def test_a_hop_commits_only_its_produces_and_the_policys_extra_artifacts() -> None:
    from src.engine.lane.lane_rules import workspace_commit_plan

    candidate, promoted = "docs/prd/ab/1.md", "docs/prd/ab.md"
    report = "docs/readiness/ab/report.md"
    both = {candidate: "c", promoted: "p", report: "r"}

    def plan(paths: list[str], also: tuple[str, ...]) -> tuple[dict[str, str], tuple[str, ...]]:
        return workspace_commit_plan(
            _CONTRACT, _WORKFLOW, "write-prd", "ab", _hop(paths), both, also
        )

    # The agent picks its mode; Mandate commits whatever it wrote within the allowed artifacts.
    assert plan([candidate, promoted], ()) == ({candidate: "c", promoted: "p"}, ())
    assert plan([promoted, report], ("readiness-report",)) == ({promoted: "p", report: "r"}, ())
    # A paper outside `produces` is refused when the policy does not name the extra artifact,
    # and nothing is committed.
    files, refusals = plan([candidate, report], ())
    assert files == {} and any(report in r for r in refusals)
