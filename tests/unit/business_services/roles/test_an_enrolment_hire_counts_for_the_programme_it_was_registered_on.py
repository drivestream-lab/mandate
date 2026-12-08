"""The hire an enrolment records is made by the person who registered the programme. With no
configured holders (the live setting) it still places the agent when its onboarding reached ready
on that programme and was registered by that person, and only then. Pure-function test."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from src.business_services.roles.role_service import ENROLMENT_EVIDENCE, current_assignments
from src.models.kernel_models import NamedVersion, VersionStamp
from src.models.fleet_models import EnrolledAgentRecord, FleetEnrolledRecord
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


def _enrolled(role: str = "product-manager", agent_id: str = "agent-1") -> StoredLedgerEntry:
    """The enrolment's own record of who it enrolled, as the ledger holds it."""
    record = FleetEnrolledRecord(
        programme="alpha",
        company_id="c",
        onboarding_id=UUID(_ONBOARDING),
        meta_commit="1" * 40,
        skills_commit="2" * 40,
        catalogue_version="1",
        catalogue_digest="3" * 64,
        coordinator_agent_id="coordinator",
        agents=(
            EnrolledAgentRecord(
                role=role,
                stance="builder",
                agent_id=agent_id,
                model="m",
                persona_hash="4" * 64,
                skills_digest="5" * 64,
                hire_digest="7" * 64,
            ),
        ),
        checks=("x",),
    )
    return StoredLedgerEntry(
        sequence=0,
        entry_id=uuid4(),
        entry_type=LedgerEntryType.FLEET_ENROLLED,
        payload=record.model_dump(mode="json"),
        version_stamp=_STAMP,
        previous_hash=None,
        entry_hash=None,
        recorded_at=datetime(2026, 12, 3, tzinfo=UTC),
    )


def _hire(
    programme: str = "alpha",
    role: str = "product-manager",
    actor: str = "person-1",
    enrolment_evidence: bool = True,
) -> StoredLedgerEntry:
    record = DecisionRecord(
        actor=actor,
        role=f"hired:{programme}:{role}",
        rung=RungType.L0,
        options_offered=(DecisionOption(option_id="hire", description="Hire"),),
        choice="hire",
        reasons=("enrolled",),
        evidence=(
            EvidenceReference(kind="persona", reference=f"{role}@0.1.0", digest="a" * 64),
            *(
                (
                    EvidenceReference(
                        kind=ENROLMENT_EVIDENCE, reference=_ONBOARDING, digest="b" * 64
                    ),
                )
                if enrolment_evidence
                else ()
            ),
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
    placed = current_assignments([_enrolled(), _hire()], frozenset(), ready)
    assert [(a.agent_id, a.programme, a.role) for a in placed] == [
        ("agent-1", "alpha", "product-manager")
    ]
    assert placed[0].card_digest is None  # a persona has no role card


def test_it_places_nobody_unless_its_enrolment_is_ready_on_that_programme_by_that_person() -> None:
    entry = _hire()
    both = [_enrolled(), entry]
    assert current_assignments(both, frozenset(), {}) == ()  # never ready, or later failed: dropped
    assert current_assignments(both, frozenset(), {_ONBOARDING: ("beta", "person-1")}) == ()
    assert current_assignments(both, frozenset(), {_ONBOARDING: ("alpha", "person-2")}) == ()
    assert current_assignments(both, frozenset(), {"other": ("alpha", "person-1")}) == ()


def test_a_registrant_with_a_role_card_but_no_enrolment_evidence_places_nobody() -> None:
    ready = {_ONBOARDING: ("alpha", "person-1")}
    bare = _hire(enrolment_evidence=False)
    assert current_assignments([_enrolled(), bare], frozenset(), ready) == ()


def test_a_hire_the_enrolment_did_not_record_for_that_agent_and_role_places_nobody() -> None:
    ready = {_ONBOARDING: ("alpha", "person-1")}
    # The decision claims agent-1 as a product-manager; the enrolment enrolled someone else, or
    # enrolled agent-1 in another role, or enrolled nobody (no fleet_enrolled entry).
    assert current_assignments([_enrolled(agent_id="agent-2"), _hire()], frozenset(), ready) == ()
    assert (
        current_assignments([_enrolled(role="intent-decider"), _hire()], frozenset(), ready) == ()
    )
    assert current_assignments([_hire()], frozenset(), ready) == ()


def test_a_gate_holders_word_alone_never_places_a_persona() -> None:
    """A holder's decision that cites a persona but no ready enrolment places nobody: only an
    enrolment hires a persona (the role-card path is the holder's, until W2-R6b)."""
    holder = _hire(actor="holder-1", enrolment_evidence=False)
    assert current_assignments([holder], frozenset({"holder-1"}), {}) == ()
    assert current_assignments([_enrolled(), holder], frozenset({"holder-1"}), {}) == ()
