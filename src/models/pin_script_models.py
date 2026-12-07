"""What the pinned release's scripts (check.py, attest.py, board_plan.py) take and print.

The scripts are the pin's own judges (prayog-skills, run with `python3 -I`); Mandate types what they
print and trusts nothing it did not ask for. `CheckResult` and `BoardPlan` are the scripts' JSON
(schema_version 1); `AttestRecord` is the `attestation:` YAML attest.py prints. Text a script
copied from an artifact (findings, titles, bodies) stays untrusted wherever it is kept.
"""

from enum import StrEnum
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

_SHA = r"^[0-9a-f]{40}$"
SUPPORTED_SCHEMA_VERSION = 1


class PinScriptsBackendType(StrEnum):
    """The implementations of the pin scripts port: the settings name one, the DI module binds it."""

    SUBPROCESS = "subprocess"


class PinScriptType(StrEnum):
    """The scripts of the pin Mandate runs, by file name under the pin's `scripts/`."""

    CHECK = "check.py"
    ATTEST = "attest.py"
    BOARD_PLAN = "board_plan.py"


class PinTree(BaseModel):
    """The pinned release as a checkout: its folder, and the commit the programme is pinned to
    (`PinnedContract.commit`). A folder at another commit is not the pin."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    root: Path
    commit: str = Field(pattern=_SHA)


class ScriptRun(BaseModel):
    """One run of a pin script, as it ended: exit code and both streams, uninterpreted."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    script: PinScriptType
    exit_code: int
    stdout: str
    stderr: str
    truncated: bool = False
    """Output beyond the cap was dropped: what remains is not the whole of what the script said."""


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
    """check.py's JSON. Strict: a wrong type, an extra key or a schema_version other than 1 is
    refused, never coerced."""

    model_config = ConfigDict(strict=True, frozen=True, extra="forbid")

    schema_version: Literal[1]
    node: str
    kind: str
    id: str
    validator: str
    verdict: CheckVerdictType
    findings: list[CheckFinding]
    outcome: str | None
    handoff: CheckHandoff | None
    next: list[str]
    drop: list[str]
    accepted_risks: list[str]


class CheckExpectation(BaseModel):
    """What Mandate asked for, from the pinned contract: the node it ran, the item, and what the
    node declares (`kind`, `validator` and the keys of its `outcomes`, which must be given)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    node: str
    id: str
    kind: str
    validator: str
    outcomes: frozenset[str]


class AttestStamp(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)

    contract_version: str = Field(alias="contract-version")
    skill: str
    skill_version: str = Field(alias="skill-version")
    profile: str
    kind: str
    repo: str
    role: str
    lane: str
    model: str


class AttestUpstream(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)

    repo: str
    pull_request: int = Field(alias="pull-request", gt=0)
    head: str = Field(pattern=_SHA)


class AttestRecord(BaseModel):
    """The `attestation:` record attest.py prints for the decider to sign."""

    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)

    initiative: str
    gate: str
    repo: str
    pull_request: int = Field(alias="pull-request", gt=0)
    head: str = Field(pattern=_SHA)
    facts_head: str = Field(alias="facts-head", pattern=_SHA)
    artifact_paths: list[str] = Field(alias="artifact-paths", min_length=1)
    digests: dict[str, str]
    upstream_heads: list[AttestUpstream] = Field(alias="upstream-heads")
    stamp: AttestStamp


class BoardTicket(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True, extra="forbid")

    key: str
    kind: str
    repo_role: str
    repo: str | None = None
    title: str
    body: str
    labels: list[str]
    parent: str | None
    state: str
    closed: bool


class BoardPlan(BaseModel):
    """board_plan.py's JSON: every ticket the board projection needs, decided by the pin."""

    model_config = ConfigDict(strict=True, frozen=True, extra="forbid")

    schema_version: Literal[1]
    id: str
    reached: list[str]
    tickets: list[BoardTicket]
