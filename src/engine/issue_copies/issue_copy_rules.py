"""Pure rules for the GitHub issue copy of a work item.

No IO. The copy is found by a hidden marker that carries `{initiative}/{id}`, never by title. What
the issue shows (title, body, labels, open or closed) is derived from the work item and the pinned
contract alone, so a sync overwrites whatever GitHub holds. Labels are the v3 ones the contract
derives: a kind, attributes, a gate and hold; nothing else is ever applied.
"""

from src.models.contract_models import DeliveryContract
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


def marker(key: str) -> str:
    """The hidden line that identifies the copy of one work item."""
    return f"{MARKER_PREFIX}{key}{MARKER_SUFFIX}"


def carries_marker(body: str, key: str) -> bool:
    """Whether the body's first line is this item's marker, exactly."""
    return body.split("\n", 1)[0].strip() == marker(key)


def labels_for(item: IssueCopyItem, contract: DeliveryContract) -> frozenset[str]:
    """The v3 labels the contract derives for the item; anything it does not name is refused."""
    derived = contract.derived_labels
    if item.kind not in contract.kinds:
        raise IssueCopyRefusedError(f"{item.kind} is not a kind of the pinned contract")
    unknown = [a for a in item.attributes if a not in contract.attributes]
    if unknown:
        raise IssueCopyRefusedError(f"not attributes of the pinned contract: {', '.join(unknown)}")
    if item.gate is not None and item.gate not in derived.gates:
        raise IssueCopyRefusedError(f"{item.gate} is not a gate label of the pinned contract")
    labels = {f"{derived.kind_prefix}{item.kind}"}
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
