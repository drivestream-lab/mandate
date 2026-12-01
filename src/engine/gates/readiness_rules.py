"""Pure rules for which work item the PRD gate asks readiness about. No IO.

The walking skeleton's work item has no readiness stage and is exempt from it; every other work
item is a real initiative whose PRD gate needs a finished readiness stage. Which item is the
skeleton is a fact of the ledger: one record per programme, role `walking-skeleton`, naming the
work item. A name inside the work item proves nothing. The key of a pull request is the one the
gate check looks the work item up by.
"""

from src.models.gate_models import PullRequestRef

SKELETON_ROLE = "walking-skeleton"
"""The ledger role of the record that names a programme's walking skeleton work item."""
SKELETON_REFUSED_ROLE = "walking-skeleton-refused"
SKELETON_INITIATIVE = "INIT-SKELETON"
"""The initiative name a skeleton item is filed under. It only makes the runner try to register
the item; the exemption comes from the ledger record alone."""
UNSCOPED_PROGRAMME = "unscoped"
"""The programme key of a skeleton item filed with no programme."""
WORK_ITEM_EVIDENCE = "work-item"


def skeleton_programme(slug: str | None) -> str:
    """The key the programme's single skeleton record is kept under."""
    return slug if slug else UNSCOPED_PROGRAMME


def is_walking_skeleton(registered: str | None, work_item_id: str) -> bool:
    """True only for the work item the programme's skeleton record names."""
    return registered is not None and registered == work_item_id


def readiness_key(ref: PullRequestRef) -> str:
    """How the gate check names a pull request when it looks up the work item it belongs to."""
    return f"{ref.repo}#{ref.number}"
