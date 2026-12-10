"""An agent's handoff, reviewed (HND-01 to HND-03, ADR-007): who may hand off, check.py on the desk
in the same turn, the manifest's handoff read, the pin's next node for its outcome, and the
desk's changes held against the paths the pin allows. An accepted answer always commits: every
reason not to is a refusal the agent can fix. Each answer is recorded (LED-02).
"""

from injector import inject
from pydantic import JsonValue

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.handoff.ask_service import AskService
from src.business_services.ledger.initiative_recorder import InitiativeRecorder
from src.business_services.pin.pin_service import PinService
from src.engine.handoff.commit_rules import commit_plan
from src.engine.handoff.entitlement_rules import handoff_refusal
from src.engine.handoff_rules import handoff_answer
from src.engine.pin.manifest_handoff import ManifestRefusedError, read_handoff
from src.engine.pin.pin_routes import PinRouteError, next_node
from src.infra_services.check_runner_service import CheckRunnerService
from src.infra_services.desk_service import DeskError, DeskService
from src.infra_services.github_app_service import GitHubAppService
from src.infra_services.paperclip_service import PaperclipService
from src.models.desk_models import Desk
from src.models.github_models import GitHubAppRoleType
from src.models.handoff_models import HandoffReview, HandoffReviewRequest
from src.models.ledger_models import LedgerEntryType
from src.models.tool_models import (
    Finding,
    HandoffAnswer,
    HandoffRefusalType,
    HandoffStatusType,
)


class HandoffReviewService(BaseBusinessService):
    @inject
    def __init__(
        self,
        desks: DeskService,
        checks: CheckRunnerService,
        github: GitHubAppService,
        pins: PinService,
        recorder: InitiativeRecorder,
        paperclip: PaperclipService,
        asks: AskService,
    ) -> None:
        super().__init__()
        self._desks = desks
        self._checks = checks
        self._github = github
        self._pins = pins
        self._recorder = recorder
        self._paperclip = paperclip
        self._asks = asks

    async def review(self, request: HandoffReviewRequest) -> HandoffReview:
        call = request.call
        step = request.step
        refusal = handoff_refusal(step, call)
        if refusal is not None:
            review = self._refused(
                request, HandoffRefusalType.NOT_ENTITLED, "not-entitled", refusal
            )
            return await self._recorded(request, review)
        desk = await self.desk(request)
        run = await self._checks.run_check(desk, step.node, request.initiative.initiative)
        answer = handoff_answer(call.initiative, call.step, call.handoff_path, run)
        if answer.status is not HandoffStatusType.ACCEPTED or run.result is None:
            return await self._recorded(request, HandoffReview(answer=answer))
        result = run.result
        handoff_path = result.handoff.path if result.handoff is not None else None
        if handoff_path is None:
            review = self._refused(
                request, HandoffRefusalType.MANIFEST_REFUSED, "no-handoff", "check.py named none"
            )
            return await self._recorded(request, review)
        try:
            manifest = read_handoff(self._desks.read_file(desk, handoff_path).decode("utf-8"))
        except (ManifestRefusedError, DeskError, OSError, UnicodeDecodeError) as error:
            review = self._refused(
                request, HandoffRefusalType.MANIFEST_REFUSED, "manifest", str(error)
            )
            return await self._recorded(request, review)
        outcome = result.outcome or manifest.outcome
        try:
            target = next_node(self._pins.pin, step.node, outcome)
        except PinRouteError as error:
            review = self._refused(
                request, HandoffRefusalType.MANIFEST_REFUSED, "outcome", str(error)
            )
            return await self._recorded(request, review)
        if manifest.outcome != outcome or manifest.next != target:
            message = (
                f"the manifest says {manifest.outcome} -> {manifest.next}; the pin says "
                f"{outcome} -> {target}"
            )
            review = self._refused(request, HandoffRefusalType.MANIFEST_REFUSED, "next", message)
            return await self._recorded(request, review)
        includable = manifest.forge.includable if manifest.forge is not None else ()
        plan = commit_plan(
            self._pins.pin,
            step.node,
            request.initiative.initiative,
            await self._desks.changes(desk),
            includable,
        )
        if plan.refused:
            findings = [
                Finding(
                    code="path-not-in-pin",
                    message=f"{path}: the pin does not let {step.node} commit or delete it",
                )
                for path in plan.refused
            ]
            review = HandoffReview(
                answer=answer.model_copy(
                    update={
                        "status": HandoffStatusType.REFUSED,
                        "refusal": HandoffRefusalType.PATH_NOT_IN_PIN,
                        "findings": [*answer.findings, *findings],
                        "next_lines": [
                            "Remove or restore every path named above, then hand off again."
                        ],
                    }
                )
            )
            return await self._recorded(request, review)
        title = manifest.forge.title if manifest.forge is not None else None
        accepted = answer.model_copy(
            update={
                "next_lines": [
                    "Accepted. Mandate commits your files with its forge App, closes this issue "
                    "and opens the next step. End your turn now; do not finish this issue."
                ]
            }
        )
        review = HandoffReview(
            answer=accepted,
            outcome=outcome,
            next_node=target,
            plan=plan,
            title=title,
        )
        # The step's work is handed off: its watchdog ends now, not as the step goes done, so it
        # cannot review the seconds between the agent's turn ending and Mandate closing the step.
        if await self._paperclip.watchdog(step.issue_id) is not None:
            await self._paperclip.remove_watchdog(step.issue_id)
        return await self._recorded(request, review)

    async def desk(self, request: HandoffReviewRequest) -> Desk:
        initiative = request.initiative
        token = await self._github.client(GitHubAppRoleType.READ).token()
        return await self._desks.prepare(
            initiative.programme,
            initiative.owner,
            initiative.meta_repo,
            initiative.initiative,
            initiative.base_branch,
            token,
        )

    @staticmethod
    def _refused(
        request: HandoffReviewRequest, refusal: HandoffRefusalType, code: str, message: str
    ) -> HandoffReview:
        return HandoffReview(
            answer=HandoffAnswer(
                status=HandoffStatusType.REFUSED,
                refusal=refusal,
                initiative=request.call.initiative,
                step=request.call.step,
                findings=[Finding(code=code, message=message[:500])],
            )
        )

    async def _recorded(
        self, request: HandoffReviewRequest, review: HandoffReview
    ) -> HandoffReview:
        accepted = review.answer.status is HandoffStatusType.ACCEPTED
        payload: dict[str, JsonValue] = {
            "step_issue_id": request.step.issue_id,
            "caller": request.call.agent_id,
            "caller_issue": request.call.issue_id,
            "run": request.call.run_id,
            "handoff_path": request.call.handoff_path,
            "status": review.answer.status.value,
            "refusal": review.answer.refusal.value if review.answer.refusal else None,
            "findings": [f.code for f in review.answer.findings],
            "outcome": review.outcome,
            "next_node": review.next_node,
            "written": list(review.plan.written) if review.plan else [],
            "deleted": list(review.plan.deleted) if review.plan else [],
        }
        await self._recorder.record(
            request.initiative,
            request.tree,
            LedgerEntryType.HANDOFF_ACCEPTED if accepted else LedgerEntryType.HANDOFF_REFUSED,
            f"handoff-{request.sequence}",
            request.call.agent_id or "unknown",
            payload,
            step=request.step.node,
            attempt=request.step.round,
        )
        asking = await self._paperclip.issue(request.step.issue_id)
        root = await self._paperclip.issue(request.tree.root.issue_id)
        await self._asks.record_answers(request.initiative.initiative, asking, root)
        return review
