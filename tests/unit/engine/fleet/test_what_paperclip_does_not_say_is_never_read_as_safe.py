"""A read-back that omits a right, a grant or a skill's origin fails closed; it is never taken as
false, empty or the same."""

import pytest
from pydantic import ValidationError

from src.engine.fleet.plan_rules import claimable, pinned_skill_keys, retry_wanted
from src.engine.fleet.rights_rules import agent_rights
from src.models.fleet_models import FleetRefusalType, FleetRefusedError, OnboardingStateType
from src.models.provisioning_models import AgentDetail, CompanySkill, InteractionReport

pytestmark = pytest.mark.req("REQ-05")

_REPO = "drivestream-lab/prayog-skills"
_PIN = "3a49701611845681cb1aa2f3d7799a368c1da271"
_LOCATOR = f"https://github.com/{_REPO}"
_AGENT = {
    "id": "a",
    "name": "n",
    "status": "paused",
    "lifecycleState": "paused",
    "adapterType": "paperclip_runner",
    "permissions": {"canCreateAgents": False, "canCreateSkills": False, "canAssignTasks": False},
    "access": {"grants": [{"permissionKey": "agents:read"}]},
}
_INTERACTIONS = InteractionReport.model_validate(
    {"effective": {"canAssignTasksToAgents": False, "canConfigureOtherAgents": False}}
)


@pytest.mark.parametrize("missing", ["permissions", "access"])
def test_an_agent_answer_without_its_rights_or_grants_is_not_read(missing: str) -> None:
    answer = {key: value for key, value in _AGENT.items() if key != missing}
    with pytest.raises(ValidationError):
        AgentDetail.model_validate(answer)


def test_an_agent_answer_without_a_flag_is_not_read() -> None:
    answer = {**_AGENT, "permissions": {"canCreateAgents": False}}
    with pytest.raises(ValidationError):
        AgentDetail.model_validate(answer)


def test_rights_are_read_only_when_every_flag_was_reported() -> None:
    complete = AgentDetail.model_validate(_AGENT)
    assert agent_rights(complete, _INTERACTIONS).grants == {"agents:read"}
    silent = AgentDetail.model_validate(
        {**_AGENT, "permissions": {"canCreateAgents": False, "canCreateSkills": False}}
    )
    with pytest.raises(FleetRefusedError) as refused:
        agent_rights(silent, _INTERACTIONS)
    assert refused.value.refusal is FleetRefusalType.LEAST_RIGHTS_NOT_HELD


def _skill(
    slug: str, key: str, locator: str | None = _LOCATOR, ref: str | None = _PIN
) -> CompanySkill:
    return CompanySkill.model_validate(
        {"id": key, "key": key, "slug": slug, "sourceRef": ref, "sourceLocator": locator}
    )


def test_skill_keys_come_only_from_skills_imported_at_the_pin() -> None:
    skills = [
        _skill("write-outline", "other/source/write-outline", locator="https://github.com/x/y"),
        _skill("write-outline", "github/1/a/write-outline"),
        _skill("write-prd", "github/1/b/write-prd"),
    ]
    assert pinned_skill_keys(skills, _REPO, _PIN, ["write-outline", "write-prd"]) == {
        "write-outline": "github/1/a/write-outline",
        "write-prd": "github/1/b/write-prd",
    }


@pytest.mark.parametrize(
    "skills",
    [
        [_skill("write-outline", "other/write-outline", locator="https://github.com/x/y")],
        [_skill("write-outline", "github/1/a/write-outline", ref="b" * 40)],
        [_skill("write-outline", "github/1/a/write-outline", locator=None)],
        [
            _skill("write-outline", "github/1/a/write-outline"),
            _skill("write-outline", "github/2/c/write-outline"),
        ],
    ],
)
def test_a_same_slug_skill_from_elsewhere_or_two_at_the_pin_are_refused(
    skills: list[CompanySkill],
) -> None:
    with pytest.raises(FleetRefusedError) as refused:
        pinned_skill_keys(skills, _REPO, _PIN, ["write-outline"])
    assert refused.value.refusal is FleetRefusalType.SKILL_NOT_PINNED


def test_an_enrolment_is_taken_over_only_when_it_is_stale() -> None:
    stale = 900.0
    assert claimable(OnboardingStateType.READY, 10_000, stale)  # a ready fleet is reconciled
    assert not claimable(OnboardingStateType.PROVISIONING, 60, stale)
    assert claimable(OnboardingStateType.PROVISIONING, 901, stale)
    for state in (
        OnboardingStateType.REGISTERING,
        OnboardingStateType.WAITING_FOR_HUMAN,
        OnboardingStateType.FAILED,
    ):
        assert claimable(state, 0, stale)


def test_registering_again_retries_what_a_person_can_fix_or_a_dead_run_left() -> None:
    stale = 900.0
    assert retry_wanted(OnboardingStateType.WAITING_FOR_HUMAN, 0, stale)
    assert retry_wanted(OnboardingStateType.FAILED, 0, stale)
    assert retry_wanted(OnboardingStateType.READY, 0, stale)  # registering again repairs the fleet
    assert not retry_wanted(OnboardingStateType.PROVISIONING, 60, stale)
    assert retry_wanted(OnboardingStateType.PROVISIONING, 901, stale)
    assert retry_wanted(OnboardingStateType.REGISTERING, 901, stale)
    assert not retry_wanted(OnboardingStateType.REGISTERING, 5, stale)
