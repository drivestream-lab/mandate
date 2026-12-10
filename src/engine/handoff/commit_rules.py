"""What the forge may commit after an accepted handoff (HND-03, ADR-007): the paths come from the
pin only. Pure.

A step may write the artifacts it produces (workflow.yaml `produces`, each by the contract's path
template) and the paths its manifest names as includable when they are the contract's artifacts
of this initiative. It may delete only an artifact the contract lets go (`drop-at`). Any other
change on the desk is refused before the handoff is accepted, so an accepted handoff always
commits.
"""

from src.engine.pin.pin_routes import artifact_path, node, path_matches
from src.models.desk_models import DeskChanges
from src.models.handoff_models import CommitPlan
from src.models.pin_models import ArtifactPath, Pin


def _contract_paths(pin: Pin, initiative: str) -> list[ArtifactPath]:
    return [artifact_path(pin, name, initiative) for name in sorted(pin.contract.artifacts)]


def _droppable_paths(pin: Pin, initiative: str) -> list[ArtifactPath]:
    return [
        artifact_path(pin, name, initiative)
        for name, artifact in sorted(pin.contract.artifacts.items())
        if artifact.drop_at is not None
    ]


def commit_plan(
    pin: Pin,
    node_id: str,
    initiative: str,
    changes: DeskChanges,
    includable: tuple[str, ...] = (),
) -> CommitPlan:
    """The commit for the desk's changes, with every path the pin does not allow refused."""
    produced = [artifact_path(pin, name, initiative) for name in node(pin, node_id).produces]
    contract = _contract_paths(pin, initiative)
    extra = [p for p in includable if any(path_matches(template, p) for template in contract)]
    written: list[str] = []
    refused: list[str] = []
    for path in changes.written:
        if any(path_matches(template, path) for template in produced) or path in extra:
            written.append(path)
        else:
            refused.append(path)
    droppable = _droppable_paths(pin, initiative)
    deleted: list[str] = []
    for path in changes.deleted:
        if any(path_matches(template, path) for template in droppable):
            deleted.append(path)
        else:
            refused.append(path)
    return CommitPlan(
        written=tuple(written), deleted=tuple(deleted), refused=tuple(sorted(refused))
    )


def commit_message(initiative: str, node_id: str, round_number: int, authoriser: str) -> str:
    return "\n".join(
        [
            f"{initiative}: {node_id}, round {round_number}",
            "",
            f"Committed by Mandate's forge App after the accepted handoff of {node_id}.",
            f"Handed off by: {authoriser}",
        ]
    )
