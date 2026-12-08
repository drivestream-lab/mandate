"""Routing, the includable allowlist and the limits come from the pinned files."""

from pathlib import Path

import pytest

from src.engine.lane.lane_rules import (
    LaneRefusedError,
    allowed_paths,
    drop_paths,
    initiative_id_problem,
    next_node_id,
    visit_cap,
)
from src.engine.lane.forge_rules import baton_problems, split_includable
from src.engine.workflows.contract_rules import parse_contract, parse_workflow
from src.models.lane_models import ForgeBaton

pytestmark = pytest.mark.req("REQ-23")

_FIXTURES = Path(__file__).parents[3] / "fixtures" / "lane-rc7"
_CONTRACT = parse_contract((_FIXTURES / "delivery-contract.yaml").read_text())
_WORKFLOW = parse_workflow((_FIXTURES / "workflow.yaml").read_text())


def test_edges_come_from_the_nodes_and_an_unknown_outcome_is_refused() -> None:
    assert next_node_id(_WORKFLOW, "run-readiness", "needs-input") == "run-readiness"
    assert next_node_id(_WORKFLOW, "prd", "pass") == "ground-prd"
    assert next_node_id(_WORKFLOW, "write-outline", "needs-input") == "stop"
    with pytest.raises(LaneRefusedError):
        next_node_id(_WORKFLOW, "write-prd", "needs-input")
    with pytest.raises(LaneRefusedError):
        next_node_id(_WORKFLOW, "nowhere", "pass")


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


def test_the_pin_owns_labels_and_the_baton_must_fill_every_required_slot() -> None:
    pin = _WORKFLOW.nodes["prd-pr-action"].forge
    assert pin is not None and pin.revise_labels == ("prd/revised",)
    whole = ForgeBaton(title="t", body_from="docs/prd/ab.md")
    assert baton_problems(pin, whole) == ()
    assert len(baton_problems(pin, ForgeBaton(includable=("docs/prd/ab.md",)))) == 2
    assert baton_problems(pin, None)
    lgtm = pin.model_copy(update={"revise_labels": ("prd/revised", "prd-lgtm")})
    assert baton_problems(lgtm, whole) == ("prd-lgtm is an approval label",)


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
