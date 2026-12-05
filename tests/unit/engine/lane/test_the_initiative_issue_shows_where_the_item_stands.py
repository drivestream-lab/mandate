"""A person follows an initiative in Paperclip on its issue: Mandate keeps a summary of where the
item stands under the brief (status, step, waiting reason, branch, pull request, steps, decisions,
latest moves) and the issue's status in step with the item."""

from src.engine.gates.reviewers_rules import met_by_signing_app, parse_reviewers
from src.engine.lane.summary_rules import (
    SUMMARY_MARKER,
    StepIssue,
    issue_status,
    item_summary,
    with_summary,
)
from src.models.lane_models import LaneState, LaneStatusType
from src.models.paperclip_models import IssueStatusType


def _state(**update: object) -> LaneState:
    base = {
        "work_item_id": "w1", "programme": "p", "kind": "initiative", "profile": "meta-pm",
        "meta_repo": "meta", "branch": "lane/INIT-X-001", "node": "prd",
        "status": LaneStatusType.RUNNING, "item_issue_id": "i1", "initiative_id": "INIT-X-001",
        "history": ["write-prd -> prd-pr-action (promoted)", "prd-pr-action -> prd (pass)"],
    }  # fmt: skip
    return LaneState.model_validate({**base, **update})


def test_the_summary_names_the_pull_request_steps_decisions_and_moves() -> None:
    text = item_summary(
        _state(pr_number=1678, waiting_reason="the merge window"),
        "org",
        [StepIssue("write-prd", 5, "MAN-312", "done")],
        ["run-readiness question 5: `A` (Mandate's policy (the skill's recommendation))"],
    )
    assert text.startswith(SUMMARY_MARKER)
    assert "[org/meta#1678](https://github.com/org/meta/pull/1678)" in text
    assert "- **Waiting for:** the merge window" in text
    assert "| write-prd | 5 | MAN-312 | done |" in text
    assert "run-readiness question 5: `A`" in text
    assert "- prd-pr-action -> prd (pass)" in text


def test_the_summary_replaces_itself_under_the_brief() -> None:
    first = with_summary("Brief text", f"{SUMMARY_MARKER}\n- old")
    second = with_summary(first, f"{SUMMARY_MARKER}\n- new")
    assert second.startswith("Brief text")
    assert "- old" not in second and second.count(SUMMARY_MARKER) == 1


def test_the_issue_status_follows_the_item() -> None:
    assert issue_status(_state()) is IssueStatusType.IN_PROGRESS
    waiting = _state(status=LaneStatusType.WAITING_FOR_HUMAN)
    assert issue_status(waiting) is IssueStatusType.BLOCKED
    assert issue_status(_state(status=LaneStatusType.COMPLETE)) is IssueStatusType.DONE


def test_a_reviewers_line_owned_by_the_signing_app_is_met_by_its_sign() -> None:
    entries = parse_reviewers(
        b"docs/prd/ @mandate-test[bot] blocking\ndocs/prd/ @org/platform advisory\n", "org"
    )
    app, team = entries
    holders = frozenset({"mandate-test[bot]"})
    assert met_by_signing_app(app, holders, "")  # before signing: the coming sign meets it
    assert met_by_signing_app(app, holders, "mandate-test[bot]")
    assert not met_by_signing_app(app, holders, "someone-else")
    assert not met_by_signing_app(app, frozenset({"other[bot]"}), "")  # not a holder
    assert not met_by_signing_app(team, holders, "")  # a team line needs its own approvals
