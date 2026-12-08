"""Pure rules for what Mandate allows in Paperclip: the provisioner's grants, an agent's least
rights, the company skill policy, the adapter report and the paused state. No IO.

Mandate never sends a right that is true, except the assign right of the members whose persona
stance is coordinator, and of its own relay.
"""

from collections.abc import Collection

from src.models.fleet_models import (
    AdapterReportType,
    AgentRights,
    FleetRefusalType,
    FleetRefusedError,
)
from src.models.paperclip_models import SkillPolicy
from src.models.persona_models import PersonaStanceType
from src.models.provisioning_models import AgentDetail, InteractionReport

REQUIRED_PROVISIONER_GRANTS = frozenset(
    {"agents:create", "agents:configure", "skills:create", "users:manage_permissions"}
)
"""What the provisioner needs: hire agents, configure them, import skills, and take grants away."""

REMOVED_AGENT_GRANTS = (
    "agents:configure",
    "skills:create",
    "agents:suggest-changes",
    "skills:suggest-changes",
)
"""The company-wide grants a new agent gets that Mandate takes away. The two suggest grants go too:
under a closed skill policy they still count as a skill-editing right."""

COORDINATOR_GRANT = "tasks:assign"
PAUSED_HOLD = "manual"


def holds_assign_right(stance: PersonaStanceType) -> bool:
    """Whether a member of this stance may assign work: the persona says so, never the catalogue.
    Only the coordinator assigns; every other member answers on the thread it is woken on."""
    return stance is PersonaStanceType.COORDINATOR


def provisioner_grant_refusal(granted: Collection[str], operator_extras: Collection[str]) -> None:
    """Refuse a provisioner that lacks a needed grant or holds one nobody named."""
    missing = REQUIRED_PROVISIONER_GRANTS - set(granted)
    if missing:
        raise FleetRefusedError(
            FleetRefusalType.UNEXPECTED_PROVISIONER_GRANT,
            f"the provisioner lacks {sorted(missing)}",
        )
    extra = set(granted) - REQUIRED_PROVISIONER_GRANTS - set(operator_extras)
    if extra:
        raise FleetRefusedError(
            FleetRefusalType.UNEXPECTED_PROVISIONER_GRANT,
            f"the provisioner holds {sorted(extra)}, which nobody named",
        )


def agent_rights(detail: AgentDetail, interactions: InteractionReport) -> AgentRights:
    """The rights Paperclip reported, or a refusal when it did not report them all: a flag that is
    missing is never taken as false."""
    if detail.permissions.can_assign_tasks is None:
        raise FleetRefusedError(
            FleetRefusalType.LEAST_RIGHTS_NOT_HELD, "Paperclip did not report canAssignTasks"
        )
    return AgentRights(
        can_create_agents=detail.permissions.can_create_agents,
        can_create_skills=detail.permissions.can_create_skills,
        can_assign_tasks=detail.permissions.can_assign_tasks,
        can_assign_tasks_to_agents=interactions.effective.can_assign_tasks_to_agents,
        can_configure_other_agents=interactions.effective.can_configure_other_agents,
        grants=frozenset(g.permission_key for g in detail.access.grants),
    )


def rights_problems(rights: AgentRights, coordinator: bool) -> tuple[str, ...]:
    """What is wrong with an agent's rights as read back; none means the least rights hold."""
    problems: list[str] = []
    flags = {
        "canCreateAgents": (rights.can_create_agents, False),
        "canCreateSkills": (rights.can_create_skills, False),
        "canConfigureOtherAgents": (rights.can_configure_other_agents, False),
        "canAssignTasks": (rights.can_assign_tasks, coordinator),
        "canAssignTasksToAgents": (rights.can_assign_tasks_to_agents, coordinator),
    }
    for name, (actual, wanted) in flags.items():
        if actual is not wanted:
            problems.append(f"{name} is {str(actual).lower()}, it must be {str(wanted).lower()}")
    for grant in REMOVED_AGENT_GRANTS:
        if grant in rights.grants:
            problems.append(f"it still holds the grant {grant}")
    if not coordinator and COORDINATOR_GRANT in rights.grants:
        problems.append(f"it holds the grant {COORDINATOR_GRANT}, which only the coordinator keeps")
    if coordinator and COORDINATOR_GRANT not in rights.grants:
        problems.append(f"the coordinator lost the grant {COORDINATOR_GRANT}")
    return tuple(problems)


def grants_to_remove(rights: AgentRights, coordinator: bool) -> tuple[str, ...]:
    """The grants to take away now, in a fixed order."""
    gone: list[str] = list(REMOVED_AGENT_GRANTS)
    if not coordinator:
        gone.append(COORDINATOR_GRANT)
    return tuple(grant for grant in gone if grant in rights.grants)


def skill_policy_needs_closing(policy: SkillPolicy) -> bool:
    """True when the policy must be set to deny by default. Refuses a policy with an allow rule:
    an operator's allowance is not Mandate's to keep or to drop."""
    if any(rule.effect == "allow" for rule in policy.rules):
        raise FleetRefusedError(
            FleetRefusalType.SKILL_POLICY_OPEN,
            "the skill policy has an allow rule, which Mandate does not set or remove",
        )
    return not (policy.materialized and policy.default_effect == "deny")


def skill_policy_closed_problem(policy: SkillPolicy) -> None:
    """Refuse when, read back, the skill policy is not closed."""
    if not (policy.materialized and policy.default_effect == "deny") or any(
        rule.effect == "allow" for rule in policy.rules
    ):
        raise FleetRefusedError(
            FleetRefusalType.SKILL_POLICY_OPEN,
            "the skill policy does not deny by default after Mandate set it",
        )


def adapter_report_ready(status: str) -> bool:
    """True for a passing adapter test; a warning or failure waits for a person. An unknown
    status is refused."""
    try:
        report = AdapterReportType(status)
    except ValueError as error:
        raise FleetRefusedError(
            FleetRefusalType.ADAPTER_REPORT_UNREADABLE, f"adapter test status {status}"
        ) from error
    return report is AdapterReportType.PASS


def paused_problem(status: str, holds: Collection[str]) -> str | None:
    """Why an agent is not paused with the manual hold, or None when it is."""
    if status != "paused" or PAUSED_HOLD not in holds:
        return f"status {status}, holds {sorted(holds)}"
    return None
