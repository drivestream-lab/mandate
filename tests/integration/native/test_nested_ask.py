"""A question nested through `ask` (ADR-006, ADR-007, G3-07), on the pinned build with a real
agent run. An asker that holds no right to assign tasks, working a step at depth 3 (initiative,
lane, step), calls Mandate's `ask` through the gateway; Mandate opens the question as a child of
the step, assigned to the owner, and records who asked whom; the asker blocks its step on it.
Agents may nest only 2 levels themselves (J3), so this is the only way a question reaches depth
4. The tree is cancelled at the end, which also stops the owner's wake."""

import asyncio
import time
import uuid

import pytest

from src.business_services.hiring.hiring_manifest_service import HiringManifestService
from src.business_services.hiring.hiring_service import HiringService
from src.business_services.hiring.tool_access_service import ToolAccessService
from src.business_services.ledger.ledger_service import LedgerService
from src.configs.programme_settings import ProgrammeSettings
from src.infra_services.paperclip_service import PaperclipService
from src.models.ledger_models import LedgerEntryType
from src.models.paperclip_models import IssueDraft, IssueStatusType, TreeControlModeType
from tests._helpers.agent_runs import agent_run
from tests._helpers.live_container import live_container

_ASKER = "product-manager"
_OWNER = "head-of-product"
_TIMEOUT_SECONDS = 300
_STEP = (
    "This is Mandate's native check of `ask`. Do nothing else. Call Mandate's `ask` tool once with "
    "step `write-outline`, owner `head-of-product`, question `Native check {tag}: may the "
    "outline name one reviewer?` and options `yes` and `no`. Then do what its answer's "
    "next_lines say: block this issue on the question, and end the turn."
)


@agent_run
@pytest.mark.req("HND-05")
async def test_an_asker_without_assign_rights_nests_a_question_at_depth_four() -> None:
    async with live_container() as container:
        paperclip = container.get(PaperclipService)
        loaded = container.get(HiringManifestService).load()
        hired = await container.get(HiringService).hire_agents(loaded)
        agent_ids = {a.persona: a.agent_id for a in hired.agents}
        await container.get(ToolAccessService).register(loaded, agent_ids)
        asker = await paperclip.agent(agent_ids[_ASKER])
        assert not asker.permissions.can_assign_tasks
        rights = await paperclip.interaction_permissions(asker.id)
        assert not rights.effective.can_assign_tasks_to_agents
        effective = await paperclip.effective_tools(asker.id)
        assert "ask" in {t.tool_name for t in effective.allowed_tools}

        tag = uuid.uuid4().hex[:6]
        root = await paperclip.create_issue(
            IssueDraft(title=f"mandate native ask check {tag}", status=IssueStatusType.BACKLOG)
        )
        try:
            lane = await paperclip.create_child_issue(
                root.id, IssueDraft(title="pm-lane", status=IssueStatusType.BACKLOG)
            )
            step = await paperclip.create_child_issue(
                lane.id,
                IssueDraft(
                    title=f"write-outline (native ask check {tag})",
                    description=_STEP.format(tag=tag),
                    assignee_agent_id=asker.id,
                ),
            )
            deadline = time.monotonic() + _TIMEOUT_SECONDS
            questions = []
            while time.monotonic() < deadline:
                questions = await paperclip.children(step.id)
                state = (await paperclip.issue(step.id)).status
                if questions and state is IssueStatusType.BLOCKED:
                    break
                await asyncio.sleep(5)
            assert len(questions) == 1, "one question under the step"
            question = questions[0]
            assert question.assignee_agent_id == agent_ids[_OWNER]
            assert (await paperclip.issue(step.id)).status is IssueStatusType.BLOCKED
            entries = await container.get(LedgerService).programme_entries(
                ProgrammeSettings.get_instance().name
            )
            asked = [
                e
                for e in entries
                if e.entry_type is LedgerEntryType.QUESTION_ASKED
                and e.payload.get("question_issue") == question.id
            ]
            assert len(asked) == 1
            assert asked[0].payload["asker"] == asker.id
            assert asked[0].payload["asking_issue"] == step.id
        finally:
            await paperclip.hold_tree(root.id, TreeControlModeType.CANCEL, "native ask cleanup")
