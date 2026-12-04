# pyright: reportPrivateUsage=false
"""The agent cannot see the item's branch, so each input file is attached to the step issue as a
document under its input key before the assignment, once, and the assignment follows."""

from typing import Any, cast

import pytest

from src.business_services.lane.step_service import StepService
from src.configs.lane_settings import LaneSettings
from src.engine.lane.lane_rules import input_key
from src.models.lane_models import StepEndType
from src.models.paperclip_models import IssueStatusType, PaperclipIssue

pytestmark = pytest.mark.req("REQ-23")


def _issue(assignee: str | None = None, status: IssueStatusType = IssueStatusType.BACKLOG):
    return PaperclipIssue.model_validate(
        {"id": "i1", "title": "t", "status": status.value, "assigneeAgentId": assignee}
    )


class _Paperclip:
    agent_id = "mandate-agent"

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []
        self.issue = _issue()

    async def list_issues(self) -> list[PaperclipIssue]:
        return []

    async def open_run(self, work_item_id: str, step: str) -> object:
        return object()

    async def create_issue(self, run: object, work_item_id: str, step: str, issue: Any):
        self.calls.append(("create", issue.description))
        return self.issue

    async def attach_document(
        self,
        run: object,
        work_item_id: str,
        step: str,
        issue_id: str,
        key: str,
        title: str,
        body: str,
    ) -> None:
        self.calls.append(("attach", f"{key}|{title}|{body}"))

    async def assign_issue(self, *args: object) -> PaperclipIssue:
        self.calls.append(("assign", ""))
        return self.issue

    async def get_issue(self, issue_id: str) -> PaperclipIssue:
        return _issue("a1", IssueStatusType.DONE)


class _Roles:
    async def require_in_role(self, *args: object) -> None:
        return None


class _Ledger:
    async def record_decision_once(self, *args: object) -> None:
        return None


class _Outputs:
    async def read(self, issue_id: str, agent_id: str, paths: list[str]) -> None:
        return None


class _Wiring:
    holders = frozenset[str]()
    stamp = None


async def test_every_input_is_attached_under_its_input_key_before_the_assignment() -> None:
    paperclip = _Paperclip()
    service = StepService(
        cast(Any, paperclip), cast(Any, _Ledger()), cast(Any, _Roles()), cast(Any, _Outputs()),
        cast(Any, _Wiring()), LaneSettings(),
    )  # fmt: skip
    inputs = {
        "docs/outline/ab-12.md": "# outline",
        "docs/readiness/ab-12/questions.md": "- q1",
    }
    result = await service.run(
        "w1", "prog", "product-manager", "a1", "write-prd", 1, "t", "do it", ["x.md"], inputs
    )
    assert result.end is StepEndType.DONE
    kinds = [kind for kind, _ in paperclip.calls]
    assert kinds == ["create", "attach", "attach", "assign"]  # the agent is woken last
    attached = [value for kind, value in paperclip.calls if kind == "attach"]
    assert attached == [
        f"{input_key('docs/outline/ab-12.md')}|Input: docs/outline/ab-12.md|# outline",
        f"{input_key('docs/readiness/ab-12/questions.md')}|"
        "Input: docs/readiness/ab-12/questions.md|- q1",
    ]


class _FailingRuns(_Paperclip):
    """Paperclip restarts a dying run: every run failed, one more is queued, the issue is open."""

    def __init__(self, statuses: list[str]) -> None:
        super().__init__()
        self.statuses = statuses

    async def get_issue(self, issue_id: str) -> PaperclipIssue:
        return _issue("a1", IssueStatusType.IN_PROGRESS)

    async def list_issue_runs(self, issue_id: str) -> list[Any]:
        from src.models.paperclip_models import PaperclipRunRecord

        return [
            PaperclipRunRecord.model_validate({"runId": f"r{i}", "agentId": "a1", "status": status})
            for i, status in enumerate(self.statuses)
        ]


def _waiting(paperclip: _Paperclip) -> StepService:
    return StepService(
        cast(Any, paperclip), cast(Any, _Ledger()), cast(Any, _Roles()), cast(Any, _Outputs()),
        cast(Any, _Wiring()), LaneSettings(step_timeout_seconds=1, poll_seconds=0.05),
    )  # fmt: skip


async def test_failed_runs_that_keep_being_restarted_end_the_step_when_its_window_passes() -> None:
    service = _waiting(_FailingRuns(["failed", "interrupted", "running"]))
    end, detail = await service._wait("i1", "a1")
    assert end is StepEndType.RUN_FAILED
    assert "2 run(s) failed and none succeeded in the step window" in detail


async def test_a_step_with_no_failed_run_is_stalled_not_failed() -> None:
    end, _ = await _waiting(_FailingRuns(["running"]))._wait("i1", "a1")
    assert end is StepEndType.STALLED
    end, _ = await _waiting(_FailingRuns(["failed", "succeeded"]))._wait("i1", "a1")
    assert end is StepEndType.STALLED  # a run succeeded: the agent just did not finish


async def test_runs_that_all_failed_end_the_step_at_once() -> None:
    end, detail = await _waiting(_FailingRuns(["failed", "timed_out"]))._wait("i1", "a1")
    assert end is StepEndType.RUN_FAILED and detail == "the run ended timed_out"
