"""Pure rules for comparing Paperclip's assignments with the ledger and for spotting a stall.

An issue Mandate filed names its work item, node and visit in its description, which only says
where to look in the ledger. The ledger holds, for each such step, the agent Mandate assigned it
to and the Paperclip issue it did that on. An assignment is explained only when the ledger
records that issue and that agent for the step, and Mandate's own agent made the change in
Paperclip. Mandate compares typed facts and judges nothing more.
"""

import re
from datetime import datetime

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

from src.models.assignment_watch_models import AssignmentChange, RecordedAssignment, StallPolicy
from src.models.paperclip_models import (
    IssueStatusType,
    PaperclipActivity,
    PaperclipIssue,
    PaperclipRunRecord,
)

_STEP_LINES = re.compile(
    r"^Work item: (?P<item>[0-9a-f-]{36})\nStep: (?P<node>\S+) visit (?P<visit>\d+) ", re.MULTILINE
)
LISTED_DESCRIPTION_CHARS = 1200
"""How much of an issue's description the pinned Paperclip's company issue list returns (seen on
the probe, 7 Dec 2026: every listed description stops at 1200 characters). The step lines must
fall inside it, or a listed step issue cannot be told apart from any other."""
_ENDED = frozenset({IssueStatusType.DONE, IssueStatusType.CANCELLED})


def step_lines(work_item_id: str, node: str, visit: int, role: str) -> str:
    """The two lines that say which step an issue is (what `step_of` reads)."""
    return f"Work item: {work_item_id}\nStep: {node} visit {visit} (role {role})\n"


TURN_END_RULE = (
    "HOW TO END EVERY TURN: never end a turn with plain chat text only; Paperclip fails a turn "
    "that does. To ask a question, post it as a comment on this issue, then call the Paperclip "
    "block tool (`paperclip_block`). When this step's work is done, call the Paperclip finish "
    "tool (`paperclip_finish`)."
)
"""What every member-facing text of Mandate tells the member about ending a turn (seen on the
probe, 8 Dec 2026: a turn that stopped in chat ended as a failed run with no result)."""


def step_description(instructions: str, work_item_id: str, node: str, visit: int, role: str) -> str:
    """A step issue's description: the task's first line (the invocation), then the step lines, so
    they stay inside what the issue list returns, then the rest of the instructions and the rule
    for ending a turn."""
    first, _, rest = instructions.partition("\n")
    head = f"{first}\n\n{step_lines(work_item_id, node, visit, role)}"
    body = f"{rest.strip()}\n\n{TURN_END_RULE}" if rest.strip() else TURN_END_RULE
    return f"{head}\n---\n{body}\n"


_ASSIGNING_ACTIONS = frozenset({"issue.created", "issue.updated"})


class _Moved(BaseModel):
    model_config = ConfigDict(extra="ignore")

    to: str | int | None = None


class _Details(BaseModel):
    """The parts of an activity entry's details that say who an issue was assigned to."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True, alias_generator=to_camel)

    changes: dict[str, _Moved] = {}
    assignee_agent_id: str | None = None


def step_of(issue: PaperclipIssue) -> str | None:
    """The ledger target (`work item:node:visit`) the issue's description names, or None."""
    found = _STEP_LINES.search(issue.description or "")
    if found is None:
        return None
    return f"{found['item']}:{found['node']}:{found['visit']}"


def assignment_changes(activity: list[PaperclipActivity]) -> list[AssignmentChange]:
    """Every entry that set an assignee, oldest first: who set it and to which agent."""
    changes: list[AssignmentChange] = []
    for entry in sorted(activity, key=lambda item: item.created_at):
        if entry.action not in _ASSIGNING_ACTIONS:
            continue
        details = _Details.model_validate(entry.details)
        target = details.assignee_agent_id
        if "assigneeAgentId" in details.changes:
            moved = details.changes["assigneeAgentId"].to
            target = moved if isinstance(moved, str) else None
        elif entry.action != "issue.created":
            continue
        if target is not None:
            changes.append(
                AssignmentChange(
                    id=entry.id,
                    agent_id=target,
                    actor_type=entry.actor_type,
                    actor_id=entry.actor_id,
                )
            )
    return changes


def unexplained_cause(
    issue_id: str,
    change: AssignmentChange,
    step: str | None,
    recorded: list[RecordedAssignment],
    own_agent: str,
) -> str | None:
    """Why this assignment is not explained by the ledger, or None when it is."""
    if (change.actor_type, change.actor_id) != ("agent", own_agent):
        return f"{change.agent_id} was assigned by {change.actor_type} {change.actor_id}, not by Mandate"
    if step is None:
        return "the issue is not one of Mandate's steps (no work item and step in its description)"
    if not recorded:
        return f"the ledger has no assignment for {step}"
    if not any(r.agent_id == change.agent_id and r.issue_id == issue_id for r in recorded):
        return (
            f"the ledger did not assign {step} to {change.agent_id} on issue {issue_id} "
            f"(it records {', '.join(sorted({f'{r.agent_id} on {r.issue_id}' for r in recorded}))})"
        )
    return None


def current_assignee_cause(issue: PaperclipIssue, changes: list[AssignmentChange]) -> str | None:
    """Why the issue's assignee now is not the one its last assigning entry set, or None. An
    assignee that no recognised entry set (another action, or an entry without an assignee) is
    never explained."""
    if issue.assignee_agent_id is None:
        return None
    if not changes:
        return f"Paperclip shows no entry that assigned {issue.assignee_agent_id}"
    last = changes[-1]
    if last.agent_id != issue.assignee_agent_id:
        return (
            f"the issue is assigned to {issue.assignee_agent_id} but its last assigning entry "
            f"{last.id} set {last.agent_id}"
        )
    return None


def is_stalled(
    issue: PaperclipIssue,
    recorded: RecordedAssignment,
    runs: list[PaperclipRunRecord],
    now: datetime,
    policy: StallPolicy,
) -> bool:
    """True when the assignment is older than the policy and the agent has no started run on it."""
    if issue.status in _ENDED or now - recorded.recorded_at < policy.after:
        return False
    return not any(run.agent_id == recorded.agent_id and run.started_at is not None for run in runs)
