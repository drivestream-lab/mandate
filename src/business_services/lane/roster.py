"""Who the agents of a programme's lane are: the roster the enrolment recorded.

A role's agent is found by the contract role and its stance (builder, challenger, decider). The
roster says which agent id; whether that agent is hired into the role is checked separately from
the ledger before any step is assigned to it.
"""

from typing import Protocol

from injector import inject

from src.business_services.fleet.fleet_onboarding_service import FleetOnboardingService
from src.engine.lane.lane_rules import LaneRefusedError
from src.models.fleet_models import OnboardingStateType


class AgentRoster(Protocol):
    async def agent_id(self, programme: str, role: str, stance: str) -> str:
        """The agent of this role and stance, or raise LaneRefusedError."""
        ...


class FleetRoster:
    """The roster of an enrolled fleet: the agent ids its onboarding recorded."""

    @inject
    def __init__(self, fleet: FleetOnboardingService) -> None:
        self._fleet = fleet

    async def agent_id(self, programme: str, role: str, stance: str) -> str:
        record = await self._fleet.state(programme)
        if record is None or record.state is not OnboardingStateType.READY:
            raise LaneRefusedError(f"the fleet of {programme} is not ready")
        found = record.agent_ids.get(f"{role}.{stance}")
        if found is None:
            raise LaneRefusedError(f"{programme} has no {role} {stance} agent")
        return found
