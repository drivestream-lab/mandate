"""The pin as Mandate reads it: workflow.yaml, delivery-contract.yaml and a manifest's handoff.

Workflow nodes, graph blocks and forge policies forbid keys these models do not describe, so a
pin that grew a key Mandate does not know is refused by name (ER-09). The contract is read for
the parts Mandate uses; the rest of it is the pin's business.
"""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class _Pinned(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)


class _PinnedPart(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore", populate_by_name=True)


class WorkflowNodeType(StrEnum):
    SKILL = "skill"
    GATE = "gate"
    EXTERNAL_ACTION = "external-action"
    STOP = "stop"


class ForgeRequirementType(StrEnum):
    REQUIRED = "required"
    OPTIONAL = "optional"


class AuthorizationType(StrEnum):
    """Who lets an external action run: the pin's authoriser explicitly, or nobody."""

    EXPLICIT = "explicit"
    AUTOMATED = "automated"


class ForgeActionType(StrEnum):
    OPEN_PR = "open_pr"


class DispatchType(StrEnum):
    MANUAL = "manual"
    ORCHESTRATED = "orchestrated"


class OnExhaustedType(StrEnum):
    ESCALATE = "escalate"


class NodeForge(_Pinned):
    """A node's forge policy: commit the workspace, open a pull request, sync the board."""

    commit_workspace: ForgeRequirementType | None = Field(default=None)
    action: ForgeActionType | None = Field(default=None)
    draft: bool | None = Field(default=None)
    revise_labels: tuple[str, ...] = Field(default=())
    requires: tuple[str, ...] = Field(default=())
    sync_board: ForgeRequirementType | None = Field(default=None)


class NodeLoop(_Pinned):
    max_rounds: int = Field(alias="max-rounds", ge=1)
    on_exhausted: OnExhaustedType = Field(alias="on-exhausted")


class WorkflowNode(_Pinned):
    """One node of workflow.yaml: what it is and where each outcome leads."""

    type: WorkflowNodeType
    validator: str | None = Field(default=None)
    handoff_from: str | dict[str, str] | None = Field(default=None)
    lane: str | None = Field(default=None)
    profile: str | None = Field(default=None)
    dispatch: DispatchType | None = Field(default=None)
    forge: NodeForge | None = Field(default=None)
    produces: tuple[str, ...] = Field(default=())
    loop: NodeLoop | None = Field(default=None)
    gate_class: str | None = Field(default=None, alias="class")
    blocking: bool | None = Field(default=None)
    decider: str | None = Field(default=None)
    skill: str | None = Field(default=None)
    merge: str | None = Field(default=None)
    evidence: str | None = Field(default=None)
    owner: str | None = Field(default=None)
    provider: str | None = Field(default=None)
    authorization: AuthorizationType | None = Field(default=None)
    reason: str | None = Field(default=None)
    outcomes: dict[str, str] = Field(default_factory=dict)


class GraphBlock(_Pinned):
    """One block of a kind's graph; blocks nest through body."""

    block: str
    id: str | None = Field(default=None)
    skill: str | None = Field(default=None)
    role: str | None = Field(default=None)
    answers: str | None = Field(default=None)
    decision: str | None = Field(default=None)
    produces: tuple[str, ...] = Field(default=())
    next: str | None = Field(default=None)
    gate_class: str | None = Field(default=None, alias="class")
    blocking: bool | None = Field(default=None)
    decider: str | None = Field(default=None)
    merge: str | None = Field(default=None)
    evidence: str | None = Field(default=None)
    of: str | None = Field(default=None)
    max_attempts: int | None = Field(default=None, alias="max-attempts")
    on_exhausted: OnExhaustedType | None = Field(default=None, alias="on-exhausted")
    reason: str | None = Field(default=None)
    body: tuple["GraphBlock", ...] = Field(default=())


class KindDefinition(_Pinned):
    first_of_programme: str | None = Field(default=None)
    graph: tuple[GraphBlock, ...]


class WorkflowDefaults(_Pinned):
    max_attempts: int = Field(alias="max-attempts", ge=1)
    on_exhausted: OnExhaustedType = Field(alias="on-exhausted")


class WorkflowDefinition(_Pinned):
    api_version: str = Field(alias="apiVersion")
    kind: str
    id: str
    contract: str
    entrypoints: dict[str, str]
    defaults: WorkflowDefaults
    kinds: dict[str, KindDefinition]
    nodes: dict[str, WorkflowNode]


class ContractArtifact(_PinnedPart):
    role: str
    path: str
    lifecycle: str
    drop_at: str | None = Field(default=None, alias="drop-at")
    n_max: int | None = Field(default=None, alias="n-max")


class ContractLane(_PinnedPart):
    personas: tuple[str, ...]
    skills: tuple[str, ...]
    judge: str | None = Field(default=None)


class ContractRoles(_PinnedPart):
    core: tuple[str, ...]
    deciders: tuple[str, ...]
    optional: tuple[str, ...] = Field(default=())


class DecisionKind(_PinnedPart):
    lane: str
    owner: str
    ask: str


class DeliveryContract(_PinnedPart):
    api_version: str = Field(alias="apiVersion")
    kind: str
    id: str
    version: int
    workflow: str
    forge_actions: tuple[str, ...]
    roles: ContractRoles
    lanes: dict[str, ContractLane]
    decision_kinds: dict[str, DecisionKind]
    artifacts: dict[str, ContractArtifact]

    @property
    def reference(self) -> str:
        """The contract's name as a workflow refers to it, such as sdd-delivery/v3."""
        return f"{self.id}/v{self.version}"


class PinVersion(_Pinned):
    """A pin Mandate knows: the prayog-skills tag, its commit and its contract."""

    tag: str
    commit: str = Field(min_length=40, max_length=40)
    contract: str


class Pin(_Pinned):
    """A pin Mandate accepted: its version, its workflow and its contract."""

    version: PinVersion
    workflow: WorkflowDefinition
    contract: DeliveryContract


class ForgeBaton(_Pinned):
    """handoff.forge of a manifest: the slots the step fills. The pin owns action, draft and
    labels, so any other key is refused."""

    title: str | None = Field(default=None)
    body_from: str | None = Field(default=None, alias="body-from")
    comment_from: str | None = Field(default=None, alias="comment-from")
    head_ref: str | None = Field(default=None)
    base_ref: str | None = Field(default=None)
    includable: tuple[str, ...] = Field(default=())


class ManifestHandoff(_Pinned):
    """The handoff that ends every manifest: this step, its outcome and the next node."""

    stage: str
    outcome: str
    next: str
    forge: ForgeBaton | None = Field(default=None)


class ArtifactPath(_Pinned):
    """Where an artifact lives for one initiative. A template with placeholders other than the
    initiative id (such as a candidate number) stays a pattern."""

    artifact: str
    path: str


class StepForgePolicy(_Pinned):
    """What the forge may do after a step, all of it from the pin."""

    node: str
    commit_workspace: ForgeRequirementType | None
    action: ForgeActionType | None
    draft: bool | None
    requires: tuple[str, ...]
    revise_labels: tuple[str, ...]
    authorization: AuthorizationType | None
    paths: tuple[ArtifactPath, ...]


class LaneRoute(_Pinned):
    """A lane as the pin walks it: where it starts, its nodes, and the nodes outside it that its
    outcomes lead to (another lane's step, or a stop)."""

    lane: str
    start: str
    nodes: tuple[str, ...]
    exits: tuple[str, ...]


class PinLock(_Pinned):
    """config/pins/<tag>/pin.lock: the pin's tag and commit, and the sha256 of each file Mandate
    vendored from it byte-exact."""

    tag: str = Field(min_length=1)
    commit: str = Field(min_length=40, max_length=40)
    source: str = Field(min_length=1)
    files: dict[str, str] = Field(min_length=1)
