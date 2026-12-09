"""Porcelain -z is read unstripped (G3), and check.py's output is typed strictly."""

import json

import pytest

from src.engine.desk.desk_rules import CheckOutputError, parse_porcelain_z, read_check_output
from src.models.desk_models import CheckResult, CheckUsageRefusal, CheckVerdictType, PorcelainEntry


def test_a_leading_space_in_the_code_is_kept_and_paths_are_whole() -> None:
    raw = " M docs/outline/INIT-1.md\0?? new file.md\0 D gone.md\0"
    assert parse_porcelain_z(raw) == [
        PorcelainEntry(code=" M", path="docs/outline/INIT-1.md"),
        PorcelainEntry(code="??", path="new file.md"),
        PorcelainEntry(code=" D", path="gone.md"),
    ]


def test_a_rename_carries_its_source_and_odd_names_survive() -> None:
    raw = "R  docs/new.md\0docs/old.md\0?? line\nbreak.md\0"
    entries = parse_porcelain_z(raw)
    assert entries[0] == PorcelainEntry(code="R ", path="docs/new.md", original_path="docs/old.md")
    assert entries[1].path == "line\nbreak.md"
    assert not entries[0].deleted and PorcelainEntry(code="D ", path="x").deleted


def test_a_malformed_entry_is_refused() -> None:
    with pytest.raises(ValueError, match="not a porcelain entry"):
        parse_porcelain_z("M\0")
    with pytest.raises(ValueError, match="without its source"):
        parse_porcelain_z("R  only.md\0")


def _check_json(verdict: str, **extra: object) -> str:
    body: dict[str, object] = {
        "schema_version": 1,
        "node": "write-outline",
        "kind": "step",
        "id": "INIT-1",
        "validator": "outline",
        "verdict": verdict,
        "findings": [{"code": "missing", "message": "no outline"}] if verdict == "FAIL" else [],
        "outcome": None,
        "handoff": None,
        "next": [],
        "drop": [],
        "accepted_risks": [],
    }
    return json.dumps(body | extra)


def test_a_pass_and_a_fail_are_typed() -> None:
    passed = read_check_output(0, _check_json("PASS"), "")
    failed = read_check_output(1, _check_json("FAIL"), "")
    assert isinstance(passed, CheckResult) and passed.verdict is CheckVerdictType.PASS
    assert isinstance(failed, CheckResult) and failed.findings[0].code == "missing"


def test_exit_two_is_a_usage_refusal() -> None:
    refused = read_check_output(2, "no validator for 'x'", "")
    assert refused == CheckUsageRefusal(message="no validator for 'x'")


@pytest.mark.parametrize(
    ("exit_code", "stdout"),
    [
        (0, _check_json("FAIL")),
        (1, _check_json("PASS")),
        (0, _check_json("PASS", unexpected=True)),
        (0, _check_json("PASS", schema_version=2)),
        (0, "not json"),
        (3, ""),
    ],
)
def test_anything_else_is_refused(exit_code: int, stdout: str) -> None:
    with pytest.raises(CheckOutputError):
        read_check_output(exit_code, stdout, "")
