"""Posts the required check mandate/gate-decision on a pull request's head (design
w2-r6b-gate-wiring 3.1, w2-rc7-agent-org 5.5).

The check passes only when `gate_decision_verdict` over the pin has no failed condition, the
commit is not the head of another open pull request into a governed branch, and exactly one gate
fits the pull request. Once the head is known, any fault posts failure on that head. After a
success the facts are read again and a success that no longer holds is withdrawn. The check never
writes to GitHub except its own status, and the ledger only records each evaluation. What to post
is decided by the pure rules in src/engine/gates; this service reads and posts.

recheck_open_gates runs the same evaluation over every open pull request into a governed branch,
so a retarget, a reopened pull request or a shared head is answered without waiting for events.
"""

from typing import Protocol

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.gates.gate_facts_reader import GateFactsReader, GateGitHubClient
from src.business_services.gates.gate_item_service import GateItem, GateItemService
from src.business_services.ledger.ledger_append_service import LedgerAppendService
from src.engine.gates.gate_decision_rules import (
    NO_SINGLE_GATE,
    failure,
    failure_after_fault,
    sharing_pulls,
    sharing_reason,
    withdrawal_after_fault,
)
from src.engine.gates.gate_sign_rules import cap_reason
from src.engine.gates.merge_gate_rules import (
    gate_decision_verdict,
    governed_branches,
    merge_gate_decider,
    merge_roles,
)
from src.exceptions.app_exceptions import BaseAppException
from src.logging import get_logger
from src.models.gate_models import PullRequestRef
from src.models.gate_sign_models import GateStep, GateStepType
from src.models.kernel_models import VersionStamp
from src.models.merge_gate_models import GateDecisionFacts
from src.models.signoff_models import (
    GateDecisionOutcome,
    GateDecisionStateType,
    OpenPull,
)

logger = get_logger()


class GitHubGateClient(GateGitHubClient, Protocol):
    """What the check needs from GitHub."""

    async def read_head_sha(self, ref: PullRequestRef) -> str: ...

    async def list_open_pulls(self, repo: str, base: str) -> tuple[OpenPull, ...]: ...

    async def post_gate_decision(
        self, repo: str, head_sha: str, state: GateDecisionStateType, description: str
    ) -> None: ...


class GateUnreadableError(BaseAppException):
    """The pull request could not be read at all, so no head exists to post a failure on."""

    def __init__(self, ref: PullRequestRef) -> None:
        super().__init__(
            code="GATE_PULL_REQUEST_UNREADABLE",
            message=f"{ref.repo}#{ref.number} could not be read; escalate",
            status_code=502,
        )


class GateDecisionCheckService(BaseBusinessService):
    """Evaluates the gate of a pull request and posts the result."""

    @inject
    def __init__(
        self, reader: GateFactsReader, ledger: LedgerAppendService, items: GateItemService
    ) -> None:
        super().__init__()
        self._reader = reader
        self._ledger = ledger
        self._items = items

    async def evaluate_and_post(
        self, github: GitHubGateClient, ref: PullRequestRef, stamp: VersionStamp
    ) -> GateDecisionOutcome:
        """Decide pass or fail by the verdict, record the evaluation, post on the head."""
        try:
            head = await github.read_head_sha(ref)
        except Exception as error:
            logger.error("pull request unreadable", repo=ref.repo, number=ref.number)
            raise GateUnreadableError(ref) from error
        try:
            outcome = await self._decide(github, ref, stamp)
        except Exception as error:  # any fault once the head is known fails the check
            return await self._post(github, ref, failure_after_fault(head, type(error).__name__))
        posted = await self._post(github, ref, outcome)
        if posted.state is not GateDecisionStateType.SUCCESS:
            return posted
        return await self._confirm_still_holds(github, ref, posted, stamp)

    async def _facts(
        self, github: GitHubGateClient, ref: PullRequestRef, item: GateItem
    ) -> GateDecisionFacts:
        steps = await self._ledger.gate_steps(ref.repo, ref.number, item.gate)
        return await self._reader.read(
            github, item.pin, ref, item.gate, item.state.initiative_id,
            roles[0] if (roles := merge_roles(item.pin.contract, item.gate)) else "", steps,
        )  # fmt: skip

    async def _decide(
        self, github: GitHubGateClient, ref: PullRequestRef, stamp: VersionStamp
    ) -> GateDecisionOutcome:
        snapshot = await github.read_pull_request(ref)
        head = snapshot.head_sha
        item = await self._items.for_pull(ref, snapshot.head_ref, snapshot.base_ref)
        if item is None:
            return failure(head, NO_SINGLE_GATE)
        candidates: list[OpenPull] = []
        governed = governed_branches(item.pin.contract)
        for branch in sorted(governed):
            candidates += await github.list_open_pulls(ref.repo, branch)
        sharing = sharing_pulls(candidates, head, ref, governed)
        if sharing:
            return failure(head, sharing_reason(sharing))
        facts = await self._facts(github, ref, item)
        verdict = gate_decision_verdict(item.pin, facts)
        reasons = [f"{f.condition.value}: {f.reason}" for f in verdict.failures]
        await self._ledger.append_gate_step(
            GateStep(
                repo=ref.repo, pull_request=ref.number, gate=item.gate,
                step=GateStepType.EVALUATED, head=head, epoch=0, once_key=None,
                detail="passed" if verdict.passed else "\n".join(reasons),
            ),
            stamp,
        )  # fmt: skip
        if not verdict.passed:
            return failure(head, cap_reason(reasons))
        return GateDecisionOutcome(
            state=GateDecisionStateType.SUCCESS,
            head_sha=head,
            reason=f"{item.gate} signed by {merge_gate_decider(item.pin.contract, item.gate)}",
            signer=facts.gate_app,
        )

    async def _confirm_still_holds(
        self,
        github: GitHubGateClient,
        ref: PullRequestRef,
        posted: GateDecisionOutcome,
        stamp: VersionStamp,
    ) -> GateDecisionOutcome:
        """Read the gate again after posting success; withdraw the success if it no longer holds."""
        try:
            again = await self._decide(github, ref, stamp)
            if again.state is GateDecisionStateType.SUCCESS and again.head_sha == posted.head_sha:
                return posted
            withdrawal = failure(posted.head_sha, f"the gate no longer holds: {again.reason}")
        except Exception as error:
            withdrawal = withdrawal_after_fault(posted, type(error).__name__)
        return await self._post(github, ref, withdrawal)

    async def _post(
        self, github: GitHubGateClient, ref: PullRequestRef, outcome: GateDecisionOutcome
    ) -> GateDecisionOutcome:
        await github.post_gate_decision(ref.repo, outcome.head_sha, outcome.state, outcome.reason)
        return outcome
