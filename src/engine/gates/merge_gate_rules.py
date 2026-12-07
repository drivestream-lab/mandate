"""The rc.7 merge gate, decided from plain values (design w2-rc7-agent-org 5.4, 5.5, 10). Pure.

Pin references are to prayog-skills v3.0.0-rc.7 (7a1dd09): `contract.yaml` is
delivery-contract.yaml, `sign-gate` is skills/sign-gate/SKILL.md, `attest.py` is
scripts/attest.py. Gates, branches, drop points, deciders, attestation fields and labels are read
from the pinned contract; nothing here names one. Every rule fails closed: what it cannot tell is
a refusal, never a pass.
"""

import json
import re
from collections.abc import Iterable, Sequence

from src.engine.gates.digest_rules import name_problem
from src.engine.gates.reviewers_rules import (
    ReviewersRefusal,
    edits_reviewers,
    path_matches,
    required_lines,
)
from src.models.contract_models import ArtifactLifecycleType, DeliveryContract, PinnedContract
from src.models.merge_gate_models import (
    DiffStatusType,
    DropCommit,
    DropEntry,
    DropScope,
    GateCondition,
    GateConditionType,
    GateDecisionFacts,
    GateLabelStateType,
    GateVerdict,
    LabelChange,
    ReviewersAtBase,
    SignCandidate,
)
from src.models.pin_script_models import AttestRecord, CheckVerdictType
from src.models.reviewers_models import ReviewerEntry, ReviewerModeType
from src.models.signoff_models import ReviewStateType

_COUNTED = frozenset(
    {ReviewStateType.APPROVED, ReviewStateType.DISMISSED, ReviewStateType.CHANGES_REQUESTED}
)


def gate_drop_points(pin: PinnedContract, gate: str) -> tuple[str, ...]:
    """The `close.drop_points` this gate carries out (contract.yaml:495-501): the one whose node
    is the gate, and each whose outcome leads to the step that opens the gate's pull request
    (`promote` at prd: write-prd `promoted` -> prd-pr-action -> prd, workflow.yaml:528, 561)."""
    nodes = pin.workflow.nodes
    points: list[str] = []
    for name, point in pin.contract.close.drop_points.items():
        node = nodes.get(point.node)
        target = nodes.get(node.outcomes.get(point.outcome, "")) if node is not None else None
        if point.node == gate or (target is not None and gate in target.outcomes.values()):
            points.append(name)
    return tuple(points)


def _root(template: str, item_id: str) -> str | None:
    """An artifact path for one item; a template with another placeholder (`{n}`) stops at the
    folder before it. None when nothing fixed is left."""
    path = template.replace("{id}", item_id)
    if "{" not in path:
        return path
    head = path.split("{", 1)[0]
    return head[: head.rfind("/") + 1] or None


def _covers(root: str, path: str) -> bool:
    return path == root or (root.endswith("/") and path.startswith(root))


def _roots(
    contract: DeliveryContract, names: Iterable[str], scope: DropScope
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """(the roots the names resolve to, the names nothing resolves). A name that is not an
    artifact is the PRD the live PRD supersedes (`superseded-prd`, contract.yaml:370-371, 505;
    sign-gate:130): it resolves through the artifacts that carry a `supersedes-field`."""
    roots: list[str] = []
    unknown: list[str] = []
    for name in names:
        artifact = contract.artifacts.get(name)
        if artifact is not None:
            if artifact.lifecycle is not ArtifactLifecycleType.EVIDENCE_OFF_TREE:
                root = _root(artifact.path, scope.item_id)
                roots += [root] if root is not None else []
            continue
        superseding = [a for a in contract.artifacts.values() if a.supersedes_field]
        if not superseding:
            unknown.append(name)
        elif scope.superseded_id is not None:
            found = (_root(a.path, scope.superseded_id) for a in superseding)
            roots += [root for root in found if root is not None]
    return tuple(roots), tuple(unknown)


def _path_problem(path: str) -> str | None:
    if path.startswith("/") or "\\" in path:
        return f"{path!r} is absolute or uses a backslash"
    for segment in path.removesuffix("/").split("/"):
        problem = name_problem(segment)
        if problem is not None:
            return f"{path!r} {problem}"
    return None


def line_decider(contract: DeliveryContract, repo_role: str, entry: ReviewerEntry) -> str | None:
    """The decider the contract binds to a REVIEWERS line's path for this repo role
    (contract.yaml:623-634), or None when the contract does not name exactly one."""
    found = {
        line.decider
        for line in contract.github.reviewers.get(repo_role, ())
        if line.path == entry.path
    }
    return next(iter(found)) if len(found) == 1 else None


def _protecting_line(
    contract: DeliveryContract, reviewers: ReviewersAtBase, decider: str, path: str
) -> str | None:
    """Why a path is protected from this gate's drop, or None. A blocking line whose decider is
    the gate's own is met by the gate's attestation (reviewer_met_by mandate, contract.yaml:
    615-622); any other blocking line, and REVIEWERS or CODEOWNERS themselves, protect."""
    if edits_reviewers([path.removesuffix("/")]):
        return f"{path} is REVIEWERS or a CODEOWNERS file"
    probes = (path.removesuffix("/"), path + "f") if path.endswith("/") else (path,)
    for entry in reviewers.entries:
        if entry.mode is not ReviewerModeType.BLOCKING:
            continue
        if not any(path_matches(entry.path, probe) for probe in probes):
            continue
        if line_decider(contract, reviewers.repo_role, entry) != decider:
            return f"{path} is under blocking REVIEWERS line {entry.line} ({entry.path})"
    return None


def drop_refusals(
    pin: PinnedContract,
    gate: str,
    scope: DropScope,
    drop: Sequence[DropEntry],
    reviewers: ReviewersAtBase,
) -> tuple[str, ...]:
    """Every reason the drop check.py printed may not be committed (design 5.4 step 2). Each
    entry must resolve under the `close.drop` artifacts of the gate's drop points
    (contract.yaml:502-505); no `..`, absolute path, symlink, or protected path. Empty is allowed.
    """
    contract = pin.contract
    merge_gate = contract.merge_gates.get(gate)
    if merge_gate is None:
        return (f"{gate} is not a merge gate of the pinned contract",)
    out: list[str] = []
    for item in (scope.item_id, scope.superseded_id):
        if item is not None and re.fullmatch(contract.item_id.pattern, item) is None:
            out.append(f"{item!r} is not an item id the contract allows")
    if out:
        return tuple(out)
    names = [n for point in gate_drop_points(pin, gate) for n in contract.close.drop.get(point, ())]
    allowed, unknown = _roots(contract, names, scope)
    out += [f"close.drop names {name}, which no artifact resolves" for name in unknown]
    every, _ = _roots(contract, contract.artifacts, scope)
    others = [root for root in every if not any(_covers(a, root) for a in allowed)]
    for entry in drop:
        problem = _path_problem(entry.path)
        if problem is None and entry.is_symlink:
            problem = f"{entry.path} is a symlink"
        if problem is None and not _allowed(entry.path, allowed, others):
            problem = f"{entry.path} is not under an artifact the {gate} gate drops"
        if problem is None:
            problem = _protecting_line(contract, reviewers, merge_gate.decider, entry.path)
        if problem is not None:
            out.append(problem)
    return tuple(out)


def _allowed(path: str, allowed: Sequence[str], others: Sequence[str]) -> bool:
    """Under an allowed root, or a folder (prd_gate.py prints `docs/readiness/{id}/`) that holds
    an allowed root and no artifact root the gate does not drop."""
    if any(_covers(root, path) for root in allowed):
        return True
    return (
        path.endswith("/")
        and any(root.startswith(path) for root in allowed)
        and not any(root.startswith(path) for root in others)
    )


def drop_commit_refusals(commit: DropCommit, drop: Sequence[str]) -> tuple[str, ...]:
    """Every reason the drop commit is not the one sign-gate NN12 asks for (sign-gate:193-202):
    the pull request's head is H', parent(H') = H, and H..H' only deletes, each file under a drop
    entry. An empty drop leaves H' = H."""
    out: list[str] = []
    if commit.pull_head != commit.drop_head:
        out.append("the pull request's head is not the drop commit H'")
    if not drop:
        if commit.drop_head != commit.facts_head or commit.changes:
            out.append("an empty drop must leave H' = H")
        return tuple(out)
    if commit.drop_parent != commit.facts_head:
        out.append("parent(H') is not the facts head H")
    if not commit.changes:
        out.append("H..H' deletes nothing")
    for change in commit.changes:
        if change.status is not DiffStatusType.REMOVED:
            out.append(f"H..H' {change.status.value} {change.path}; only deletions are allowed")
        elif not any(_covers(entry, change.path) for entry in drop):
            out.append(f"H..H' deletes {change.path}, which no drop entry names")
    return tuple(out)


def sign_refusals(contract: DeliveryContract, candidate: SignCandidate) -> tuple[str, ...]:
    """Every reason not to sign (design 5.4 step 3): a draft (sign-gate NN4, 46-48), the decider
    among the change's authors (`author-is-decider`, NN3, 164-166), the `hold` label
    (contract.yaml:350)."""
    out: list[str] = []
    if candidate.is_draft:
        out.append("the pull request is a draft")
    if candidate.decider in candidate.authors:
        out.append(f"author-is-decider: {candidate.decider} made this change")
    if contract.derived_labels.hold in candidate.labels:
        out.append(f"the pull request carries {contract.derived_labels.hold}")
    return tuple(out)


def _comparable(record: AttestRecord) -> dict[str, str]:
    dumped = record.model_dump(mode="json", by_alias=True, exclude={"stamp": {"model"}})
    return {key: json.dumps(value) for key, value in dumped.items()}


def attestation_differences(signed: AttestRecord, re_attest: AttestRecord) -> tuple[str, ...]:
    """Every field where the signed record and attest.py's re-run differ; only `stamp.model` may
    (design 5.4 step 6, 5.5). The re-run's `artifact-paths` and digests follow the pin's KEEP
    (attest.py:33, 53-59), so the signed record's own list is never the reference."""
    left, right = _comparable(signed), _comparable(re_attest)
    out = [f"{key} differs from the re-run" for key in left if left[key] != right.get(key)]
    if list(re_attest.digests) != re_attest.artifact_paths:
        out.append("the re-run's digests do not follow exactly its artifact-paths")
    return tuple(out)


def attestation_field_problem(contract: DeliveryContract, record: AttestRecord) -> str | None:
    """None when the record's keys are exactly `records.attestation.fields` (contract.yaml:556)."""
    keys = set(record.model_dump(by_alias=True))
    if keys != set(contract.records.attestation.fields):
        return "the attestation's fields are not the pinned contract's"
    return None


def _gate_approve(facts: GateDecisionFacts) -> AttestRecord | str:
    """The gate App's standing review: an Approve, on H', carrying an attestation."""
    own = [
        review
        for review in facts.reviews
        if review.reviewer.lower() == facts.gate_app.lower() and review.state in _COUNTED
    ]
    if not own:
        return f"no Approve from the gate App {facts.gate_app}"
    latest = max(own, key=lambda review: review.review_id)
    if latest.state is not ReviewStateType.APPROVED:
        return f"the gate App's latest review is {latest.state.value}, not an Approve"
    if latest.commit_id != facts.head:
        return "the gate App's Approve is not on the head"
    if latest.attestation is None:
        return "the gate App's Approve carries no attestation"
    return latest.attestation


def gate_decision_verdict(pin: PinnedContract, facts: GateDecisionFacts) -> GateVerdict:
    """mandate/gate-decision on head H' (design 5.5), naming every condition that fails."""
    contract = pin.contract
    merge_gate = contract.merge_gates.get(facts.gate)
    if merge_gate is None:
        return _verdict([(GateConditionType.UNKNOWN_GATE, f"{facts.gate} is not a merge gate")])
    failed: list[tuple[GateConditionType, str]] = []
    governed = {role.default for role in contract.branches.roles.values()}
    if facts.base_ref not in governed:
        failed.append((GateConditionType.UNGOVERNED_BRANCH, f"{facts.base_ref} is not governed"))
    approve = _gate_approve(facts)
    record = approve if isinstance(approve, AttestRecord) else None
    if record is None:
        failed.append((GateConditionType.GATE_APPROVE, str(approve)))
    else:
        failed += [(GateConditionType.GATE_APPROVE, r) for r in _record_mismatch(facts, record)]
        if record.stamp.role != merge_gate.decider:
            failed.append(
                (GateConditionType.GATE_APPROVE, "the attestation's role is not the gate's decider")
            )
        field_problem = attestation_field_problem(contract, record)
        if field_problem is not None:
            failed.append((GateConditionType.ATTESTATION_FIELDS, field_problem))
    failed += [(GateConditionType.RE_ATTEST, r) for r in _re_attest_problems(facts, record)]
    failed += [(GateConditionType.FACTS_HEAD, r) for r in _facts_problems(facts, record)]
    failed += [(GateConditionType.REVIEWERS, r) for r in _reviewers_problems(pin, facts, record)]
    failed += [(GateConditionType.DIFF_SCOPE, r) for r in _scope_problems(facts)]
    if contract.derived_labels.hold in facts.labels:
        failed.append(
            (GateConditionType.HOLD, f"the pull request carries {contract.derived_labels.hold}")
        )
    if merge_gate.upstream is not None:
        failed += [(GateConditionType.UPSTREAM, r) for r in _upstream_problems(facts, record)]
    return _verdict(failed)


def _verdict(failed: Sequence[tuple[GateConditionType, str]]) -> GateVerdict:
    return GateVerdict(failures=tuple(GateCondition(condition=c, reason=r) for c, r in failed))


def _record_mismatch(facts: GateDecisionFacts, record: AttestRecord) -> list[str]:
    asked = (facts.gate, facts.repo, facts.pull_request, facts.head)
    if (record.gate, record.repo, record.pull_request, record.head) != asked:
        return ["the attestation is for another gate, repository, pull request or head"]
    return []


def _re_attest_problems(facts: GateDecisionFacts, record: AttestRecord | None) -> list[str]:
    if facts.re_attest is None:
        return ["attest.py was not re-run on a clean checkout of the head"]
    out: list[str] = []
    if facts.re_attest.head != facts.head:
        out.append("the re-run is not of the head")
    if record is not None:
        out += attestation_differences(record, facts.re_attest)
    return out


def _facts_problems(facts: GateDecisionFacts, record: AttestRecord | None) -> list[str]:
    if record is None:
        return ["no attested facts-head"]
    out: list[str] = []
    if facts.head_parent != record.facts_head:
        out.append("parent(H') is not the attested facts-head")
    check = facts.facts_check
    if check is None or (check.node, check.id) != (facts.gate, record.initiative):
        out.append("check.py was not run for this gate and item at the facts-head")
    elif check.verdict is not CheckVerdictType.PASS:
        out.append("check.py does not pass at the facts-head")
    return out


def _reviewers_problems(
    pin: PinnedContract, facts: GateDecisionFacts, record: AttestRecord | None
) -> list[str]:
    """A blocking line is met per `reviewer_met_by.mandate` (`decider-attestation`,
    contract.yaml:615-622): the gate App's attestation by that line's decider. REVIEWERS is read
    from the base branch (sign-gate NN2, 163)."""
    if facts.reviewers.read_from != facts.base_ref:
        return [f"REVIEWERS was read from {facts.reviewers.read_from}, not the base branch"]
    try:
        lines = required_lines(facts.reviewers.entries, facts.changed)
    except ReviewersRefusal as refusal:
        return [str(refusal)]
    role = record.stamp.role if record is not None else None
    return [
        f"REVIEWERS line {entry.line} ({entry.path}) is not met by its decider's attestation"
        for entry in lines
        if role is None or line_decider(pin.contract, facts.reviewers.repo_role, entry) != role
    ]


def _scope_problems(facts: GateDecisionFacts) -> list[str]:
    if not facts.changed.complete:
        return ["the pull request's file list is incomplete"]
    scope = (*facts.includable, *facts.drop)
    return [
        f"{path} is outside the gate's includable and drop paths"
        for path in facts.changed.paths
        if not any(_covers(entry, path) for entry in scope)
    ]


def _upstream_problems(facts: GateDecisionFacts, record: AttestRecord | None) -> list[str]:
    upstream = facts.upstream
    if upstream is None or record is None:
        return ["the upstream cannot be checked without its facts and the attestation"]
    if len(record.upstream_heads) != 1:
        return ["the attestation does not name exactly one upstream head"]
    named = record.upstream_heads[0]
    out: list[str] = []
    if named.repo != upstream.prd_source_repo:
        out.append("the upstream is not the meta repo grounding names")
    if not upstream.merged:
        out.append("the upstream pull request is not merged into meta's integration branch")
    if upstream.latest_attested_head is None or named.head != upstream.latest_attested_head:
        out.append("the upstream head is not the one in its latest valid Approve attestation")
    return out


def labels_after_signing(
    contract: DeliveryContract, gate: str, labels: Sequence[str]
) -> LabelChange | str:
    """sign-gate NN13 (203-205): add `{gate}/approved`, remove `{gate}/revised` and `{gate}/stale`,
    each a label of `github.labels` (contract.yaml:578-596); else the refusal."""
    states = set(contract.derived_labels.gates)
    if states != {state.value for state in GateLabelStateType}:
        return "the contract's gate label states are not the ones Mandate knows"
    known = {label.name for label in contract.github.labels}
    names = {state: f"{gate}/{state.value}" for state in GateLabelStateType}
    missing = sorted(name for name in names.values() if name not in known)
    if gate not in contract.merge_gates or missing:
        return f"{gate} has no gate labels in the contract: {', '.join(missing)}"
    approved = names[GateLabelStateType.APPROVED]
    return LabelChange(
        add=() if approved in labels else (approved,),
        remove=tuple(
            names[state]
            for state in (GateLabelStateType.REVISED, GateLabelStateType.STALE)
            if names[state] in labels
        ),
    )
