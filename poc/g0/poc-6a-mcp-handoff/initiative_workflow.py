"""Scratch initiative workflow for PoC 6a (G0, deleted in G2).

One workflow per initiative. An agent's handoff arrives as a Temporal Update. The Update runs the
pin's check.py for the step on the desk (an activity) and returns `accepted` or a typed refusal
with findings. The workflow keeps every handoff it judged, readable by a query.
"""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass, field
from datetime import timedelta

from temporalio import activity, workflow

DESK_VOLUME = "mandate-sandbox-desk"
DESK_IMAGE = "mandate-poc-desk:g0"
DESK_REPO = "/desk/mandate-sandbox/mandate-sandbox-meta"
CHECK_SCRIPT = "prayog-skills/scripts/check.py"


@dataclass
class HandoffRequest:
    initiative: str
    step: str
    handoff_path: str
    caller: dict[str, str] = field(default_factory=dict)


@dataclass
class CheckInput:
    step: str
    initiative: str


@dataclass
class CheckOutput:
    exit_code: int
    verdict: str
    findings: list[dict[str, str]]
    next_lines: list[str]
    handoff_path: str
    outcome: str
    duration_ms: int
    usage_error: str


@dataclass
class HandoffResult:
    status: str  # accepted | refused
    refusal: str  # "" when accepted; else a refusal type
    initiative: str
    step: str
    findings: list[dict[str, str]]
    next_lines: list[str]
    handoff_path: str
    check_duration_ms: int
    judged_at: str


@dataclass
class OverrideRequest:
    initiative: str
    step: str
    reason: str
    approved_action_request_id: str
    caller: dict[str, str] = field(default_factory=dict)


@dataclass
class OverrideResult:
    status: str  # override_recorded | refused
    refusal: str
    initiative: str
    step: str
    approved_action_request_id: str
    recorded_at: str


@activity.defn
async def run_check(inp: CheckInput) -> CheckOutput:
    """Run the pin's check.py for the step on the desk working tree (read-only mount)."""
    cmd = [
        "docker", "run", "--rm", "-u", "502:502",
        "-e", "GIT_CONFIG_COUNT=1", "-e", "GIT_CONFIG_KEY_0=safe.directory",
        "-e", "GIT_CONFIG_VALUE_0=*",
        "-v", f"{DESK_VOLUME}:/desk:ro", "-w", DESK_REPO, DESK_IMAGE,
        "python3", CHECK_SCRIPT, inp.step, inp.initiative, "--json",
    ]
    started = time.monotonic()
    proc = await asyncio.create_subprocess_exec(
        *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    out, err = await proc.communicate()
    duration_ms = int((time.monotonic() - started) * 1000)
    code = proc.returncode if proc.returncode is not None else -1
    if code == 2 or not out.strip():
        return CheckOutput(code, "USAGE", [], [], "", "", duration_ms, err.decode()[-500:])
    data = json.loads(out)
    handoff = data.get("handoff") or {}
    return CheckOutput(
        exit_code=code,
        verdict=str(data.get("verdict", "")),
        findings=[{"code": str(f["code"]), "message": str(f["message"])} for f in data["findings"]],
        next_lines=[str(n) for n in data.get("next", [])],
        handoff_path=str(handoff.get("path", "")),
        outcome=str(data.get("outcome") or ""),
        duration_ms=duration_ms,
        usage_error="",
    )


@workflow.defn
class InitiativeWorkflow:
    @workflow.init
    def __init__(self, initiative: str) -> None:
        # init, so an update-with-start sees the initiative before run() begins
        self._initiative = initiative
        self._handoffs: list[dict[str, object]] = []
        self._overrides: list[dict[str, object]] = []
        self._closed = False

    @workflow.run
    async def run(self, initiative: str) -> list[dict[str, object]]:
        await workflow.wait_condition(lambda: self._closed)
        return self._handoffs

    @workflow.signal
    def close(self) -> None:
        self._closed = True

    @workflow.query
    def handoffs(self) -> list[dict[str, object]]:
        return self._handoffs

    @workflow.update
    async def handoff(self, req: HandoffRequest) -> HandoffResult:
        now = workflow.now().isoformat()
        if req.initiative != self._initiative:
            return self._record(req, HandoffResult(
                "refused", "wrong-initiative", req.initiative, req.step,
                [{"code": "wrong-initiative",
                  "message": f"this workflow is {self._initiative}, not {req.initiative}"}],
                [], "", 0, now))
        check = await workflow.execute_activity(
            run_check, CheckInput(req.step, req.initiative),
            start_to_close_timeout=timedelta(seconds=120),
        )
        if check.verdict == "USAGE":
            result = HandoffResult(
                "refused", "unknown-step", req.initiative, req.step,
                [{"code": "unknown-step", "message": f"check.py refused the step: {check.usage_error}"}],
                [], "", check.duration_ms, now)
        elif check.verdict != "PASS":
            result = HandoffResult(
                "refused", "check-failed", req.initiative, req.step, check.findings,
                check.next_lines, check.handoff_path, check.duration_ms, now)
        elif req.handoff_path.lstrip("./") != check.handoff_path:
            result = HandoffResult(
                "refused", "handoff-path-mismatch", req.initiative, req.step,
                [{"code": "handoff-path-mismatch",
                  "message": f"you named {req.handoff_path}; the manifest handoff on the desk is "
                             f"{check.handoff_path}"}],
                check.next_lines, check.handoff_path, check.duration_ms, now)
        else:
            result = HandoffResult(
                "accepted", "", req.initiative, req.step, check.findings,
                check.next_lines, check.handoff_path, check.duration_ms, now)
        return self._record(req, result)

    @workflow.update
    def override_cap(self, req: OverrideRequest) -> OverrideResult:
        """A cap override reaches Mandate only after a person approved it in Paperclip.

        The gateway executes an approved call itself, with the session `approved-action:<id>`;
        Mandate records that approval id. A call without one never passed the approval, so it is
        refused (fail closed).
        """
        now = workflow.now().isoformat()
        if req.initiative != self._initiative:
            result = OverrideResult("refused", "wrong-initiative", req.initiative, req.step, "", now)
        elif not req.approved_action_request_id:
            result = OverrideResult("refused", "approval-missing", req.initiative, req.step, "", now)
        else:
            result = OverrideResult("override_recorded", "", req.initiative, req.step,
                                    req.approved_action_request_id, now)
        self._overrides.append({"request": req.__dict__, "result": result.__dict__})
        return result

    @workflow.query
    def overrides(self) -> list[dict[str, object]]:
        return self._overrides

    def _record(self, req: HandoffRequest, result: HandoffResult) -> HandoffResult:
        self._handoffs.append({"request": req.__dict__, "result": result.__dict__})
        return result
