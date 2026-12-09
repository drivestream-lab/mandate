"""Temporal settings (prefix TEMPORAL): the existing server, its namespace and this deployment's
task queue (one per purpose, so a verify and a walk deployment never take each other's tasks)."""

from typing import ClassVar

from pydantic import Field

from src.configs.base_settings import BaseSettings


class TemporalSettings(BaseSettings):
    PREFIX: ClassVar[str] = "TEMPORAL"

    host: str = Field(description="Temporal's frontend host")
    port: int = Field(default=7233)
    namespace: str = Field(min_length=1)
    task_queue: str = Field(min_length=1)

    def address(self) -> str:
        return f"{self.host}:{self.port}"
