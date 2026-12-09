"""Scratch Mandate MCP service for PoC 6a (G0, deleted in G2).

One host process that:
- serves an MCP server (streamable HTTP) with the tool `handoff`, behind a bearer token, for
  Paperclip's connector gateway;
- turns each `handoff` call into a Temporal Update on the initiative's workflow in `mandate-poc`;
- runs the Temporal worker for that workflow and its check.py activity.

Run: .venv/bin/python handoff_service.py   (see README.md)
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import secrets
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import asdict
from pathlib import Path

import uvicorn
from mcp.server.fastmcp import Context, FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from temporalio.client import Client, WithStartWorkflowOperation
from temporalio.common import WorkflowIDConflictPolicy
from temporalio.worker import Worker

from initiative_workflow import (
    HandoffRequest,
    HandoffResult,
    InitiativeWorkflow,
    OverrideRequest,
    OverrideResult,
    run_check,
)

TEMPORAL_ADDRESS = "127.0.0.1:7233"
NAMESPACE = "mandate-poc"
TASK_QUEUE = "mandate-poc-initiative"
PORT = int(os.environ.get("POC_MCP_PORT", "8061"))
TOKEN_FILE = Path(os.path.expanduser("~/.mandate/secrets/poc/handoff-mcp.token"))
LOG_FILE = Path(__file__).with_name("service-log.jsonl")
# Headers the gateway may forward about the caller (never the Authorization header).
CONTEXT_HEADER_PREFIXES = ("x-paperclip-", "x-mcp-", "mcp-")

log = logging.getLogger("poc6a")
_client: Client | None = None


def _event(kind: str, **fields: object) -> None:
    line = json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "kind": kind,
                       **fields}, default=str)
    log.info(line)
    with LOG_FILE.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def workflow_id(initiative: str) -> str:
    return f"initiative-{initiative}"


mcp = FastMCP(
    "mandate",
    instructions="Mandate, the trust layer. Call `handoff` when your step is done and check.py "
    "passed; Mandate judges it again and answers accepted or refused with findings.",
    host="0.0.0.0",
    port=PORT,
    stateless_http=True,
    json_response=True,
    transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=[f"host.docker.internal:{PORT}", f"127.0.0.1:{PORT}", f"localhost:{PORT}"],
        allowed_origins=[],
    ),
)


@mcp.tool(
    name="handoff",
    description=(
        "Hand your finished step to Mandate. Give the initiative id, the step (the workflow node "
        "you ran, e.g. write-outline) and the handoff path check.py printed (e.g. "
        "docs/outline/INIT-X.md). Mandate re-runs check.py on the desk and answers "
        "status=accepted, or status=refused with a refusal type and findings to fix."
    ),
)
async def handoff(initiative: str, step: str, handoff_path: str, ctx: Context) -> dict[str, object]:
    caller: dict[str, str] = {}
    request = ctx.request_context.request
    if isinstance(request, Request):
        caller = {k: v for k, v in request.headers.items() if k.startswith(CONTEXT_HEADER_PREFIXES)}
    started = time.monotonic()
    _event("tool_call", tool="handoff", initiative=initiative, step=step,
           handoff_path=handoff_path, caller=caller)
    assert _client is not None
    start_op = WithStartWorkflowOperation(
        InitiativeWorkflow.run, initiative, id=workflow_id(initiative), task_queue=TASK_QUEUE,
        id_conflict_policy=WorkflowIDConflictPolicy.USE_EXISTING,
    )
    result: HandoffResult = await _client.execute_update_with_start_workflow(
        InitiativeWorkflow.handoff,
        HandoffRequest(initiative, step, handoff_path, caller),
        start_workflow_operation=start_op,
    )
    handle = await start_op.workflow_handle()
    elapsed_ms = int((time.monotonic() - started) * 1000)
    out = asdict(result) | {"workflow_id": handle.id, "run_id": handle.result_run_id,
                            "tool_elapsed_ms": elapsed_ms}
    _event("tool_result", tool="handoff", **out)
    return out


APPROVED_SESSION_PREFIX = "approved-action:"


@mcp.tool(
    name="override_cap",
    description=(
        "Ask for an override when a loop has reached its round cap (or another policy cap) and "
        "you believe one more round is right. Give the initiative id, the step and your reason. "
        "A person must approve this call in Paperclip before it runs; Mandate records the "
        "approved override and answers status=override_recorded."
    ),
)
async def override_cap(initiative: str, step: str, reason: str, ctx: Context) -> dict[str, object]:
    caller: dict[str, str] = {}
    request = ctx.request_context.request
    if isinstance(request, Request):
        caller = {k: v for k, v in request.headers.items() if k.startswith(CONTEXT_HEADER_PREFIXES)}
    session = caller.get("x-paperclip-gateway-session-id", "")
    approved = session[len(APPROVED_SESSION_PREFIX):] if session.startswith(
        APPROVED_SESSION_PREFIX) else ""
    _event("tool_call", tool="override_cap", initiative=initiative, step=step, reason=reason,
           approved_action_request_id=approved, caller=caller)
    assert _client is not None
    start_op = WithStartWorkflowOperation(
        InitiativeWorkflow.run, initiative, id=workflow_id(initiative), task_queue=TASK_QUEUE,
        id_conflict_policy=WorkflowIDConflictPolicy.USE_EXISTING,
    )
    result: OverrideResult = await _client.execute_update_with_start_workflow(
        InitiativeWorkflow.override_cap,
        OverrideRequest(initiative, step, reason, approved, caller),
        start_workflow_operation=start_op,
    )
    handle = await start_op.workflow_handle()
    out = asdict(result) | {"workflow_id": handle.id, "run_id": handle.result_run_id}
    _event("tool_result", tool="override_cap", **out)
    return out


def _bearer_guard(token: str) -> Callable[[Request, Callable[[Request], Awaitable[Response]]],
                                          Awaitable[Response]]:
    async def guard(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        auth = request.headers.get("authorization", "")
        if not secrets.compare_digest(auth, f"Bearer {token}"):
            _event("auth_refused", path=request.url.path, client=str(request.client))
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        _event("http", method=request.method, path=request.url.path,
               headers={k: v for k, v in request.headers.items() if k != "authorization"})
        return await call_next(request)

    return guard


@contextlib.asynccontextmanager
async def _temporal_worker() -> AsyncIterator[None]:
    global _client
    _client = await Client.connect(TEMPORAL_ADDRESS, namespace=NAMESPACE)
    worker = Worker(_client, task_queue=TASK_QUEUE, workflows=[InitiativeWorkflow],
                    activities=[run_check])
    task = asyncio.create_task(worker.run())
    _event("worker_started", namespace=NAMESPACE, task_queue=TASK_QUEUE)
    try:
        yield
    finally:
        await worker.shutdown()
        task.cancel()


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    token = TOKEN_FILE.read_text(encoding="utf-8").strip()
    if not token:
        raise SystemExit(f"empty token file {TOKEN_FILE}")
    app = mcp.streamable_http_app()
    app.add_middleware(BaseHTTPMiddleware, dispatch=_bearer_guard(token))
    async with _temporal_worker():
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=PORT, log_level="info"))
        await server.serve()


if __name__ == "__main__":
    asyncio.run(main())
