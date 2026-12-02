"""Fixtures for the persona journeys: the stack, a throwaway database, the board's desk and
Mandate's identity, which the operator lets set other agents' instructions for the test.

Mandate's agent is provisioned without canConfigureOtherAgents (the contract tests prove that
refusal). Setting a persona into an agent's instructions needs it, so the operator's step is
done here, through the board as a person would, and taken back after each test.
"""

from collections.abc import Iterator

import httpx
import pytest

from tests.contract.paperclip.paperclip_stack import MandateIdentity
from tests.journeys.hire_a_role.conftest import board_user, desk
from tests.journeys.sign_a_gate.conftest import (
    agent_host,
    app_postgres,
    mandate_identity,
    paperclip,
    throwaway_database,
)

__all__ = [
    "agent_host",
    "app_postgres",
    "board",
    "board_user",
    "desk",
    "mandate_identity",
    "paperclip",
    "throwaway_database",
]


@pytest.fixture(scope="session")
def board(mandate_identity: MandateIdentity) -> Iterator[httpx.Client]:
    """The operator's own signed-in session on the provisioned Paperclip, signed in once."""
    client = httpx.Client(
        base_url=mandate_identity.base_url,
        headers={"Origin": mandate_identity.base_url},
        timeout=60,
    )
    try:
        client.post(
            "/api/auth/sign-in/email",
            json={
                "email": mandate_identity.board_email,
                "password": mandate_identity.board_password,
            },
        ).raise_for_status()
        yield client
    finally:
        client.close()


def _allow(board: httpx.Client, identity: MandateIdentity, may_configure: bool) -> None:
    board.patch(
        f"/api/agents/{identity.agent_id}/interaction-permissions",
        json={"canAssignTasksToAgents": True, "canConfigureOtherAgents": may_configure},
    ).raise_for_status()


@pytest.fixture
def mandate_may_set_instructions(
    board: httpx.Client, mandate_identity: MandateIdentity
) -> Iterator[None]:
    """The operator's one setting that lets Mandate's agent write other agents' instructions."""
    _allow(board, mandate_identity, True)
    try:
        yield
    finally:
        _allow(board, mandate_identity, False)
