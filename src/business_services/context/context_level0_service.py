"""Level 0 codebase context: a pass-through search over a git checkout at a commit.

It retrieves and cites. It never ranks by opinion, summarises or judges (ER-04): each answer is
the matching lines, in file order, each with repo, path, line and the commit it was read at.
Every answer also produces one usage record with the engine and level, handed to a sink.
"""

import subprocess
from dataclasses import dataclass, field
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
    truncated_notes: list[str]


class ContextUsageRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    question: ContextQuestionType
    subject: str
    engine: str
    level: int
    fallback_from_level: int | None
    citation_count: int
    truncated_count: int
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


@dataclass
class _Scan:
    """What one repo's search found: definitions and other hits kept to a bound, and the total."""

    definitions: list[ContextCitation] = field(default_factory=lambda: [])
    others: list[ContextCitation] = field(default_factory=lambda: [])
    total: int = 0

    def kept(self) -> list[ContextCitation]:
        return (self.definitions + self.others)[:_MAX_CITATIONS_PER_REPO]

    def dropped(self) -> int:
        return self.total - len(self.kept())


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
        scans = {repo: self._scan(repo, behaviour, commits) for repo in self._checkouts}
        return self._answer(ContextQuestionType.WHERE_IMPLEMENTED, behaviour, scans, commits)

    def what_calls(self, symbol: str, commits: dict[str, str] | None = None) -> ContextAnswer:
        """Lines that use the symbol followed by a call, leaving out its definition."""
        scans = {
            repo: self._scan(repo, symbol + "(", commits, skip_definitions=True)
            for repo in self._checkouts
        }
        return self._answer(ContextQuestionType.WHAT_CALLS, symbol, scans, commits)

    def repos_touched(
        self, capability: str, commits: dict[str, str] | None = None
    ) -> ContextAnswer:
        """Every repo with a mention of the term, one first citation per file."""
        scans = {
            repo: self._scan(repo, capability, commits, one_per_file=True)
            for repo in self._checkouts
        }
        return self._answer(ContextQuestionType.REPOS_TOUCHED, capability, scans, commits)

    def crosses_repo_boundary(
        self, repo: str, commits: dict[str, str] | None = None
    ) -> ContextAnswer:
        """Lines in the repo that name another known repo."""
        self._require_repo(repo)
        scan = _Scan()
        for other in self._checkouts:
            if other != repo:
                self._scan(repo, other, commits, into=scan)
        return self._answer(ContextQuestionType.CROSSES_REPO_BOUNDARY, repo, {repo: scan}, commits)

    def _answer(
        self,
        question: ContextQuestionType,
        subject: str,
        scans: dict[str, _Scan],
        commits: dict[str, str] | None,
    ) -> ContextAnswer:
        citations = [c for scan in scans.values() for c in scan.kept()]
        truncated = [
            f"{repo}: {scan.dropped()} more matches not shown (limit {_MAX_CITATIONS_PER_REPO})"
            for repo, scan in scans.items()
            if scan.dropped() > 0
        ]
        notes = [
            f"{repo}: read at {commit[:12]}, but the checkout is at {self._head(repo)[:12]}; "
            "the answer may be out of date"
            for repo, commit in sorted((commits or {}).items())
            if self._resolve(repo, commit) != self._head(repo)
        ]
        answer = ContextAnswer(
            question=question,
            subject=subject,
            engine=ENGINE_NAME,
            level=ENGINE_LEVEL,
            citations=citations,
            stale_notes=notes,
            truncated_notes=truncated,
        )
        self._usage_sink.send(
            ContextUsageRecord(
                question=question,
                subject=subject,
                engine=ENGINE_NAME,
                level=ENGINE_LEVEL,
                fallback_from_level=None,
                citation_count=len(citations),
                truncated_count=sum(scan.dropped() for scan in scans.values()),
                answered_at=datetime.now(UTC),
            )
        )
        return answer

    def _scan(
        self,
        repo: str,
        term: str,
        commits: dict[str, str] | None,
        *,
        skip_definitions: bool = False,
        one_per_file: bool = False,
        into: _Scan | None = None,
    ) -> _Scan:
        """Stream git grep at the commit, keeping at most a bounded number of each kind."""
        for named in commits or {}:
            self._require_repo(named)
        self._require_repo(repo)
        if not term.strip():
            raise ContextLookupError("an empty search term")
        commit = (commits or {}).get(repo)
        sha = self._resolve(repo, commit) if commit else self._head(repo)
        scan = into if into is not None else _Scan()
        seen_paths: set[str] = set()
        process = subprocess.Popen(
            ["git", "-C", str(self._checkouts[repo]), "grep", "-z", "-n", "-I", "-i", "-F"]
            + ["-e", term, sha, "--"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        assert process.stdout is not None and process.stderr is not None
        for line in process.stdout:
            prefixed_path, number, text = line.rstrip("\n").split("\0", 2)
            path = prefixed_path[len(sha) + 1 :]
            definition = _is_definition(text)
            if (skip_definitions and definition) or (one_per_file and path in seen_paths):
                continue
            seen_paths.add(path)
            scan.total += 1
            kept = scan.definitions if definition else scan.others
            if len(kept) < _MAX_CITATIONS_PER_REPO:
                kept.append(
                    ContextCitation(
                        repo=repo,
                        path=path,
                        start_line=int(number),
                        end_line=int(number),
                        commit=sha,
                        text=text.strip(),
                    )
                )
        error = process.stderr.read()
        if process.wait() not in (0, 1):  # git grep exits 1 for no match
            raise ContextLookupError(f"git grep failed in {repo}: {error.strip()}")
        return scan

    def _require_repo(self, repo: str) -> None:
        if repo not in self._checkouts:
            raise ContextLookupError(f"unknown repo {repo!r}")

    def _head(self, repo: str) -> str:
        return self._resolve(repo, "HEAD")

    def _resolve(self, repo: str, rev: str) -> str:
        self._require_repo(repo)
        result = subprocess.run(
            ["git", "-C", str(self._checkouts[repo]), "rev-parse", "--verify", f"{rev}^{{commit}}"],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            raise ContextLookupError(f"cannot read {rev!r} in {repo}: {result.stderr.strip()}")
        return result.stdout.strip()


def _is_definition(text: str) -> bool:
    return text.lstrip().startswith(_DEFINITION_MARKERS)
