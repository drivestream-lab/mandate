"""Paperclip settings (prefix PAPERCLIP): the pinned instance, Mandate's company, the board key."""

from typing import ClassVar

from pydantic import Field, SecretStr

from src.configs.base_settings import BaseSettings
from src.configs.secret_file import SecretFilePath, read_secret_file

PINNED_PAPERCLIP_COMMIT = "a665ed6a1b990a96f11f73ea7bd73a8228e511e9"
"""The one Paperclip build Mandate runs on (ADR-002). Code only: no setting can replace it."""


class PaperclipSettings(BaseSettings):
    PREFIX: ClassVar[str] = "PAPERCLIP"

    host: str = Field(description="Paperclip's host")
    port: int = Field(default=3190)
    company_id: str = Field(min_length=1, description="The existing company Mandate works in")
    board_key_file: SecretFilePath = Field(description="File holding Mandate's board key")
    request_timeout_seconds: float = Field(default=30.0, gt=0)

    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}/api"

    def board_key(self) -> SecretStr:
        return read_secret_file(self.board_key_file)
