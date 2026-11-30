"""Level 0 context answers, asked over MCP against real git repos (no mocked answers)."""

import json
import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest

from src.business_services.context.context_level0_service import (
    ContextAnswer,
    ContextLevel0Service,
    ContextLookupError,
    JsonLinesUsageSink,
)
from src.context_main import build_context_server


def _git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.test", *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


def _commit(repo: Path, files: dict[str, str], message: str) -> str:
    for name, body in files.items():
        (repo / name).write_text(body, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


@pytest.fixture
def repos(tmp_path: Path) -> Iterator[dict[str, Path]]:
    billing, web = tmp_path / "billing", tmp_path / "web"
    for repo in (billing, web):
        repo.mkdir()
        _git(repo, "init", "-q")
    _commit(billing, {"pay.py": "def charge_card(amount):\n    return amount\n"}, "first")
    _commit(
        web,
        {"app.py": "from billing import pay\n\ndef checkout():\n    return charge_card(3)\n"},
        "first",
    )
    yield {"billing": billing, "web": web}


@pytest.fixture
def usage_file(tmp_path: Path) -> Path:
    return tmp_path / "usage.jsonl"


async def _ask(
    repos: dict[str, Path], usage_file: Path, tool: str, arguments: dict[str, object]
) -> ContextAnswer:
    server = build_context_server(ContextLevel0Service(repos, JsonLinesUsageSink(usage_file)))
    result = await server.call_tool(tool, arguments)
    assert isinstance(result, tuple)
    structured = result[1]
    assert isinstance(structured, dict)
    return ContextAnswer.model_validate(structured)


@pytest.mark.req("REQ-34")
async def test_where_implemented_cites_repo_path_line_and_commit(
    repos: dict[str, Path], usage_file: Path
) -> None:
    answer = await _ask(repos, usage_file, "where_implemented", {"behaviour": "charge_card"})
    first = answer.citations[0]
    assert (first.repo, first.path, first.start_line) == ("billing", "pay.py", 1)
    assert first.commit == _git(repos["billing"], "rev-parse", "HEAD")
    assert all(
        c.repo and c.path and c.commit and c.end_line >= c.start_line for c in answer.citations
    )


@pytest.mark.req("REQ-34")
async def test_what_calls_names_the_caller_and_leaves_out_the_definition(
    repos: dict[str, Path], usage_file: Path
) -> None:
    answer = await _ask(repos, usage_file, "what_calls", {"symbol": "charge_card"})
    assert [(c.repo, c.path, c.start_line) for c in answer.citations] == [("web", "app.py", 4)]


@pytest.mark.req("REQ-34")
async def test_repos_touched_and_boundary_crossings(
    repos: dict[str, Path], usage_file: Path
) -> None:
    touched = await _ask(repos, usage_file, "repos_touched", {"capability": "charge_card"})
    assert {c.repo for c in touched.citations} == {"billing", "web"}
    crossing = await _ask(repos, usage_file, "crosses_repo_boundary", {"repo": "web"})
    assert [(c.repo, c.path, c.start_line) for c in crossing.citations] == [("web", "app.py", 1)]


@pytest.mark.req("REQ-35")
async def test_an_answer_read_at_an_older_commit_says_so(
    repos: dict[str, Path], usage_file: Path
) -> None:
    old = _git(repos["billing"], "rev-parse", "HEAD")
    _commit(
        repos["billing"], {"pay.py": "def charge_card(amount, tax):\n    return amount\n"}, "second"
    )
    answer = await _ask(
        repos,
        usage_file,
        "where_implemented",
        {"behaviour": "charge_card", "commits": {"billing": old}},
    )
    assert answer.citations[0].commit == old
    assert answer.citations[0].text == "def charge_card(amount):"
    assert "out of date" in answer.stale_notes[0]
    current = await _ask(repos, usage_file, "where_implemented", {"behaviour": "charge_card"})
    assert current.stale_notes == []


@pytest.mark.req("REQ-38")
async def test_each_answer_sends_a_usage_record_with_engine_and_level(
    repos: dict[str, Path], usage_file: Path
) -> None:
    await _ask(repos, usage_file, "what_calls", {"symbol": "charge_card"})
    await _ask(repos, usage_file, "repos_touched", {"capability": "checkout"})
    records = [json.loads(line) for line in usage_file.read_text().splitlines()]
    assert [r["question"] for r in records] == ["what_calls", "repos_touched"]
    assert all(r["engine"] == "git-grep" and r["level"] == 0 for r in records)
    assert records[0]["citation_count"] == 1


@pytest.mark.req("REQ-34")
def test_an_unknown_repo_or_commit_stops_the_answer(
    repos: dict[str, Path], usage_file: Path
) -> None:
    service = ContextLevel0Service(repos, JsonLinesUsageSink(usage_file))
    with pytest.raises(ContextLookupError):
        service.crosses_repo_boundary("missing")
    with pytest.raises(ContextLookupError):
        service.where_implemented("charge_card", {"billing": "deadbeef"})
    assert not usage_file.exists()


@pytest.mark.req("REQ-34")
async def test_the_cap_comes_after_ordering_and_says_what_it_cut(
    repos: dict[str, Path], usage_file: Path
) -> None:
    mentions = "".join(f"x{n} = target_rule\n" for n in range(30))
    _commit(repos["billing"], {"rules.py": mentions + "def target_rule():\n    pass\n"}, "many")
    answer = await _ask(repos, usage_file, "where_implemented", {"behaviour": "target_rule"})
    assert len(answer.citations) == 20
    assert answer.citations[0].text == "def target_rule():"
    assert answer.citations[0].start_line == 31
    assert answer.truncated_notes == ["billing: 11 more matches not shown (limit 20)"]
    record = json.loads(usage_file.read_text().splitlines()[-1])
    assert record["truncated_count"] == 11 and record["citation_count"] == 20


@pytest.mark.req("REQ-34")
async def test_a_colon_in_a_file_name_is_cited_whole(
    repos: dict[str, Path], usage_file: Path
) -> None:
    _commit(repos["web"], {"notes:v2.py": "def colon_case():\n    pass\n"}, "colon")
    answer = await _ask(repos, usage_file, "where_implemented", {"behaviour": "colon_case"})
    assert [(c.path, c.start_line, c.text) for c in answer.citations] == [
        ("notes:v2.py", 1, "def colon_case():")
    ]


@pytest.mark.req("REQ-34")
def test_a_commit_for_an_unconfigured_repo_is_refused(
    repos: dict[str, Path], usage_file: Path
) -> None:
    service = ContextLevel0Service(repos, JsonLinesUsageSink(usage_file))
    with pytest.raises(ContextLookupError):
        service.where_implemented("charge_card", {"nowhere": "HEAD"})
    assert not usage_file.exists()
