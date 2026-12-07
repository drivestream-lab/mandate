"""The initiative issue's live summary: where the item stands, so a person can follow it in
Paperclip. Facts only, from the item's state and its step issues; written under the brief and
rewritten on every move. Pure: no IO."""

from collections.abc import Sequence
from dataclasses import dataclass

from src.models.lane_models import LaneState, LaneStatusType
from src.models.paperclip_models import IssueStatusType

SUMMARY_MARKER = "## Where it stands (kept up to date by Mandate)"
MAX_MOVES = 12
MAX_DECISIONS = 30


@dataclass(frozen=True)
class StepIssue:
    node: str
    visit: int
    identifier: str
    status: str


def issue_status(state: LaneState) -> IssueStatusType:
    """The initiative issue's status for the item's: done when the lane is complete, blocked when
    it failed, otherwise in progress. Waiting for a person is shown in the summary, never as
    `blocked`: a blocked status is a person's hold, which Mandate reads and must not fake."""
    if state.status is LaneStatusType.COMPLETE:
        return IssueStatusType.DONE
    if state.status is LaneStatusType.FAILED:
        return IssueStatusType.BLOCKED
    return IssueStatusType.IN_PROGRESS


def status_to_set(current: IssueStatusType, wanted: IssueStatusType) -> IssueStatusType | None:
    """The status Mandate sets on the initiative issue, or None to leave it: a status a person
    set to hold the walk (`blocked`) is never undone by Mandate, except by the item ending."""
    if current is wanted:
        return None
    if current is IssueStatusType.BLOCKED and wanted is IssueStatusType.IN_PROGRESS:
        return None
    return wanted


def item_summary(
    state: LaneState, owner: str, steps: Sequence[StepIssue], decisions: Sequence[str]
) -> str:
    """The summary section, starting with its marker."""
    label = {
        LaneStatusType.STARTING: "starting",
        LaneStatusType.RUNNING: "running",
        LaneStatusType.WAITING_FOR_HUMAN: "waiting for a person",
        LaneStatusType.COMPLETE: "complete",
        LaneStatusType.FAILED: "stopped, not complete",
    }[state.status]
    lines = [SUMMARY_MARKER, "", f"- **Status:** {label}", f"- **Step:** {state.node}"]
    if state.waiting_reason:
        lines.append(f"- **Waiting for:** {state.waiting_reason}")
    lines.append(f"- **Branch:** `{state.branch}` in `{owner}/{state.meta_repo}`")
    if state.pr_number is not None:
        url = f"https://github.com/{owner}/{state.meta_repo}/pull/{state.pr_number}"
        lines.append(f"- **Pull request:** [{owner}/{state.meta_repo}#{state.pr_number}]({url})")
    if steps:
        lines += [
            "",
            "### Steps",
            "",
            "| Step | Visit | Issue | Status |",
            "| --- | --- | --- | --- |",
        ]
        lines += [f"| {s.node} | {s.visit} | {s.identifier} | {s.status} |" for s in steps]
    if decisions:
        lines += ["", "### Decisions taken", ""]
        lines += [f"- {d}" for d in decisions[-MAX_DECISIONS:]]
    if state.history:
        lines += ["", "### Latest moves", ""]
        lines += [f"- {m}" for m in state.history[-MAX_MOVES:]]
    return "\n".join(lines)


def merged_note(head: str | None, merge_commit: str | None) -> str:
    """The move a merged gate leaves: the signed head when Mandate merged it; only the merge
    commit when a person merged the pull request (Mandate did not read its head then)."""
    if head:
        return f"merged {head} as {merge_commit}"
    return f"merged by a person as {merge_commit}"


def with_summary(description: str, summary: str) -> str:
    """The issue's description with its summary section replaced (or added under the rest)."""
    head = description.split(SUMMARY_MARKER, 1)[0].rstrip()
    return f"{head}\n\n{summary}\n"
