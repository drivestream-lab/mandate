"""Fixtures for the start-up wiring journey: the stack, a migrated database and Mandate's identity."""

from tests.contract.paperclip.conftest import mandate_identity
from tests.journeys.decide_blind_first.test_call_sealed_before_the_holder_sees_the_decision import (
    throwaway_database,
)

__all__ = ["mandate_identity", "throwaway_database"]
