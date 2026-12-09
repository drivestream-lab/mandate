"""What each persona's agent must hold, and where a live agent differs (HIR-01)."""

from pathlib import Path

import pytest

from src.engine.hiring.agent_rules import (
    SkillsMissingError,
    agent_changes,
    agent_name,
    find_agent,
    hire_order,
    pinned_skill_keys,
    wanted_agent,
)
from src.engine.hiring.manifest_rules import MANIFEST_FILE, parse_manifest
from src.engine.workflow_rules import programme_workflow_id
from src.models.hiring_models import HiringManifest
from src.models.paperclip_models import Agent, AgentPermissions, CompanySkill
from tests._helpers.pin_content import PIN_COMMIT, PIN_TAG

_PIN_DIR = Path(__file__).resolve().parents[2] / "config" / "pins" / PIN_TAG


@pytest.fixture(scope="module")
def manifest() -> HiringManifest:
    return parse_manifest((_PIN_DIR / MANIFEST_FILE).read_text(encoding="utf-8"))


def _skill(slug: str, ref: str, key: str | None = None) -> CompanySkill:
    return CompanySkill(
        id=slug,
        key=key or f"github/1/{ref[:4]}/{slug}",
        slug=slug,
        source_type="github",
        source_ref=ref,
    )


@pytest.mark.req("HIR-01")
def test_superiors_are_hired_first(manifest: HiringManifest) -> None:
    order = hire_order(manifest)
    assert order[0] == "delivery-coordinator"
    for persona, spec in manifest.personas.items():
        if spec.reports_to is not None:
            assert order.index(spec.reports_to) < order.index(persona)


@pytest.mark.req("HIR-01")
def test_skills_are_taken_at_the_pinned_commit_only() -> None:
    listing = [
        _skill("write-prd", "a" * 40),
        _skill("write-prd", PIN_COMMIT, "github/x/pin/write-prd"),
    ]
    assert pinned_skill_keys(listing, ["write-prd"], PIN_COMMIT) == {
        "write-prd": "github/x/pin/write-prd"
    }
    with pytest.raises(SkillsMissingError, match="write-spec"):
        pinned_skill_keys(listing, ["write-prd", "write-spec"], PIN_COMMIT)


def _live(manifest: HiringManifest, **changes: object) -> Agent:
    wanted = wanted_agent(
        manifest, "prog", "product-manager", "sup", {"write-outline": "k1", "write-prd": "k2"}
    )
    agent = Agent(
        id="a1",
        company_id="c",
        name=wanted.name,
        role=wanted.paperclip_role,
        status="idle",
        title=wanted.title,
        reports_to="sup",
        adapter_type=wanted.adapter_type,
        adapter_config={**wanted.adapter_config, "instructionsFilePath": "/x"},
        budget_monthly_cents=wanted.budget_monthly_cents,
        permissions=AgentPermissions(),
        metadata={"mandate": {**wanted.metadata, "extra": "kept"}},
    )
    return agent.model_copy(update=changes)


@pytest.mark.req("HIR-01")
def test_a_matching_agent_has_no_changes_and_drift_is_named(manifest: HiringManifest) -> None:
    wanted = wanted_agent(
        manifest, "prog", "product-manager", "sup", {"write-outline": "k1", "write-prd": "k2"}
    )
    assert wanted.skill_keys == ("k1", "k2")
    assert wanted.can_assign_tasks is False
    assert list(agent_changes(_live(manifest), wanted)) == []
    drifted = _live(
        manifest,
        title="Someone",
        reports_to=None,
        adapter_config={**wanted.adapter_config, "model": "claude-opus-5-5"},
        metadata=None,
    )
    assert list(agent_changes(drifted, wanted)) == [
        "title",
        "reports-to",
        "adapter-config",
        "metadata",
    ]


def test_agents_are_found_by_name_and_terminated_ones_are_not(manifest: HiringManifest) -> None:
    live = _live(manifest)
    assert live.name == agent_name("prog", "product-manager")
    assert (
        find_agent([live, live.model_copy(update={"id": "a2", "status": "terminated"})], live.name)
        == live
    )
    assert find_agent([], live.name) is None
    with pytest.raises(LookupError):
        find_agent([live, live.model_copy(update={"id": "a2"})], live.name)


def test_one_programme_workflow_per_programme() -> None:
    assert programme_workflow_id("mandate-sandbox") == "programme-mandate-sandbox"
