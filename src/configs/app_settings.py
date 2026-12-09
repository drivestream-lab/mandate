"""Process-wide settings: environment, logging and the API's bind address."""

from enum import StrEnum
from typing import ClassVar, Literal

from pydantic import Field

from src.configs.base_settings import BaseSettings

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]
"""Log levels loguru and the stdlib root logger share."""


class LogFormatType(StrEnum):
    """Text for local runs, one JSON object per line when deployed."""

    TEXT = "text"
    JSON = "json"


class AppSettings(BaseSettings):
    """Settings every process reads (prefix APP)."""

    PREFIX: ClassVar[str] = "APP"

    environment: Literal["development", "verify", "lab", "production"] = Field(
        default="development", description="Where Mandate runs; stamped on every log line"
    )
    host: str = Field(default="127.0.0.1", description="The API's bind address")
    port: int = Field(default=8000, description="The API's port")
    log_level: LogLevel = Field(default="INFO")
    log_format: LogFormatType = Field(default=LogFormatType.TEXT)
    release: str = Field(
        default="local", min_length=1, description="Mandate's release, stamped on ledger entries"
    )
