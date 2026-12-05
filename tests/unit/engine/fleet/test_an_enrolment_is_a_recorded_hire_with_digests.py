"""The hire of an enrolled agent is a decision record that names what the agent was given."""

from datetime import UTC, datetime

import pytest

from src.engine.fleet.hire_rules import (
    enrolment_decision,
    hire_digest,
    hired_role_key,
    skills_digest,
)
from src.engine.fleet.plan_rules import input_digest, persona_held, plan_fleet, setup_id
from src.models.ledger_models import DecisionRecord
from tests.unit.engine.fleet.fleet_support import (
    PINNED_SKILLS,
    PROFILE,
    ROLES,
    catalogue,
    lane,
    personas,
)

pytestmark = pytest.mark.req("REQ-05")


def _decision(onboarding: str = "o-1", at: datetime | None = None) -> DecisionRecord:
    plan = plan_fleet(
        "mandate-sandbox",
        "company-1",
        catalogue(),
        "a" * 64,
        lane(),
        ROLES,
        PINNED_SKILLS,
        PROFILE,
        personas(),
    )
    agent = plan.agents[0]
    return enrolment_decision(
        "mandate-sandbox",
        agent,
        "agent-1",
        plan.cards[agent.role],
        "c" * 40,
        skills_digest({"write-outline": {"SKILL.md": "text"}}),
        "harness-user",
        onboarding,
        at or datetime(2026, 12, 3, tzinfo=UTC),
    )


def test_the_hire_names_role_agent_persona_skills_card_model_and_rung() -> None:
    record = _decision()
    assert record.role == hired_role_key("mandate-sandbox", "product-manager")
    assert record.choice == "hire"
    assert record.target_version == "agent-1"
    assert record.model_version == "claude-sonnet-5-5"  # the PM role runs on Sonnet (KD, 5 Dec)
    assert {e.kind for e in record.evidence} == {"role-card", "persona", "skills", "enrolment"}
    assert record.actor == "harness-user"


def test_the_digests_change_with_what_the_agent_was_given() -> None:
    a = skills_digest({"write-outline": {"SKILL.md": "one"}})
    assert a != skills_digest({"write-outline": {"SKILL.md": "two"}})
    assert a == skills_digest({"write-outline": {"SKILL.md": "one"}})
    assert hire_digest(_decision("o-1")) != hire_digest(_decision("o-2"))


def test_the_same_inputs_give_the_same_input_digest_in_any_order() -> None:
    assert input_digest({"a": "1", "b": "2"}) == input_digest({"b": "2", "a": "1"})
    assert input_digest({"a": "1"}) != input_digest({"a": "2"})


def test_the_persona_is_held_only_when_hash_and_text_both_match() -> None:
    assert persona_held("a" * 64, "text", "a" * 64, "text")
    assert not persona_held("a" * 64, "text", "b" * 64, "text")
    assert not persona_held("a" * 64, "text", "a" * 64, "text\n")


def test_the_hire_digest_does_not_depend_on_when_it_was_decided() -> None:
    first = _decision("o-1", datetime(2026, 12, 3, tzinfo=UTC))
    later = _decision("o-1", datetime(2026, 12, 4, tzinfo=UTC))
    assert hire_digest(first) == hire_digest(later)


def test_the_same_programme_in_another_company_has_other_agent_ids() -> None:
    one = setup_id("company-1", "mandate-sandbox", "product-manager", "builder")
    assert one == setup_id("company-1", "mandate-sandbox", "product-manager", "builder")
    assert one != setup_id("company-2", "mandate-sandbox", "product-manager", "builder")
