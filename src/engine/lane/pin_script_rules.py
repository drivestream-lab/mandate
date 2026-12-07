"""Whether a pin script's run may be trusted, and what it said. Pure: no IO.

Rules on check.py's result (design 5.1): `outcome` is trusted only when the verdict is PASS with
exit 0; FAIL must come with exit 1. Any other pairing, exit 2, output that is not JSON, a
schema_version other than 1, or a node, id, kind or validator other than what was asked is a typed
refusal, and so is an outcome the node does not declare. Nothing is repaired or defaulted (ER-09).
What a script printed is untrusted text: a refusal names the cause, never echoes the output.
"""

import json
from enum import StrEnum

from pydantic import ValidationError

from src.engine.gates.plain_yaml import mapping_of, read_plain_yaml
from src.models.pin_script_models import (
    SUPPORTED_SCHEMA_VERSION,
    AttestRecord,
    BoardPlan,
    CheckExpectation,
    CheckResult,
    CheckVerdictType,
    PinScriptType,
    ScriptRun,
)

EXIT_PASS = 0
EXIT_FAIL = 1
EXIT_USAGE = 2


class PinScriptRefusalType(StrEnum):
    USAGE_ERROR = "usage-error"
    UNEXPECTED_EXIT = "unexpected-exit"
    NOT_JSON = "not-json"
    WRONG_SCHEMA_VERSION = "wrong-schema-version"
    MALFORMED = "malformed"
    VERDICT_EXIT_MISMATCH = "verdict-exit-mismatch"
    NOT_WHAT_WAS_ASKED = "not-what-was-asked"
    OUTCOME_NOT_DECLARED = "outcome-not-declared"
    OUTPUT_TRUNCATED = "output-truncated"


class PinScriptRefusedError(ValueError):
    """A pin script's run is not trusted; `reason` is the typed cause."""

    def __init__(self, reason: PinScriptRefusalType, detail: str) -> None:
        self.reason = reason
        self.detail = detail
        super().__init__(f"{reason}: {detail}")


def _json_of(run: ScriptRun) -> dict[str, object]:
    try:
        loaded: object = json.loads(run.stdout)
    except ValueError as error:
        raise PinScriptRefusedError(
            PinScriptRefusalType.NOT_JSON, f"{run.script} printed no JSON"
        ) from error
    document = mapping_of(loaded)
    if document is None:
        raise PinScriptRefusedError(PinScriptRefusalType.MALFORMED, "the JSON is not an object")
    version = document.get("schema_version")
    if version != SUPPORTED_SCHEMA_VERSION or isinstance(version, bool):
        raise PinScriptRefusedError(
            PinScriptRefusalType.WRONG_SCHEMA_VERSION,
            f"{run.script} schema_version is not {SUPPORTED_SCHEMA_VERSION}",
        )
    return document


def _typed_fields_refusal(error: ValidationError) -> PinScriptRefusedError:
    """Only a count: a field name may come from the script's output, which is untrusted."""
    return PinScriptRefusedError(
        PinScriptRefusalType.MALFORMED,
        f"{len(error.errors())} fields are not as the contract says",
    )


def _whole(run: ScriptRun) -> None:
    if run.truncated:
        raise PinScriptRefusedError(
            PinScriptRefusalType.OUTPUT_TRUNCATED, f"{run.script} printed more than is kept"
        )


def trusted_check(run: ScriptRun, expected: CheckExpectation) -> CheckResult:
    """The check result of this run when every rule holds, else the typed refusal."""
    _whole(run)
    if run.exit_code == EXIT_USAGE:
        raise PinScriptRefusedError(PinScriptRefusalType.USAGE_ERROR, "check.py exited 2")
    if run.exit_code not in (EXIT_PASS, EXIT_FAIL):
        raise PinScriptRefusedError(
            PinScriptRefusalType.UNEXPECTED_EXIT, f"check.py exited {run.exit_code}"
        )
    _json_of(run)
    try:
        result = CheckResult.model_validate_json(run.stdout)
    except ValidationError as error:
        raise _typed_fields_refusal(error) from error
    wanted = (result.verdict is CheckVerdictType.PASS and run.exit_code == EXIT_PASS) or (
        result.verdict is CheckVerdictType.FAIL and run.exit_code == EXIT_FAIL
    )
    if not wanted:
        raise PinScriptRefusedError(
            PinScriptRefusalType.VERDICT_EXIT_MISMATCH,
            f"verdict {result.verdict} with exit {run.exit_code}",
        )
    for name, got, asked in (
        ("node", result.node, expected.node),
        ("id", result.id, expected.id),
        ("kind", result.kind, expected.kind),
        ("validator", result.validator, expected.validator),
    ):
        if got != asked:
            raise PinScriptRefusedError(
                PinScriptRefusalType.NOT_WHAT_WAS_ASKED, f"the result's {name} is not {asked!r}"
            )
    if result.verdict is CheckVerdictType.PASS and result.outcome not in expected.outcomes:
        raise PinScriptRefusedError(
            PinScriptRefusalType.OUTCOME_NOT_DECLARED, "the outcome is not one the node declares"
        )
    return result


def _printed_ok(run: ScriptRun) -> None:
    if run.exit_code != EXIT_PASS:
        raise PinScriptRefusedError(
            PinScriptRefusalType.UNEXPECTED_EXIT, f"{run.script} exited {run.exit_code}"
        )


def attest_record(
    run: ScriptRun, gate: str, item_id: str, pull_request: int, facts_head: str
) -> AttestRecord:
    """The record attest.py printed, when it exited 0 and is about the gate, item, pull request
    and facts head that were asked."""
    if run.script is not PinScriptType.ATTEST:
        raise PinScriptRefusedError(PinScriptRefusalType.MALFORMED, "not an attest.py run")
    _whole(run)
    _printed_ok(run)
    read = read_plain_yaml(run.stdout, "attest.py's output", "an attestation record")
    body = mapping_of(read.document)
    inner = mapping_of(body.get("attestation")) if body is not None else None
    if read.problem is not None or inner is None or len(body or {}) != 1:
        raise PinScriptRefusedError(PinScriptRefusalType.MALFORMED, "no attestation record")
    try:
        record = AttestRecord.model_validate(inner)
    except ValidationError as error:
        raise _typed_fields_refusal(error) from error
    asked = (gate, item_id, pull_request, facts_head)
    if (record.gate, record.initiative, record.pull_request, record.facts_head) != asked:
        raise PinScriptRefusedError(
            PinScriptRefusalType.NOT_WHAT_WAS_ASKED, "the record is for another gate or item"
        )
    return record


def trusted_board_plan(run: ScriptRun, item_id: str) -> BoardPlan:
    """The plan board_plan.py printed, when it exited 0 and is for the item asked."""
    if run.script is not PinScriptType.BOARD_PLAN:
        raise PinScriptRefusedError(PinScriptRefusalType.MALFORMED, "not a board_plan.py run")
    _whole(run)
    _printed_ok(run)
    _json_of(run)
    try:
        plan = BoardPlan.model_validate_json(run.stdout)
    except ValidationError as error:
        raise _typed_fields_refusal(error) from error
    if plan.id != item_id:
        raise PinScriptRefusedError(
            PinScriptRefusalType.NOT_WHAT_WAS_ASKED, "the plan is for another item"
        )
    return plan
