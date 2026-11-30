"""Fixtures for the hiring journeys: the stack, a throwaway database and the board user.

The desk and the board user sign in to Paperclip once per run, not once per test: Paperclip
rate-limits sign-ins, and these journeys have more tests than it allows in a short time.
"""

from collections.abc import Iterator

import pytest

from tests.contract.paperclip.paperclip_stack import MandateIdentity
from tests.journeys.sign_a_gate.conftest import (
    BoardUser,
    agent_host,
    app_postgres,
    mandate_identity,
    paperclip,
    throwaway_database,
)
from tests.journeys.test_agents.conftest import AgentDesk

__all__ = [
    "agent_host",
    "app_postgres",
    "mandate_identity",
    "paperclip",
    "throwaway_database",
]


@pytest.fixture(scope="session")
def desk(mandate_identity: MandateIdentity, agent_host: str) -> Iterator[AgentDesk]:
    """The board's desk on the provisioned Paperclip, signed in once."""
    opened = AgentDesk(mandate_identity)
    try:
        yield opened
    finally:
        opened.close()


@pytest.fixture(scope="session")
def board_user(mandate_identity: MandateIdentity) -> Iterator[BoardUser]:
    """The board user who answers questions as a person, signed in once."""
    user = BoardUser(mandate_identity)
    try:
        yield user
    finally:
        user.close()
