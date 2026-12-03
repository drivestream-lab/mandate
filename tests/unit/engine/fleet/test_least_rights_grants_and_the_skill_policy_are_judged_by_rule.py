"""What Mandate allows in Paperclip is decided by pure rules: the provisioner's grants, an agent's
least rights, the skill policy, the adapter report and the paused state."""

import pytest

from src.configs.fleet_settings import NAMED_OPERATOR_GRANTS
from src.engine.fleet.rights_rules import (
    REQUIRED_PROVISIONER_GRANTS,
    adapter_report_ready,
    grants_to_remove,
    paused_problem,
    provisioner_grant_refusal,
    rights_problems,
    skill_policy_closed_problem,
    skill_policy_needs_closing,
)
from src.models.fleet_models import AgentRights, FleetRefusalType, FleetRefusedError
from src.models.paperclip_models import SkillPolicy, SkillPolicyRule, SkillPolicySubject

pytestmark = pytest.mark.req("REQ-05")

_NEW_AGENT_GRANTS = frozenset(
    {
        "agents:configure",
        "skills:create",
        "agents:suggest-changes",
        "skills:suggest-changes",
        "tasks:assign",
        "agents:read",
        "tools:use",
    }
)


def _rights(**changes: bool | frozenset[str]) -> AgentRights:
    base: dict[str, bool | frozenset[str]] = {
        "can_create_agents": False,
        "can_create_skills": False,
        "can_assign_tasks": False,
        "can_assign_tasks_to_agents": False,
        "can_configure_other_agents": False,
        "grants": frozenset({"agents:read", "tools:use"}),
    }
    return AgentRights.model_validate({**base, **changes})


def test_a_provisioner_with_the_needed_grants_and_the_named_extras_is_accepted() -> None:
    provisioner_grant_refusal(
        REQUIRED_PROVISIONER_GRANTS | set(NAMED_OPERATOR_GRANTS), NAMED_OPERATOR_GRANTS
    )


@pytest.mark.parametrize(
    "granted",
    [
        REQUIRED_PROVISIONER_GRANTS | {"company:delete"},
        REQUIRED_PROVISIONER_GRANTS - {"skills:create"},
    ],
)
def test_a_provisioner_with_an_unnamed_or_missing_grant_is_refused(granted: set[str]) -> None:
    with pytest.raises(FleetRefusedError) as refused:
        provisioner_grant_refusal(granted, NAMED_OPERATOR_GRANTS)
    assert refused.value.refusal is FleetRefusalType.UNEXPECTED_PROVISIONER_GRANT


def test_least_rights_hold_when_every_flag_is_false_and_the_broad_grants_are_gone() -> None:
    assert rights_problems(_rights(), coordinator=False) == ()


def test_a_flag_that_is_true_or_a_grant_that_stayed_is_named() -> None:
    problems = rights_problems(
        _rights(can_create_skills=True, grants=_NEW_AGENT_GRANTS), coordinator=False
    )
    assert any("canCreateSkills" in p for p in problems)
    assert any("agents:configure" in p for p in problems)
    assert any("skills:suggest-changes" in p for p in problems)
    assert any("tasks:assign" in p for p in problems)


def test_the_coordinator_keeps_the_assign_right_and_nothing_else() -> None:
    kept = _rights(
        can_assign_tasks=True,
        can_assign_tasks_to_agents=True,
        grants=frozenset({"tasks:assign", "agents:read"}),
    )
    assert rights_problems(kept, coordinator=True) == ()
    assert any("canAssignTasks" in p for p in rights_problems(_rights(), coordinator=True))
    stripped = _rights(can_assign_tasks=True, can_assign_tasks_to_agents=True)
    assert any("lost the grant" in p for p in rights_problems(stripped, coordinator=True))
    assert any(
        "canConfigureOtherAgents" in p
        for p in rights_problems(
            kept.model_copy(update={"can_configure_other_agents": True}), coordinator=True
        )
    )


def test_the_grants_to_take_away_leave_the_assign_grant_only_to_the_coordinator() -> None:
    rights = _rights(grants=_NEW_AGENT_GRANTS)
    assert grants_to_remove(rights, coordinator=False) == (
        "agents:configure",
        "skills:create",
        "agents:suggest-changes",
        "skills:suggest-changes",
        "tasks:assign",
    )
    assert "tasks:assign" not in grants_to_remove(rights, coordinator=True)


def _policy(
    default: str = "allow", materialized: bool = False, allow_rule: bool = False
) -> SkillPolicy:
    rules = (
        (
            SkillPolicyRule(
                id="r",
                effect="allow",
                subject=SkillPolicySubject(type="all_agents"),
                actions=("skills.create",),
            ),
        )
        if allow_rule
        else ()
    )
    return SkillPolicy(default_effect=default, materialized=materialized, rules=rules)


def test_an_open_skill_policy_is_closed_and_a_closed_one_is_left_alone() -> None:
    assert skill_policy_needs_closing(_policy())
    assert not skill_policy_needs_closing(_policy("deny", True))
    skill_policy_closed_problem(_policy("deny", True))


def test_an_allow_rule_or_an_open_read_back_is_skill_policy_open() -> None:
    for call in (
        lambda: skill_policy_needs_closing(_policy("deny", True, allow_rule=True)),
        lambda: skill_policy_closed_problem(_policy()),
    ):
        with pytest.raises(FleetRefusedError) as refused:
            call()
        assert refused.value.refusal is FleetRefusalType.SKILL_POLICY_OPEN


def test_only_a_passing_adapter_test_lets_the_fleet_on() -> None:
    assert adapter_report_ready("pass")
    assert not adapter_report_ready("warn")
    assert not adapter_report_ready("fail")
    with pytest.raises(FleetRefusedError) as refused:
        adapter_report_ready("great")
    assert refused.value.refusal is FleetRefusalType.ADAPTER_REPORT_UNREADABLE


def test_paused_means_paused_with_the_manual_hold() -> None:
    assert paused_problem("paused", ["manual"]) is None
    assert paused_problem("idle", ["manual"]) is not None
    assert paused_problem("paused", []) is not None
