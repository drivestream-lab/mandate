"""The read-only GitHub front (HIR-04): forwards an agent's MCP call to github-mcp-server with
every mcp-* header, swaps in a mandate-test-3 (read App) installation token, and passes back only
the reply headers MCP needs. The token never reaches Paperclip or an agent; the server runs
--read-only, so a write tool does not exist there, and the gateway blocks writes too (G3)."""

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.infra_services.github_app_service import GitHubAppService
from src.infra_services.github_mcp_upstream_service import GitHubMcpUpstreamService
from src.engine.github.front_rules import reply_headers, upstream_headers
from src.models.github_front_models import FrontReply, FrontRequest
from src.models.github_models import GitHubAppRoleType


class GitHubFrontService(BaseBusinessService):
    @inject
    def __init__(self, github: GitHubAppService, upstream: GitHubMcpUpstreamService) -> None:
        super().__init__()
        self._github = github
        self._upstream = upstream

    async def forward(self, request: FrontRequest) -> FrontReply:
        token = await self._github.client(GitHubAppRoleType.READ).token()
        headers = upstream_headers(request.headers, token)
        reply = await self._upstream.send(request.model_copy(update={"headers": headers}))
        return reply.model_copy(update={"headers": reply_headers(reply.headers)})
