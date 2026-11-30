"""Opens a gate: gets the deciding role's call, seals it with the gate state, then posts the brief.

Order matters. The call is hashed into the ledger and committed together with the gate row
before anything is posted, so the pull request never shows a gate whose call is not sealed.
A sealing failure (an orphan ledger head included) rolls the transaction back and nothing is
posted. The brief is measured first, so one too long to post never reaches the role or the
ledger. The brief is rendered from the gate's content; at intent and design gates the call
is not an input to the text at all.
"""

from typing import Protocol
from uuid import UUID

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.gates.outside_content_service import OutsideContentService
from src.business_services.gates.sealed_call_service import (
    DecidingRoleCallSource,
    SealedCallService,
)
from src.database.postgres.repository.gates.gate_repository import GateRepository
from src.engine.gates.brief import render_brief
from src.engine.gates.untrusted_rules import MAX_BRIEF_CHARS
from src.exceptions.app_exceptions import BaseAppException
from src.infra_services.postgres_service import PostgresService
from src.models.gate_models import GateBrief, OpenedGate, OutsideContentRequest, PullRequestRef
from src.models.kernel_models import VersionStamp


class BriefPoster(Protocol):
    """Posts a brief on a gate's pull request."""

    async def post_brief(self, pull_request: PullRequestRef, body: str) -> None: ...


class BriefTooLargeError(BaseAppException):
    """The brief, before any call, is too long to post; nothing was asked for or sealed."""

    def __init__(self, length: int) -> None:
        super().__init__(
            code="BRIEF_TOO_LARGE",
            message=f"the brief is {length} characters, over the {MAX_BRIEF_CHARS} allowed",
            status_code=422,
        )


class OutsideContentUnavailableError(BaseAppException):
    """Outside content was asked for but this service has no way to read it."""

    def __init__(self) -> None:
        super().__init__(
            code="OUTSIDE_CONTENT_UNAVAILABLE",
            message="outside content cannot be read here, so the gate is not opened",
            status_code=500,
        )


class GateOpeningService(BaseBusinessService):
    """Opens gates with a sealed call and a posted brief."""

    @inject
    def __init__(
        self,
        postgres_service: PostgresService,
        gates: GateRepository,
        sealed_calls: SealedCallService,
        outside_content: OutsideContentService | None = None,
    ) -> None:
        super().__init__()
        self._outside_content = outside_content
        self._postgres = postgres_service
        self._gates = gates
        self._sealed_calls = sealed_calls

    async def open_gate(
        self,
        work_item_id: UUID,
        brief: GateBrief,
        pull_request: PullRequestRef,
        source: DecidingRoleCallSource,
        poster: BriefPoster,
        stamp: VersionStamp,
        outside: OutsideContentRequest | None = None,
    ) -> OpenedGate:
        """Seal the call (or its absence) with the gate row, commit, then post the brief.

        With `outside`, the issue text, comments and changed code it names are read from GitHub
        first and the ones a non-role account wrote join the brief, marked. A request that
        cannot be read stops the gate before anything is asked or sealed."""
        if outside is not None:
            if self._outside_content is None:
                raise OutsideContentUnavailableError()
            found = await self._outside_content.collect(outside)
            brief = brief.model_copy(update={"untrusted": brief.untrusted + found})
        size = len(render_brief(brief, None))
        if size > MAX_BRIEF_CHARS:
            raise BriefTooLargeError(size)
        call = await self._sealed_calls.obtain_call(source, brief)
        async with self._postgres.transaction() as session:
            gate_id = await self._gates.open_gate(session, work_item_id, brief.gate_class.value)
            sealed = await self._sealed_calls.seal_in(session, gate_id, brief.head_sha, call, stamp)
        body = render_brief(brief, call)
        await poster.post_brief(pull_request, body)
        return OpenedGate(gate_id=gate_id, sealed=sealed, brief_body=body)
