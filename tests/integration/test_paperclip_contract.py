"""PaperclipService against the pinned Paperclip build, in Mandate's configured company.

Writes stay inside one throwaway tree per run: a backlog root with no assignee (so no agent wakes),
cancelled with a tree hold at the end. The PAPERCLIP_* settings come from .env.verify.
"""

import hashlib
import uuid
from collections.abc import AsyncGenerator

import pytest

from src.configs.base_settings import BaseSettings
from src.infra_services import paperclip_service as paperclip_module
from src.infra_services.paperclip_service import (
    PaperclipRequestError,
    PaperclipService,
    UnknownPaperclipBuildError,
)
from tests._helpers.agent_runs import agent_run
from src.models.paperclip_models import (
    Issue,
    IssueDraft,
    IssueStatusType,
    TreeControlModeType,
    TreeHoldStatusType,
)


@pytest.fixture
async def paperclip() -> AsyncGenerator[PaperclipService]:
    BaseSettings.clear_instances()
    service = PaperclipService()
    await service.initialize()
    yield service
    await service.close()


@pytest.fixture
async def throwaway_root(paperclip: PaperclipService) -> AsyncGenerator[Issue]:
    root = await paperclip.create_issue(
        IssueDraft(
            title=f"mandate contract test {uuid.uuid4().hex[:8]}",
            description="Throwaway tree from Mandate's integration tests; cancelled at the end.",
            status=IssueStatusType.BACKLOG,
        )
    )
    yield root
    await paperclip.hold_tree(root.id, TreeControlModeType.CANCEL, "contract test cleanup")


async def test_the_server_is_the_pinned_build_and_the_company_exists(
    paperclip: PaperclipService,
) -> None:
    assert (await paperclip.company()).id == paperclip.company_id
    assert await paperclip.health_check()


async def test_an_unknown_build_stops(
    paperclip: PaperclipService, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(paperclip_module, "PINNED_PAPERCLIP_COMMIT", "0" * 40)
    with pytest.raises(UnknownPaperclipBuildError):
        await paperclip.require_pinned_build()


async def test_the_issue_tree_children_descendants_and_comments(
    paperclip: PaperclipService, throwaway_root: Issue
) -> None:
    child = await paperclip.create_child_issue(
        throwaway_root.id, IssueDraft(title="child", status=IssueStatusType.BACKLOG)
    )
    grandchild = await paperclip.create_child_issue(
        child.id, IssueDraft(title="grandchild", status=IssueStatusType.BACKLOG)
    )
    assert child.parent_id == throwaway_root.id
    assert [issue.id for issue in await paperclip.children(throwaway_root.id)] == [child.id]
    assert {issue.id for issue in await paperclip.descendants(throwaway_root.id)} == {
        child.id,
        grandchild.id,
    }
    comment = await paperclip.add_comment(child.id, "contract test comment")
    assert comment.id in {found.id for found in await paperclip.comments(child.id)}
    assert (await paperclip.issue(grandchild.id)).parent_id == child.id
    done = await paperclip.set_issue_status(grandchild.id, IssueStatusType.CANCELLED)
    assert done.status is IssueStatusType.CANCELLED


async def test_a_tree_hold_pauses_and_is_released(
    paperclip: PaperclipService, throwaway_root: Issue
) -> None:
    hold = await paperclip.hold_tree(throwaway_root.id, TreeControlModeType.PAUSE, "contract test")
    assert hold.status is TreeHoldStatusType.ACTIVE
    assert hold.id in {found.id for found in await paperclip.tree_holds(throwaway_root.id)}
    released = await paperclip.release_tree_hold(throwaway_root.id, hold.id, "contract test")
    assert released.status is TreeHoldStatusType.RELEASED


@agent_run
async def test_a_watchdog_is_set_read_and_removed(
    paperclip: PaperclipService, throwaway_root: Issue
) -> None:
    agent = (await paperclip.agents())[0]
    assert await paperclip.watchdog(throwaway_root.id) is None
    watchdog = await paperclip.set_watchdog(throwaway_root.id, agent.id, "contract test")
    assert watchdog.watchdog_agent_id == agent.id
    assert (await paperclip.watchdog(throwaway_root.id)) is not None
    await paperclip.remove_watchdog(throwaway_root.id)
    assert await paperclip.watchdog(throwaway_root.id) is None


async def test_an_instructions_file_carries_its_hash_and_a_stale_write_is_refused(
    paperclip: PaperclipService,
) -> None:
    agent = (await paperclip.agents())[0]
    bundle = await paperclip.instructions_bundle(agent.id)
    entry = await paperclip.instructions_file(agent.id, bundle.entry_file)
    assert entry.content_hash == hashlib.sha256(entry.content.encode()).hexdigest()
    assert entry.content_hash in {file.content_hash for file in bundle.files}
    # A file that does not exist has no hash, so a write naming one is stale and nothing is written.
    with pytest.raises(PaperclipRequestError) as refused:
        await paperclip.write_instructions_file(
            agent.id, "mandate-contract-probe.md", "never written", "0" * 64
        )
    assert refused.value.status_code == 409


async def test_tools_profiles_trust_rules_and_approvals_parse(paperclip: PaperclipService) -> None:
    agents = await paperclip.agents()
    assert agents and all(agent.company_id == paperclip.company_id for agent in agents)
    assert (await paperclip.agent(agents[0].id)).id == agents[0].id
    for connection in await paperclip.connections():
        assert connection.company_id == paperclip.company_id
        await paperclip.connection_installs(connection.id)
    profiles = await paperclip.tool_profiles()
    assert all(profile.company_id == paperclip.company_id for profile in profiles)
    await paperclip.effective_profiles(agents[0].id)
    await paperclip.trust_rules()
    await paperclip.action_requests()
    for approval in await paperclip.approvals():
        assert (await paperclip.approval(approval.id)).status is approval.status
