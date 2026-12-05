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


class _Board:
    """The board calls a recovery makes: what was cleared and reset, in order."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    async def agent_status(self, agent_id: str) -> str:
        return "error"

    async def clear_error(self, agent_id: str) -> None:
        self.calls.append("clear-error")

    async def reset_session(self, agent_id: str, task_key: str) -> None:
        self.calls.append(f"reset-session:{task_key}")


async def test_every_input_is_attached_under_its_input_key_before_the_assignment() -> None:
    paperclip = _Paperclip()
    service = StepService(
        cast(Any, paperclip), cast(Any, _Ledger()), cast(Any, _Roles()), cast(Any, _Outputs()),
        cast(Any, _Wiring()), cast(Any, _Board()), LaneSettings(),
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
            # Newest first; a run keeps its id as newer runs are added in front of it.
            PaperclipRunRecord.model_validate(
                {"runId": f"r{len(self.statuses) - i}", "agentId": "a1", "status": status}
            )
            for i, status in enumerate(self.statuses)
        ]


def _waiting(paperclip: _Paperclip, board: "_Board | None" = None) -> StepService:
    return StepService(
        cast(Any, paperclip), cast(Any, _Ledger()), cast(Any, _Roles()), cast(Any, _Outputs()),
        cast(Any, _Wiring()), cast(Any, board or _Board()),
        LaneSettings(step_timeout_seconds=1, poll_seconds=0.05),
    )  # fmt: skip


async def test_failed_runs_that_keep_being_restarted_end_the_step_when_its_window_passes() -> None:
    service = _waiting(_FailingRuns(["failed", "interrupted", "running"]))
    end, detail = await service._wait("i1", "a1")
    assert end is StepEndType.RUN_FAILED
    assert "2 run(s) failed and none succeeded in the step window" in detail


async def test_a_step_with_no_failed_run_is_stalled_not_failed() -> None:
    end, _ = await _waiting(_FailingRuns(["running"]))._wait("i1", "a1")
    assert end is StepEndType.STALLED
    # Paperclip lists runs newest first: the latest run succeeded after an earlier one failed.
    end, _ = await _waiting(_FailingRuns(["succeeded", "failed"]))._wait("i1", "a1")
    assert end is StepEndType.STALLED  # a run succeeded: the agent just did not finish


async def test_runs_that_all_failed_end_the_step_at_once() -> None:
    # Newest first, as Paperclip lists them: the latest run timed out.
    end, detail = await _waiting(_FailingRuns(["timed_out", "failed"]))._wait("i1", "a1")
    assert end is StepEndType.RUN_FAILED and detail == "the run ended timed_out"


class _CrashingAgent(_FailingRuns):
    """Every wake gives one more run, and it fails too (a runner that keeps crashing)."""

    def __init__(self) -> None:
        super().__init__(["failed"])
        self.notes: list[str] = []

    async def post_comment(self, run: object, work_item_id: str, step: str, issue_id: str,
                           body: str) -> object:  # fmt: skip
        self.notes.append(body)
        self.statuses.insert(0, "failed")  # the newest run first, as Paperclip lists them
        return object()

    async def reopen_issue(self, *args: object) -> None:
        return None


async def test_a_failed_run_is_woken_again_then_its_session_is_reset_then_the_step_fails() -> None:
    paperclip, board = _CrashingAgent(), _Board()
    end, detail = await _waiting(paperclip, board)._wait("i1", "a1", None, "w1", "readiness:1")
    assert end is StepEndType.RUN_FAILED
    assert "kept failing after 2 recoveries" in detail
    assert board.calls == ["clear-error", "clear-error", "reset-session:i1"]
    assert len(paperclip.notes) == 2
    assert "session for it has been reset" in paperclip.notes[1]


async def test_a_recovered_run_that_succeeds_lets_the_step_go_on() -> None:
    class _Recovers(_CrashingAgent):
        async def post_comment(self, run: object, work_item_id: str, step: str, issue_id: str,
                               body: str) -> object:  # fmt: skip
            self.notes.append(body)
            self.statuses.insert(0, "succeeded")
            return object()

    paperclip = _Recovers()
    end, _ = await _waiting(paperclip)._wait("i1", "a1", None, "w1", "readiness:1")
    # Woken once, its next run succeeded; the agent just did not finish in the window.
    assert end is StepEndType.STALLED
    assert len(paperclip.notes) == 1
