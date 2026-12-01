"""Pure rules for comparing Paperclip's assignments with the ledger and for spotting a stall.

An issue Mandate filed names its work item, node and visit in its description. The ledger holds,
for each such step, the agent Mandate assigned it to. Mandate compares the two and never judges
more than that: an assignment is explained or it is not.
"""

import re
from datetime import datetime

from src.models.assignment_watch_models import RecordedAssignment, StallPolicy
from src.models.paperclip_models import (
    IssueStatusType,
    PaperclipIssue,
    PaperclipRunRecord,
    RunStatusType,
)

_STEP_LINES = re.compile(
    r"^Work item: (?P<item>[0-9a-f-]{36})\nStep: (?P<node>\S+) visit (?P<visit>\d+) ", re.MULTILINE
)
_ENDED = frozenset({IssueStatusType.DONE, IssueStatusType.CANCELLED})
_NOT_STARTED = frozenset({RunStatusType.QUEUED, RunStatusType.SCHEDULED_RETRY})


def step_of(issue: PaperclipIssue) -> str | None:
    """The ledger target (`work item:node:visit`) the issue's description names, or None."""
    found = _STEP_LINES.search(issue.description or "")
    if found is None:
        return None
    return f"{found['item']}:{found['node']}:{found['visit']}"


def unexplained_cause(issue: PaperclipIssue, recorded: RecordedAssignment | None) -> str | None:
    """Why the issue's current assignee is not explained by the ledger, or None when it is."""
    if issue.assignee_agent_id is None:
        return None
    step = step_of(issue)
    if step is None:
        return "the issue is not one of Mandate's steps (no work item and step in its description)"
    if recorded is None:
        return f"the ledger has no assignment for {step}"
    if recorded.agent_id != issue.assignee_agent_id:
        return (
            f"the ledger assigned {step} to {recorded.agent_id}, "
            f"Paperclip has it with {issue.assignee_agent_id}"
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
    return not any(run.issue_id == issue.id and run.status not in _NOT_STARTED for run in runs)
