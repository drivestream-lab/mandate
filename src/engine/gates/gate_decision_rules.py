"""What mandate/gate-decision posts, decided from plain values. Pure: no IO, no clock.

The check reads GitHub, the pin's scripts and the ledger; this module only judges what it read.
Every fault maps to failure, and a commit that heads another open pull request into a governed
branch cannot be signed once for both.
"""

from collections.abc import Sequence

from src.models.gate_models import PullRequestRef
from src.models.signoff_models import GateDecisionOutcome, GateDecisionStateType, OpenPull

PAGE_SIZE = 100
NO_SINGLE_GATE = "no single gate for this pull request"


def next_page(page: int, batch_size: int) -> int | None:
    """The next page to ask GitHub for, or None once a short page shows the list has ended."""
    return page + 1 if batch_size >= PAGE_SIZE else None


def sharing_pulls(
    candidates: Sequence[OpenPull], head_sha: str, own: PullRequestRef, governed: frozenset[str]
) -> tuple[OpenPull, ...]:
    """Other open pull requests into a governed branch whose head is exactly this commit."""
    return tuple(
        pull
        for pull in candidates
        if pull.head_sha == head_sha and pull.ref != own and pull.base_ref in governed
    )


def failure(head_sha: str, reason: str) -> GateDecisionOutcome:
    return GateDecisionOutcome(
        state=GateDecisionStateType.FAILURE, head_sha=head_sha, reason=reason, signer=None
    )


def failure_after_fault(head_sha: str, error_name: str) -> GateDecisionOutcome:
    """Any fault once the head is known: fail on that head, naming the kind of fault."""
    return failure(head_sha, f"the gate could not be read or judged ({error_name})")


def sharing_reason(sharing: Sequence[OpenPull]) -> str:
    """Why a commit that heads several pull requests cannot be signed once."""
    numbers = ", ".join(f"#{pull.ref.number}" for pull in sharing)
    return f"this commit is also the head of {numbers}, so one signoff cannot cover both"


def withdrawal_after_fault(posted: GateDecisionOutcome, error_name: str) -> GateDecisionOutcome:
    """Failure replacing a success when the second read itself failed."""
    return failure(
        posted.head_sha, f"the gate no longer holds: it could not be read again ({error_name})"
    )
