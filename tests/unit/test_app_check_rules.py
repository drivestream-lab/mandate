"""Each App must be installed on the programme's repos with its role's permissions (HIR-06)."""

import pytest

from src.engine.github.app_check_rules import app_problems
from src.models.github_models import GitHubAppRoleType


@pytest.mark.req("HIR-06")
def test_a_missing_repo_and_a_weak_permission_are_named() -> None:
    problems = app_problems(
        GitHubAppRoleType.FORGE,
        ["mandate-sandbox-meta"],
        ["mandate-sandbox-meta", "mandate-sandbox-svc"],
        {"contents": "read", "pull_requests": "write", "issues": "admin", "metadata": "read"},
    )
    assert problems == ["not installed on mandate-sandbox-svc", "contents is read, needs write"]


def test_more_than_the_role_needs_passes() -> None:
    granted = {"contents": "write", "metadata": "read", "administration": "write"}
    assert (
        app_problems(
            GitHubAppRoleType.HELD, ["mandate-sandbox-svc"], ["mandate-sandbox-svc"], granted
        )
        == []
    )
    assert app_problems(GitHubAppRoleType.READ, [], [], {}) != []
