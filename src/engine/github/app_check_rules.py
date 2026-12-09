"""Whether each App is installed on the programme's repos with its role's permissions (HIR-06,
ADR-005). Pure: the caller reads the installation's repositories and permissions."""

from collections.abc import Iterable, Mapping

from src.models.github_models import GitHubAppRoleType

_LEVELS = {"read": 1, "write": 2, "admin": 3}

ROLE_PERMISSIONS: dict[GitHubAppRoleType, dict[str, str]] = {
    GitHubAppRoleType.FORGE: {
        "contents": "write",
        "pull_requests": "write",
        "issues": "write",
        "metadata": "read",
    },
    GitHubAppRoleType.GATE: {
        "contents": "write",
        "pull_requests": "write",
        "statuses": "write",
        "issues": "write",
        "metadata": "read",
    },
    GitHubAppRoleType.READ: {
        "contents": "read",
        "pull_requests": "read",
        "issues": "read",
        "actions": "read",
        "metadata": "read",
    },
    GitHubAppRoleType.HELD: {"metadata": "read"},
}
"""The least each role needs (design 5.3); more is reported, not refused."""


def app_problems(
    role: GitHubAppRoleType,
    installed_repos: Iterable[str],
    programme_repos: Iterable[str],
    permissions: Mapping[str, str],
) -> list[str]:
    """Every reason this App cannot do its role on the programme's repos."""
    problems: list[str] = []
    missing = sorted(set(programme_repos) - set(installed_repos))
    if missing:
        problems.append(f"not installed on {', '.join(missing)}")
    for name, level in sorted(ROLE_PERMISSIONS[role].items()):
        held = permissions.get(name)
        if held is None or _LEVELS.get(held, 0) < _LEVELS[level]:
            problems.append(f"{name} is {held or 'not granted'}, needs {level}")
    return problems
