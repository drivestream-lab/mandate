"""ForgeClient: the platform's only way to publish a work item's files and open its pull request.

Content skills never commit, push, branch, open pull requests or apply labels (forge-side-effects,
Content producers). After a content hop Mandate applies the node's `forge.commit_workspace`; after
an authorisation it applies `open_draft_pr`. The author of every commit and of the pull request is
the forge App, never Mandate's signer App. The text that is committed is what the agent attached,
cut down to the includable allowlist; nothing else is staged.
"""

from collections.abc import Mapping

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.engine.lane.lane_rules import (
    AgentFixableRefusalError,
    LaneRefusedError,
    allowed_paths,
    commit_policy,
    drop_paths,
    node_of,
    pin_forge_problems,
    workspace_commit_plan,
)
from src.infra_services.github_forge_service import GitHubForgeService
from src.models.contract_models import PinnedContract
from src.models.lane_models import (
    ForgeCommitRequest,
    ForgeCommitResult,
    ForgePullRequestRequest,
    ForgePullRequestResult,
    Handoff,
)

PR_ACTION = "open_draft_pr"


class ForgeService(BaseBusinessService):
    """Applies the pin's forge policy to what a hop produced."""

    @inject
    def __init__(self, github: GitHubForgeService) -> None:
        super().__init__()
        self._github = github

    async def commit_workspace(
        self,
        pin: PinnedContract,
        repo: str,
        branch: str,
        base: str,
        work_item: str,
        initiative: str,
        node_id: str,
        visit: int,
        handoff: Handoff,
        attached: Mapping[str, str],
        drops: tuple[str, ...] = (),
        also: tuple[str, ...] = (),
    ) -> ForgeCommitResult | None:
        """Commit the allowed files of this hop (and, when `only` is given, only those of the hop's
        mode), and delete what the contract drops at `drop_at`.
        None when the pin says disabled or optional with nothing to publish. A refusal raises."""
        files, refusals = workspace_commit_plan(
            pin.contract, pin.workflow, node_id, initiative, handoff, dict(attached), also
        )
        if refusals:
            raise AgentFixableRefusalError("; ".join(refusals))
        deletes: tuple[str, ...] = ()
        for drop_at in drops:
            deletes += await self._deletes(pin, repo, branch, base, initiative, drop_at, files)
        deletes = tuple(dict.fromkeys(deletes))
        if not files and not deletes:
            return None
        return await self._github.commit_files(
            repo,
            branch,
            base,
            ForgeCommitRequest(
                work_item=work_item,
                node=node_id,
                visit=visit,
                message=f"{node_id}: {initiative}",
                files=files,
                deletes=deletes,
            ),
        )

    async def commit_checkpoint(
        self,
        pin: PinnedContract,
        repo: str,
        branch: str,
        base: str,
        work_item: str,
        initiative: str,
        node_id: str,
        visit: int,
        turn: int,
        desk_files: Mapping[str, str],
        also: tuple[str, ...] = (),
    ) -> ForgeCommitResult | None:
        """Commit what a step has written so far, between its turns, so no work lives only in an
        agent's session: only the paths the node may write, never the handoff. Its own trailer
        (the node, the turn) keeps the step's final commit from being taken for a replay of it.
        None when the node commits nothing or nothing it may write is there."""
        node = node_of(pin.workflow, node_id)
        if commit_policy(node) == "disabled":
            return None
        allowed = allowed_paths(pin.contract, node, initiative, also)
        files = {p: t for p, t in desk_files.items() if p in allowed}
        if not files:
            return None
        return await self._github.commit_files(
            repo,
            branch,
            base,
            ForgeCommitRequest(
                work_item=work_item,
                node=f"{node_id} checkpoint {turn}",
                visit=visit,
                message=f"{node_id}: checkpoint {turn} of visit {visit}, {initiative}",
                files=files,
            ),
        )

    async def commit_drop(
        self,
        pin: PinnedContract,
        repo: str,
        branch: str,
        base: str,
        work_item: str,
        initiative: str,
        node_id: str,
        visit: int,
        drop_at: str,
    ) -> ForgeCommitResult | None:
        """Only deletions: the papers the contract drops at a gate or a promote."""
        deletes = await self._deletes(pin, repo, branch, base, initiative, drop_at, {})
        if not deletes:
            return None
        return await self._github.commit_files(
            repo,
            branch,
            base,
            ForgeCommitRequest(
                work_item=work_item,
                node=node_id,
                visit=visit,
                message=f"{node_id}: drop {drop_at} papers of {initiative}",
                deletes=deletes,
            ),
        )

    async def open_pull_request(
        self,
        pin: PinnedContract,
        repo: str,
        branch: str,
        base: str,
        work_item: str,
        node_id: str,
        handoff: Handoff,
        body: str,
        carried_title: str | None = None,
    ) -> ForgePullRequestResult:
        """Open the ready pull request the pin names at `node_id`, with its projection labels.

        The pin wins: labels outside it, a draft ask, an approval label or a missing required slot
        fails closed. A title carried forward from an earlier handoff stands in for a missing one.
        """
        node = pin.workflow.nodes.get(node_id)
        forge = node.forge if node else None
        if node is None or forge is None or forge.action != PR_ACTION or forge.draft is not False:
            raise LaneRefusedError(f"{node_id} is not an open_draft_pr node with draft: false")
        slots = handoff.forge
        if slots is not None and slots.title is None and carried_title is not None:
            slots = slots.model_copy(update={"title": carried_title})
        problems = pin_forge_problems(forge, slots, forge.requires)
        if problems or slots is None or slots.title is None:
            raise LaneRefusedError("; ".join(problems) or "the title is missing")
        return await self._github.open_pull(
            repo,
            ForgePullRequestRequest(
                work_item=work_item,
                title=slots.title,
                body=body,
                labels=forge.apply_labels,
                head=branch,
                base=base,
            ),
        )

    async def _deletes(
        self,
        pin: PinnedContract,
        repo: str,
        branch: str,
        base: str,
        initiative: str,
        drop_at: str | None,
        writing: Mapping[str, str],
    ) -> tuple[str, ...]:
        if drop_at is None:
            return ()
        ref = branch if await self._branch_exists(repo, branch) else base
        present = await self._github.read_tree_files(repo, ref)
        return tuple(
            path
            for path in drop_paths(pin.contract, drop_at, initiative, present)
            if path not in writing
        )

    async def _branch_exists(self, repo: str, branch: str) -> bool:
        return await self._github.branch_exists(repo, branch)
