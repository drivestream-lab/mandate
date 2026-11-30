"""The delivery contract and workflow as the pinned skills release defines them.

Everything here is read from delivery-contract.yaml and workflow.yaml at the pinned ref. Mandate's
code names no gate, kind, role, label, artifact or attestation key; it holds what the files say.
"""

from pydantic import BaseModel, ConfigDict, Field


class _Pinned(BaseModel):
    """The release carries keys Mandate does not read; those are ignored."""

    model_config = ConfigDict(frozen=True, extra="ignore", populate_by_name=True)


class MergeGate(_Pinned):
    """One merge gate: its class, the pull requests it governs, who decides, what it follows."""

    gate_class: str = Field(alias="class", min_length=1)
    merge: str = Field(min_length=1)
    decider: str = Field(min_length=1)
    upstream: str | None = None
    evidence: str | None = None


class Artifact(_Pinned):
    """Where an artifact lives: the repo role that holds it and its path template."""

    role: str = Field(min_length=1)
    path: str = Field(min_length=1)


class DerivedLabels(_Pinned):
    """How labels are derived from gates, kinds and attributes."""

    gates: tuple[str, ...]
    kind_prefix: str
    attr_prefix: str
    hold: str


class AttestationDigest(_Pinned):
    algorithm: str
    encoding: str


class Attestation(_Pinned):
    """The attestation record format: where it sits, its top-level key and the digest rule."""

    location: str
    format: str
    top_level_key: str = Field(alias="top-level-key")
    extra_keys: str = Field(alias="extra-keys")
    fields: tuple[str, ...]
    digest: AttestationDigest


class ContractRecords(_Pinned):
    attestation: Attestation


class Stamp(_Pinned):
    fields: tuple[str, ...]


class ContractRoles(_Pinned):
    core: tuple[str, ...]
    deciders: tuple[str, ...]
    optional: tuple[str, ...] = ()


class DeliveryContract(_Pinned):
    """delivery-contract.yaml."""

    id: str = Field(min_length=1)
    version: int
    workflow: str = Field(min_length=1)
    blocks: tuple[str, ...]
    roles: ContractRoles
    kinds: tuple[str, ...]
    attributes: tuple[str, ...]
    merge_gates: dict[str, MergeGate]
    artifacts: dict[str, Artifact]
    derived_labels: DerivedLabels
    records: ContractRecords
    stamp: Stamp

    @property
    def reference(self) -> str:
        """The name a workflow and a programme pin use for this contract."""
        return f"{self.id}/v{self.version}"


class GraphBlock(_Pinned):
    """One block of a kind's graph; parallel and loop blocks nest their body."""

    block: str = Field(min_length=1)
    id: str | None = None
    body: tuple["GraphBlock", ...] = ()


class KindGraph(_Pinned):
    graph: tuple[GraphBlock, ...]


class WorkflowDefinition(_Pinned):
    """workflow.yaml: the contract it is for and the graph of each kind it defines."""

    id: str = Field(min_length=1)
    contract: str = Field(min_length=1)
    kinds: dict[str, KindGraph]


class PinnedContract(BaseModel):
    """A contract and workflow that loaded and passed the rules, at the tag and the commit it names."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    repo: str
    ref: str
    commit: str = Field(min_length=40, max_length=40)
    contract: DeliveryContract
    workflow: WorkflowDefinition
