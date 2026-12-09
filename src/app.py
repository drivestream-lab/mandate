"""create_app(): the API process's FastAPI app, wired through the one container."""

from collections.abc import AsyncGenerator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from mcp.server.fastmcp import FastMCP

from src.api.github_front.github_front_route import github_front_route
from src.api.health.health_router import router as health_router
from src.api.mcp.connector_guard import ConnectorGuard
from src.api.mcp.mcp_server import build_mcp_server
from src.api.v1.operator_router import router as operator_router
from src.business_services.github_front.github_front_service import GitHubFrontService
from src.business_services.handoff.ask_service import AskService
from src.business_services.handoff.authorise_service import AuthoriseService
from src.business_services.handoff.handoff_service import HandoffService
from src.configs.mcp_settings import McpSettings
from src.di.dependency_container import (
    close_all_services,
    configure_container,
    initialize_all_services,
    provide_service,
)
from src.exceptions.app_exceptions import BaseAppException
from src.logging import get_logger
from src.logging.logging_context import logging_context
from src.logging.logging_setup import setup_logging
from src.models.error_models import ErrorBody, ErrorResponse

logger = get_logger()


def _lifespan(mcp_server: FastMCP) -> Callable[[FastAPI], AbstractAsyncContextManager[None]]:
    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncGenerator[None]:
        with logging_context():
            await initialize_all_services()
            logger.info("Mandate API started")
        async with mcp_server.session_manager.run():
            yield
        with logging_context():
            await close_all_services()
            logger.info("Mandate API stopped")

    return lifespan


async def _app_exception_handler(request: Request, error: Exception) -> JSONResponse:
    status_code = error.status_code if isinstance(error, BaseAppException) else 500
    code = error.code if isinstance(error, BaseAppException) else "INTERNAL"
    message = error.message if isinstance(error, BaseAppException) else "internal error"
    correlation_id = request.headers.get("x-correlation-id", "")
    body = ErrorResponse(error=ErrorBody(code=code, message=message), correlation_id=correlation_id)
    return JSONResponse(status_code=status_code, content=body.model_dump(mode="json"))


def create_app() -> FastAPI:
    """Load settings and build the container (failing fast on a missing secret), then the app."""
    setup_logging()
    configure_container()
    mcp_settings = McpSettings.get_instance()
    mcp_server = build_mcp_server(
        provide_service(HandoffService),
        provide_service(AskService),
        provide_service(AuthoriseService),
        mcp_settings,
    )
    mcp_app = mcp_server.streamable_http_app()
    mcp_app.router.routes.insert(0, github_front_route(provide_service(GitHubFrontService)))
    app = FastAPI(title="Mandate", lifespan=_lifespan(mcp_server), docs_url=None, redoc_url=None)
    app.add_exception_handler(BaseAppException, _app_exception_handler)
    app.include_router(health_router)
    app.include_router(operator_router)
    # Last: everything FastAPI does not route (/mcp and /github/mcp) goes to the MCP app, behind
    # the connector's bearer token.
    app.mount("/", ConnectorGuard(mcp_app, mcp_settings.connector_token().get_secret_value()))
    return app
