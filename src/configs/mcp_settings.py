"""Mandate's MCP interface settings (prefix MCP): the connector's bearer token file, the hosts the
gateway may address Mandate by, and the gateway's tool timeout (ADR-004, A4)."""

from typing import ClassVar

from pydantic import Field, SecretStr

from src.configs.base_settings import BaseSettings
from src.configs.secret_file import SecretFilePath, read_secret_file


class McpSettings(BaseSettings):
    PREFIX: ClassVar[str] = "MCP"

    connector_token_file: SecretFilePath = Field(
        description="The bearer token Paperclip's gateway sends on every /mcp call"
    )
    allowed_hosts: str = Field(
        default="127.0.0.1:*,localhost:*,host.docker.internal:*",
        description="Comma-separated Host values accepted (DNS-rebinding protection)",
    )
    gateway_timeout_seconds: float = Field(default=10.0, gt=0, le=60)
    github_upstream_url: str = Field(
        default="http://github-mcp-server:8082/",
        description="GitHub's read-only github-mcp-server, fronted at /github/mcp",
    )
    gateway_base_url: str | None = Field(
        default=None,
        description="How Paperclip's gateway reaches this deployment, e.g. "
        "http://host.docker.internal:8070; the hire registers <it>/mcp and <it>/github/mcp",
    )
    connection_label: str = Field(
        default="verify",
        min_length=1,
        description="Names this deployment's connections on the gateway, e.g. Mandate (verify)",
    )
    answer_margin_seconds: float = Field(
        default=2.0, ge=0, description="Answer this long before the gateway gives up"
    )

    def connector_token(self) -> SecretStr:
        return read_secret_file(self.connector_token_file)

    def answer_budget_seconds(self) -> float:
        return max(self.gateway_timeout_seconds - self.answer_margin_seconds, 1.0)
