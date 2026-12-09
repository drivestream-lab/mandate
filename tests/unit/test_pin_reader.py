"""The pin reader takes steps, lanes, outcomes, forge policy, paths and authorisers from rc.7
content, and refuses a pin it does not know."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from src.engine.pin.manifest_handoff import ManifestRefusedError, read_handoff
from src.engine.pin.pin_reader import PinRefusedError, read_pin
from src.engine.pin.pin_routes import (
    PinRouteError,
    artifact_path,
    handoff_artifact,
    lane_route,
    next_node,
    path_matches,
    step_forge_policy,
)
from src.models.pin_models import (
    ArtifactPath,
    AuthorizationType,
    ForgeActionType,
    ForgeRequirementType,
    Pin,
)
from tests._helpers.pin_content import PIN_COMMIT, PIN_TAG, artifact_file, pin_file

_INITIATIVE = "INIT-SANDBOX-001"


@pytest.fixture(scope="module")
def pin() -> Pin:
    return read_pin(
        PIN_TAG, PIN_COMMIT, pin_file("workflow.yaml"), pin_file("delivery-contract.yaml")
    )


@pytest.mark.req("RTE-01")
def test_the_pm_lane_is_resolved_from_the_pin(pin: Pin) -> None:
    route = lane_route(pin, "initiative", "pm")
    assert route.start == "write-outline"
    assert route.nodes == (
        "write-outline",
        "outline",
        "write-prd",
        "run-readiness",
        "prd-pr-action",
        "prd",
    )
    assert set(route.exits) == {"stop", "ground-prd"}


@pytest.mark.req("RTE-01")
def test_the_spec_lane_is_resolved_from_the_pin(pin: Pin) -> None:
    route = lane_route(pin, "initiative", "spec")
    assert route.start == "ground-prd"
    assert set(route.nodes) == {
        "ground-prd",
        "write-spec",
        "write-tests",
        "review-spec",
        "spec-pr-action",
        "spec",
    }
    assert set(route.exits) == {"stop", "write-prd", "build-wave"}


@pytest.mark.req("RTE-01")
def test_an_unknown_pin_tag_is_refused() -> None:
    with pytest.raises(PinRefusedError, match="not a pin Mandate knows"):
        read_pin(
            "v3.0.0-rc.8", PIN_COMMIT, pin_file("workflow.yaml"), pin_file("delivery-contract.yaml")
        )


@pytest.mark.req("RTE-01")
def test_a_known_tag_at_another_commit_is_refused() -> None:
    with pytest.raises(PinRefusedError, match="is at"):
        read_pin(PIN_TAG, "0" * 40, pin_file("workflow.yaml"), pin_file("delivery-contract.yaml"))


@pytest.mark.req("RTE-01")
def test_a_contract_of_another_version_is_refused() -> None:
    contract = pin_file("delivery-contract.yaml").replace("version: 3\n", "version: 4\n", 1)
    with pytest.raises(PinRefusedError, match="sdd-delivery/v4"):
        read_pin(PIN_TAG, PIN_COMMIT, pin_file("workflow.yaml"), contract)


@pytest.mark.req("RTE-01")
def test_a_node_key_mandate_does_not_know_is_refused_by_name() -> None:
    workflow = pin_file("workflow.yaml").replace(
        "  write-outline:\n    type: skill\n",
        "  write-outline:\n    type: skill\n    colour: red\n",
    )
    with pytest.raises(PinRefusedError, match="colour"):
        read_pin(PIN_TAG, PIN_COMMIT, workflow, pin_file("delivery-contract.yaml"))


@pytest.mark.req("RTE-01")
def test_an_outcome_leading_nowhere_is_refused() -> None:
    workflow = pin_file("workflow.yaml").replace(
        "      promoted: prd-pr-action\n", "      promoted: open-the-pr\n"
    )
    with pytest.raises(PinRefusedError, match="open-the-pr, which is not a node"):
        read_pin(PIN_TAG, PIN_COMMIT, workflow, pin_file("delivery-contract.yaml"))


def test_outcomes_lead_where_the_pin_says(pin: Pin) -> None:
    assert next_node(pin, "write-prd", "promoted") == "prd-pr-action"
    assert next_node(pin, "run-readiness", "reshape") == "write-outline"
    with pytest.raises(PinRouteError, match="no outcome"):
        next_node(pin, "write-prd", "approved")
    with pytest.raises(PinRouteError, match="no node"):
        next_node(pin, "write-brief", "pass")


def test_the_handoff_artifact_is_named_per_outcome(pin: Pin) -> None:
    assert handoff_artifact(pin, "write-outline", "pass") == "outline"
    assert handoff_artifact(pin, "write-prd", "promoted") == "prd"
    assert handoff_artifact(pin, "write-prd", "findings") == "prd-candidate"
    with pytest.raises(PinRouteError):
        handoff_artifact(pin, "prd-pr-action", "pass")


def test_a_step_forge_policy_and_its_paths_come_from_the_pin(pin: Pin) -> None:
    policy = step_forge_policy(pin, "write-prd", _INITIATIVE)
    assert policy.commit_workspace is ForgeRequirementType.REQUIRED
    assert policy.action is None
    assert [p.path for p in policy.paths] == [
        f"docs/prd/{_INITIATIVE}/{{n}}.md",
        f"docs/prd/{_INITIATIVE}.md",
    ]


def test_pull_request_nodes_carry_their_authorisation(pin: Pin) -> None:
    prd_pr = step_forge_policy(pin, "prd-pr-action", _INITIATIVE)
    assert prd_pr.action is ForgeActionType.OPEN_PR
    assert prd_pr.authorization is AuthorizationType.EXPLICIT
    assert prd_pr.draft is False
    assert prd_pr.requires == ("title",)
    spec_pr = step_forge_policy(pin, "spec-pr-action", _INITIATIVE)
    assert spec_pr.authorization is AuthorizationType.AUTOMATED


def test_paths_match_their_artifact_templates(pin: Pin) -> None:
    candidate = artifact_path(pin, "prd-candidate", _INITIATIVE)
    assert path_matches(candidate, f"docs/prd/{_INITIATIVE}/2.md")
    assert not path_matches(candidate, f"docs/prd/{_INITIATIVE}/2/extra.md")
    assert not path_matches(candidate, "docs/prd/INIT-OTHER-001/2.md")
    tests_dir = artifact_path(pin, "tests", _INITIATIVE)
    assert path_matches(tests_dir, f"tests/acceptance/{_INITIATIVE}/test_flow.py")
    assert not path_matches(tests_dir, f"tests/acceptance/{_INITIATIVE}/../../src/app.py")


@given(st.lists(st.sampled_from(["a", "..", ".", "b", ""]), min_size=1, max_size=5))
def test_a_directory_artifact_never_matches_a_path_that_climbs_out(parts: list[str]) -> None:
    template = ArtifactPath(artifact="tests", path="tests/acceptance/INIT-X-001/")
    path = "tests/acceptance/INIT-X-001/" + "/".join(parts)
    if ".." in parts:
        assert not path_matches(template, path)


def test_the_manifest_handoff_is_read_from_the_artifact() -> None:
    outline = read_handoff(artifact_file("outline-manifest.md"))
    assert (outline.stage, outline.outcome, outline.next) == ("write-outline", "pass", "outline")
    assert outline.forge is None
    promoted = read_handoff(artifact_file("promoted-prd-manifest.md"))
    assert promoted.next == "prd-pr-action"
    assert promoted.forge is not None
    assert promoted.forge.title == "prd: INIT-FX-010"
    assert promoted.forge.body_from == "docs/prd/INIT-FX-010.md"
    assert promoted.forge.includable == ("docs/prd/INIT-FX-010.md",)


def test_a_baton_naming_what_the_pin_owns_is_refused() -> None:
    text = artifact_file("promoted-prd-manifest.md").replace(
        '"title": "prd: INIT-FX-010",', '"title": "prd: INIT-FX-010", "draft": true,'
    )
    with pytest.raises(ManifestRefusedError, match="draft"):
        read_handoff(text)


def test_a_baton_with_an_unfilled_placeholder_is_refused() -> None:
    text = artifact_file("promoted-prd-manifest.md").replace('"prd: INIT-FX-010"', '"prd: {id}"')
    with pytest.raises(ManifestRefusedError, match="placeholder"):
        read_handoff(text)


def test_an_artifact_without_a_manifest_is_refused() -> None:
    with pytest.raises(ManifestRefusedError, match="no `## manifest`"):
        read_handoff("# INIT-X-001\n\n## summary\nNothing here.\n")
