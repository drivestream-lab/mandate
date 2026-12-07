"""Pin script settings: how the pinned release's scripts are run."""

from typing import ClassVar

from pydantic import Field

from src.configs.base_settings import BaseSettings
from src.models.pin_script_models import PinScriptsBackendType


class PinScriptsSettings(BaseSettings):
    PREFIX: ClassVar[str] = "PIN_SCRIPTS"

    backend: PinScriptsBackendType = Field(default=PinScriptsBackendType.SUBPROCESS)
    python: str = Field(default="python3", description="The interpreter, run with -I")
    timeout_seconds: float = Field(default=120.0, gt=0)
    max_output_bytes: int = Field(default=2_000_000, gt=0)
