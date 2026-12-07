"""A person follows an initiative in Paperclip on its issue: Mandate keeps a summary of where the
item stands under the brief (status, step, waiting reason, branch, pull request, steps, decisions,
latest moves) and the issue's status in step with the item."""

from pathlib import Path

import yaml

from src.engine.gates.reviewers_rules import met_by_signing_app, parse_reviewers
from src.engine.lane.lane_rules import handoff_problems, parse_handoff
from src.models.contract_models import WorkflowDefinition
from src.engine.lane.summary_rules import (
    SUMMARY_MARKER,
    StepIssue,
    issue_status,
    item_summary,
    merged_note,
    status_to_set,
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
    # Waiting is shown in the summary, never as blocked: blocked is a person's hold.
    assert issue_status(waiting) is IssueStatusType.IN_PROGRESS
    assert issue_status(_state(status=LaneStatusType.FAILED)) is IssueStatusType.BLOCKED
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


def test_a_handoff_into_a_pull_request_action_must_carry_its_slots() -> None:
    fixture = next(
        (Path(__file__).resolve().parents[3] / "fixtures" / "lane-rc7").glob("work*.yaml")
    )
    workflow = WorkflowDefinition.model_validate(yaml.safe_load(fixture.read_text("utf-8")))
    bare = parse_handoff(
        "handoff:\n  contract: sdd-delivery/v3\n  stage: write-prd\n  outcome: promoted\n"
        "  artifact:\n    path: docs/prd/INIT-X-001.md\n  blockers: []\n  signals: {}\n"
        "  next_candidates: [prd-pr-action]\n  human_checkpoint: false\n  external_action: true\n"
    )
    assert not isinstance(bare, str)
    problems = handoff_problems(bare, "write-prd", workflow, "sdd-delivery/v3")
    assert problems and "forge.title" in problems[0]


def test_a_merge_by_a_person_is_noted_without_a_head() -> None:
    assert merged_note("a" * 40, "b" * 40) == f"merged {'a' * 40} as {'b' * 40}"
    assert merged_note(None, "b" * 40) == f"merged by a person as {'b' * 40}"
    assert "None" not in merged_note(None, "b" * 40)


def test_mandate_never_undoes_a_persons_hold() -> None:
    blocked, running, done = (
        IssueStatusType.BLOCKED,
        IssueStatusType.IN_PROGRESS,
        IssueStatusType.DONE,
    )
    assert status_to_set(blocked, running) is None  # a person's hold stays
    assert status_to_set(running, running) is None  # nothing to change
    assert status_to_set(running, done) is done
    assert status_to_set(IssueStatusType.TODO, running) is running
