"""Mandate's real container for integration tests: every service started against the verify
deployment's infrastructure (the settings come from .env.verify through make verify)."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from injector import Injector

from src.configs.base_settings import BaseSettings
from src.di.dependency_container import (
    close_all_services,
    configure_container,
    initialize_all_services,
    reset_container,
)


@asynccontextmanager
async def live_container() -> AsyncGenerator[Injector]:
    reset_container()
    BaseSettings.clear_instances()
    container = configure_container()
    await initialize_all_services()
    try:
        yield container
    finally:
        await close_all_services()
        reset_container()
