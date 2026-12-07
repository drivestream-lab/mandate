"""The delivery contract and workflow as the pinned skills release defines them.

Everything here is read from delivery-contract.yaml and workflow.yaml at the pinned ref. Mandate's
code names no gate, kind, role, label, artifact or attestation key; it holds what the files say.

The models describe prayog-skills v3.0.0-rc.6 and refuse any key they do not describe, naming it
(extra="forbid"): a release that adds a field is a decision for a person, never silently ignored.
"""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class _Pinned(BaseModel):
    """A key the pinned release has and these models do not describe is refused with its name."""

    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)


class Naming(_Pinned):
    """The id convention every identifier of the contract, and every initiative id, follows."""

    pattern: str = Field(min_length=1)
    max_length: int = Field(gt=0)


class MergeGate(_Pinned):
    """One merge gate: its class, the pull requests it governs, who decides, what it follows."""

    gate_class: str = Field(alias="class", min_length=1)
    merge: str = Field(min_length=1)
    decider: str = Field(min_length=1)
    upstream: str | None = None
    evidence: str | None = None


class ArtifactLifecycleType(StrEnum):
    """How long an artifact lives (rc.5 and after): walk-time papers leave develop at `drop-at`, others stay,
    and evidence-off-tree is never a repo file."""

    WALK_TIME = "walk-time"
    KEEP_ON_DEVELOP = "keep-on-develop"
    EVIDENCE_OFF_TREE = "evidence-off-tree"


class Artifact(_Pinned):
    """Where an artifact lives: the repo role that holds it, its path template and its lifecycle.

    `drop_at` names the gate or step whose sign drops a walk-time paper; `n_max` bounds the PRD
    candidates (rival product shapes); `fold_into` names the artifact a last sign folds it into.
    """

    role: str = Field(min_length=1)
    path: str = Field(min_length=1)
    lifecycle: ArtifactLifecycleType | None = None
    drop_at: str | None = Field(default=None, alias="drop-at", min_length=1)
    n_max: int | None = Field(default=None, alias="n-max", ge=1)
    fold_into: str | None = Field(default=None, alias="fold-into", min_length=1)
    supersedes_field: str | None = Field(default=None, alias="supersedes-field", min_length=1)


class DerivedLabels(_Pinned):
    """How labels are derived from gates, kinds and attributes."""

    gates: tuple[str, ...]
    kind_prefix: str
    attr_prefix: str
    hold: str


class DigestExample(_Pinned):
    """The contract's worked example of the digest rule."""

    directory: str
    files: dict[str, str]
    digest: str


class AttestationDigest(_Pinned):
    """The digest rule of the attestation record."""

    algorithm: str
    encoding: str
    file: str | None = None
    directory: str | None = None
    paths_relative_to: str | None = Field(default=None, alias="paths-relative-to")
    text_encoding: str | None = Field(default=None, alias="text-encoding")
    line: str | None = None
    separator: str | None = None
    trailing_newline: bool | None = Field(default=None, alias="trailing-newline")
    example: DigestExample | None = None


class UpstreamHeadsRule(_Pinned):
    item: tuple[str, ...]


class Attestation(_Pinned):
    """The attestation record format: where it sits, its top-level key and the digest rule."""

    location: str
    format: str
    top_level_key: str = Field(alias="top-level-key")
    extra_keys: str = Field(alias="extra-keys")
    pull_request: str | None = Field(default=None, alias="pull-request")
    gate: str | None = None
    fields: tuple[str, ...]
    digest: AttestationDigest
    upstream_heads: UpstreamHeadsRule | None = Field(default=None, alias="upstream-heads")


class QuestionRecord(_Pinned):
    """The fields a product question record has."""

    fields: tuple[str, ...]


class FieldsRecord(_Pinned):
    """A record the contract defines by its field list (brief, deployment, incident and so on)."""

    fields: tuple[str, ...]
    path: str | None = None


class ContractRecords(_Pinned):
    attestation: Attestation
    brief: FieldsRecord | None = None
    question: QuestionRecord | None = None
    deployment: FieldsRecord | None = None
    incident: FieldsRecord | None = None
    task_context: FieldsRecord | None = Field(default=None, alias="task-context")
    learning: FieldsRecord | None = None
    online_signal: FieldsRecord | None = Field(default=None, alias="online-signal")


class ContractDefaults(_Pinned):
    """Limits the contract sets; a rule that needs one and finds none stops."""

    max_rounds: int | None = Field(default=None, alias="max-rounds", ge=1)
    max_attempts: int | None = Field(default=None, alias="max-attempts", ge=1)
    on_exhausted: str | None = Field(default=None, alias="on-exhausted", min_length=1)


class Stamp(_Pinned):
    fields: tuple[str, ...]


class ContractRoles(_Pinned):
    core: tuple[str, ...]
    deciders: tuple[str, ...]
    optional: tuple[str, ...] = ()


class Versioning(_Pinned):
    """How the contract's own version moves."""

    pin: str
    pin_change: str
    minor: str
    major: str


class RecordedDecision(_Pinned):
    """A decision the contract has Mandate record, with its class."""

    decision_class: str = Field(alias="class", min_length=1)
    blocking: bool | None = None


class CloseRules(_Pinned):
    """The close of an initiative: the sign that closes, the papers each sign drops (the only
    purge, in the same pull request as that sign, on the touched repository) and the fold of the
    tests."""

    skill: str
    purge_command: bool = Field(alias="purge-command")
    fold_from: str = Field(alias="fold-from")
    fold_into: str = Field(alias="fold-into")
    area_field: str = Field(alias="area-field")
    area_default: str = Field(alias="area-default")
    drop: dict[str, tuple[str, ...]]


class Canary(_Pinned):
    """Which pin an item uses while the contract moves."""

    in_flight: str = Field(alias="in-flight")
    new_items: str = Field(alias="new-items")


class GithubLabel(_Pinned):
    name: str = Field(min_length=1)
    color: str
    description: str
    profiles: tuple[str, ...]


class ReviewRole(_Pinned):
    role: str = Field(min_length=1)
    profiles: tuple[str, ...]


class ContractGithub(_Pinned):
    """The labels and review roles the contract has GitHub carry."""

    labels: tuple[GithubLabel, ...]
    review_roles: dict[str, ReviewRole]


class Lane(_Pinned):
    """A persona-scoped skill set (rc.6): its personas are contract roles, its judge grades the
    lane's artifacts in a fresh context."""

    personas: tuple[str, ...]
    skills: tuple[str, ...]
    judge: str | None = None


class DecisionAskType(StrEnum):
    """When a decision's owner is asked (rc.6 `decision_kinds`)."""

    ALWAYS = "always"
    ON_FAIL = "on-fail"


class DecisionKind(_Pinned):
    """A kind of decision, the lane it belongs to and the persona that owns it."""

    lane: str = Field(min_length=1)
    owner: str = Field(min_length=1)
    ask: DecisionAskType


class ManifestSpine(_Pinned):
    """The shared manifest vocabularies every lane's manifest uses (rc.6)."""

    source_stages: dict[str, str]
    vocab: dict[str, tuple[str, ...]]


class HandoffRule(_Pinned):
    """The handoff every manifest ends with (rc.6): `next` is the workflow target of
    (stage, outcome), and readiness maps its `recommend.action` to an outcome."""

    fields: tuple[str, ...]
    readiness_outcome: dict[str, str] = Field(default_factory=dict)


class DeliveryContract(_Pinned):
    """delivery-contract.yaml."""

    api_version: str | None = Field(default=None, alias="apiVersion")
    kind: str | None = None
    id: str = Field(min_length=1)
    version: int
    status: str | None = None
    workflow: str = Field(min_length=1)
    naming: Naming | None = None
    versioning: Versioning | None = None
    blocks: tuple[str, ...]
    repo_roles: tuple[str, ...] = ()
    enforcement_profiles: tuple[str, ...] = ()
    roles: ContractRoles
    lanes: dict[str, Lane] = Field(default_factory=dict)
    decision_kinds: dict[str, DecisionKind] = Field(default_factory=dict)
    manifest: ManifestSpine | None = None
    handoff: HandoffRule | None = None
    kinds: tuple[str, ...]
    attributes: tuple[str, ...]
    merge_gates: dict[str, MergeGate]
    recorded_decisions: dict[str, RecordedDecision] = Field(default_factory=dict)
    derived_labels: DerivedLabels
    artifacts: dict[str, Artifact]
    close: CloseRules | None = None
    canary: Canary | None = None
    stamp: Stamp
    records: ContractRecords
    defaults: ContractDefaults = ContractDefaults()
    github: ContractGithub | None = None

    @property
    def reference(self) -> str:
        """The name a workflow and a programme pin use for this contract."""
        return f"{self.id}/v{self.version}"


class GraphBlock(_Pinned):
    """One block of a kind's graph; parallel and loop blocks nest their body."""

    block: str = Field(min_length=1)
    id: str | None = None
    skill: str | None = None
    role: str | None = None
    produces: tuple[str, ...] = ()
    next: str | None = None
    answers: str | None = None
    decision: str | None = None
    gate_class: str | None = Field(default=None, alias="class")
    blocking: bool | None = None
    decider: str | None = None
    merge: str | None = None
    evidence: str | None = None
    of: str | None = None
    max_attempts: int | None = Field(default=None, alias="max-attempts", ge=1)
    on_exhausted: str | None = Field(default=None, alias="on-exhausted")
    reason: str | None = None
    body: tuple["GraphBlock", ...] = ()


class KindGraph(_Pinned):
    graph: tuple[GraphBlock, ...]
    first_of_programme: str | None = None


class WorkflowNodeType(StrEnum):
    """The node types the pinned workflow defines; any other type is refused when it loads."""

    SKILL = "skill"
    GATE = "gate"
    EXTERNAL_ACTION = "external-action"
    STOP = "stop"


class NodeForge(_Pinned):
    """What forge does for a node: stage the workspace, or open the pull request. `draft: false`
    is the ask for a ready pull request (rc.4 and after)."""

    commit_workspace: str | None = None
    action: str | None = None
    draft: bool | None = None
    apply_labels: tuple[str, ...] = ()
    requires: tuple[str, ...] = ()


class WorkflowNode(_Pinned):
    """One node of workflow.yaml: where each outcome leads and what the node needs.

    A skill node names the artifacts it produces; a gate names its decider; an external action
    names its owner; a stop names its reason. Outcomes map an outcome name to the next node id.
    """

    type: WorkflowNodeType
    lane: str | None = None
    profile: str | None = None
    dispatch: str | None = None
    forge: NodeForge | None = None
    gate_class: str | None = Field(default=None, alias="class")
    blocking: bool | None = None
    skill: str | None = None
    merge: str | None = None
    evidence: str | None = None
    provider: str | None = None
    authorization: str | None = None
    outcomes: dict[str, str] = Field(default_factory=dict)
    produces: tuple[str, ...] = ()
    decider: str | None = None
    owner: str | None = None
    reason: str | None = None


class WorkflowDefinition(_Pinned):
    """workflow.yaml: the contract it is for, its entrypoints, nodes and the graph of each kind."""

    api_version: str | None = Field(default=None, alias="apiVersion")
    kind: str | None = None
    id: str = Field(min_length=1)
    contract: str = Field(min_length=1)
    entrypoints: dict[str, str]
    defaults: ContractDefaults = ContractDefaults()
    nodes: dict[str, WorkflowNode]
    kinds: dict[str, KindGraph]


class PinnedContract(BaseModel):
    """A contract and workflow that loaded and passed the rules, at the tag and the commit it names."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    repo: str
    ref: str
    commit: str = Field(min_length=40, max_length=40)
    contract: DeliveryContract
    workflow: WorkflowDefinition
