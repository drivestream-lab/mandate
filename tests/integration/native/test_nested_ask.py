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
from src.infra_services.paperclip_service import PaperclipService
from src.models.ledger_models import LedgerEntryType
from src.models.paperclip_models import IssueDraft, IssueStatusType, TreeControlModeType
from tests._helpers.agent_runs import agent_run
from tests._helpers.live_container import live_container

_ASKER = "product-manager"
_OWNERS = {"shape": "senior-product-manager", "head-of-product": "head-of-product"}
_TIMEOUT_SECONDS = 300
_STEP = (
    "This is Mandate's native check of `ask`. Do nothing else.\n"
    "1. Call Mandate's `ask` tool with initiative `{initiative}`, step `write-outline`, owner "
    "`shape`, question `Native check {tag} A: is the outline's shape the narrow one?` and "
    "options `yes` and `no`.\n"
    "2. Call `ask` again with the same initiative and step, owner `head-of-product`, question "
    "`Native check {tag} B: may the outline name one reviewer?` and options `yes` and `no`.\n"
    "3. Do what the second answer's next_lines say: block this issue on every question it "
    "names, and end the turn."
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
        initiative = f"INIT-NATIVE-{tag.upper()}"
        root = await paperclip.create_issue(
            IssueDraft(
                title=f"{initiative}: mandate native ask check", status=IssueStatusType.BACKLOG
            )
        )
        try:
            lane = await paperclip.create_child_issue(
                root.id, IssueDraft(title="pm-lane", status=IssueStatusType.BACKLOG)
            )
            step = await paperclip.create_child_issue(
                lane.id,
                IssueDraft(
                    title=f"write-outline (native ask check {tag})",
                    description=_STEP.format(tag=tag, initiative=initiative),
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
            assert len(questions) == 2, "two questions under the step"
            by_owner = {q.assignee_agent_id: q for q in questions}
            assert set(by_owner) == {agent_ids[p] for p in _OWNERS.values()}
            assert (await paperclip.issue(step.id)).status is IssueStatusType.BLOCKED
            blockers = {b.id for b in (await paperclip.issue(step.id)).blocked_by}
            assert {q.id for q in questions} <= blockers, "blocked on both questions"
            entries = await container.get(LedgerService).entries(initiative)
            asked = {
                str(e.payload["question_issue"]): e
                for e in entries
                if e.entry_type is LedgerEntryType.QUESTION_ASKED
                and e.payload.get("asking_issue") == step.id
            }
            assert set(asked) == {q.id for q in questions}
            for entry in asked.values():
                assert entry.payload["asker"] == asker.id
                assert entry.payload["root_issue_id"] == root.id
                assert entry.initiative == initiative
            kinds = {e.payload["owner"]: e.payload["decision_kind"] for e in asked.values()}
            assert kinds == {"shape": "shape", "head-of-product": None}
        finally:
            await paperclip.hold_tree(root.id, TreeControlModeType.CANCEL, "native ask cleanup")
