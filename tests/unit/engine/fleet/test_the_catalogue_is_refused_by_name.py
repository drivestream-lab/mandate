"""The catalogue is checked against the lane and the pin, and each failure is refused by name."""

import pytest
import yaml

from src.engine.fleet.plan_rules import plan_fleet
from src.models.fleet_models import (
    Catalogue,
    FleetPlan,
    FleetRefusalType,
    FleetRefusedError,
)
from tests.unit.engine.fleet.fleet_support import (
    PINNED_SKILLS,
    PROFILE,
    ROLES,
    catalogue,
    catalogue_text,
    lane,
    personas,
)

pytestmark = pytest.mark.req("REQ-05")


def _plan(
    cat: Catalogue | None = None,
    texts: dict[str, str] | None = None,
    skills: frozenset[str] = PINNED_SKILLS,
) -> FleetPlan:
    return plan_fleet(
        "mandate-sandbox",
        "company-1",
        cat if cat is not None else catalogue(),
        "a" * 64,
        lane(),
        ROLES,
        skills,
        PROFILE,
        texts if texts is not None else personas(),
    )


def _refusal(
    cat: Catalogue | None = None,
    texts: dict[str, str] | None = None,
    skills: frozenset[str] = PINNED_SKILLS,
) -> FleetRefusalType:
    with pytest.raises(FleetRefusedError) as refused:
        _plan(cat, texts, skills)
    return refused.value.refusal


def test_the_pm_lane_plans_the_builder_the_challenger_and_the_decider() -> None:
    plan = _plan()
    assert [(a.role, a.stance.value, a.skills) for a in plan.agents] == [
        ("product-manager", "builder", ("write-outline", "write-prd")),
        ("product-manager", "challenger", ("run-readiness",)),
        ("intent-decider", "decider", ("sign-gate",)),
        ("delivery-coordinator", "coordinator", ()),
    ]
    models = {a.role: a.model for a in plan.agents}
    assert models["product-manager"] == "claude-sonnet-5-5"  # KD, 5 Dec 2026
    assert models["intent-decider"] == "claude-haiku-5-5"
    coordinator = plan.agents[-1]
    assert coordinator.model == "claude-sonnet-5-5"  # KD, 5 Dec 2026: Sonnet for the DC only
    assert coordinator.name == "mandate-sandbox delivery-coordinator coordinator"
    # The relay keeps its setup id (so its key and rights), under its new name.
    assert plan.coordinator_name == "mandate-sandbox mandate-relay"
    assert plan.coordinator_setup_id not in {a.setup_id for a in plan.agents}
    assert len({a.setup_id for a in plan.agents}) == 4


def test_every_agent_gets_the_shared_persona_with_a_version_naming_both() -> None:
    plan = _plan()
    for agent in plan.agents:
        assert "# How this team works (every role)" in agent.persona_text
        assert agent.persona_version.endswith("+shared.0.5.0")
    builder = next(a for a in plan.agents if a.stance.value == "builder")
    assert builder.persona_version == "0.2.0+shared.0.5.0"


def test_a_role_that_is_not_in_the_contract_is_unknown() -> None:
    cat = catalogue()
    stranger = cat.roles["product-manager"]
    changed = cat.model_copy(update={"roles": {**cat.roles, "astronaut": stranger}})
    assert _refusal(cat=changed) is FleetRefusalType.UNKNOWN_ROLE


def test_a_role_the_lane_needs_without_an_entry_has_no_baseline() -> None:
    cat = catalogue()
    only_pm = cat.model_copy(update={"roles": {"product-manager": cat.roles["product-manager"]}})
    assert _refusal(cat=only_pm) is FleetRefusalType.NO_BASELINE_FOR_ROLE


def test_a_missing_persona_file_has_no_baseline() -> None:
    texts = personas()
    del texts["personas/intent-decider.md"]
    assert _refusal(texts=texts) is FleetRefusalType.NO_BASELINE_FOR_ROLE


def test_a_persona_for_another_role_or_stance_has_no_baseline() -> None:
    texts = personas()
    texts["personas/intent-decider.md"] = texts["personas/product-manager.builder.md"]
    assert _refusal(texts=texts) is FleetRefusalType.NO_BASELINE_FOR_ROLE


def test_a_skill_that_is_not_the_roles_on_the_lane_is_refused() -> None:
    cat = catalogue()
    pm = cat.roles["product-manager"]
    stances = dict(pm.stances)
    builder = next(s for s in stances if s.value == "builder")
    stances[builder] = stances[builder].model_copy(
        update={"skills_from_role": ("write-outline", "write-spec")}
    )
    changed = cat.model_copy(
        update={
            "roles": {**cat.roles, "product-manager": pm.model_copy(update={"stances": stances})}
        }
    )
    assert _refusal(cat=changed) is FleetRefusalType.SKILL_NOT_OF_ROLE


def test_a_lane_skill_no_stance_holds_is_unassigned_once_per_role_and_skill() -> None:
    cat = catalogue()
    pm = cat.roles["product-manager"]
    stances = {s: v for s, v in pm.stances.items() if s.value == "builder"}
    changed = cat.model_copy(
        update={
            "roles": {**cat.roles, "product-manager": pm.model_copy(update={"stances": stances})}
        }
    )
    assert _refusal(cat=changed) is FleetRefusalType.ROLE_SKILL_UNASSIGNED


def test_a_run_readiness_held_by_the_challenger_counts_as_assigned() -> None:
    assert "run-readiness" in {s for a in _plan().agents for s in a.skills}


def test_a_skill_missing_from_the_pin_or_the_profile_is_not_pinned() -> None:
    assert _refusal(skills=PINNED_SKILLS - {"run-readiness"}) is FleetRefusalType.SKILL_NOT_PINNED


def test_a_card_that_does_not_hold_the_gates_the_lane_gives_the_role_is_refused() -> None:
    changed = catalogue_text().replace("gates_held: [intent]", "gates_held: []")
    cat = Catalogue.model_validate(yaml.safe_load(changed))
    assert _refusal(cat=cat) is FleetRefusalType.CARD_NOT_OF_ROLE
