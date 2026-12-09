"""create_app(): the API process's FastAPI app, wired through the one container."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from src.api.health.health_router import router as health_router
from src.di.dependency_container import (
    close_all_services,
    configure_container,
    initialize_all_services,
)
from src.exceptions.app_exceptions import BaseAppException
from src.logging import get_logger
from src.logging.logging_context import logging_context
from src.logging.logging_setup import setup_logging
from src.models.error_models import ErrorBody, ErrorResponse

logger = get_logger()


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None]:
    with logging_context():
        await initialize_all_services()
        logger.info("Mandate API started")
    yield
    with logging_context():
        await close_all_services()
        logger.info("Mandate API stopped")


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
    app = FastAPI(title="Mandate", lifespan=lifespan, docs_url=None, redoc_url=None)
    app.add_exception_handler(BaseAppException, _app_exception_handler)
    app.include_router(health_router)
    return app
