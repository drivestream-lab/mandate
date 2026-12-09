"""Scratch Mandate service for PoC 6 (G0, deleted in G2).

One host process that:
- serves Mandate's MCP server at /mcp (tools `handoff`, `override_cap`, `sign_gate`) for the
  Paperclip connection "Mandate";
- fronts GitHub's official github-mcp-server (read-only, its own container on 127.0.0.1:8083) at
  /github/mcp for the Paperclip connection "Mandate GitHub (read-only)": it checks Paperclip's
  bearer key, then replaces it with mandate-test-3's installation token, minted and refreshed
  here, so the GitHub token never reaches Paperclip or an agent;
- runs the Temporal worker for InitiativeWorkflow and GateWorkflow.

Run: .venv/bin/python mandate_service.py   (see README.md)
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

import httpx
import uvicorn
from mcp.server.fastmcp import Context, FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from starlette.background import BackgroundTask
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route
from temporalio.client import (
    Client,
    WithStartWorkflowOperation,
    WorkflowUpdateHandle,
    WorkflowUpdateStage,
)
from temporalio.common import WorkflowIDConflictPolicy
from temporalio.worker import Worker

import github_app
import paperclip_api
from activities import ALL_ACTIVITIES
from github_app import AppRoleType
from workflows import (
    GateResult,
    GateWorkflow,
    HandoffRequest,
    HandoffResult,
    InitiativeWorkflow,
    OverrideRequest,
    OverrideResult,
    SignGateRequest,
)

TEMPORAL_ADDRESS = "127.0.0.1:7233"
NAMESPACE = "mandate-poc"
TASK_QUEUE = "mandate-poc-g0-6"
PORT = int(os.environ.get("POC_MCP_PORT", "8061"))
GITHUB_MCP_UPSTREAM = "http://127.0.0.1:8083/"
TOKEN_FILE = Path(os.path.expanduser("~/.mandate/secrets/poc/handoff-mcp.token"))
LOG_FILE = Path(__file__).with_name("service-log.jsonl")
CONTEXT_HEADER_PREFIXES = ("x-paperclip-", "x-mcp-", "mcp-")
FORWARD_TO_GITHUB = ("content-type", "accept", "last-event-id")  # plus every mcp-* header
FORWARD_FROM_GITHUB = ("content-type", "mcp-session-id", "cache-control")

log = logging.getLogger("poc6")
_client: Client | None = None
_http: httpx.AsyncClient | None = None


def _event(kind: str, **fields: object) -> None:
    line = json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "kind": kind,
                       **fields}, default=str)
    log.info(line)
    with LOG_FILE.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def _caller(ctx: Context) -> dict[str, str]:
    request = ctx.request_context.request
    if isinstance(request, Request):
        return {k: v for k, v in request.headers.items() if k.startswith(CONTEXT_HEADER_PREFIXES)}
    return {}


def _start_op(initiative: str) -> WithStartWorkflowOperation:
    return WithStartWorkflowOperation(
        InitiativeWorkflow.run, initiative, id=f"initiative-{initiative}", task_queue=TASK_QUEUE,
        id_conflict_policy=WorkflowIDConflictPolicy.USE_EXISTING)


mcp = FastMCP(
    "mandate",
    instructions="Mandate, the trust layer. Call `handoff` when your step is done and check.py "
    "passed. A gate's decider calls `sign_gate` with its decision; Mandate does the signing.",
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
        "you ran, e.g. write-prd) and the handoff path check.py printed (e.g. "
        "docs/prd/INIT-X.md). Mandate re-runs check.py on the desk and answers status=accepted "
        "(then its forge commits your files to the pull request), or status=refused with "
        "findings to fix."
    ),
)
async def handoff(initiative: str, step: str, handoff_path: str, ctx: Context) -> dict[str, object]:
    caller = _caller(ctx)
    started = time.monotonic()
    _event("tool_call", tool="handoff", initiative=initiative, step=step,
           handoff_path=handoff_path, caller=caller)
    assert _client is not None
    op = _start_op(initiative)
    result: HandoffResult = await _client.execute_update_with_start_workflow(
        InitiativeWorkflow.handoff, HandoffRequest(initiative, step, handoff_path, caller),
        start_workflow_operation=op)
    handle = await op.workflow_handle()
    out = asdict(result) | {"workflow_id": handle.id,
                            "tool_elapsed_ms": int((time.monotonic() - started) * 1000)}
    _event("tool_result", tool="handoff", **out)
    return out


@mcp.tool(
    name="sign_gate",
    description=(
        "For a gate's decider only. Give your decision on a merge gate: the initiative id, the "
        "gate (e.g. prd), verdict `approve` or `refuse`, and your numbered reasons (quote every "
        "accepted risk). Mandate re-reads the facts with check.py, and on approve drops the "
        "walk-time papers, attests, posts the Approve review and the mandate/gate-decision check "
        "as the gate App. It answers status=approved or status=refused with the reason."
    ),
)
async def sign_gate(initiative: str, gate: str, verdict: str, reasons: str,
                    ctx: Context) -> dict[str, object]:
    caller = _caller(ctx)
    started = time.monotonic()
    _event("tool_call", tool="sign_gate", initiative=initiative, gate=gate, verdict=verdict,
           reasons=reasons, caller=caller)
    assert _client is not None
    op = _start_op(initiative)
    handle = await _client.start_update_with_start_workflow(
        InitiativeWorkflow.sign_gate, SignGateRequest(initiative, gate, verdict, reasons, caller),
        start_workflow_operation=op, wait_for_stage=WorkflowUpdateStage.ACCEPTED)
    try:
        result: GateResult = await asyncio.wait_for(asyncio.shield(handle.result()),
                                                    SIGN_GATE_WAIT_S)
    except TimeoutError:
        # The gateway gives a tool call 10 s by default; the gate visit goes on in Temporal and
        # Mandate posts its result on the caller's issue when it ends.
        issue = caller.get("x-paperclip-issue-id", "")
        _BACKGROUND.add(asyncio.create_task(_post_gate_result_later(handle, issue)))
        out: dict[str, object] = {"status": "in_progress", "initiative": initiative, "gate": gate,
                                  "note": "Mandate is signing; the result will be posted on this "
                                  "issue as a comment when the gate visit ends.",
                                  "tool_elapsed_ms": int((time.monotonic() - started) * 1000)}
        _event("tool_result", tool="sign_gate", **out)
        return out
    out = asdict(result) | {"tool_elapsed_ms": int((time.monotonic() - started) * 1000)}
    out.pop("gated_blobs", None)
    _event("tool_result", tool="sign_gate", **out)
    return out


SIGN_GATE_WAIT_S = 8.0
_BACKGROUND: set[asyncio.Task[None]] = set()


def _gate_comment(r: GateResult) -> str:
    lines = [f"**Mandate: {r.gate} gate visit {r.visit} {r.status}**"
             + (f" ({r.refusal})" if r.refusal else ""),
             f"- signed head: `{r.head}`", f"- facts-head: `{r.facts_head}`",
             f"- review: {r.review_url or 'none'}", f"- PR comment: {r.comment_url or 'none'}",
             f"- mandate/gate-decision: {r.status_state}", f"- labels: {', '.join(r.labels)}",
             f"- dropped: {', '.join(r.dropped) or 'nothing'}",
             f"- gate workflow: http://localhost:8233/namespaces/mandate-poc/workflows/{r.workflow_id}"]
    lines += [f"- finding `{f['code']}`: {f['message']}" for f in r.findings]
    return "\n".join(lines)


async def _post_gate_result_later(handle: WorkflowUpdateHandle[GateResult], issue: str) -> None:
    result = await handle.result()
    out = asdict(result)
    out.pop("gated_blobs", None)
    _event("tool_result_late", tool="sign_gate", issue=issue, **out)
    if not issue:
        return

    def post() -> None:
        with paperclip_api.client() as c:
            paperclip_api.call(c, "POST", f"/issues/{issue}/comments", {"body": _gate_comment(result)})

    await asyncio.to_thread(post)
    _event("gate_result_posted", issue=issue)


APPROVED_SESSION_PREFIX = "approved-action:"


@mcp.tool(
    name="override_cap",
    description=(
        "Ask for an override when a loop has reached its round cap and you believe one more "
        "round is right. Give the initiative id, the step and your reason. A person must approve "
        "this call in Paperclip before it runs; Mandate records the approved override."
    ),
)
async def override_cap(initiative: str, step: str, reason: str, ctx: Context) -> dict[str, object]:
    caller = _caller(ctx)
    session = caller.get("x-paperclip-gateway-session-id", "")
    approved = session.removeprefix(APPROVED_SESSION_PREFIX) if session.startswith(
        APPROVED_SESSION_PREFIX) else ""
    _event("tool_call", tool="override_cap", initiative=initiative, step=step, reason=reason,
           approved_action_request_id=approved, caller=caller)
    assert _client is not None
    result: OverrideResult = await _client.execute_update_with_start_workflow(
        InitiativeWorkflow.override_cap, OverrideRequest(initiative, step, reason, approved, caller),
        start_workflow_operation=_start_op(initiative))
    out = asdict(result)
    _event("tool_result", tool="override_cap", **out)
    return out


async def github_proxy(request: Request) -> Response:
    """Front github-mcp-server: Paperclip's key is checked by the guard, the App token goes upstream."""
    assert _http is not None
    body = await request.body()
    caller = {k: v for k, v in request.headers.items() if k.startswith(CONTEXT_HEADER_PREFIXES)}
    with contextlib.suppress(ValueError):
        msg = json.loads(body) if body else {}
        if isinstance(msg, dict) and msg.get("method") == "tools/call":
            _event("github_tool_call", tool=msg.get("params", {}).get("name"),
                   arguments=msg.get("params", {}).get("arguments"), caller=caller)
    headers = {k: v for k, v in request.headers.items()
               if k.lower() in FORWARD_TO_GITHUB or k.lower().startswith("mcp-")}
    token = await asyncio.to_thread(github_app.installation_token, AppRoleType.REVIEW)
    headers["authorization"] = f"Bearer {token}"
    upstream = await _http.send(_http.build_request(
        request.method, GITHUB_MCP_UPSTREAM, headers=headers, content=body), stream=True)
    out_headers = {k: v for k, v in upstream.headers.items() if k.lower() in FORWARD_FROM_GITHUB}
    if upstream.status_code >= 400:
        detail = (await upstream.aread()).decode(errors="replace")[:600]
        _event("github_upstream_error", status=upstream.status_code, request=body.decode()[:800],
               response=detail)
        await upstream.aclose()
        return Response(detail, status_code=upstream.status_code, headers=out_headers)
    return StreamingResponse(upstream.aiter_raw(), status_code=upstream.status_code,
                             headers=out_headers, background=BackgroundTask(upstream.aclose))


def _bearer_guard(token: str) -> Callable[[Request, Callable[[Request], Awaitable[Response]]],
                                          Awaitable[Response]]:
    async def guard(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        if not secrets.compare_digest(request.headers.get("authorization", ""), f"Bearer {token}"):
            _event("auth_refused", path=request.url.path, client=str(request.client))
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        _event("http", method=request.method, path=request.url.path,
               headers={k: v for k, v in request.headers.items() if k != "authorization"})
        return await call_next(request)

    return guard


@contextlib.asynccontextmanager
async def _temporal_worker() -> AsyncIterator[None]:
    global _client, _http
    _client = await Client.connect(TEMPORAL_ADDRESS, namespace=NAMESPACE)
    _http = httpx.AsyncClient(timeout=httpx.Timeout(60, read=300))
    worker = Worker(_client, task_queue=TASK_QUEUE, workflows=[InitiativeWorkflow, GateWorkflow],
                    activities=ALL_ACTIVITIES)
    task = asyncio.create_task(worker.run())
    _event("worker_started", namespace=NAMESPACE, task_queue=TASK_QUEUE)
    try:
        yield
    finally:
        await worker.shutdown()
        task.cancel()
        await _http.aclose()


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    token = TOKEN_FILE.read_text(encoding="utf-8").strip()
    if not token:
        raise SystemExit(f"empty token file {TOKEN_FILE}")
    app = mcp.streamable_http_app()
    app.router.routes.insert(0, Route("/github/mcp", github_proxy, methods=["GET", "POST", "DELETE"]))
    app.add_middleware(BaseHTTPMiddleware, dispatch=_bearer_guard(token))
    async with _temporal_worker():
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=PORT, log_level="info"))
        await server.serve()


if __name__ == "__main__":
    asyncio.run(main())
