"""Mandate's MCP interface (ADR-004): streamable HTTP at /mcp behind the connector's bearer token.

Each tool is declared in models/tool_models.py with its risk annotations and its explicit gateway
policy (HIR-03); the caller's x-paperclip-* headers are read into a typed CallerContext.
"""

from mcp.server.fastmcp import Context, FastMCP
from mcp.server.session import ServerSession
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from starlette.requests import Request

from src.business_services.handoff.ask_service import AskService
from src.business_services.handoff.authorise_service import AuthoriseService
from src.business_services.handoff.handoff_service import HandoffService
from src.configs.mcp_settings import McpSettings
from src.models.tool_models import (
    ASK_TOOL,
    AUTHORISE_TOOL,
    HANDOFF_TOOL,
    AskAnswer,
    AuthoriseAnswer,
    AuthoriseDecisionType,
    CallerContext,
    HandoffAnswer,
    ToolDeclaration,
)

CALLER_HEADER_PREFIX = "x-paperclip-"
_CALLER_FIELDS = frozenset(CallerContext.model_fields)


def caller_context(headers: dict[str, str]) -> CallerContext:
    """The gateway's forwarded caller headers, e.g. x-paperclip-agent-id, as a typed model."""
    lowered = {name.lower(): value for name, value in headers.items()}
    fields = {
        name.removeprefix(CALLER_HEADER_PREFIX).replace("-", "_"): value
        for name, value in lowered.items()
        if name.startswith(CALLER_HEADER_PREFIX)
    }
    return CallerContext.model_validate({k: v for k, v in fields.items() if k in _CALLER_FIELDS})


def tool_annotations(declaration: ToolDeclaration) -> ToolAnnotations:
    return ToolAnnotations(
        title=declaration.title,
        readOnlyHint=declaration.read_only,
        destructiveHint=declaration.destructive,
        idempotentHint=declaration.idempotent,
        openWorldHint=declaration.open_world,
    )


def _headers(context: Context[ServerSession, object, Request]) -> dict[str, str]:
    request = context.request_context.request
    if not isinstance(request, Request):
        return {}
    return {name.lower(): value for name, value in request.headers.items()}


def build_mcp_server(
    handoff: HandoffService, ask: AskService, authorise: AuthoriseService, settings: McpSettings
) -> FastMCP:
    server = FastMCP(
        "mandate",
        instructions=(
            "Mandate, the trust layer. Call `handoff` when your step is done; Mandate runs the "
            "pin's check.py on the desk and answers accepted, refused with findings, or queued. "
            "Call `ask` to put a question to its owner; then block your issue on the question. "
            "As an external action's authoriser, call `authorise` to authorise or hold it."
        ),
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=[h.strip() for h in settings.allowed_hosts.split(",") if h.strip()],
            allowed_origins=[],
        ),
    )

    @server.tool(
        name=HANDOFF_TOOL.name,
        title=HANDOFF_TOOL.title,
        description=HANDOFF_TOOL.description,
        annotations=tool_annotations(HANDOFF_TOOL),
    )
    async def handoff_tool(
        initiative: str, step: str, handoff_path: str, ctx: Context[ServerSession, object, Request]
    ) -> HandoffAnswer:
        return await handoff.handoff(caller_context(_headers(ctx)), initiative, step, handoff_path)

    @server.tool(
        name=ASK_TOOL.name,
        title=ASK_TOOL.title,
        description=ASK_TOOL.description,
        annotations=tool_annotations(ASK_TOOL),
    )
    async def ask_tool(
        initiative: str,
        step: str,
        owner: str,
        question: str,
        options: list[str],
        ctx: Context[ServerSession, object, Request],
    ) -> AskAnswer:
        return await ask.ask(
            caller_context(_headers(ctx)), initiative, step, owner, question, options
        )

    @server.tool(
        name=AUTHORISE_TOOL.name,
        title=AUTHORISE_TOOL.title,
        description=AUTHORISE_TOOL.description,
        annotations=tool_annotations(AUTHORISE_TOOL),
    )
    async def authorise_tool(
        initiative: str,
        step: str,
        decision: AuthoriseDecisionType,
        reason: str,
        ctx: Context[ServerSession, object, Request],
    ) -> AuthoriseAnswer:
        return await authorise.authorise(
            caller_context(_headers(ctx)), initiative, step, decision, reason
        )

    _ = (handoff_tool, ask_tool, authorise_tool)  # registered by the decorator
    return server
