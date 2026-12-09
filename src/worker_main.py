"""The worker process: Mandate's Temporal worker (ADR-001)."""

import asyncio
import signal

from temporalio.worker import Worker

from src.activities.activity_registry import activity_handlers
from src.di.dependency_container import (
    close_all_services,
    configure_container,
    get_container,
    initialize_all_services,
)
from src.infra_services.temporal_client_service import TemporalClientService
from src.workflows.workflow_registry import WORKFLOWS
from src.logging import get_logger
from src.logging.logging_context import logging_context
from src.logging.logging_setup import setup_logging

logger = get_logger()


async def run_worker() -> None:
    """Start every service, then run the Temporal worker until SIGTERM or SIGINT."""
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for signal_number in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(signal_number, stop.set)
    with logging_context():
        await initialize_all_services()
        container = get_container()
        temporal = container.get(TemporalClientService)
        worker = Worker(
            temporal.client,
            task_queue=temporal.task_queue,
            workflows=list(WORKFLOWS),
            activities=list(activity_handlers(container).values()),
        )
        logger.info(f"Mandate worker started on task queue {temporal.task_queue}")
        try:
            async with worker:
                await stop.wait()
        finally:
            await close_all_services()
            logger.info("Mandate worker stopped")


def main() -> None:
    setup_logging()
    configure_container()
    asyncio.run(run_worker())


if __name__ == "__main__":
    main()
