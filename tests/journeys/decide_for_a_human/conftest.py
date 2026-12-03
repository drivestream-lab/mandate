"""Fixtures for the decision journeys: the stack, a database, Mandate's client and scripted deciders."""

from collections.abc import AsyncIterator

import pytest

from src.business_services.gates.sealed_call_service import SealedCallService
from src.business_services.lane.decision_service import DecisionService
from src.business_services.ledger.ledger_append_service import LedgerAppendService
from src.configs.lane_settings import LaneSettings
from src.database.postgres.repository.ledger.ledger_repository import LedgerRepository
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.models.assignment_watch_models import AssignmentWatchWiring
from tests.journeys.hire_a_role.conftest import (
    agent_host,
    app_postgres,
    board_user,
    desk,
    mandate_identity,
    paperclip,
    throwaway_database,
)
from tests.journeys.sign_a_gate.support import STAMP
from tests.journeys.test_agents.conftest import AgentDesk

__all__ = [
    "agent_host",
    "app_postgres",
    "board_user",
    "desk",
    "mandate_identity",
    "paperclip",
    "throwaway_database",
]

_DECIDERS: dict[tuple[str, str], str] = {}


def decider(desk_: AgentDesk, mode: str) -> str:
    """One scripted decider per mode for the whole run: hiring one per test starves Paperclip."""
    key = (desk_.identity.company_id, mode)
    if key not in _DECIDERS:
        _DECIDERS[key] = desk_.hire(
            f"Intent decider {mode}", "lane_decider.py", {"DECIDER_MODE": mode}
        )
    return _DECIDERS[key]


@pytest.fixture
async def decisions(
    postgres: PostgresService, paperclip: PaperclipService
) -> AsyncIterator[DecisionService]:
    repository = LedgerRepository()
    ledger = LedgerAppendService(postgres, repository)
    settings = LaneSettings(human_window_seconds=6, answer_timeout_seconds=90, poll_seconds=1.0)
    yield DecisionService(
        paperclip,
        ledger,
        SealedCallService(postgres, ledger, repository),
        AssignmentWatchWiring(stamp=STAMP, holders=frozenset()),
        settings,
    )
