"""Journey: Mandate's own agent is checked again at each step. If its permission set changes after
the work item started, the next step is refused, nothing is assigned, and why is recorded.

Real Paperclip (the board revokes the right to assign tasks mid-item), Postgres and sandbox meta
repo. The permission is restored afterwards.
"""

from uuid import uuid4

import httpx
import pytest

from src.business_services.programmes.programme_readiness_service import (
    ProgrammeNotReadyError,
)
from src.business_services.runner.step_runner_service import ASSIGNMENT_ROLE
from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.models.programme_models import Programme
from src.models.signoff_models import MANDATE_ACTOR
from tests.contract.paperclip.paperclip_stack import MandateIdentity
from tests.journeys.outline_to_initiative.support import hire_into, step_runner
from tests.journeys.sign_a_gate.conftest import BoardUser
from tests.journeys.sign_a_gate.support import Services
from tests.journeys.test_agents.conftest import AgentDesk

pytestmark = [pytest.mark.req("REQ-21"), pytest.mark.req("REQ-40")]


def _set_assigning(identity: MandateIdentity, agent_id: str, allowed: bool) -> None:
    with httpx.Client(
        base_url=identity.base_url, headers={"Origin": identity.base_url}, timeout=60
    ) as board:
        board.post(
            "/api/auth/sign-in/email",
            json={"email": identity.board_email, "password": identity.board_password},
        ).raise_for_status()
        board.patch(
            f"/api/agents/{agent_id}/interaction-permissions",
            json={"canAssignTasksToAgents": allowed, "canConfigureOtherAgents": False},
        ).raise_for_status()


async def test_a_step_is_refused_and_recorded_once_mandates_agent_may_no_longer_assign(
    postgres: PostgresService,
    paperclip: PaperclipService,
    mandate_identity: MandateIdentity,
    repository_access: GitHubRepositoryAccessService,
    programme: Programme,
    desk: AgentDesk,
    board_user: BoardUser,
) -> None:
    services = Services(postgres)
    await hire_into(services, programme, "tech-lead", desk, paperclip, board_user)
    runner = step_runner(
        services, postgres, paperclip, repository_access, frozenset({board_user.user_id})
    )
    item = uuid4()
    await runner.start_work_item(programme, item, "development")
    first = await runner.open_step(programme, item, "write-spec", 1)
    assert first.issue_id is not None

    _set_assigning(mandate_identity, mandate_identity.agent_id, False)
    try:
        with pytest.raises(ProgrammeNotReadyError, match="may not assign tasks to agents"):
            await runner.open_step(programme, item, "write-spec", 2)
    finally:
        _set_assigning(mandate_identity, mandate_identity.agent_id, True)

    refusals = await services.ledger.decision_records(
        MANDATE_ACTOR, ASSIGNMENT_ROLE, f"{item}:write-spec:2:permissions"
    )
    assert len(refusals) == 1 and refusals[0].choice == "refuse"
    assert "may not assign tasks to agents" in refusals[0].reasons[0]
    # Nothing was assigned for the refused step.
    assert (
        await services.ledger.decision_records(
            MANDATE_ACTOR, ASSIGNMENT_ROLE, f"{item}:write-spec:2"
        )
        == []
    )
