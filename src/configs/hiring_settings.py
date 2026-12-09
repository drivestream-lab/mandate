"""Hiring settings (prefix HIRING): where the hiring manifests per pin live (ADR-009), and how long
a hire waits on Paperclip for the model test-opens (D7)."""

from typing import ClassVar

from pydantic import Field

from src.configs.base_settings import BaseSettings


class HiringSettings(BaseSettings):
    PREFIX: ClassVar[str] = "HIRING"

    config_dir: str = Field(
        default="config/pins", description="Holds <pin>/hiring.yaml and the files it names"
    )
    model_check_timeout_seconds: float = Field(default=600.0, gt=0)
