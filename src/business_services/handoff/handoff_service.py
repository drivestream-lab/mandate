"""handoff (HND-01): the MCP tool's call as an Update on the initiative's running workflow,
answered inside the gateway's tool timeout, or `queued` when the check cannot finish in time (the
update goes on in the workflow)."""

import asyncio

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.configs.github_settings import GitHubSettings
from src.configs.mcp_settings import McpSettings
from src.configs.paperclip_settings import PINNED_PAPERCLIP_COMMIT
from src.configs.programme_settings import ProgrammeSettings
from src.infra_services.temporal_client_service import (
    InitiativeUpdateRefusedError,
    InitiativeWorkflowNotFoundError,
    TemporalClientService,
)
from src.models.initiative_models import IntakeBrief
from src.models.tool_models import (
    CallerContext,
    Finding,
    HandoffAnswer,
    HandoffRefusalType,
    HandoffStatusType,
)
from src.models.workflow_models import InitiativeInput, ToolCall


class HandoffService(BaseBusinessService):
    @inject
    def __init__(self, temporal: TemporalClientService) -> None:
        super().__init__()
        self._temporal = temporal
        self._mcp = McpSettings.get_instance()
        self._programme = ProgrammeSettings.get_instance()
        self._owner = GitHubSettings.get_instance().owner

    def initiative_input(
        self, initiative: str, intake: IntakeBrief | None = None
    ) -> InitiativeInput:
        return InitiativeInput(
            programme=self._programme.name,
            initiative=initiative,
            pin=self._programme.pin,
            paperclip_build=PINNED_PAPERCLIP_COMMIT,
            owner=self._owner,
            meta_repo=self._programme.meta_repo,
            base_branch=self._programme.base_branch,
            intake=intake,
            step_recovery_seconds=self._programme.step_recovery_seconds,
        )

    async def handoff(
        self, caller: CallerContext, initiative: str, step: str, handoff_path: str
    ) -> HandoffAnswer:
        call = ToolCall(
            tool="handoff",
            initiative=initiative,
            step=step,
            handoff_path=handoff_path,
            agent_id=caller.agent_id,
            issue_id=caller.issue_id,
            run_id=caller.run_id,
        )
        sending = asyncio.ensure_future(
            self._temporal.send_tool_call(self.initiative_input(initiative), call)
        )
        try:
            return await asyncio.wait_for(
                asyncio.shield(sending), timeout=self._mcp.answer_budget_seconds()
            )
        except TimeoutError:
            return HandoffAnswer(status=HandoffStatusType.QUEUED, initiative=initiative, step=step)
        except InitiativeWorkflowNotFoundError:
            return HandoffAnswer(
                status=HandoffStatusType.REFUSED,
                refusal=HandoffRefusalType.UNKNOWN_INITIATIVE,
                initiative=initiative,
                step=step,
                findings=[Finding(code="unknown-initiative", message=f"{initiative} is not open")],
            )
        except InitiativeUpdateRefusedError as error:
            return HandoffAnswer(
                status=HandoffStatusType.REFUSED,
                refusal=HandoffRefusalType.UNKNOWN_STEP,
                initiative=initiative,
                step=step,
                findings=[Finding(code="refused", message=str(error)[:500])],
            )
