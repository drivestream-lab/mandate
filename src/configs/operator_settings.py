"""The operator token: the shared secret every operator ingress call carries (ADR-005)."""

from typing import ClassVar

from pydantic import Field, SecretStr

from src.configs.base_settings import BaseSettings
from src.configs.secret_file import SecretFilePath, read_secret_file


class OperatorSettings(BaseSettings):
    """Settings for the operator ingress (prefix OPERATOR)."""

    PREFIX: ClassVar[str] = "OPERATOR"

    token_file: SecretFilePath = Field(
        description="File holding the operator token, under ~/.mandate/secrets/<env>/"
    )

    def token(self) -> SecretStr:
        """The operator token, read from its file."""
        return read_secret_file(self.token_file)
