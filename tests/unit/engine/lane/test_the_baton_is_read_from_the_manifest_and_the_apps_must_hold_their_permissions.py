"""The forge baton is `handoff.forge` of the manifest, with the pin owning action, draft and
labels; a directory in `includable` stands for the files under it; each App's missing permission is
named."""

from pathlib import Path

import pytest

from src.engine.lane.forge_rules import (
    FORGE_APP_PERMISSIONS,
    GATE_APP_PERMISSIONS,
    permission_problems,
    read_baton,
    staging_plan,
)
from src.engine.workflows.contract_rules import parse_contract, parse_workflow
from src.models.lane_models import ForgeBaton

pytestmark = pytest.mark.req("REQ-23")

_FIXTURES = Path(__file__).parents[3] / "fixtures" / "lane-rc7"
_CONTRACT = parse_contract((_FIXTURES / "delivery-contract.yaml").read_text())
_WORKFLOW = parse_workflow((_FIXTURES / "workflow.yaml").read_text())


def _manifest(forge: str) -> str:
    return (
        "---\nskill: write-prd\n---\n\n# X\n\n## summary\nText.\n\n## manifest\n\n```json\n"
        f'{{"handoff": {{"stage": "write-prd", "outcome": "promoted", "forge": {forge}}}}}\n'
        "```\n\n## after\nMore.\n"
    )


def test_the_baton_is_the_forge_slots_of_the_manifests_handoff() -> None:
    baton = read_baton(
        _manifest(
            '{"title": "prd: ab", "body-from": "docs/prd/ab.md", "comment-from": "docs/c.md",'
            ' "includable": ["docs/prd/ab.md"]}'
        )
    )
    assert baton == ForgeBaton(
        title="prd: ab",
        body_from="docs/prd/ab.md",
        comment_from="docs/c.md",
        includable=("docs/prd/ab.md",),
    )
    assert read_baton(_manifest("null")) is None


@pytest.mark.parametrize(
    "forge",
    [
        '{"title": "t", "labels": ["prd-lgtm"]}',
        '{"title": "t", "draft": true}',
        '{"title": "t", "action": "open_pr"}',
        '{"title": "prd: {id}"}',
        '{"includable": "docs/prd/ab.md"}',
    ],
)
def test_a_baton_with_a_pin_owned_key_or_a_loose_placeholder_is_refused(forge: str) -> None:
    assert isinstance(read_baton(_manifest(forge)), str)


def test_a_text_without_a_manifest_block_is_refused() -> None:
    assert isinstance(read_baton("# X\n\n## summary\nNo manifest.\n"), str)
    assert isinstance(read_baton("## manifest\n\nno block\n"), str)


def test_a_directory_in_includable_stands_for_the_offered_files_under_it() -> None:
    node = "build-wave"
    folder = _CONTRACT.artifacts["tests"].path.replace("{id}", "ab")
    assert folder.endswith("/")
    offered = {f"{folder}a.md": "a", f"{folder}b.md": "b", "docs/other.md": "x"}
    files, refusals = staging_plan(
        _CONTRACT, _WORKFLOW, node, "ab", ForgeBaton(includable=(folder,)), offered
    )
    assert refusals == () and set(files) == {f"{folder}a.md", f"{folder}b.md"}


def test_each_missing_permission_is_named_with_its_app() -> None:
    held = {"contents": "write", "pull_requests": "read", "issues": "write", "metadata": "read"}
    assert permission_problems("forge", FORGE_APP_PERMISSIONS, held) == (
        "the forge App lacks the pull_requests permission (write required, read granted)",
    )
    problems = permission_problems("gate", GATE_APP_PERMISSIONS, {"contents": "write"})
    assert len(problems) == 5 and any("organization_projects" in p for p in problems)
    assert (
        permission_problems("forge", FORGE_APP_PERMISSIONS, {**held, "pull_requests": "admin"})
        == ()
    )
