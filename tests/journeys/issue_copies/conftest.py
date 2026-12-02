"""Fixtures for the issue copy journeys: the same stack, programme and GitHub access as the
assignment watch journeys."""

from tests.journeys.assignment_watch.conftest import (
    agent_host,
    app_postgres,
    board_user,
    desk,
    mandate_identity,
    meta_commit,
    paperclip,
    programme,
    repository_access,
    role_agents,
    throwaway_database,
)

__all__ = [
    "agent_host",
    "app_postgres",
    "board_user",
    "desk",
    "mandate_identity",
    "meta_commit",
    "paperclip",
    "programme",
    "repository_access",
    "role_agents",
    "throwaway_database",
]
