"""Intake's pure rules on the rc.7 pin and its hiring manifest (INT-01, INT-02, RTE-02): the id
from the brief, the lane facts block, and who works each step of the PM lane."""

import pytest

from src.engine.hiring.manifest_rules import MANIFEST_FILE, parse_manifest
from src.engine.intake.intake_rules import (
    IntakeRefusedError,
    initiative_id,
    lane_description,
    read_lane_facts,
    step_title,
)
from src.engine.pin.pin_reader import read_pin
from src.engine.pin.pin_routes import PinRouteError
from src.engine.routing.step_rules import (
    authorise_body,
    stale_desk,
    deliverable_kind,
    entry_node,
    lane_owner,
    node_lane,
    step_body,
    step_persona,
    watcher,
)
from src.models.hiring_models import HiringManifest
from src.models.desk_models import DeskChanges
from src.models.initiative_models import DeliverableKindType, LaneFacts
from src.models.pin_models import Pin
from tests._helpers.pin_content import PIN_COMMIT, PIN_DIR, PIN_TAG, pin_file

_BRIEF = "Testers want a 404 for an unknown route to name the method and path.\nRead-only."


@pytest.fixture
def pin() -> Pin:
    return read_pin(
        PIN_TAG, PIN_COMMIT, pin_file("workflow.yaml"), pin_file("delivery-contract.yaml")
    )


@pytest.fixture
def manifest() -> HiringManifest:
    return parse_manifest((PIN_DIR / MANIFEST_FILE).read_text(encoding="utf-8"))


@pytest.mark.req("INT-01")
def test_the_same_brief_names_the_same_initiative_whatever_its_spacing() -> None:
    first = initiative_id("INIT-MANDATE", _BRIEF)
    assert first == initiative_id("INIT-MANDATE", "  " + _BRIEF.replace("\n", "   ") + "\n")
    assert first.startswith("INIT-MANDATE-") and len(first) == len("INIT-MANDATE-") + 6
    assert first != initiative_id("INIT-MANDATE", _BRIEF + " Also log it.")
    with pytest.raises(IntakeRefusedError):
        initiative_id("INIT-MANDATE", "   ")
    assert step_title("write-prd", first, 2) == f"write-prd: {first}, round 2"


@pytest.mark.req("INT-02")
def test_the_lane_facts_block_reads_back_what_mandate_wrote() -> None:
    facts = LaneFacts(
        initiative="INIT-X-1",
        lane="pm",
        owner="senior-product-manager",
        root_issue_id="root-1",
        desk="/desk/p/INIT-X-1/meta",
        branch="initiative/INIT-X-1",
        current_step="write-outline (MAN-9)",
    )
    read = read_lane_facts(lane_description(facts))
    assert read["initiative"] == "INIT-X-1"
    assert read["root issue"] == "root-1"
    assert read["current step"] == "write-outline (MAN-9)"
    assert read["pull request"] == "none"
    assert read_lane_facts("a description with no facts") == {}


@pytest.mark.req("RTE-02")
def test_the_pm_lane_steps_go_to_the_personas_the_pin_and_manifest_name(
    pin: Pin, manifest: HiringManifest
) -> None:
    entry = entry_node(pin)
    assert entry == "write-outline"
    assert node_lane(pin, entry) == "pm"
    assert lane_owner(pin, manifest, "pm") == "senior-product-manager"
    assert lane_owner(pin, manifest, "spec") == "tech-lead"
    assert step_persona(pin, manifest, "write-outline", "pm") == "product-manager"
    assert step_persona(pin, manifest, "write-prd", "pm") == "product-manager"
    assert step_persona(pin, manifest, "run-readiness", "pm") == "product-reviewer"
    assert step_persona(pin, manifest, "prd-pr-action", "pm") == "senior-product-manager"
    assert step_persona(pin, manifest, "outline", "pm") == "head-of-product"
    assert watcher(manifest) == "delivery-coordinator"
    assert deliverable_kind(pin, "write-outline") is DeliverableKindType.FILE
    assert deliverable_kind(pin, "prd-pr-action") is DeliverableKindType.DECISION_COMMENT
    with pytest.raises(PinRouteError):
        step_persona(pin, manifest, "build-wave", "implement")
    with pytest.raises(PinRouteError):
        entry_node(pin, "no-such-entrypoint")


def test_a_step_body_names_the_desk_the_check_and_the_handoff() -> None:
    body = step_body(
        "INIT-X-1",
        "write-outline",
        1,
        "/desk/p/INIT-X-1/meta",
        "initiative/INIT-X-1",
        "MAN-1",
        DeliverableKindType.FILE,
        "Mind the brief.",
    )
    assert "`/desk/p/INIT-X-1/meta`" in body
    assert "check.py write-outline INIT-X-1" in body
    assert "`handoff`" in body and "`ask`" in body
    assert "Mind the brief." in body


def test_an_authorise_step_names_the_branch_and_the_authorise_tool() -> None:
    body = authorise_body("INIT-X-1", "prd-pr-action", 1, "initiative/INIT-X-1", "MAN-1", None)
    assert "`initiative/INIT-X-1`" in body and "`authorise`" in body and "`hold`" in body


@pytest.mark.req("RTE-05")
def test_a_step_never_wakes_on_a_desk_with_changes_nobody_handed_off() -> None:
    assert stale_desk(DeskChanges(written=(), deleted=())) is None
    refusal = stale_desk(DeskChanges(written=("docs/x.md",), deleted=("docs/y.md",)))
    assert refusal is not None and "docs/x.md" in refusal and "docs/y.md (deleted)" in refusal
