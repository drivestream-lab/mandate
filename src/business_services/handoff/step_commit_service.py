"""After an accepted handoff (HND-03, ADR-007): Mandate's forge App commits the step's files to the
initiative branch through the Git Data API, the desk follows the commit, check.py runs again on
the committed head, and the step issue is closed by Mandate. Its watchdog was removed when the
handoff was accepted (a watchdog also fires at rest and on done: finding K1); finishing removes
it again if it is still there. Each act is recorded (LED-02).

Closing waits, for at most the settle wait, until the agent's run has ended its turn (the handoff
answer tells it to), then sets the step done with its comment in one change. A separate comment
on a step whose run is live is steered into that run and interrupts it (finding K9).

Idempotent: when the branch is already ahead of the desk (a retry after the commit), the desk
follows first and the commit is not made twice.
"""

import asyncio
import time

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.ledger.initiative_recorder import InitiativeRecorder
from src.configs.programme_settings import ProgrammeSettings
from src.engine.handoff.commit_rules import commit_message
from src.infra_services.check_runner_service import CheckRunnerService
from src.infra_services.desk_service import DeskService
from src.infra_services.github_app_service import GitHubAppService
from src.infra_services.paperclip_service import PaperclipService
from src.models.desk_models import CheckVerdictType, Desk
from src.models.github_models import GitHubAppRoleType
from src.models.handoff_models import FinishStepRequest, StepCommit, StepCommitRequest
from src.models.ledger_models import LedgerEntryType
from src.models.paperclip_models import IssueStatusType


class StepCommitError(RuntimeError):
    """The commit or the re-check at the committed head failed; the message is the cause."""


class StepCommitService(BaseBusinessService):
    @inject
    def __init__(
        self,
        desks: DeskService,
        checks: CheckRunnerService,
        github: GitHubAppService,
        paperclip: PaperclipService,
        recorder: InitiativeRecorder,
    ) -> None:
        super().__init__()
        self._desks = desks
        self._checks = checks
        self._github = github
        self._paperclip = paperclip
        self._recorder = recorder
        self._settle_seconds = ProgrammeSettings.get_instance().step_settle_seconds

    async def commit(self, request: StepCommitRequest) -> StepCommit:
        initiative = request.initiative
        tree = request.tree
        step = request.step
        plan = request.review.plan
        if plan is None:
            raise StepCommitError("an accepted handoff carries its commit plan")
        read_token = await self._github.client(GitHubAppRoleType.READ).token()
        desk = await self._desks.prepare(
            initiative.programme,
            initiative.owner,
            tree.repo,
            initiative.initiative,
            initiative.base_branch,
            read_token,
        )
        forge = self._github.client(GitHubAppRoleType.FORGE)
        remote = await forge.branch_ref(tree.repo, tree.branch)
        if remote is None:
            raise StepCommitError(f"{tree.repo} has no {tree.branch}")
        sha: str | None = None
        if remote.object.sha != desk.head:
            desk = await self._desks.follow(desk, read_token)
            sha = desk.head
        elif plan.written or plan.deleted:
            written = {path: self._desks.read_file(desk, path) for path in plan.written}
            sha = await forge.commit_files(
                tree.repo,
                tree.branch,
                desk.head,
                written,
                list(plan.deleted),
                commit_message(initiative.initiative, step.node, step.round, step.persona),
            )
            desk = await self._desks.follow(desk, read_token)
        left = await self._desks.changes(desk)
        if left.written or left.deleted:
            raise StepCommitError(f"the desk still differs from {desk.head}: {left}")
        rechecked = await self._recheck(desk, step.node, initiative.initiative)
        await self._recorder.record(
            initiative,
            tree,
            LedgerEntryType.FORGE_COMMIT,
            "forge-commit",
            "forge-app",
            {
                "repo": tree.repo,
                "branch": tree.branch,
                "commit": sha,
                "head": desk.head,
                "written": list(plan.written),
                "deleted": list(plan.deleted),
                "rechecked": rechecked,
                "step_issue_id": step.issue_id,
            },
            step=step.node,
            attempt=step.round,
            authoriser=step.agent_id,
        )
        return StepCommit(sha=sha, rechecked=rechecked)

    async def finish(self, request: FinishStepRequest) -> None:
        step = request.step
        if await self._paperclip.watchdog(step.issue_id) is not None:
            await self._paperclip.remove_watchdog(step.issue_id)
        await self._settle(step.issue_id)
        issue = await self._paperclip.issue(step.issue_id)
        if issue.status not in (IssueStatusType.DONE, IssueStatusType.CANCELLED):
            await self._paperclip.set_issue_status_with_comment(
                step.issue_id, IssueStatusType.DONE, request.reason
            )
        await self._recorder.record(
            request.initiative,
            request.tree,
            LedgerEntryType.STEP_FINISHED,
            "step-finished",
            "mandate",
            {"step_issue_id": step.issue_id, "reason": request.reason},
            step=step.node,
            attempt=step.round,
        )

    async def _settle(self, issue_id: str) -> None:
        """Let the agent's run end its turn before the step closes, for at most the settle wait;
        a run still live then is stopped by Paperclip as the step closes."""
        deadline = time.monotonic() + self._settle_seconds
        while time.monotonic() < deadline and await self._paperclip.has_active_run(issue_id):
            await asyncio.sleep(2)

    async def _recheck(self, desk: Desk, node: str, initiative: str) -> bool:
        """check.py again at the committed head (H): it must still pass."""
        run = await self._checks.run_check(desk, node, initiative)
        if run.result is None or run.result.verdict is not CheckVerdictType.PASS:
            raise StepCommitError(
                f"check.py {node} does not pass at the committed head {desk.head}"
            )
        return True
