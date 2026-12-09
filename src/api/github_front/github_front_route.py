"""/github/mcp: the read-only GitHub front's route. It is added to the MCP app, so the connector
guard covers it as it covers /mcp."""

from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from src.business_services.github_front.github_front_service import GitHubFrontService
from src.models.github_front_models import FrontRequest

GITHUB_FRONT_PATH = "/github/mcp"


def github_front_route(front: GitHubFrontService) -> Route:
    async def forward(request: Request) -> Response:
        reply = await front.forward(
            FrontRequest(
                method=request.method,
                headers=dict(request.headers),
                content=await request.body(),
            )
        )
        return Response(reply.content, status_code=reply.status_code, headers=reply.headers)

    return Route(GITHUB_FRONT_PATH, forward, methods=["GET", "POST", "DELETE"])
