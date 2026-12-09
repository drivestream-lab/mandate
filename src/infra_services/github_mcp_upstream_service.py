"""The HTTP client to GitHub's read-only github-mcp-server sidecar (D23); it never publishes a port
of its own, and only this service talks to it."""

import httpx
from injector import inject

from src.configs.mcp_settings import McpSettings
from src.infra_services.base_infra_service import BaseInfraService
from src.models.github_front_models import FrontReply, FrontRequest


class GitHubMcpUpstreamService(BaseInfraService):
    @inject
    def __init__(self) -> None:
        self._url = McpSettings.get_instance().github_upstream_url
        self._client: httpx.AsyncClient | None = None

    async def initialize(self) -> None:
        self._client = httpx.AsyncClient(timeout=60.0)

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def health_check(self) -> bool:
        return self._client is not None

    async def send(self, request: FrontRequest) -> FrontReply:
        if self._client is None:
            raise RuntimeError("GitHubMcpUpstreamService is not open")
        response = await self._client.request(
            request.method, self._url, headers=request.headers, content=request.content
        )
        return FrontReply(
            status_code=response.status_code,
            headers=dict(response.headers),
            content=response.content,
        )
