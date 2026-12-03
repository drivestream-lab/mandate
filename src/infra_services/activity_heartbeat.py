"""Heartbeats for a long activity: a worker that is killed hard stops beating, so Temporal retries
the activity in minutes instead of waiting out its whole window."""

import asyncio
from collections.abc import Awaitable

from temporalio import activity

BEAT_SECONDS = 10.0


async def with_heartbeat[T](work: Awaitable[T], every: float = BEAT_SECONDS) -> T:
    """Run `work` while beating every `every` seconds."""

    async def beat() -> None:
        while True:
            await asyncio.sleep(every)
            activity.heartbeat()

    task = asyncio.create_task(beat())
    try:
        return await work
    finally:
        task.cancel()
