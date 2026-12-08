"""The delivery contract and workflow as the pinned skills release defines them.

Everything here is read from delivery-contract.yaml and workflow.yaml at the pinned ref. Mandate's
code names no gate, kind, role, label, artifact or attestation key; it holds what the files say.

The models mirror prayog-skills v3.0.0-rc.7 section by section, so a later release is a change
of fields here, and refuse any key they do not describe, naming it (extra="forbid"): a release that
adds a field is a decision for a person, never silently ignored (ER-09).
"""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

type _Words = tuple[str, ...]


class _Pinned(BaseModel):
    """A key the pinned release has and these models do not describe is refused with its name."""

    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)


class Naming(_Pinned):
    """The id convention of the contract's own identifiers (`naming`, and `item_id` for work items)."""

    pattern: str = Field(min_length=1)
    max_length: int = Field(gt=0)


class ArtifactId(_Pinned):
    """An id minted inside an artifact (`ids.artifact.<PREFIX>`)."""

    name: str = Field(min_length=1)
    namespace: str = Field(min_length=1)
    minted_by: str = Field(min_length=1)
    lives_in: str = Field(min_length=1)
    manifest_key: str | None = None
    format: str | None = None


class IdFormat(_Pinned):
    """An id shape by name and format (`ids.question`, `ids.file.<name>`)."""

    name: str = Field(min_length=1)
    format: str = Field(min_length=1)


class CheckRows(_Pinned):
    """The rubric rows of one skill's checks (`ids.checks.<PREFIX>`)."""

    name: str = Field(min_length=1)
    skill: str = Field(min_length=1)
    rows: _Words


class Ids(_Pinned):
    artifact: dict[str, ArtifactId]
    question: IdFormat
    checks: dict[str, CheckRows]
    file: dict[str, IdFormat]


class Versioning(_Pinned):
    """How the contract's own version moves."""

    pin: str
    pin_change: str
    minor: str
    major: str


class BranchRole(_Pinned):
    """A branch role the merge gates merge into, its default name and the roles it accepts."""

    default: str = Field(min_length=1)
    accepts: _Words


class Branches(_Pinned):
    """`branches`: the branch roles and the work branch template (`{kind}/{id}`)."""

    roles: dict[str, BranchRole]
    work: str = Field(min_length=1)


class BoardTicket(_Pinned):
    repo_role: str = Field(min_length=1)
    source: str = Field(min_length=1)
    key: str = Field(min_length=1)
    title: str = Field(min_length=1)
    labels: _Words = ()
    parent: str | None = None
    body: str | None = None


class Board(_Pinned):
    """`board`: the tickets `sync_board` projects, their states and the step that sets each."""

    tickets: dict[str, BoardTicket]
    states: _Words
    closed: _Words
    derive: dict[str, dict[str, str]]


class RepoLayout(_Pinned):
    folders: _Words
    files: _Words


class ContractRoles(_Pinned):
    core: _Words
    deciders: _Words
    optional: _Words


class Lane(_Pinned):
    """A persona-scoped skill set: its personas are contract roles, its judge grades the lane's
    artifacts in a fresh context."""

    personas: _Words
    skills: _Words
    judge: str | None = None


class DecisionAskType(StrEnum):
    """When a decision's owner is asked (`decision_kinds.<kind>.ask`)."""

    ALWAYS = "always"
    ON_FAIL = "on-fail"


class DecisionKind(_Pinned):
    """A kind of decision, the lane it belongs to and the persona that owns it."""

    lane: str = Field(min_length=1)
    owner: str = Field(min_length=1)
    ask: DecisionAskType


class ManifestVocab(_Pinned):
    """`manifest.vocab`: the shared manifest vocabularies, one field per list."""

    outline_status: _Words
    challenge_verdict: _Words
    shape_verdict: _Words
    threshold_for: _Words
    adjacent_effect: _Words
    data_to: _Words
    data_basis: _Words
    input_handling: _Words
    req_evidence: _Words
    negative_paths: _Words
    nfr_areas: _Words
    nfr_area_value: _Words
    counted_by: _Words
    assumption_evidence: _Words
    confirm_stage: _Words
    assumption_status: _Words
    row_verdict: _Words
    severity: _Words
    red_team_verdict: _Words
    recommend_action: _Words
    escalation_choice: _Words
    cap_verdict: _Words
    contract_role: _Words
    prd_via: _Words
    ground_verdict: _Words
    route: _Words
    adr_disposition: _Words
    adr_status: _Words
    adr_concern: _Words
    file_action: _Words
    proof_kind: _Words
    case_path: _Words
    review_action: _Words
    judge_mode: _Words


class ManifestSpine(_Pinned):
    """The shared manifest vocabularies every lane's manifest uses."""

    source_stages: dict[str, str]
    vocab: ManifestVocab


class HandoffRule(_Pinned):
    """The handoff every manifest ends with: `next` is the workflow target of (stage, outcome);
    readiness, grounding and review map their own action to an outcome."""

    fields: _Words
    readiness_outcome: dict[str, str]
    ground_outcome: dict[str, str]
    review_outcome: dict[str, str]


class MergeGate(_Pinned):
    """One merge gate: its class, the pull requests it governs, who decides, what it follows."""

    gate_class: str = Field(alias="class", min_length=1)
    merge: str = Field(min_length=1)
    decider: str = Field(min_length=1)
    upstream: str | None = None
    evidence: str | None = None


class RecordedDecision(_Pinned):
    """A decision the contract has Mandate record, with its class."""

    decision_class: str = Field(alias="class", min_length=1)
    blocking: bool | None = None


class DerivedLabels(_Pinned):
    """How labels are derived from gates, kinds and attributes."""

    gates: _Words
    kind_prefix: str
    attr_prefix: str
    hold: str


class ArtifactLifecycleType(StrEnum):
    """How long an artifact lives: walk-time papers leave the integration branch at `drop-at`,
    keep-on-integration stays, evidence-off-tree is never a repo file."""

    WALK_TIME = "walk-time"
    KEEP_ON_INTEGRATION = "keep-on-integration"
    EVIDENCE_OFF_TREE = "evidence-off-tree"


class Artifact(_Pinned):
    """Where an artifact lives: the repo role that holds it, its path template and its lifecycle.

    `drop_at` names the drop point whose sign drops a walk-time paper; `n_max` bounds the PRD
    candidates (rival product shapes); `fold_into` names the artifact a last sign folds it into.
    """

    role: str = Field(min_length=1)
    path: str = Field(min_length=1)
    lifecycle: ArtifactLifecycleType
    drop_at: str | None = Field(default=None, alias="drop-at", min_length=1)
    n_max: int | None = Field(default=None, alias="n-max", ge=1)
    fold_into: str | None = Field(default=None, alias="fold-into", min_length=1)
    supersedes_field: str | None = Field(default=None, alias="supersedes-field", min_length=1)


class DropPoint(_Pinned):
    """The one workflow step and outcome that carries out a drop point."""

    node: str = Field(min_length=1)
    outcome: str = Field(min_length=1)


class CloseRules(_Pinned):
    """The close of an initiative: the sign that closes, the step that carries out each drop
    point, the papers each drop point drops (the only purge, in the same pull request as that
    sign, on the touched repository) and the fold of the tests."""

    skill: str
    purge_command: bool = Field(alias="purge-command")
    fold_from: str = Field(alias="fold-from")
    fold_into: str = Field(alias="fold-into")
    area_field: str = Field(alias="area-field")
    area_default: str = Field(alias="area-default")
    drop_points: dict[str, DropPoint]
    drop: dict[str, _Words]


class Canary(_Pinned):
    """Which pin an item uses while the contract moves."""

    in_flight: str = Field(alias="in-flight")
    new_items: str = Field(alias="new-items")


class Stamp(_Pinned):
    fields: _Words


class DigestExample(_Pinned):
    """The contract's worked example of the digest rule."""

    directory: str
    files: dict[str, str]
    digest: str


class AttestationDigest(_Pinned):
    """The digest rule of the attestation record."""

    algorithm: str
    encoding: str
    file: str
    directory: str
    paths_relative_to: str = Field(alias="paths-relative-to")
    text_encoding: str = Field(alias="text-encoding")
    line: str
    separator: str
    trailing_newline: bool = Field(alias="trailing-newline")
    example: DigestExample


class UpstreamHeadsRule(_Pinned):
    item: _Words


class Attestation(_Pinned):
    """The attestation record format: where it sits, its keys and the digest rule. `fields`
    carries `head` (the commit approved, after the drop), `facts-head` (the commit the facts were
    read at, before the drop) and `stamp`."""

    location: str
    format: str
    top_level_key: str = Field(alias="top-level-key")
    extra_keys: str = Field(alias="extra-keys")
    pull_request: str = Field(alias="pull-request")
    gate: str
    digest: AttestationDigest
    upstream_heads: UpstreamHeadsRule = Field(alias="upstream-heads")
    fields: _Words


class FieldsRecord(_Pinned):
    """A record the contract defines by its field list (brief, question, deployment and so on)."""

    fields: _Words
    path: str | None = None


class ContractRecords(_Pinned):
    attestation: Attestation
    brief: FieldsRecord
    question: FieldsRecord
    deployment: FieldsRecord
    incident: FieldsRecord
    task_context: FieldsRecord = Field(alias="task-context")
    learning: FieldsRecord
    online_signal: FieldsRecord = Field(alias="online-signal")


class OnExhaustedType(StrEnum):
    """What happens when a step's attempts or a loop's rounds run out (rc.7 has only escalate)."""

    ESCALATE = "escalate"


class StepDefaults(_Pinned):
    """How often a failing step is retried and what happens then (`defaults`, in both files)."""

    max_attempts: int = Field(alias="max-attempts", ge=1)
    on_exhausted: OnExhaustedType = Field(alias="on-exhausted")


class GithubLabel(_Pinned):
    name: str = Field(min_length=1)
    color: str
    description: str
    profiles: _Words


class ReviewerMetBy(_Pinned):
    """How a blocking REVIEWERS line is met in each enforcement profile."""

    github: str = Field(min_length=1)
    mandate: str = Field(min_length=1)


class ReviewerModeType(StrEnum):
    BLOCKING = "blocking"
    ADVISORY = "advisory"


class ReviewerLine(_Pinned):
    """One REVIEWERS line: a path, the decider who reviews it and whether a no blocks."""

    path: str = Field(min_length=1)
    decider: str = Field(min_length=1)
    mode: ReviewerModeType


class RulesetCommon(_Pinned):
    merge_methods: _Words
    required_pull_request: bool
    dismiss_stale_reviews: bool
    block_force_push: bool
    block_deletion: bool
    require_up_to_date: bool
    enforcement: str
    bypass: _Words
    role_checks: dict[str, _Words]


class RulesetProfile(_Pinned):
    required_approvals: int = Field(ge=0)
    require_code_owner_reviews: bool
    required_status_checks: _Words


class Rulesets(_Pinned):
    """Branch rulesets on the governed branches, common and per enforcement profile."""

    common: RulesetCommon
    github: RulesetProfile
    mandate: RulesetProfile


class ReviewRole(_Pinned):
    role: str = Field(min_length=1)
    profiles: _Words


class ContractGithub(_Pinned):
    """What the contract has GitHub carry: labels, REVIEWERS, rulesets and review roles."""

    labels: tuple[GithubLabel, ...]
    reviewer_met_by: ReviewerMetBy
    reviewers: dict[str, tuple[ReviewerLine, ...]]
    rulesets: Rulesets
    review_roles: dict[str, ReviewRole]


class DeliveryContract(_Pinned):
    """delivery-contract.yaml."""

    api_version: str = Field(alias="apiVersion")
    kind: str
    id: str = Field(min_length=1)
    version: int
    status: str
    workflow: str = Field(min_length=1)
    naming: Naming
    ids: Ids
    item_id: Naming
    versioning: Versioning
    blocks: _Words
    repo_roles: _Words
    enforcement_profiles: _Words
    branches: Branches
    forge_actions: _Words
    board: Board
    repo_layout: dict[str, RepoLayout]
    roles: ContractRoles
    lanes: dict[str, Lane]
    decision_kinds: dict[str, DecisionKind]
    manifest: ManifestSpine
    handoff: HandoffRule
    kinds: _Words
    attributes: _Words
    merge_gates: dict[str, MergeGate]
    recorded_decisions: dict[str, RecordedDecision]
    derived_labels: DerivedLabels
    artifacts: dict[str, Artifact]
    close: CloseRules
    canary: Canary
    stamp: Stamp
    records: ContractRecords
    defaults: StepDefaults
    github: ContractGithub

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
    produces: _Words = ()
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


class DispatchType(StrEnum):
    """Who starts a skill node: a person (`manual`) or the orchestrator."""

    MANUAL = "manual"
    ORCHESTRATED = "orchestrated"


class AuthorizationType(StrEnum):
    """Whether an external action needs an explicit go or runs on its own."""

    EXPLICIT = "explicit"
    AUTOMATED = "automated"


class ForgeRequirementType(StrEnum):
    """Whether a forge action of a node must happen or may."""

    REQUIRED = "required"
    OPTIONAL = "optional"


class NodeForge(_Pinned):
    """What forge does for a node: stage the workspace, open the pull request (`draft: false` is
    the ask for a ready one; `revise_labels` only on a pull request that already exists), and
    sync the board."""

    commit_workspace: ForgeRequirementType | None = None
    action: str | None = None
    draft: bool | None = None
    revise_labels: _Words = ()
    requires: _Words = ()
    sync_board: ForgeRequirementType | None = None


class NodeLoop(_Pinned):
    """An author-judge loop on a node: its round cap and what happens when it is reached."""

    max_rounds: int = Field(alias="max-rounds", ge=1)
    on_exhausted: OnExhaustedType = Field(alias="on-exhausted")


class WorkflowNode(_Pinned):
    """One node of workflow.yaml: where each outcome leads and what the node needs.

    A skill node names its validator (run by `check.py`), the artifact whose manifest carries its
    handoff (one, or one per outcome) and what it produces; a gate names its decider; an external
    action names its owner and authorisation; a stop names its reason.
    """

    type: WorkflowNodeType
    validator: str | None = Field(default=None, min_length=1)
    handoff_from: str | dict[str, str] | None = None
    lane: str | None = None
    profile: str | None = None
    dispatch: DispatchType | None = None
    forge: NodeForge | None = None
    gate_class: str | None = Field(default=None, alias="class")
    blocking: bool | None = None
    skill: str | None = None
    merge: str | None = None
    evidence: str | None = None
    provider: str | None = None
    authorization: AuthorizationType | None = None
    owner: str | None = None
    decider: str | None = None
    loop: NodeLoop | None = None
    produces: _Words = ()
    outcomes: dict[str, str] = Field(default_factory=dict)
    reason: str | None = None


class WorkflowDefinition(_Pinned):
    """workflow.yaml: the contract it is for, its entrypoints, defaults, kinds and nodes."""

    api_version: str = Field(alias="apiVersion")
    kind: str
    id: str = Field(min_length=1)
    contract: str = Field(min_length=1)
    entrypoints: dict[str, str]
    defaults: StepDefaults
    kinds: dict[str, KindGraph]
    nodes: dict[str, WorkflowNode]


class LockProfile(BaseModel):
    """One profile of `delivery-contract.lock.json`: its repo layout. Every field the lock holds
    is named, so a release that adds or drops one is refused (ER-09); `meta-pm` has none."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    constitution: str | None = None
    rules_glob: str | None = None
    spec_root: str | None = None
    product_spec_dir: str | None = None
    as_built: str | None = None
    adr_dir: str | None = None
    reports_dir: str | None = None
    tests_readme: str | None = None
    source_roots: tuple[str, ...] = ()
    unit_tests_dir: str | None = None
    live_verify_dir: str | None = None
    fixtures_dir: str | None = None
    debug_tests_dir: str | None = None


class PinnedLock(BaseModel):
    """The part of the lock Mandate reads: which contract it was generated from and each profile's
    layout. The other top-level keys of the lock are the contract's own, read from the yaml."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    contract: str = Field(min_length=1)
    generated_from: tuple[str, ...]
    profiles: dict[str, LockProfile]


class PinnedContract(BaseModel):
    """A contract and workflow that loaded and passed the rules, at the tag and the commit it names."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    repo: str
    ref: str
    commit: str = Field(min_length=40, max_length=40)
    contract: DeliveryContract
    workflow: WorkflowDefinition
    lock: PinnedLock | None = None
    """The pin's lock; None only where a test builds a pin without one (no ADR path is then allowed)."""
