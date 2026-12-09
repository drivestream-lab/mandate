"""Runs check.py for a step on the initiative's desk (ADR-006, ADR-007): prepares the desk from
the read App (fetch only; nothing is pushed) and runs the pinned check.py there."""

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.infra_services.check_runner_service import CheckRunnerService
from src.infra_services.desk_service import DeskService
from src.infra_services.github_app_service import GitHubAppService
from src.models.desk_models import CheckRun
from src.models.github_models import GitHubAppRoleType
from src.models.workflow_models import StepCheckRequest


class StepCheckService(BaseBusinessService):
    @inject
    def __init__(
        self, desks: DeskService, checks: CheckRunnerService, github: GitHubAppService
    ) -> None:
        super().__init__()
        self._desks = desks
        self._checks = checks
        self._github = github

    async def check(self, request: StepCheckRequest) -> CheckRun:
        initiative = request.initiative
        token = await self._github.client(GitHubAppRoleType.READ).token()
        desk = await self._desks.prepare(
            initiative.programme,
            initiative.owner,
            initiative.meta_repo,
            initiative.initiative,
            initiative.base_branch,
            token,
        )
        return await self._checks.run_check(desk, request.step, initiative.initiative)
