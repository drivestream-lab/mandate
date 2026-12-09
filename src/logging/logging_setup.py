"""Loguru setup: text locally, one flat JSON object per line when deployed (logging-loguru.mdc)."""

import json
import logging
import sys
import threading

from loguru import logger

from src.configs.app_settings import AppSettings, LogFormatType
from src.models.log_models import SerializedLogLine

SERVICE_NAME = "mandate"
_TEXT_FORMAT = (
    "<green>{time:YYYY-MM-DD HH:mm:ss.SSS}</green> | <level>{level: <8}</level> | "
    "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> | {message} | {extra}"
)
_setup_lock = threading.Lock()
_is_setup = False


def flat_json_line(serialized: str, environment: str) -> str:
    """One flat JSON object for a loguru serialized record, with the required top-level fields."""
    line = SerializedLogLine.model_validate_json(serialized)
    record = line.record
    output: dict[str, object] = {
        "timestamp": record.time.repr,
        "level": record.level.name,
        "message": record.message,
        "logger": record.name,
        "function": record.function,
        "line": record.line,
    }
    for key, value in record.extra.items():
        output.setdefault(key, value)
    if record.exception is not None:
        output["exception"] = f"{record.exception.type}: {record.exception.value}"
    output["service"] = SERVICE_NAME
    output["environment"] = environment
    output.setdefault("correlation_id", "")
    return json.dumps(output, default=str)


class _FlatJsonSink:
    def __init__(self, environment: str) -> None:
        self._environment = environment

    def write(self, message: str) -> None:
        sys.stdout.write(flat_json_line(message, self._environment) + "\n")
        sys.stdout.flush()


class _InterceptHandler(logging.Handler):
    """Send stdlib records (uvicorn, temporalio, sqlalchemy) to loguru."""

    def emit(self, record: logging.LogRecord) -> None:
        logger.opt(depth=6, exception=record.exc_info).log(record.levelname, record.getMessage())


def setup_logging() -> None:
    """Configure loguru and the stdlib root level from AppSettings, once per process."""
    global _is_setup
    with _setup_lock:
        if _is_setup:
            return
        settings = AppSettings.get_instance()
        logger.remove()
        if settings.log_format is LogFormatType.JSON:
            logger.add(
                _FlatJsonSink(settings.environment).write,
                level=settings.log_level,
                serialize=True,
            )
        else:
            logger.add(sys.stdout, level=settings.log_level, format=_TEXT_FORMAT)
        logger.configure(
            extra={
                "service": SERVICE_NAME,
                "environment": settings.environment,
                "correlation_id": "",
            },
        )
        root = logging.getLogger()
        root.handlers.clear()
        root.addHandler(_InterceptHandler())
        root.setLevel(settings.log_level)
        _is_setup = True
