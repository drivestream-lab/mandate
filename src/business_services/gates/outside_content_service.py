"""Finds the text a gate's brief must mark as written outside the programme.

It reads an issue, its comments and a pull request's changed code through Mandate's GitHub App,
takes each author from the GitHub account that wrote it, and returns an UntrustedItem for every
text whose account is not one of the programme's role logins. It reads no text for meaning.
"""

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.engine.gates.untrusted_rules import mark_content
from src.infra_services.github_app_service import GitHubAppService
from src.models.gate_models import (
    GitHubContent,
    OutsideContentRequest,
    PullRequestRef,
    UntrustedItem,
)


class OutsideContentService(BaseBusinessService):
    """Builds the marked items of a gate from GitHub."""

    @inject
    def __init__(self, github: GitHubAppService) -> None:
        super().__init__()
        self._github = github

    async def collect(self, request: OutsideContentRequest) -> tuple[UntrustedItem, ...]:
        """Marked items for the issue, pull request, comments and code the request names."""
        contents: list[GitHubContent] = []
        if request.issue_number is not None:
            contents.append(
                await self._github.read_issue_content(request.repo, request.issue_number)
            )
        if request.pull_number is not None:
            contents.append(
                await self._github.read_pull_content(
                    PullRequestRef(repo=request.repo, number=request.pull_number)
                )
            )
        seen: set[tuple[str, str, str]] = set()
        merged: list[UntrustedItem] = []
        for content in contents:
            for item in mark_content(content, request.role_logins):
                key = (item.reference, item.author, item.raw)
                if key not in seen:
                    merged.append(item)
                seen.add(key)
        return tuple(merged)
