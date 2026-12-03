"""The hire an enrolment records is made by the person who registered the programme. With no
configured holders (the live setting) it still places the agent when its onboarding reached ready
on that programme and was registered by that person, and only then. Pure-function test."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from src.business_services.roles.role_service import ENROLMENT_EVIDENCE, current_assignments
from src.models.kernel_models import NamedVersion, VersionStamp
from src.models.ledger_models import (
    DecisionOption,
    DecisionRecord,
    EvidenceReference,
    LedgerEntryType,
    RungType,
    StoredLedgerEntry,
)

pytestmark = pytest.mark.req("REQ-05")

_STAMP = VersionStamp(
    contract="1",
    block_versions=(NamedVersion(name="gate", version="1"),),
    skills=(),
    rules="r1",
    agent_setup="a1",
    policy_revision="p1",
    mandate_release="0.1.0",
)
_ONBOARDING = "7a8d9ef0-0000-4000-8000-000000000001"


def _hire(
    programme: str = "alpha", role: str = "product-manager", actor: str = "person-1"
) -> StoredLedgerEntry:
    record = DecisionRecord(
        actor=actor,
        role=f"hired:{programme}:{role}",
        rung=RungType.L0,
        options_offered=(DecisionOption(option_id="hire", description="Hire"),),
        choice="hire",
        reasons=("enrolled",),
        evidence=(
            EvidenceReference(kind="role-card", reference=f"{role}@v1", digest="a" * 64),
            EvidenceReference(kind=ENROLMENT_EVIDENCE, reference=_ONBOARDING, digest="b" * 64),
        ),
        target_version="agent-1",
        workflow_version="w1",
        model_version="m1",
        decided_at=datetime(2026, 12, 3, tzinfo=UTC),
    )
    return StoredLedgerEntry(
        sequence=1,
        entry_id=uuid4(),
        entry_type=LedgerEntryType.DECISION,
        payload=record.model_dump(mode="json"),
        version_stamp=_STAMP,
        previous_hash=None,
        entry_hash=None,
        recorded_at=datetime(2026, 12, 3, tzinfo=UTC),
    )


def test_an_enrolment_hire_places_the_agent_with_no_configured_holders() -> None:
    ready = {_ONBOARDING: ("alpha", "person-1")}
    placed = current_assignments([_hire()], frozenset(), ready)
    assert [(a.agent_id, a.programme, a.role) for a in placed] == [
        ("agent-1", "alpha", "product-manager")
    ]


def test_it_places_nobody_unless_its_enrolment_is_ready_on_that_programme_by_that_person() -> None:
    entry = _hire()
    assert current_assignments([entry], frozenset(), {}) == ()  # the enrolment never reached ready
    assert current_assignments([entry], frozenset(), {_ONBOARDING: ("beta", "person-1")}) == ()
    assert current_assignments([entry], frozenset(), {_ONBOARDING: ("alpha", "person-2")}) == ()
    assert current_assignments([entry], frozenset(), {"other": ("alpha", "person-1")}) == ()
