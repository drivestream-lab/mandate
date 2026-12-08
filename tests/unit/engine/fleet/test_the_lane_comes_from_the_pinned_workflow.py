"""The lane is the kind that starts at the profile's entrypoint, up to and including the first
merge gate, with each role's skills and gates as the workflow says them."""

import pytest
import yaml

from src.engine.fleet.lane_rules import check_pin, derive_lane, read_profile
from src.engine.workflows.contract_rules import parse_contract, parse_workflow
from src.models.fleet_models import FleetRefusalType, FleetRefusedError
from tests.unit.engine.fleet.fleet_support import CONTRACT_TEXT, WORKFLOW_TEXT, lane

pytestmark = pytest.mark.req("REQ-05")

_COMMIT = "3a49701611845681cb1aa2f3d7799a368c1da271"
_OTHER = "b" * 40


def test_the_lane_runs_from_the_entrypoint_to_the_first_merge_gate() -> None:
    found = lane()
    assert found.kind == "initiative"
    assert [e.skill or e.gate for e in found.entries] == [
        "write-outline",
        "outline",
        "write-prd",
        "run-readiness",
        "sign-gate",
    ]
    assert found.roles() == ("product-manager", "intent-decider")


def test_each_role_has_only_its_own_skills_and_gate_classes_on_the_lane() -> None:
    found = lane()
    assert found.skills_of("product-manager") == {"write-outline", "write-prd", "run-readiness"}
    assert found.skills_of("intent-decider") == {"sign-gate"}
    assert found.gate_classes_of("intent-decider") == {"intent"}
    assert found.gate_classes_of("product-manager") == frozenset()
    assert found.skills_of("tech-lead") == frozenset()


def test_a_role_not_in_the_contract_on_the_lane_is_unknown() -> None:
    document = yaml.safe_load(CONTRACT_TEXT)
    document["roles"]["deciders"].remove("intent-decider")
    contract = parse_contract(yaml.safe_dump(document))
    with pytest.raises(FleetRefusedError) as refused:
        derive_lane(contract, parse_workflow(WORKFLOW_TEXT), "meta-pm")
    assert refused.value.refusal is FleetRefusalType.UNKNOWN_ROLE


def test_a_profile_without_an_entrypoint_or_a_lane_without_a_merge_gate_is_refused() -> None:
    contract, workflow = parse_contract(CONTRACT_TEXT), parse_workflow(WORKFLOW_TEXT)
    with pytest.raises(FleetRefusedError, match="no entrypoint"):
        derive_lane(contract, workflow, "meta-other")
    cut = parse_workflow(
        WORKFLOW_TEXT.replace(
            "        merge: meta-into-integration\n        next: per-repo\n", "", 1
        )
    )
    with pytest.raises(FleetRefusedError, match="before any merge gate"):
        derive_lane(contract, cut, "meta-pm")


def test_a_pin_names_the_submodule_commit_or_a_tag_whose_tip_is_it() -> None:
    check_pin(_COMMIT, _COMMIT, None)
    check_pin("v3.0.0-rc.5", _COMMIT, _COMMIT)


@pytest.mark.parametrize(
    ("ref", "tip"),
    [(_OTHER, None), ("v3.0.0-rc.5", _OTHER), ("v3.0.0-rc.5", None)],
)
def test_a_pin_that_points_elsewhere_is_a_mismatch(ref: str, tip: str | None) -> None:
    with pytest.raises(FleetRefusedError) as refused:
        check_pin(ref, _COMMIT, tip)
    assert refused.value.refusal is FleetRefusalType.PIN_MISMATCH


def test_a_submodule_that_is_not_a_commit_is_a_mismatch() -> None:
    with pytest.raises(FleetRefusedError) as refused:
        check_pin("v3.0.0-rc.5", "not-a-commit", None)
    assert refused.value.refusal is FleetRefusalType.PIN_MISMATCH


def test_a_profile_file_that_does_not_load_is_refused() -> None:
    assert (
        read_profile("profile: meta-pm\nrequirements_skills: [write-outline]\n").profile
        == "meta-pm"
    )
    with pytest.raises(FleetRefusedError):
        read_profile("profile: [")
