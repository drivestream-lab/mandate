"""Correlation ids: every log inside a request, job or workflow activity carries one."""

import uuid
from collections.abc import Generator
from contextlib import contextmanager

from loguru import logger


@contextmanager
def logging_context(correlation_id: str | None = None) -> Generator[str]:
    """Bind a correlation id (a new one when none is given) to every log in this scope."""
    bound = correlation_id or str(uuid.uuid4())
    with logger.contextualize(correlation_id=bound):
        yield bound
