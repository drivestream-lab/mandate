"""How a check.py run becomes handoff's answer (HND-01): accepted only when check.py passed and the
caller handed off the path check.py names; otherwise refused with a type and the findings."""

from src.models.desk_models import CheckRun, CheckVerdictType
from src.models.tool_models import Finding, HandoffAnswer, HandoffRefusalType, HandoffStatusType


def _normalised(path: str | None) -> str | None:
    return path.removeprefix("./") if path is not None else None


def handoff_answer(
    initiative: str, step: str, handoff_path: str | None, run: CheckRun
) -> HandoffAnswer:
    if run.result is None:
        message = run.usage_refusal.message if run.usage_refusal is not None else "no result"
        return HandoffAnswer(
            status=HandoffStatusType.REFUSED,
            refusal=HandoffRefusalType.UNKNOWN_STEP,
            initiative=initiative,
            step=step,
            findings=[Finding(code="unknown-step", message=message)],
        )
    result = run.result
    findings = [Finding(code=f.code, message=f.message) for f in result.findings]
    named = result.handoff.path if result.handoff is not None else None
    base = HandoffAnswer(
        status=HandoffStatusType.REFUSED,
        initiative=initiative,
        step=step,
        findings=findings,
        next_lines=list(result.next),
        handoff_path=named,
    )
    if result.verdict is not CheckVerdictType.PASS:
        return base.model_copy(update={"refusal": HandoffRefusalType.CHECK_FAILED})
    if _normalised(handoff_path) != _normalised(named):
        mismatch = Finding(
            code="handoff-path-mismatch",
            message=f"you handed off {handoff_path!r}; check.py names {named!r}",
        )
        return base.model_copy(
            update={
                "refusal": HandoffRefusalType.HANDOFF_PATH_MISMATCH,
                "findings": [*findings, mismatch],
            }
        )
    return base.model_copy(update={"status": HandoffStatusType.ACCEPTED})
