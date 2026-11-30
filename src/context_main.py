"""mandate-context gateway entrypoint (its own container).

May import only src.models, src.engine and its own business service; import-linter enforces it.
Agents ask over MCP; every answer cites repo, path, lines and commit.
"""

import os
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from src.business_services.context.context_level0_service import (
    ContextLevel0Service,
    JsonLinesUsageSink,
)


def build_context_server(service: ContextLevel0Service) -> FastMCP:
    server = FastMCP("mandate-context")

    server.add_tool(service.where_implemented, description="Where a behaviour is implemented.")
    server.add_tool(service.what_calls, description="What calls a function or method.")
    server.add_tool(service.repos_touched, description="Which repos a capability touches.")
    server.add_tool(
        service.crosses_repo_boundary, description="What in a repo reaches across to another repo."
    )
    return server


def main() -> None:
    """MANDATE_CONTEXT_REPOS is name=path pairs separated by commas; usage goes to a JSON lines file."""
    checkouts = {
        name: Path(path)
        for name, path in (
            pair.split("=", 1) for pair in os.environ["MANDATE_CONTEXT_REPOS"].split(",")
        )
    }
    sink = JsonLinesUsageSink(Path(os.environ["MANDATE_CONTEXT_USAGE_FILE"]))
    build_context_server(ContextLevel0Service(checkouts, sink)).run()


if __name__ == "__main__":
    main()
