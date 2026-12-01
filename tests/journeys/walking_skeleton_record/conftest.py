"""Fixtures for the walking-skeleton record journey: the stack, a throwaway database, Paperclip
and Mandate's GitHub client (only built, never used to write)."""

from tests.journeys.release_a_wave.conftest import attestations, evidence_service, evidence_settings
from tests.journeys.sign_a_gate.conftest import (
    app_postgres,
    github_app,
    mandate_identity,
    paperclip,
    throwaway_database,
)

__all__ = [
    "app_postgres",
    "attestations",
    "evidence_service",
    "evidence_settings",
    "github_app",
    "mandate_identity",
    "paperclip",
    "throwaway_database",
]
