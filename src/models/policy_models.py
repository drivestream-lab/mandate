"""Mandate's forge policy: data the pinned contract does not carry, read from `policy/forge.yaml`.

The code names none of these values; it holds what the file says. Every name in the file must exist
in the pin, which `forge_policy_refusals` checks against the loaded contract and workflow.
"""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class _Policy(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class DropRule(_Policy):
    """A drop (a close.drop key) a node's hop carries out when it writes `when_writes`."""

    when_writes: str = Field(min_length=1)
    at: str = Field(min_length=1)


class NodeWrites(_Policy):
    also_produces: tuple[str, ...] = ()
    drops: tuple[DropRule, ...] = ()


class PolicyOutcomes(_Policy):
    action_done: str = Field(min_length=1)
    """The outcome recorded when Mandate carried out an external action."""
    merge_on: str = Field(min_length=1)
    """The gate outcome on which a blocking merge gate merges."""


class GatePolicy(_Policy):
    promoted: str = Field(min_length=1)
    """The artifact the gate's pull request must carry; the attestation covers it."""
    questions: str = Field(min_length=1)
    """The question record whose unanswered blocking questions hold the gate."""
    drops_at: str | None = None
    """The close.drop point the gate's sign carries out."""


class InitiativeIdPolicy(_Policy):
    """An interim id form that replaces the contract's naming pattern for minting."""

    format: str = Field(min_length=1)
    """A format with one `{n}` field, the sequence number."""
    pattern: str = Field(min_length=1)


class ForgePolicy(_Policy):
    version: str = Field(min_length=1)
    writes: dict[str, NodeWrites] = Field(default_factory=dict)
    outcomes: PolicyOutcomes
    gates: dict[str, GatePolicy] = Field(default_factory=dict)
    initiative_ids: InitiativeIdPolicy | None = None


class EscalationActionKeyType(StrEnum):
    """The escalation actions a policy may name (the option ids Mandate offers)."""

    RERUN = "rerun"
    BACK = "back"
    CANCEL = "cancel"
    OTHER = "other"


class PersonFloorType(StrEnum):
    """What always goes to a person, whatever an agent judges."""

    FOR_PERSON = "for_person"
    HUMAN_ONLY_CARD = "human_only_card"
    CANCEL = "cancel"
    MERGE_INTO_MAIN = "merge_into_main"


class SeparationType(StrEnum):
    """Duties the coordinator never holds."""

    SIGN_GATE = "sign_gate"
    DECISION_KIND = "decision_kind"


class CoordinatorAuthority(_Policy):
    decides: tuple[EscalationActionKeyType, ...] = ()
    recommends_only: tuple[EscalationActionKeyType, ...] = ()
    max_calls_per_item: int = Field(ge=0)


class AnswerSourceType(StrEnum):
    """Who answers a question a skill asks."""

    SKILL_RECOMMENDATION = "skill_recommendation"
    OWNER_JUDGEMENT = "owner_judgement"


class EscalationRouteType(StrEnum):
    """Where an escalation goes."""

    RERUN = "rerun"
    COORDINATOR = "coordinator"
    PERSON = "person"


class MergeApprovalType(StrEnum):
    """What a signed merge gate's pull request needs before Mandate merges it."""

    WINDOW = "window"
    REVIEWERS = "reviewers"
    PERSON = "person"


class MergePolicy(_Policy):
    approval: MergeApprovalType
    window_seconds: int = Field(ge=0)


class QuestionPolicy(_Policy):
    answer_with: AnswerSourceType


class EscalationPolicy(_Policy):
    on_failure: EscalationRouteType
    on_round_limit: EscalationRouteType


class DeliveryAuthority(_Policy):
    """policy/delivery-authority.yaml: who may take which call alone, and what always goes to a
    person. Mandate enforces it; it bounds judgement and holds none."""

    version: str = Field(min_length=1)
    last_node: str = Field(
        min_length=1, description="The last node the lane runs; a route past it ends the walk"
    )
    push_phrase: str = Field(
        min_length=1, description="What a person writes to have the forge push the desk as it is"
    )
    questions: QuestionPolicy
    escalation: EscalationPolicy
    merges: MergePolicy
    coordinator: CoordinatorAuthority
    person_floor: tuple[PersonFloorType, ...]
    separation: tuple[SeparationType, ...] = ()
