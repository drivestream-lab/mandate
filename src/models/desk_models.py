"""Desks (a git worktree per initiative and repo, ADR-006) and what the pin's check.py prints.

check.py's JSON (schema_version 1) is typed strictly: a wrong type, an extra key or another schema
version is refused, never coerced. Text check.py copied from an artifact stays untrusted.
"""

from enum import StrEnum
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict


class Desk(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    path: Path
    branch: str
    head: str


class PorcelainEntry(BaseModel):
    """One entry of `git status --porcelain=v1 -z`: the two-letter code kept as git wrote it (a
    leading space is meaning, G3), the path, and for a rename or copy the original path."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    code: str
    path: str
    original_path: str | None = None

    @property
    def deleted(self) -> bool:
        return "D" in self.code


class DeskChanges(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    written: tuple[str, ...]
    deleted: tuple[str, ...]


class CheckVerdictType(StrEnum):
    PASS = "PASS"
    FAIL = "FAIL"


class CheckFinding(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True, extra="forbid")

    code: str
    message: str


class CheckHandoff(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True, extra="forbid")

    path: str
    artifact: str


class CheckResult(BaseModel):
    """check.py --json, schema_version 1."""

    model_config = ConfigDict(strict=True, frozen=True, extra="forbid")

    schema_version: Literal[1]
    node: str
    kind: Literal["step", "gate"]
    id: str
    validator: str
    verdict: CheckVerdictType
    findings: list[CheckFinding]
    outcome: str | None
    handoff: CheckHandoff | None
    next: list[str]
    drop: list[str]
    accepted_risks: list[str]


class CheckUsageRefusal(BaseModel):
    """check.py exited 2: the node names no validator (or the call was malformed)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    message: str


class CheckRun(BaseModel):
    """One check.py run on a desk: its typed result or its usage refusal, and how long it took."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    result: CheckResult | None
    usage_refusal: CheckUsageRefusal | None
    duration_ms: int
