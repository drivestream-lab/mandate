"""Voids a signoff when its head moved or an upstream pull request changed, and says so.

The ledger decides: a void is an entry Mandate writes (choice "voided"), once per gate, head and
cause, and the check reads it back. The revised and stale labels are shown for people and are
never read to decide anything; anyone may apply or remove them. Mandate applies one when it
records the void (and takes the approved label off), and removes both once the holder's signoff on the current head passes.
This service reads GitHub and the ledger and writes the ledger and labels; it never signs.
"""

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Protocol

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.gates.signoff_service import SIGNOFF_CHOICE, PullRequestReader
from src.business_services.ledger.ledger_append_service import LedgerAppendService
from src.engine.gates.voiding_rules import (
    attested_upstream_heads,
    changed_upstreams,
    heads_newest_first,
    recorded_no_failure_reason,
    revised_cause,
    revised_role,
    review_evidence,
    approved_label_to_remove,
    other_holder_approve_stands,
    approves_on_head,
    stale_approves_on_head,
    stale_cause,
    stale_failure_reason,
    signoff_role,
    stale_role,
    earlier_approves,
    unresolved_no,
    upstream_evidence,
)
from src.models.gate_models import PullRequestRef
from src.models.kernel_models import VersionStamp
from src.models.ledger_models import DecisionOption, DecisionRecord, EvidenceReference
from src.models.signoff_models import (
    MANDATE_ACTOR,
    DecisionLink,
    GateRule,
    PullRequestSnapshot,
    SignoffReading,
    UpstreamHead,
)

_WORKFLOW_VERSION = "gate-voiding/1"
_RULES_VERSION = "mandate-rules"


class LabelClient(Protocol):
    """What voiding needs from GitHub besides reading."""

    async def add_label(self, ref: PullRequestRef, label: str) -> None: ...

    async def remove_label(self, ref: PullRequestRef, label: str) -> None: ...


class SignoffVoidingService(BaseBusinessService):
    """Records voids and labels them; reads recorded no's on linked artifacts."""

    @inject
    def __init__(self, ledger: LedgerAppendService) -> None:
        super().__init__()
        self._ledger = ledger

    async def void_superseded_signoff(
        self,
        github: LabelClient,
        snapshot: PullRequestSnapshot,
        rule: GateRule,
        stamp: VersionStamp,
    ) -> bool:
        """Record the void of a signoff the ledger holds for an earlier head, and label the pull request.

        True when there is one. Each signoff voided by each new head is recorded once, so a head
        that returns after being signed and voided again is voided again.
        """
        for earlier in earlier_approves(snapshot, rule):
            recorded = await self._ledger.latest_choice(
                earlier.reviewer, signoff_role(rule), earlier.head_sha
            )
            if recorded != SIGNOFF_CHOICE:
                continue
            review_ids = approves_on_head(snapshot, earlier.head_sha)
            await self._record(
                rule,
                revised_role(rule),
                earlier.head_sha,
                revised_cause(review_ids, snapshot.head_sha),
                (f"{earlier.reviewer}'s recorded signoff on {earlier.head_sha} no longer holds",),
                review_evidence(review_ids),
                stamp,
            )
            await self._label(github, snapshot, rule, rule.revised_label, True)
            return True
        return False

    async def stale_failure(
        self,
        github: LabelClient,
        snapshot: PullRequestSnapshot,
        signoff: SignoffReading,
        rule: GateRule,
        upstream_now: Sequence[UpstreamHead],
        stamp: VersionStamp,
    ) -> str | None:
        """The reason this signoff is stale, or None. Records the void when it is first seen.

        The baseline is what the holder attested: a linked upstream pull request that the
        attestation does not name, or names at another head, is stale.
        """
        changed = changed_upstreams(attested_upstream_heads(signoff.attestation), upstream_now)
        if not changed:
            return None
        await self._record(
            rule,
            stale_role(rule),
            snapshot.head_sha,
            stale_cause(changed, signoff.review_id),
            (f"an upstream change after {signoff.signer} reviewed against it",),
            review_evidence(stale_approves_on_head(snapshot, upstream_now))
            + upstream_evidence(changed),
            stamp,
        )
        await self._label(
            github,
            snapshot,
            rule,
            rule.stale_label,
            not other_holder_approve_stands(snapshot, rule, signoff.review_id),
        )
        return stale_failure_reason(rule.stale_label)

    async def clear_labels(
        self, github: LabelClient, snapshot: PullRequestSnapshot, rule: GateRule
    ) -> None:
        """Remove revised and stale once the signoff on the current head has passed."""
        for label in (rule.revised_label, rule.stale_label):
            if label in snapshot.labels:
                await github.remove_label(snapshot.ref, label)

    async def unresolved_no_failure(
        self,
        github: PullRequestReader,
        downstream: PullRequestRef,
        links: Sequence[DecisionLink],
    ) -> str | None:
        """The reason a linked decision's recorded no blocks this merge, or None.

        Only the holder of that decision, in that decision's own role, counts.
        """
        for link in links:
            if link.downstream != downstream:
                continue
            artifact = await github.read_pull_request(link.artifact)
            choices = [
                await self._ledger.latest_choice(link.holder, link.decision_role, head)
                for head in heads_newest_first(artifact)
            ]
            if unresolved_no(choices):
                return recorded_no_failure_reason(link.artifact, link.holder)
        return None

    async def _record(
        self,
        rule: GateRule,
        role: str,
        target_head: str,
        cause: str,
        reasons: tuple[str, ...],
        evidence: tuple[EvidenceReference, ...],
        stamp: VersionStamp,
    ) -> None:
        """Write a void once per cause; a new cause on the same gate and head is a correction."""
        record = DecisionRecord(
            actor=MANDATE_ACTOR,
            role=role,
            rung=rule.rung,
            options_offered=(
                DecisionOption(option_id=cause, description="The signoff no longer counts"),
            ),
            choice=cause,
            reasons=reasons,
            evidence=evidence,
            target_version=target_head,
            workflow_version=_WORKFLOW_VERSION,
            model_version=_RULES_VERSION,
            decided_at=datetime.now(UTC),
        )
        await self._ledger.record_decision_once(record, stamp, "another cause voided it")

    async def _label(
        self,
        github: LabelClient,
        snapshot: PullRequestSnapshot,
        rule: GateRule,
        label: str,
        signoff_voided: bool,
    ) -> None:
        """Show the void and, unless a signoff still stands, take the approved label off: the
        labels never show a signoff that no longer stands. A revised void names every Approve on
        the head; a stale one names one, so the label stays only while another holder's Approve
        still stands. Both steps are idempotent."""
        if label not in snapshot.labels:
            await github.add_label(snapshot.ref, label)
        approved = approved_label_to_remove(snapshot.labels, rule) if signoff_voided else None
        if approved is not None:
            await github.remove_label(snapshot.ref, approved)
