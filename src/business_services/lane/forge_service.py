"""ForgeClient: the platform's only way to publish a work item's files and open its pull request.

Content skills never commit, push, branch, open pull requests or apply labels (forge-side-effects,
Content producers). After a content hop Mandate applies the node's `forge.commit_workspace`; after
an authorisation it applies `open_pr`. The author of every commit and of the pull request is
the forge App, never Mandate's signer App. The text that is committed is what the agent attached,
cut down to the baton's includable (else the stage's contract artifact paths); nothing else is
staged, never `git add -A`. The forge App (mandate-test-2) commits and opens; the gate App
(mandate-test) decides, labels and merges.
"""

import os
from collections.abc import Mapping
from enum import StrEnum
from pathlib import Path

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.engine.fleet.desk_rules import work_branch
from src.engine.lane.forge_rules import (
    FORGE_APP_PERMISSIONS,
    GATE_APP_PERMISSIONS,
    baton_problems,
    permission_problems,
    staging_plan,
    unsafe_path,
)
from src.engine.lane.lane_rules import (
    AgentFixableRefusalError,
    LaneRefusedError,
    allowed_paths,
    commit_policy,
    drop_paths,
    node_of,
)
from src.infra_services.github_app_service import GitHubAppService, GitHubError
from src.infra_services.github_forge_service import GitHubForgeService
from src.models.contract_models import PinnedContract
from src.models.lane_models import (
    ForgeBaton,
    ForgeCommitRequest,
    ForgeCommitResult,
    ForgePullRequestRequest,
    ForgePullRequestResult,
)

PR_ACTION = "open_pr"


class StagedFromType(StrEnum):
    """Where staged text did not come from a desk: the one named case a symlink check is skipped."""

    ISSUE_DOCUMENTS = "issue-documents"
    """The agent had no working folder and saved its files as issue documents: nothing on disk."""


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
        baton: ForgeBaton | None,
        attached: Mapping[str, str],
        desk: Path | StagedFromType,
        drops: tuple[str, ...] = (),
        also: tuple[str, ...] = (),
    ) -> ForgeCommitResult | None:
        """Commit the baton's includable files of this hop (else the stage's contract artifact
        paths), and delete what the contract drops at `drop_at`. A path that is or sits behind a
        symlink in the `desk` is refused; only files that came as issue documents have no desk.
        None when the pin says disabled or optional with nothing to publish. A refusal raises."""
        files, refusals = staging_plan(
            pin.contract, pin.workflow, node_id, initiative, baton, attached, also
        )
        refusals = (*refusals, *symlinked_paths(desk, tuple(files)))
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
        baton: ForgeBaton | None,
        body: str,
        carried_title: str | None = None,
    ) -> ForgePullRequestResult:
        """Open the ready pull request the pin names at `node_id` (open-pr NN3: "Pin `draft:
        false`. Do not open a draft").

        The pin wins (NN2): the baton cannot name labels, an action or a draft state, and a
        missing required slot fails closed (NN1). `revise_labels` go on only when the pull request
        already exists (Process 4: "never on the first open"), and never an approval label (NN4). A
        title carried forward from an earlier baton stands in for a missing one.
        """
        node = pin.workflow.nodes.get(node_id)
        forge = node.forge if node else None
        if node is None or forge is None or forge.action != PR_ACTION or forge.draft is not False:
            raise LaneRefusedError(f"{node_id} is not an open_pr node with draft: false")
        if baton is not None and baton.title is None and carried_title is not None:
            baton = baton.model_copy(update={"title": carried_title})
        problems = baton_problems(forge, baton)
        if problems or baton is None or baton.title is None:
            raise LaneRefusedError("; ".join(problems) or "the title is missing")
        return await self._github.open_pull(
            repo,
            ForgePullRequestRequest(
                work_item=work_item,
                title=baton.title,
                body=body,
                revise_labels=forge.revise_labels,
                head=branch,
                base=base,
            ),
        )

    async def push_desk(
        self,
        pin: PinnedContract,
        repo: str,
        branch: str,
        base: str,
        work_item: str,
        kind: str,
        initiative: str,
        node_id: str,
        visit: int,
        request: int,
        files: Mapping[str, str],
        deletes: tuple[str, ...],
        desk: Path,
    ) -> ForgeCommitResult | None:
        """A person asked to push the branch: the desk goes to it as it is, with no includable
        cut, only the path rules (no `..`, absolute or symlink path). Only the item's own work branch
        (`branches.work`) is pushed to, never the base. `request` counts the person's
        asks for this step, so each ask is its own commit and a replay finds it. None when the
        desk holds no change."""
        if branch == base or branch != work_branch(pin.contract, kind, initiative):
            raise LaneRefusedError(f"{branch} is not the work branch of {initiative}")
        bad = [f"{p} {why}" for p in (*files, *deletes) if (why := unsafe_path(p)) is not None]
        bad += symlinked_paths(desk, (*files, *deletes))
        if bad:
            raise LaneRefusedError("; ".join(bad))
        if not files and not deletes:
            return None
        return await self._github.commit_files(
            repo,
            branch,
            base,
            ForgeCommitRequest(
                work_item=work_item,
                node=f"{node_id} push {request}",
                visit=visit,
                message=f"{node_id}: push of the desk as it is (ask {request})",
                files=dict(files),
                deletes=deletes,
            ),
        )

    async def missing_app_permissions(self, gate: GitHubAppService) -> tuple[str, ...]:
        """Every permission the forge App and the gate App lack, by name, read live from each
        App's own installation (as the App itself). Empty when both hold what the design needs."""
        try:
            forge = await self._github.installation_permissions()
            decider = await gate.installation_permissions()
        except GitHubError as error:
            return (f"the App permissions cannot be read: {error}",)
        return permission_problems("forge", FORGE_APP_PERMISSIONS, forge) + permission_problems(
            "gate", GATE_APP_PERMISSIONS, decider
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


def symlinked_paths(desk: Path | StagedFromType, paths: tuple[str, ...]) -> tuple[str, ...]:
    """The paths that are, or sit behind, a symlink in the desk; none for issue documents."""
    if isinstance(desk, StagedFromType):
        return ()
    found: list[str] = []
    for path in paths:
        here = desk
        for part in path.split("/"):
            here = here / part
            if os.path.islink(here):
                found.append(f"{path} is or sits behind a symlink")
                break
    return tuple(found)
