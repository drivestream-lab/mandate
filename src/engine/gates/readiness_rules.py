"""Pure rules for which work item the PRD gate asks readiness about. No IO.

The walking skeleton's work item has no readiness stage and is exempt from it; every other work
item is a real initiative whose PRD gate needs a finished readiness stage. Which item is the
skeleton is decided by trusted deployed configuration alone (a programme, a work item and a PRD
pull request) and then recorded in the ledger, bound to the work item's pinned digest and that
pull request. A filed item cannot name itself the skeleton, and a name inside it means nothing.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from src.models.gate_models import PullRequestRef
from src.models.skeleton_models import TrustedSkeleton

SKELETON_ROLE = "walking-skeleton"
"""The ledger role of the records that name a programme's walking skeleton work item."""
SKELETON_REFUSED_ROLE = "walking-skeleton-refused"
WORK_ITEM_EVIDENCE = "work-item"
DIGEST_EVIDENCE = "work-item-digest"
PRD_PULL_EVIDENCE = "prd-pull"


class ReadinessChoiceType(StrEnum):
    """What the PRD gate is given for a work item."""

    EXEMPTION = "exemption"
    REQUIREMENT = "requirement"
    NOT_WIRED = "not_wired"


def readiness_choice(is_skeleton: bool, readiness_wired: bool) -> ReadinessChoiceType:
    """The walking skeleton gets its named exemption. Any other item gets the requirement that its
    readiness stage finished, or nothing at all (so the gate fails) where none is wired."""
    if is_skeleton:
        return ReadinessChoiceType.EXEMPTION
    return ReadinessChoiceType.REQUIREMENT if readiness_wired else ReadinessChoiceType.NOT_WIRED


@dataclass(frozen=True)
class SkeletonBinding:
    """What a skeleton record binds: the work item, its pinned digest and its PRD pull request."""

    work_item_id: str
    digest: str
    prd_pull: str


def readiness_key(ref: PullRequestRef) -> str:
    """How the gate check names a pull request when it looks up the work item it belongs to."""
    return f"{ref.repo}#{ref.number}"


def binding_evidence(binding: SkeletonBinding) -> tuple[tuple[str, str], ...]:
    """The (kind, reference) pairs a skeleton record carries."""
    return (
        (WORK_ITEM_EVIDENCE, binding.work_item_id),
        (DIGEST_EVIDENCE, binding.digest),
        (PRD_PULL_EVIDENCE, binding.prd_pull),
    )


def binding_from(pairs: Iterable[tuple[str, str]]) -> SkeletonBinding | None:
    """The binding in a record's evidence, or None unless each of the three is there exactly once."""
    found: dict[str, list[str]] = {
        WORK_ITEM_EVIDENCE: [],
        DIGEST_EVIDENCE: [],
        PRD_PULL_EVIDENCE: [],
    }
    for kind, reference in pairs:
        if kind in found:
            found[kind].append(reference)
    if any(len(values) != 1 for values in found.values()):
        return None
    return SkeletonBinding(
        found[WORK_ITEM_EVIDENCE][0], found[DIGEST_EVIDENCE][0], found[PRD_PULL_EVIDENCE][0]
    )


def is_trusted_skeleton(
    configured: Sequence[TrustedSkeleton],
    programme: str | None,
    work_item_id: UUID,
    prd_pull: PullRequestRef,
) -> bool:
    """True only if deployed configuration names exactly this work item and PRD pull request as
    the programme's skeleton. An item with no programme is never the skeleton."""
    if programme is None:
        return False
    return any(
        entry.programme == programme
        and entry.work_item_id == work_item_id
        and entry.prd_pull == prd_pull
        for entry in configured
    )


def is_walking_skeleton(
    recorded: SkeletonBinding | None, work_item_id: str, digest: str, prd_pull: str
) -> bool:
    """True only for the work item the programme's first record names, at the digest and PRD pull
    request the record bound. Anything else about the item changing ends the exemption."""
    return recorded == SkeletonBinding(work_item_id, digest, prd_pull)
