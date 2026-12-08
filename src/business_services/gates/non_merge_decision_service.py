"""Non-merge decisions: what a holder decided, written to the ledger with that holder, once.

Mandate never decides here: it records what a holder did.
"""

from datetime import datetime
from uuid import UUID

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.ledger.ledger_append_service import LedgerAppendService
from src.engine.gates.non_merge_rules import ReadDecision, decision_role
from src.exceptions.app_exceptions import BaseAppException
from src.models.gate_models import GateBrief
from src.models.kernel_models import VersionStamp
from src.models.ledger_models import (
    DecisionOption,
    DecisionRecord,
    RungType,
    StoredLedgerEntry,
)

_WORKFLOW_VERSION = "non-merge-decision/1"
_IDENTITY_VERSION = "recorded-from-source"


class DecisionNotOfferedError(BaseAppException):
    """A holder chose something the brief did not offer."""

    def __init__(self, option_id: str) -> None:
        super().__init__(
            code="DECISION_NOT_OFFERED",
            message=f"the decision {option_id} is not one of the options offered",
            status_code=409,
        )


class NonMergeDecisionService(BaseBusinessService):
    """Records a holder's decision that is not a merge: the request for changes the voiding rules
    read. Asking for decisions is gone; this stays until the merge gate is rewired (R6b)."""

    @inject
    def __init__(self, ledger: LedgerAppendService) -> None:
        super().__init__()
        self._ledger = ledger

    async def record_decision(
        self,
        brief: GateBrief,
        read: ReadDecision,
        rung: RungType,
        decided_at: datetime,
        stamp: VersionStamp,
        gate_id: UUID,
    ) -> StoredLedgerEntry | None:
        """Write the holder's decision with their identity, once; None when already there.

        It is recorded under the role of the decision's own gate, so a recorded no belongs to that
        decision and its holder alone.
        """
        if read.option_id not in {option.option_id for option in brief.options}:
            raise DecisionNotOfferedError(read.option_id)
        role = decision_role(brief.gate_class, gate_id)
        record = DecisionRecord(
            actor=read.holder,
            role=role,
            rung=rung,
            options_offered=tuple(
                DecisionOption(option_id=option.option_id, description=option.description)
                for option in brief.options
            ),
            choice=read.option_id,
            reasons=(f"decided by {read.holder} where the artifact lives",),
            evidence=(),
            target_version=brief.head_sha,
            workflow_version=_WORKFLOW_VERSION,
            model_version=_IDENTITY_VERSION,
            decided_at=read.decided_at or decided_at,
        )
        return await self._ledger.record_decision_once(
            record, stamp, f"{read.holder} changed their decision to {read.option_id}"
        )
