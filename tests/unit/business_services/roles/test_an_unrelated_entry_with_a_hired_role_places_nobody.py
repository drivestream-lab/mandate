"""A ledger entry that only looks like a hiring places nobody: it must cite a role card and have
been made by a holder. A pure-function test; the live path is in tests/journeys/hire_a_role."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from src.business_services.roles.role_service import current_assignments
from src.models.kernel_models import NamedVersion, VersionStamp
from src.models.ledger_models import (
    DecisionOption,
    DecisionRecord,
    EvidenceReference,
    LedgerEntryType,
    StoredLedgerEntry,
    RungType,
)

_HOLDER = "person-1"
_STAMP = VersionStamp(
    contract="1",
    block_versions=(NamedVersion(name="gate", version="1"),),
    skills=(),
    rules="r1",
    agent_setup="a1",
    policy_revision="p1",
    mandate_release="0.1.0",
)


def _entry(actor: str, evidence: tuple[EvidenceReference, ...], sequence: int) -> StoredLedgerEntry:
    record = DecisionRecord(
        actor=actor,
        role="hired:alpha:security-engineer",
        rung=RungType.L0,
        options_offered=(DecisionOption(option_id="hire", description="Hire"),),
        choice="hire",
        reasons=("because",),
        evidence=evidence,
        target_version="agent-1",
        workflow_version="w1",
        model_version="m1",
        decided_at=datetime(2026, 11, 30, tzinfo=UTC),
    )
    return StoredLedgerEntry(
        sequence=sequence,
        entry_id=uuid4(),
        entry_type=LedgerEntryType.DECISION,
        payload=record.model_dump(mode="json"),
        version_stamp=_STAMP,
        previous_hash=None,
        entry_hash=None,
        recorded_at=datetime(2026, 11, 30, tzinfo=UTC),
    )


_CARD = (EvidenceReference(kind="role-card", reference="security-engineer@v1", digest="a" * 64),)
_OTHER = (EvidenceReference(kind="ci", reference="run 1", digest="b" * 64),)


@pytest.mark.req("REQ-06")
def test_only_a_holders_decision_citing_a_role_card_places_an_agent() -> None:
    holders = frozenset({_HOLDER})

    assert current_assignments([_entry(_HOLDER, _OTHER, 1)], holders) == ()
    assert current_assignments([_entry(_HOLDER, (), 2)], holders) == ()
    assert current_assignments([_entry("mandate[app]", _CARD, 3)], holders) == ()
    assert len(current_assignments([_entry(_HOLDER, _CARD, 4)], holders)) == 1
