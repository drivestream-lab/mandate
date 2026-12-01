"""Pure rules for which work item the PRD gate asks readiness about. No IO.

The walking skeleton's work item has no readiness stage and is exempt from it by name; every
other work item is a real initiative whose PRD gate needs a finished readiness stage. The key of
a pull request is the one the gate check looks the work item up by.
"""

from src.models.gate_models import PullRequestRef

SKELETON_INITIATIVE = "INIT-SKELETON"
"""The initiative of the walking skeleton's work item."""


def is_skeleton_initiative(initiative: str) -> bool:
    """True only for the walking skeleton's initiative; anything else is a real initiative."""
    return initiative == SKELETON_INITIATIVE


def readiness_key(ref: PullRequestRef) -> str:
    """How the gate check names a pull request when it looks up the work item it belongs to."""
    return f"{ref.repo}#{ref.number}"
