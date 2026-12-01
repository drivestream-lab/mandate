"""Fixtures for the readiness journeys: the stack, a throwaway database and the board user."""

from tests.journeys.hire_a_role.conftest import (
    agent_host,
    app_postgres,
    board_user,
    desk,
    mandate_identity,
    paperclip,
    throwaway_database,
)

__all__ = [
    "agent_host",
    "app_postgres",
    "board_user",
    "desk",
    "mandate_identity",
    "paperclip",
    "throwaway_database",
]
