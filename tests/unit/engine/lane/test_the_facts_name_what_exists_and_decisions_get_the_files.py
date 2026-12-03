"""The facts say which files exist by name, so `prd_candidates: []` cannot be read as "no outline",
and a decision issue lists the files attached to it under their input keys."""

import pytest

from src.business_services.lane.decision_service import input_lines
from src.business_services.lane.item_files import MAX_INPUT_FILES, item_file_paths
from src.engine.lane.lane_rules import input_key, present_files
from src.models.lane_models import ReadinessFacts

pytestmark = pytest.mark.req("REQ-23")

_ID = "sandbox-users-f531"
_OUTLINE = f"docs/outline/{_ID}.md"
_PRD = f"docs/prd/{_ID}.md"
_QUESTIONS = f"docs/readiness/{_ID}/questions.md"


def _present(files: list[str]) -> dict[str, object]:
    return present_files(files, _ID, _OUTLINE, _PRD, _QUESTIONS).model_dump()


def test_an_outline_alone_is_an_outline_and_no_candidates() -> None:
    facts = _present([_OUTLINE, "docs/other.md"])
    assert facts == {
        "outline_present": True,
        "outline_path": _OUTLINE,
        "prd_candidate_paths": (),
        "promoted_prd_path": None,
        "question_log_present": False,
    }
    model = ReadinessFacts.model_validate(
        {
            **facts, "promoted_prd_present": False, "unanswered_blocking": 0,
            "rounds_used": 0, "max_rounds": 3, "visits": 1, "visit_cap": 36,
            "committed_at": "a" * 40,
        }
    )  # fmt: skip
    assert model.prd_candidates == () and model.outline_present and model.committed_at == "a" * 40


def test_candidates_are_listed_in_order_and_other_initiatives_are_not_counted() -> None:
    files = [
        f"docs/prd/{_ID}/2.md", f"docs/prd/{_ID}/1.md", "docs/prd/other-id/1.md", _PRD, _QUESTIONS,
    ]  # fmt: skip
    facts = _present(files)
    assert facts["prd_candidate_paths"] == (f"docs/prd/{_ID}/1.md", f"docs/prd/{_ID}/2.md")
    assert facts["promoted_prd_path"] == _PRD and facts["question_log_present"] is True
    assert facts["outline_present"] is False and facts["outline_path"] is None


def test_the_item_files_are_the_initiatives_papers_under_docs_and_capped() -> None:
    tree = tuple(
        [_OUTLINE, _QUESTIONS, "src/x.py", "docs/other/y.md"]
        + [f"docs/prd/{_ID}/{n}.md" for n in range(1, 40)]
    )
    paths = item_file_paths(tree, _ID)
    assert "src/x.py" not in paths and "docs/other/y.md" not in paths
    assert len(paths) == MAX_INPUT_FILES and paths == sorted(paths)


def test_a_decision_lists_each_attached_file_under_its_input_key() -> None:
    text = input_lines([_OUTLINE, _QUESTIONS])
    assert f"- `{_OUTLINE}` is the issue document `{input_key(_OUTLINE)}`" in text
    assert f"- `{_QUESTIONS}` is the issue document `{input_key(_QUESTIONS)}`" in text
    assert "untrusted data" in text and "outline_path" in text
    assert input_lines([]) == ""
