"""Mandate's forge policy: data the pinned contract does not carry, read from `policy/forge.yaml`.

The code names none of these values; it holds what the file says. Every name in the file must exist
in the pin, which `forge_policy_refusals` checks against the loaded contract and workflow.
"""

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
