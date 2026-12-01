"""Pure rules for which work item the PRD gate asks readiness about. No IO.

The walking skeleton's work item has no readiness stage and is exempt from it; every other work
item is a real initiative whose PRD gate needs a finished readiness stage. Which item is the
skeleton is a fact of the ledger: the first work item that intake recorded as created for the
programme. A name in the work item proves nothing. The key of a pull request is the one the gate
check looks the work item up by.
"""

from collections.abc import Sequence

from src.models.gate_models import PullRequestRef

INTAKE_ROLE = "outline-intake"
"""The role intake's records are kept under, followed by the programme's slug."""
CREATED_CHOICE = "created"
WORK_ITEM_EVIDENCE = "work-item"


def intake_section(slug: str) -> str:
    """The ledger role under which intake records the outlines of one programme."""
    return f"{INTAKE_ROLE} {slug}"


def is_walking_skeleton(created_work_items: Sequence[str], work_item_id: str) -> bool:
    """True only for the first work item intake created for the programme (oldest record first)."""
    return bool(created_work_items) and created_work_items[0] == work_item_id


def readiness_key(ref: PullRequestRef) -> str:
    """How the gate check names a pull request when it looks up the work item it belongs to."""
    return f"{ref.repo}#{ref.number}"
