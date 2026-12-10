"""authorise (HND-02, HND-04, ADR-007): the pin's authoriser authorises or holds an external
action through Mandate's tool, whose caller the gateway forwards. The call is an Update on the
initiative workflow, answered inside the gateway's timeout. On `authorise` at an open_pr node,
Mandate's forge App opens the pull request: the title the step's handoff named, a body Mandate
composes from the artifact, the branch's changes, the check and the authoriser, draft as the pin
says. Each decision and the pull request are recorded.
"""

import asyncio

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.handoff.handoff_service import HandoffService
from src.business_services.intake.intake_service import IntakeService
from src.business_services.ledger.initiative_recorder import InitiativeRecorder
from src.business_services.pin.pin_service import PinService
from src.configs.mcp_settings import McpSettings
from src.engine.handoff.pull_request_rules import pull_request_body
from src.engine.pin.pin_routes import step_forge_policy
from src.infra_services.check_runner_service import CheckRunnerService
from src.infra_services.desk_service import DeskService
from src.infra_services.github_app_service import GitHubAppService
from src.infra_services.temporal_client_service import (
    InitiativeUpdateRefusedError,
    InitiativeWorkflowNotFoundError,
    TemporalClientService,
)
from src.models.github_models import GitHubAppRoleType
from src.models.handoff_models import AuthorisationRecord, PullRequestRef, PullRequestRequest
from src.models.ledger_models import LedgerEntryType
from src.models.tool_models import (
    AuthoriseAnswer,
    AuthoriseDecisionType,
    AuthoriseStatusType,
    CallerContext,
)
from src.models.workflow_models import AuthoriseCall


class AuthoriseService(BaseBusinessService):
    @inject
    def __init__(
        self,
        temporal: TemporalClientService,
        handoff: HandoffService,
        recorder: InitiativeRecorder,
        github: GitHubAppService,
        desks: DeskService,
        checks: CheckRunnerService,
        pins: PinService,
        intake: IntakeService,
    ) -> None:
        super().__init__()
        self._temporal = temporal
        self._handoff = handoff
        self._recorder = recorder
        self._github = github
        self._desks = desks
        self._checks = checks
        self._pins = pins
        self._intake = intake

    async def authorise(
        self,
        caller: CallerContext,
        initiative: str,
        step: str,
        decision: AuthoriseDecisionType,
        reason: str,
    ) -> AuthoriseAnswer:
        call = AuthoriseCall(
            initiative=initiative,
            step=step,
            decision=decision,
            reason=reason,
            agent_id=caller.agent_id,
            issue_id=caller.issue_id,
            run_id=caller.run_id,
            gateway_session_id=caller.gateway_session_id,
        )
        sending = asyncio.ensure_future(
            self._temporal.send_authorise_call(self._handoff.initiative_input(initiative), call)
        )
        budget = McpSettings.get_instance().answer_budget_seconds()
        try:
            return await asyncio.wait_for(asyncio.shield(sending), timeout=budget)
        except TimeoutError:
            return AuthoriseAnswer(
                status=AuthoriseStatusType.REFUSED,
                initiative=initiative,
                step=step,
                reason="Mandate did not answer in time; call authorise again with the same values",
            )
        except (InitiativeWorkflowNotFoundError, InitiativeUpdateRefusedError) as error:
            return AuthoriseAnswer(
                status=AuthoriseStatusType.REFUSED,
                initiative=initiative,
                step=step,
                reason=str(error)[:500],
            )

    async def record(self, record: AuthorisationRecord) -> None:
        call = record.call
        await self._recorder.record(
            record.initiative,
            record.tree,
            LedgerEntryType.AUTHORISATION,
            f"authorisation-{call.decision.value}" if record.refusal is None else "refused",
            call.agent_id or "unknown",
            {
                "step_issue_id": record.step.issue_id,
                "decision": call.decision.value,
                "reason": call.reason,
                "refusal": record.refusal,
                "caller_issue": call.issue_id,
                "run": call.run_id,
                "gateway_session": call.gateway_session_id,
            },
            step=record.step.node,
            attempt=record.step.round,
            authoriser=call.agent_id if record.refusal is None else None,
        )

    async def open_pull_request(self, request: PullRequestRequest) -> PullRequestRef:
        initiative = request.initiative
        tree = request.tree
        forge = self._github.client(GitHubAppRoleType.FORGE)
        existing = await forge.open_pull_requests(tree.repo, tree.branch)
        if existing:
            opened = existing[0]
        else:
            token = await self._github.client(GitHubAppRoleType.READ).token()
            desk = await self._desks.prepare(
                initiative.programme,
                initiative.owner,
                tree.repo,
                initiative.initiative,
                initiative.base_branch,
                token,
            )
            run = await self._checks.run_check(desk, request.source_node, initiative.initiative)
            verdict = run.result.verdict.value if run.result is not None else "no result"
            changes = await forge.compare_files(tree.repo, initiative.base_branch, tree.branch)
            body = pull_request_body(
                initiative.initiative,
                request.artifact_path,
                self._desks.read_file(desk, request.artifact_path).decode("utf-8"),
                [(change.status, change.filename) for change in changes],
                f"`check.py {request.source_node} {initiative.initiative}`: {verdict} at "
                f"{desk.head[:12]}",
                f"{request.authoriser_persona} ({request.authoriser})",
                request.reason,
            )
            policy = step_forge_policy(self._pins.pin, request.step.node, initiative.initiative)
            opened = await forge.create_pull_request(
                tree.repo,
                tree.branch,
                initiative.base_branch,
                request.title,
                body,
                bool(policy.draft),
            )
        await self._intake.write_lane_facts(initiative, tree, pull_request=opened.html_url)
        await self._recorder.record(
            initiative,
            tree,
            LedgerEntryType.PULL_REQUEST_OPENED,
            "pull-request-opened",
            "forge-app",
            {
                "repo": tree.repo,
                "number": opened.number,
                "url": opened.html_url,
                "title": opened.title,
                "head": opened.head.sha,
                "step_issue_id": request.step.issue_id,
            },
            step=request.step.node,
            attempt=request.step.round,
            authoriser=request.authoriser,
        )
        return PullRequestRef(number=opened.number, url=opened.html_url)
