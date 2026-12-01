"""Pure rules for the GitHub issue copy of a work item.

No IO. The copy is found by a hidden marker that carries `{initiative}/{id}`, never by title. What
the issue shows (title, body, labels, open or closed) is derived from the work item and the pinned
contract alone, so a sync overwrites whatever GitHub holds. Labels are the v3 ones the contract
derives: a kind, attributes, a gate and hold; nothing else is ever applied.
"""

from collections.abc import Collection
from datetime import datetime, timedelta

from src.models.contract_models import DeliveryContract, WorkflowNodeType
from src.models.issue_copy_models import (
    IssueCopyItem,
    IssueSnapshot,
    IssueStateType,
    IssueWrite,
)

MARKER_PREFIX = "<!-- mandate-issue-copy: "
MARKER_SUFFIX = " -->"
_CLOSED = frozenset({IssueStateType.DONE, IssueStateType.STOPPED})


class IssueCopyRefusedError(ValueError):
    """The copy cannot be written; the message is the cause."""


class IssueCopyPendingError(IssueCopyRefusedError):
    """A create may be in flight or may have been lost; try again after the window."""


def state_for_node(node_type: WorkflowNodeType) -> IssueStateType:
    """The state a work item shows while it is at a node of this type: a skill or an external
    action is in progress, a gate is in review, and a stop node is the end of the workflow."""
    if node_type is WorkflowNodeType.GATE:
        return IssueStateType.IN_REVIEW
    if node_type is WorkflowNodeType.STOP:
        return IssueStateType.DONE
    return IssueStateType.IN_PROGRESS


def require_app_author(issue: IssueSnapshot, app_login: str) -> None:
    """An issue Mandate writes to is one Mandate's App wrote; anyone else's is never touched."""
    if issue.author != app_login:
        raise IssueCopyRefusedError(
            f"#{issue.number} was written by {issue.author}, not by Mandate's App"
        )


def choose_copy(
    candidates: Collection[IssueSnapshot], key: str, app_login: str
) -> IssueSnapshot | None:
    """The one issue Mandate's App wrote that opens with this item's marker. Text from any other
    account, or opening with another item's marker, is not a copy whatever it says; more than
    one match stops the sync."""
    matches = [
        issue
        for issue in candidates
        if issue.author == app_login and carries_marker(issue.body, key)
    ]
    if len(matches) > 1:
        numbers = ", ".join(f"#{issue.number}" for issue in matches)
        raise IssueCopyRefusedError(f"{key} has more than one issue: {numbers}")
    return matches[0] if matches else None


def pending_is_recent(decided_at: datetime, now: datetime, window: timedelta) -> bool:
    """Whether a create recorded as pending may still be in flight or not yet listed."""
    return now - decided_at < window


def marker(key: str) -> str:
    """The hidden line that identifies the copy of one work item."""
    return f"{MARKER_PREFIX}{key}{MARKER_SUFFIX}"


def carries_marker(body: str, key: str) -> bool:
    """Whether the body's first line is this item's marker, exactly."""
    return body.split("\n", 1)[0].strip() == marker(key)


def labels_for(item: IssueCopyItem, contract: DeliveryContract) -> frozenset[str]:
    """The v3 labels the contract derives for the item; anything it does not name is refused."""
    derived = contract.derived_labels
    if item.kind is not None and item.kind not in contract.kinds:
        raise IssueCopyRefusedError(f"{item.kind} is not a kind of the pinned contract")
    unknown = [a for a in item.attributes if a not in contract.attributes]
    if unknown:
        raise IssueCopyRefusedError(f"not attributes of the pinned contract: {', '.join(unknown)}")
    if item.gate is not None and item.gate not in derived.gates:
        raise IssueCopyRefusedError(f"{item.gate} is not a gate label of the pinned contract")
    labels = set[str]()
    if item.kind is not None:
        labels.add(f"{derived.kind_prefix}{item.kind}")
    labels |= {f"{derived.attr_prefix}{a}" for a in item.attributes}
    if item.gate is not None:
        labels.add(item.gate)
    if item.hold:
        labels.add(derived.hold)
    return frozenset(labels)


def body_for(item: IssueCopyItem, contract_ref: str) -> str:
    """The issue body: the marker first, then the derived state and a plain statement of the rule."""
    return "\n".join(
        (
            marker(item.key),
            f"Work item: {item.key}",
            f"State: {item.state.value}",
            f"Contract: {contract_ref}",
            "",
            "This issue is a one-way copy of a Mandate work item. Editing it changes nothing in "
            "Mandate, and the next sync puts back what Mandate shows.",
        )
    )


def wanted(item: IssueCopyItem, contract: DeliveryContract) -> IssueWrite:
    """What the issue should say for this item."""
    return IssueWrite(
        title=item.title,
        body=body_for(item, contract.reference),
        labels=labels_for(item, contract),
        open=item.state not in _CLOSED,
    )


def differs(current: IssueSnapshot, target: IssueWrite) -> bool:
    """Whether GitHub holds something other than what Mandate shows."""
    return (
        current.title != target.title
        or current.body != target.body
        or current.labels != target.labels
        or current.open != target.open
    )
