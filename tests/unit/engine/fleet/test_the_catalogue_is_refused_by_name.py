"""The hiring list is checked against the lane, the pin and the persona library, and each failure
is refused by name."""

import pytest

from src.engine.fleet.plan_rules import (
    HiredMember,
    hired_members,
    plan_fleet,
    read_catalogue,
    refuse_stances,
)
from src.models.persona_models import PersonaStanceType
from src.models.fleet_models import (
    Catalogue,
    CatalogueHire,
    FleetPlan,
    FleetRefusalType,
    FleetRefusedError,
)
from tests.unit.engine.fleet.fleet_support import (
    catalogue,
    catalogue_text,
    lane,
    personas,
    roles,
    sources,
    workflow,
)

pytestmark = pytest.mark.req("REQ-05")

_W2_HIRES = [
    "delivery-coordinator",
    "head-of-product",
    "senior-product-manager",
    "product-manager",
    "product-reviewer",
    "architect",
    "tech-lead",
    "engineer",
    "quality-engineer",
    "spec-reviewer",
]


def _plan(cat: Catalogue | None = None, texts: dict[str, str] | None = None) -> FleetPlan:
    return plan_fleet(
        "mandate-sandbox",
        "company-1",
        cat if cat is not None else catalogue(),
        "a" * 64,
        lane(),
        roles(),
        workflow(),
        texts if texts is not None else personas(),
        sources(),
    )


def _refusal(cat: Catalogue | None = None, texts: dict[str, str] | None = None) -> FleetRefusalType:
    with pytest.raises(FleetRefusedError) as refused:
        _plan(cat, texts)
    return refused.value.refusal


def _with_hires(**changes: CatalogueHire | None) -> Catalogue:
    cat = catalogue()
    hires = {name: hire for name, hire in cat.hires.items() if changes.get(name, hire) is not None}
    hires.update({name: hire for name, hire in changes.items() if hire is not None})
    return cat.model_copy(update={"hires": hires})


def test_the_ten_w2_hires_are_planned_with_the_model_their_persona_names() -> None:
    plan = _plan()
    assert [a.persona_id for a in plan.agents] == _W2_HIRES
    by_id = {a.persona_id: a for a in plan.agents}
    assert by_id["senior-product-manager"].model == "claude-opus-5-5"
    assert by_id["product-manager"].model == "claude-sonnet-5-5"
    assert by_id["head-of-product"].model == "claude-haiku-5-5"
    assert by_id["product-manager"].skills == ("write-outline", "write-prd")
    assert by_id["product-manager"].reports_to == "senior-product-manager"
    assert by_id["delivery-coordinator"].reports_to == "board"
    assert by_id["delivery-coordinator"].name == "mandate-sandbox delivery-coordinator"
    assert len({a.setup_id for a in plan.agents}) == 10
    assert len({a.key for a in plan.agents}) == 10
    # The relay keeps its setup id (so its key and rights), under its new name.
    assert plan.coordinator_name == "mandate-sandbox mandate-relay"
    assert plan.coordinator_setup_id not in {a.setup_id for a in plan.agents}


def test_every_agent_gets_the_team_practice_with_a_version_naming_both() -> None:
    plan = _plan()
    for agent in plan.agents:
        assert "# How this team works (every member)" in agent.persona_text
        assert agent.persona_version.endswith("+shared.0.6.1")
    assert plan.agents[0].persona_version == "0.1.0+shared.0.6.1"


def test_a_hire_whose_persona_is_not_in_the_library_has_no_baseline() -> None:
    cat = _with_hires(astronaut=CatalogueHire(paperclip_role="general", budget_monthly_cents=1))
    assert _refusal(cat=cat) is FleetRefusalType.NO_BASELINE_FOR_ROLE


def test_a_persona_of_a_role_the_contract_lacks_is_unknown() -> None:
    texts = personas()
    key = "personas/library/engineer.md"
    texts[key] = texts[key].replace("role: tech-lead", "role: astronaut")
    assert _refusal(texts=texts) is FleetRefusalType.UNKNOWN_ROLE


def test_a_role_the_lane_needs_with_nobody_hired_has_no_baseline() -> None:
    cat = catalogue()
    without_pm = cat.model_copy(
        update={
            "hires": {
                n: h
                for n, h in cat.hires.items()
                if n not in ("product-manager", "product-reviewer", "senior-product-manager")
            }
        }
    )
    assert _refusal(cat=without_pm) is FleetRefusalType.NO_BASELINE_FOR_ROLE


def test_a_member_whose_superior_is_not_hired_is_refused() -> None:
    cat = catalogue()
    no_lead = cat.model_copy(
        update={"hires": {n: h for n, h in cat.hires.items() if n != "tech-lead"}}
    )
    assert _refusal(cat=no_lead) is FleetRefusalType.PERSONA_REFUSED


def test_a_library_that_does_not_load_refuses_the_plan() -> None:
    texts = personas()
    key = "personas/library/architect.md"
    texts[key] = texts[key].replace("reports_to: delivery-coordinator", "reports_to: nobody")
    assert _refusal(texts=texts) is FleetRefusalType.PERSONA_REFUSED


def test_a_missing_persona_file_has_no_baseline() -> None:
    texts = personas()
    del texts["personas/library/architect.md"]
    assert _refusal(texts=texts) is FleetRefusalType.NO_BASELINE_FOR_ROLE


def test_a_skill_that_is_not_the_roles_in_the_workflow_is_refused() -> None:
    cat = catalogue()
    pm = cat.hires["product-manager"]
    changed = _with_hires(
        **{"product-manager": pm.model_copy(update={"skills": ("write-outline", "write-spec")})}
    )
    assert changed.hires["product-manager"].skills[1] == "write-spec"
    assert _refusal(cat=changed) is FleetRefusalType.SKILL_NOT_OF_ROLE


def test_a_lane_skill_no_hire_holds_is_unassigned() -> None:
    cat = catalogue()
    reviewer = cat.hires["product-reviewer"]
    changed = _with_hires(**{"product-reviewer": reviewer.model_copy(update={"skills": ()})})
    assert _refusal(cat=changed) is FleetRefusalType.ROLE_SKILL_UNASSIGNED


def test_run_readiness_held_by_the_judge_counts_as_assigned() -> None:
    assert "run-readiness" in {s for a in _plan().agents for s in a.skills}


def _with_frontmatter(persona: str, old: str, new: str) -> dict[str, str]:
    texts = personas()
    key = f"personas/library/{persona}.md"
    assert old in texts[key]
    texts[key] = texts[key].replace(old, new, 1)
    return texts


def test_the_product_reviewer_as_a_coordinator_is_refused() -> None:
    texts = _with_frontmatter("product-reviewer", "stance: judge", "stance: coordinator")
    assert _refusal(texts=texts) is FleetRefusalType.PERSONA_REFUSED


def test_the_delivery_coordinator_as_a_builder_is_refused() -> None:
    texts = _with_frontmatter("delivery-coordinator", "stance: coordinator", "stance: builder")
    assert _refusal(texts=texts) is FleetRefusalType.PERSONA_REFUSED


def test_a_product_manager_as_a_decider_is_refused_by_the_contract() -> None:
    texts = _with_frontmatter("product-manager", "stance: builder", "stance: decider")
    assert _refusal(texts=texts) is FleetRefusalType.STANCE_NOT_OF_ROLE


def test_a_judge_of_a_role_that_judges_no_lane_is_refused() -> None:
    texts = _with_frontmatter("quality-engineer", "stance: builder", "stance: judge")
    assert _refusal(texts=texts) is FleetRefusalType.STANCE_NOT_OF_ROLE


def test_a_fleet_with_zero_or_two_assigners_fails_the_plan() -> None:
    members = hired_members(catalogue(), personas())
    coordinator = next(m for m in members if m.stance is PersonaStanceType.COORDINATOR)
    others = tuple(m for m in members if m is not coordinator)
    second = HiredMember(
        persona=others[0].persona.model_copy(update={"stance": PersonaStanceType.COORDINATOR}),
        skills=(),
    )
    for fleet in (others, (*members, second)):
        with pytest.raises(FleetRefusedError) as refused:
            refuse_stances(fleet, sources())
        assert refused.value.refusal is FleetRefusalType.NOT_ONE_ASSIGNER


def test_a_model_the_catalogue_does_not_list_is_refused() -> None:
    texts = _with_frontmatter("architect", "model: claude-haiku-5-5", "model: claude-opus-9-9")
    assert _refusal(texts=texts) is FleetRefusalType.UNKNOWN_MODEL


def test_a_repeated_hire_is_refused_not_dropped() -> None:
    text = catalogue_text().replace(
        "  head-of-product:\n",
        "  head-of-product:\n    paperclip_role: general\n  head-of-product:\n",
        1,
    )
    with pytest.raises(FleetRefusedError) as refused:
        read_catalogue(text)
    assert refused.value.refusal is FleetRefusalType.INPUTS_UNREADABLE
    assert "head-of-product" in str(refused.value) and "twice" in str(refused.value)


def test_a_repeated_catalogue_key_at_the_top_is_refused_by_name() -> None:
    with pytest.raises(FleetRefusedError, match="the key rung appears twice"):
        read_catalogue(catalogue_text() + "rung: L1\n")
