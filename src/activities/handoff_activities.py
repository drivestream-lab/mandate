"""Activities for handoff: thin adapters over business services (ADR-001)."""

from injector import inject
from temporalio import activity
from temporalio.exceptions import ApplicationError

from src.business_services.handoff.authorise_service import AuthoriseService
from src.business_services.handoff.handoff_review_service import HandoffReviewService
from src.business_services.handoff.step_check_service import StepCheckService
from src.business_services.handoff.step_commit_service import StepCommitError, StepCommitService
from src.models.desk_models import CheckRun
from src.models.handoff_models import (
    AuthorisationRecord,
    FinishStepRequest,
    HandoffReview,
    HandoffReviewRequest,
    PullRequestRef,
    PullRequestRequest,
    StepCommit,
    StepCommitRequest,
)
from src.models.workflow_models import ActivityNameType, StepCheckRequest


class HandoffActivities:
    @inject
    def __init__(
        self,
        checks: StepCheckService,
        reviews: HandoffReviewService,
        commits: StepCommitService,
        authorisations: AuthoriseService,
    ) -> None:
        self._checks = checks
        self._reviews = reviews
        self._commits = commits
        self._authorisations = authorisations

    @activity.defn(name=ActivityNameType.RUN_STEP_CHECK.value)
    async def run_step_check(self, request: StepCheckRequest) -> CheckRun:
        return await self._checks.check(request)

    @activity.defn(name=ActivityNameType.REVIEW_HANDOFF.value)
    async def review_handoff(self, request: HandoffReviewRequest) -> HandoffReview:
        return await self._reviews.review(request)

    @activity.defn(name=ActivityNameType.COMMIT_STEP.value)
    async def commit_step(self, request: StepCommitRequest) -> StepCommit:
        try:
            return await self._commits.commit(request)
        except StepCommitError as error:
            raise ApplicationError(str(error), type="StepCommit", non_retryable=True) from error

    @activity.defn(name=ActivityNameType.FINISH_STEP.value)
    async def finish_step(self, request: FinishStepRequest) -> None:
        await self._commits.finish(request)

    @activity.defn(name=ActivityNameType.RECORD_AUTHORISATION.value)
    async def record_authorisation(self, record: AuthorisationRecord) -> None:
        await self._authorisations.record(record)

    @activity.defn(name=ActivityNameType.OPEN_PULL_REQUEST.value)
    async def open_pull_request(self, request: PullRequestRequest) -> PullRequestRef:
        return await self._authorisations.open_pull_request(request)
