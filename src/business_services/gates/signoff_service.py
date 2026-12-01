"""Reads a gate's signoff on the current head and records the signer's decision in the ledger.

Reading is a comparison, not a judgement: the pull request's label, attested Approve and ready
state are checked against the gate's rule by a pure function. Recording writes the signer's
decision once per head (a repeat finds the entry already there), so the check can require that
the decision is in the ledger before it passes. This service only reads GitHub and writes the
ledger; it never signs.
"""

from datetime import UTC, datetime
from uuid import UUID
from typing import Protocol

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.ledger.ledger_append_service import LedgerAppendService
from src.engine.gates.signoff_rules import assess_signoff
from src.engine.gates.voiding_rules import (
    EDITED_FAILURE_REASON,
    NOT_PINNED_REASON,
    attestation_edited_role,
    edited_roles,
    revised_roles,
    signoff_role,
    stale_roles,
    attestation_evidence,
    attestation_key,
    attestation_role,
    body_digest,
    edited_approves,
    pinned_digest,
    voided_review_ids,
)
from src.models.gate_models import PullRequestRef
from src.models.kernel_models import VersionStamp
from src.models.ledger_models import DecisionOption, DecisionRecord, RungType, StoredLedgerEntry
from src.models.signoff_models import (
    MANDATE_ACTOR,
    WORK_ITEM_PIN_ROLE,
    GateRule,
    PullRequestSnapshot,
    SignoffAssessment,
    SignoffReading,
)

SIGNOFF_CHOICE = "signed"
READINESS_EXEMPTION_ROLE = "readiness-exemption"
_WORKFLOW_VERSION = "gate-signoff/1"
_IDENTITY_VERSION = "github-identity"


class PullRequestReader(Protocol):
    """Reads a pull request from GitHub."""

    async def read_pull_request(self, ref: PullRequestRef) -> PullRequestSnapshot: ...


class SignoffService(BaseBusinessService):
    """Reads signoffs and records them."""

    @inject
    def __init__(self, ledger: LedgerAppendService) -> None:
        super().__init__()
        self._ledger = ledger

    async def read_signoff(
        self, reader: PullRequestReader, ref: PullRequestRef, rule: GateRule
    ) -> tuple[PullRequestSnapshot, SignoffAssessment]:
        """The pull request as it is now, and its signoff on that head or why there is none.

        Each reviewer's standing review is chosen first. One that a void names, or whose body was
        ever edited, leaves that reviewer with no signoff: an older review is never reached behind
        it.
        """
        snapshot = await reader.read_pull_request(ref)
        voided: set[int] = set()
        for role in (*revised_roles(rule), *stale_roles(rule)):
            for record in await self._ledger.decision_records(
                MANDATE_ACTOR, role, snapshot.head_sha
            ):
                voided |= voided_review_ids(record.evidence)
        edited = {review.review_id for review in snapshot.reviews if review.edited}
        assessment = assess_signoff(snapshot, rule, frozenset(voided | edited))
        if assessment.signoff is not None:
            return snapshot, assessment
        if edited_approves(snapshot, rule):
            return snapshot, SignoffAssessment(signoff=None, reason=EDITED_FAILURE_REASON)
        if voided:
            ids = ", ".join(str(item) for item in sorted(voided))
            return snapshot, SignoffAssessment(
                signoff=None,
                reason=f"{assessment.reason}; Approves {ids} on this head were voided",
            )
        return snapshot, assessment

    async def record_edited_approves(
        self, snapshot: PullRequestSnapshot, rule: GateRule, stamp: VersionStamp
    ) -> None:
        """Record each edited holder Approve on the head, as Mandate's own entry. Nothing is
        recorded as the holder's signoff for them, so a fresh Approve is still found."""
        for review in edited_approves(snapshot, rule):
            key = attestation_key(snapshot.head_sha, review.review_id)
            await self._write(
                review.review_id,
                body_digest(review.body),
                rule,
                attestation_edited_role(rule),
                key,
                "edited",
                stamp,
            )

    async def attestation_failure(
        self, signoff: SignoffReading, rule: GateRule, stamp: VersionStamp, may_record: bool
    ) -> str | None:
        """The reason the signed Approve body is no longer the one first seen, or None.

        An Approve whose body was ever edited, by anyone, is never pinned: the edit is recorded
        and the check fails. Otherwise the first check pins the SHA-256 of the exact body as
        Mandate's own record, and every later check compares the live body with it; a difference
        is recorded as an edit and fails the check. An edit once recorded fails that review for
        good.
        """
        key = attestation_key(signoff.head_sha, signoff.review_id)
        for role in edited_roles(rule):
            if await self._ledger.latest_choice(MANDATE_ACTOR, role, key):
                return EDITED_FAILURE_REASON
        pinned = await self._ledger.latest_decision_record(
            MANDATE_ACTOR, attestation_role(rule), key
        )
        if pinned is None:
            if not may_record:
                return NOT_PINNED_REASON
            await self._write(
                signoff.review_id,
                signoff.body_digest,
                rule,
                attestation_role(rule),
                key,
                "pinned",
                stamp,
            )
            return None
        if pinned_digest(pinned.evidence) == signoff.body_digest:
            return None
        await self._write(
            signoff.review_id,
            signoff.body_digest,
            rule,
            attestation_edited_role(rule),
            key,
            "edited",
            stamp,
        )
        return EDITED_FAILURE_REASON

    async def _write(
        self,
        review_id: int,
        digest: str,
        rule: GateRule,
        role: str,
        key: str,
        choice: str,
        stamp: VersionStamp,
    ) -> None:
        record = DecisionRecord(
            actor=MANDATE_ACTOR,
            role=role,
            rung=rule.rung,
            options_offered=(DecisionOption(option_id=choice, description=choice),),
            choice=choice,
            reasons=(f"the body of review {review_id} as first seen",),
            evidence=attestation_evidence(review_id, digest),
            target_version=key,
            workflow_version=_WORKFLOW_VERSION,
            model_version=_IDENTITY_VERSION,
            decided_at=datetime.now(UTC),
        )
        await self._ledger.record_decision_once(record, stamp, "the body changed again")

    async def record_readiness_exemption(
        self, work_item_id: UUID, head_sha: str, stamp: VersionStamp
    ) -> None:
        """Record, once per work item and head, that the PRD gate passed without readiness
        because the walking skeleton has no readiness stage."""
        await self._ledger.record_decision_once(
            DecisionRecord(
                actor=MANDATE_ACTOR,
                role=READINESS_EXEMPTION_ROLE,
                rung=RungType.L0,
                options_offered=(DecisionOption(option_id="exempt", description="exempt"),),
                choice="exempt",
                reasons=(f"work item {work_item_id}: the walking skeleton has no readiness stage",),
                evidence=(),
                target_version=f"{work_item_id}:{head_sha}",
                workflow_version=_WORKFLOW_VERSION,
                model_version="typed-rule",
                decided_at=datetime.now(UTC),
            ),
            stamp,
            "the exemption changed",
        )

    async def skeleton_pinned(self, issue_id: str, work_item_digest: str) -> bool:
        """True when the ledger pinned a work item with this digest for this issue when it was
        filed: the one record that makes an item the walking skeleton's."""
        pin = await self._ledger.latest_decision_record(MANDATE_ACTOR, WORK_ITEM_PIN_ROLE, issue_id)
        return pin is not None and [e.digest for e in pin.evidence] == [work_item_digest]

    async def readiness_exemption_recorded(self, work_item_id: UUID, head_sha: str) -> bool:
        """True when the exemption was recorded for this work item and head."""
        return bool(
            await self._ledger.decision_records(
                MANDATE_ACTOR, READINESS_EXEMPTION_ROLE, f"{work_item_id}:{head_sha}"
            )
        )

    async def is_recorded(self, signoff: SignoffReading, rule: GateRule) -> bool:
        """True when the ledger holds this signer's decision on this head."""
        choice = await self._ledger.latest_choice(
            signoff.signer, signoff_role(rule), signoff.head_sha
        )
        return choice == SIGNOFF_CHOICE

    async def record_signoff(
        self,
        signoff: SignoffReading,
        rule: GateRule,
        stamp: VersionStamp,
    ) -> StoredLedgerEntry | None:
        """Write the signer's decision once per head; None when it was already there."""
        record = DecisionRecord(
            actor=signoff.signer,
            role=signoff_role(rule),
            rung=rule.rung,
            options_offered=(
                DecisionOption(option_id=SIGNOFF_CHOICE, description="Sign the gate on this head"),
            ),
            choice=SIGNOFF_CHOICE,
            reasons=(f"{signoff.label} applied, Approve with attestation, pull request ready",),
            evidence=(),
            target_version=signoff.head_sha,
            workflow_version=_WORKFLOW_VERSION,
            model_version=_IDENTITY_VERSION,
            decided_at=signoff.signed_at,
        )
        return await self._ledger.record_decision_once(
            record, stamp, "the signoff on this head changed"
        )
