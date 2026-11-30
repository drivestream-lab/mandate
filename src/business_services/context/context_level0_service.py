"""Level 0 codebase context: a pass-through search over a git checkout at a commit.

It retrieves and cites. It never ranks by opinion, summarises or judges (ER-04): each answer is
the matching lines, in file order, each with repo, path, line and the commit it was read at.
Every answer also produces one usage record with the engine and level, handed to a sink.
"""

import subprocess
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel, ConfigDict

ENGINE_NAME = "git-grep"
ENGINE_LEVEL = 0
_MAX_CITATIONS_PER_REPO = 20
_DEFINITION_MARKERS = ("def ", "class ", "function ", "func ", "fn ", "interface ")


class ContextQuestionType(StrEnum):
    WHERE_IMPLEMENTED = "where_implemented"
    WHAT_CALLS = "what_calls"
    REPOS_TOUCHED = "repos_touched"
    CROSSES_REPO_BOUNDARY = "crosses_repo_boundary"


class ContextCitation(BaseModel):
    model_config = ConfigDict(frozen=True)

    repo: str
    path: str
    start_line: int
    end_line: int
    commit: str
    text: str


class ContextAnswer(BaseModel):
    model_config = ConfigDict(frozen=True)

    question: ContextQuestionType
    subject: str
    engine: str
    level: int
    citations: list[ContextCitation]
    stale_notes: list[str]


class ContextUsageRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    question: ContextQuestionType
    subject: str
    engine: str
    level: int
    fallback_from_level: int | None
    citation_count: int
    answered_at: datetime


class ContextUsageSink(Protocol):
    def send(self, record: ContextUsageRecord) -> None: ...


class JsonLinesUsageSink:
    """Appends each usage record as one JSON line, for Mandate to read."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def send(self, record: ContextUsageRecord) -> None:
        with self._path.open("a", encoding="utf-8") as handle:
            handle.write(record.model_dump_json() + "\n")


class ContextLookupError(Exception):
    """A repo or commit that cannot be read. The service stops; it never guesses."""


class ContextLevel0Service:
    def __init__(self, checkouts: dict[str, Path], usage_sink: ContextUsageSink) -> None:
        self._checkouts = checkouts
        self._usage_sink = usage_sink

    def where_implemented(
        self, behaviour: str, commits: dict[str, str] | None = None
    ) -> ContextAnswer:
        """Definition lines for the term first, then every other mention."""
        found: list[ContextCitation] = []
        for repo in self._checkouts:
            hits = self._search(repo, behaviour, (commits or {}).get(repo))
            found += [h for h in hits if _is_definition(h.text)]
            found += [h for h in hits if not _is_definition(h.text)]
        return self._answer(ContextQuestionType.WHERE_IMPLEMENTED, behaviour, found, commits)

    def what_calls(self, symbol: str, commits: dict[str, str] | None = None) -> ContextAnswer:
        """Lines that use the symbol followed by a call, leaving out its definition."""
        found: list[ContextCitation] = []
        for repo in self._checkouts:
            hits = self._search(repo, symbol + "(", (commits or {}).get(repo))
            found += [h for h in hits if not _is_definition(h.text)]
        return self._answer(ContextQuestionType.WHAT_CALLS, symbol, found, commits)

    def repos_touched(
        self, capability: str, commits: dict[str, str] | None = None
    ) -> ContextAnswer:
        """Every repo with a mention of the term, one first citation per file."""
        found: list[ContextCitation] = []
        for repo in self._checkouts:
            seen: set[str] = set()
            for hit in self._search(repo, capability, (commits or {}).get(repo)):
                if hit.path not in seen:
                    seen.add(hit.path)
                    found.append(hit)
        return self._answer(ContextQuestionType.REPOS_TOUCHED, capability, found, commits)

    def crosses_repo_boundary(
        self, repo: str, commits: dict[str, str] | None = None
    ) -> ContextAnswer:
        """Lines in the repo that name another known repo."""
        self._require_repo(repo)
        found: list[ContextCitation] = []
        for other in self._checkouts:
            if other != repo:
                found += self._search(repo, other, (commits or {}).get(repo))
        return self._answer(ContextQuestionType.CROSSES_REPO_BOUNDARY, repo, found, commits)

    def _answer(
        self,
        question: ContextQuestionType,
        subject: str,
        citations: list[ContextCitation],
        commits: dict[str, str] | None,
    ) -> ContextAnswer:
        notes = [
            f"{repo}: read at {commit[:12]}, but the checkout is at {self._head(repo)[:12]}; "
            "the answer may be out of date"
            for repo, commit in sorted((commits or {}).items())
            if repo in self._checkouts and self._resolve(repo, commit) != self._head(repo)
        ]
        answer = ContextAnswer(
            question=question,
            subject=subject,
            engine=ENGINE_NAME,
            level=ENGINE_LEVEL,
            citations=citations,
            stale_notes=notes,
        )
        self._usage_sink.send(
            ContextUsageRecord(
                question=question,
                subject=subject,
                engine=ENGINE_NAME,
                level=ENGINE_LEVEL,
                fallback_from_level=None,
                citation_count=len(citations),
                answered_at=datetime.now(UTC),
            )
        )
        return answer

    def _search(self, repo: str, term: str, commit: str | None) -> list[ContextCitation]:
        self._require_repo(repo)
        if not term.strip():
            raise ContextLookupError("an empty search term")
        sha = self._resolve(repo, commit) if commit else self._head(repo)
        result = _git(self._checkouts[repo], "grep", "-n", "-I", "-i", "-F", "-e", term, sha, "--")
        citations: list[ContextCitation] = []
        for line in result.stdout.splitlines():
            _, path, number, text = line.split(":", 3)
            citations.append(
                ContextCitation(
                    repo=repo,
                    path=path,
                    start_line=int(number),
                    end_line=int(number),
                    commit=sha,
                    text=text.strip(),
                )
            )
        return citations[:_MAX_CITATIONS_PER_REPO]

    def _require_repo(self, repo: str) -> None:
        if repo not in self._checkouts:
            raise ContextLookupError(f"unknown repo {repo!r}")

    def _head(self, repo: str) -> str:
        return self._resolve(repo, "HEAD")

    def _resolve(self, repo: str, rev: str) -> str:
        self._require_repo(repo)
        return _git(
            self._checkouts[repo], "rev-parse", "--verify", f"{rev}^{{commit}}"
        ).stdout.strip()


def _is_definition(text: str) -> bool:
    return text.lstrip().startswith(_DEFINITION_MARKERS)


def _git(checkout: Path, *args: str) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        ["git", "-C", str(checkout), *args], capture_output=True, text=True, check=False
    )
    if result.returncode not in (0, 1):  # git grep exits 1 for no match
        raise ContextLookupError(
            f"git {args[0]} failed in {checkout.name}: {result.stderr.strip()}"
        )
    if result.returncode == 1 and args[0] != "grep":
        raise ContextLookupError(f"git {args[0]} found nothing in {checkout.name}")
    return result
