"""The rc.7 merge gate, decided from plain values (design w2-rc7-agent-org 5.4, 5.5, 10). Pure.

Pin references are to prayog-skills v3.0.0-rc.7 (7a1dd09): `contract.yaml` is
delivery-contract.yaml, `sign-gate` is skills/sign-gate/SKILL.md, `attest.py` is
scripts/attest.py. Gates, branches, drop points, deciders, attestation fields and labels are read
from the pinned contract; nothing here names one. Every rule fails closed: what it cannot tell is
a refusal, never a pass.
"""

import json
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence

from src.engine.gates.gate_sign_rules import scan_problems
from src.engine.gates.reviewers_rules import (
    ReviewersRefusal,
    edits_reviewers,
    path_matches,
    required_lines,
)
from src.models.contract_models import (
    ArtifactLifecycleType,
    DeliveryContract,
    PinnedContract,
    WorkflowDefinition,
)
from src.models.merge_gate_models import (
    DiffStatusType,
    DropCommit,
    DropEntry,
    DropScope,
    GateCondition,
    GateConditionType,
    GateDecisionFacts,
    GateLabelStateType,
    GateReview,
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
    """The item's own path: the template rendered for it, or, for a template with another
    placeholder (`docs/prd/{id}/{n}.md`), the item's own folder. None for a template without
    `{id}` or whose fixed part is a folder other items share."""
    if "{id}" not in template:
        return None
    path = template.replace("{id}", item_id)
    if "{" not in path:
        return path
    head = path.split("{", 1)[0]
    head = head[: head.rfind("/") + 1]
    return head if head.endswith(f"/{item_id}/") else None


def _own_folder(template: str, item_id: str) -> str | None:
    """The folder that is the item's own (`docs/readiness/{id}/`), or None."""
    if "/{id}/" not in template:
        return None
    return template.split("/{id}/", 1)[0] + f"/{item_id}/"


def _covers(root: str, path: str) -> bool:
    return path == root or (root.endswith("/") and path.startswith(root))


def _overlap(left: str, right: str) -> bool:
    return _covers(left, right) or _covers(right, left)


class _Resolved:
    """What a list of `close.drop` names resolves to for one item."""

    def __init__(self, contract: DeliveryContract, names: Sequence[str], scope: DropScope) -> None:
        self.roots: list[str] = []
        self.folders: list[str] = []
        self.unknown: list[str] = []
        superseding = [a for a in contract.artifacts.values() if a.supersedes_field]
        for name in names:
            artifact = contract.artifacts.get(name)
            if artifact is not None:
                if artifact.lifecycle is not ArtifactLifecycleType.EVIDENCE_OFF_TREE:
                    self._add(artifact.path, scope.item_id)
            elif not superseding:
                self.unknown.append(name)
            elif scope.superseded_id is not None:
                for each in superseding:
                    self._add(each.path, scope.superseded_id)

    def _add(self, template: str, item_id: str) -> None:
        root, folder = _root(template, item_id), _own_folder(template, item_id)
        self.roots += [root] if root is not None else []
        self.folders += [folder] if folder is not None else []


def kept_roots(contract: DeliveryContract, names: Iterable[str], item_id: str) -> tuple[str, ...]:
    """This item's paths of every artifact the names do not drop: what the drop must not reach."""
    dropped = set(names)
    found = (
        _root(artifact.path, item_id)
        for name, artifact in contract.artifacts.items()
        if name not in dropped and artifact.lifecycle is not ArtifactLifecycleType.EVIDENCE_OFF_TREE
    )
    return tuple(root for root in found if root is not None)


def name_problem(name: str) -> str | None:
    """Why a path segment cannot be part of a gate's path, or None."""
    if name == "" or name in (".", ".."):
        return "has an empty, . or .. segment"
    try:
        name.encode("utf-8")
    except UnicodeEncodeError:
        return "is not valid UTF-8"
    if any(unicodedata.category(char) == "Cc" for char in name):
        return "has a control character"
    return None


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
    found = [
        line.decider
        for line in contract.github.reviewers.get(repo_role, ())
        if line.path == entry.path
    ]
    return found[0] if len(found) == 1 else None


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
    if scope.superseded_id == scope.item_id:
        return (f"{scope.item_id} cannot supersede itself",)
    names = [n for point in gate_drop_points(pin, gate) for n in contract.close.drop.get(point, ())]
    resolved = _Resolved(contract, names, scope)
    out += [f"close.drop names {name}, which no artifact resolves" for name in resolved.unknown]
    kept = kept_roots(contract, names, scope.item_id)
    out += [
        f"the drop would reach {root}, which this item keeps"
        for root in resolved.roots
        if any(_overlap(root, k) for k in kept)
    ]
    if out:
        return tuple(out)
    for entry in drop:
        problem = _path_problem(entry.path)
        if problem is None and entry.is_symlink:
            problem = f"{entry.path} is a symlink"
        if problem is None and not _allowed(entry.path, resolved, kept):
            problem = f"{entry.path} is not this item's paper that the {gate} gate drops"
        if problem is None:
            problem = _protecting_line(contract, reviewers, merge_gate.decider, entry.path)
        if problem is not None:
            out.append(problem)
    return tuple(out)


def _allowed(path: str, resolved: _Resolved, kept: Sequence[str]) -> bool:
    """Under one of the item's dropped paths, or the item's own folder of a dropped artifact
    (prd_gate.py prints `docs/readiness/{id}/`) when it holds nothing the item keeps."""
    if any(_covers(root, path) for root in resolved.roots):
        return True
    return path in resolved.folders and not any(_covers(path, k) for k in kept)


def drop_commit_refusals(commit: DropCommit, drop: Sequence[str]) -> tuple[str, ...]:
    """Every reason the drop commit is not the one sign-gate NN12 asks for (sign-gate:193-202):
    the pull request's head is H', parent(H') = H, and H..H' only deletes, each file under a drop
    entry. An empty drop leaves H' = H."""
    out: list[str] = []
    if commit.pull_head != commit.drop_head:
        out.append("the pull request's head is not the drop commit H'")
    if not commit.complete:
        out.append("the H..H' listing is incomplete")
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
    if not candidate.authors:
        out.append("the change's authors are unknown")
    if candidate.decider.casefold() in {author.casefold() for author in candidate.authors}:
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


def _gate_approve(facts: GateDecisionFacts) -> GateReview | str:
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
    return latest


def gate_decision_verdict(pin: PinnedContract, facts: GateDecisionFacts) -> GateVerdict:
    """mandate/gate-decision on head H' (design 5.5), naming every condition that fails."""
    contract = pin.contract
    merge_gate = contract.merge_gates.get(facts.gate)
    if merge_gate is None:
        return _verdict([(GateConditionType.UNKNOWN_GATE, f"{facts.gate} is not a merge gate")])
    failed: list[tuple[GateConditionType, str]] = []
    roles = merge_roles(contract, facts.gate)
    if roles is None:
        failed.append(
            (GateConditionType.WRONG_BRANCH, f"{facts.gate} merges from no one repo role")
        )
    else:
        source, target = roles
        if facts.base_ref != contract.branches.roles[target].default:
            failed.append(
                (
                    GateConditionType.WRONG_BRANCH,
                    f"{facts.gate} does not merge into {facts.base_ref}",
                )
            )
        if facts.reviewers.repo_role != source:
            failed.append(
                (GateConditionType.WRONG_BRANCH, f"{facts.gate} merges from {source} repos")
            )
    approve = _gate_approve(facts)
    record = approve.attestation if isinstance(approve, GateReview) else None
    if not isinstance(approve, GateReview) or record is None:
        failed.append((GateConditionType.GATE_APPROVE, str(approve)))
    else:
        failed += [
            (GateConditionType.APPROVE_REVIVED, r) for r in _revived_problems(facts, approve)
        ]
        failed += [(GateConditionType.GATE_APPROVE, r) for r in _record_mismatch(facts, record)]
        if record.stamp.role != merge_gate.decider:
            failed.append(
                (GateConditionType.GATE_APPROVE, "the attestation's role is not the gate's decider")
            )
        field_problem = attestation_field_problem(contract, record)
        if field_problem is not None:
            failed.append((GateConditionType.ATTESTATION_FIELDS, field_problem))
        if record.stamp.profile != mandate_profile(contract):
            failed.append(
                (GateConditionType.ATTESTATION_FIELDS, "the attestation's profile is not mandate's")
            )
    failed += [(GateConditionType.RE_ATTEST, r) for r in _re_attest_problems(facts, record)]
    failed += [(GateConditionType.FACTS_HEAD, r) for r in _facts_problems(facts, record)]
    failed += [(GateConditionType.REVIEWERS, r) for r in _reviewers_problems(pin, facts, record)]
    failed += [(GateConditionType.DIFF_SCOPE, r) for r in _scope_problems(pin, facts, roles)]
    if contract.derived_labels.hold in facts.labels:
        failed.append(
            (GateConditionType.HOLD, f"the pull request carries {contract.derived_labels.hold}")
        )
    if merge_gate.upstream is not None:
        failed += [(GateConditionType.UPSTREAM, r) for r in _upstream_problems(facts, record)]
    return _verdict(failed)


def _revived_problems(facts: GateDecisionFacts, review: GateReview) -> list[str]:
    """The Approve counts only when the ledger's sign entry names this review on this head in the
    current epoch, and GitHub shows no push-class event after the Approve (design 3.7)."""
    out: list[str] = []
    entry = facts.sign_entry
    if entry is None:
        out.append("the ledger holds no sign entry for this pull request and gate")
    else:
        if entry.review_id != review.review_id or entry.head != facts.head:
            out.append("the Approve is not the one Mandate's ledger recorded signing on this head")
        if not entry.current:
            out.append("the sign entry belongs to an earlier epoch")
    out += [f"after the Approve: {reason}" for reason in scan_problems(facts.pushes_after_approve)]
    return out


def mandate_profile(contract: DeliveryContract) -> str:
    """The enforcement profile Mandate runs under: `reviewer_met_by.mandate` and `rulesets.mandate`
    name it, and it must be one of the contract's enforcement profiles (ER-09)."""
    name = "mandate"
    if name not in contract.enforcement_profiles:
        raise ValueError("the contract has no mandate enforcement profile")
    return name


def governed_branches(contract: DeliveryContract) -> frozenset[str]:
    """The branches every merge into which is a gate: the default of each branch role a merge gate
    merges into. A contract with none is refused, never defaulted (ER-09)."""
    targets = {gate.merge.partition("-into-")[2] for gate in contract.merge_gates.values()}
    found = {contract.branches.roles[t].default for t in targets if t in contract.branches.roles}
    if not found:
        raise ValueError("the contract's branch roles name no governed branch")
    return frozenset(found)


def merge_gate_decider(contract: DeliveryContract, gate: str) -> str:
    """The contract role that decides a gate (`merge_gates.<gate>.decider`)."""
    merge_gate = contract.merge_gates.get(gate)
    if merge_gate is None:
        raise ValueError(f"{gate} is not a merge gate of the pinned contract")
    return merge_gate.decider


def profile_adr_dir(pin: PinnedContract, profile_name: str | None) -> str | None:
    """The ADR directory of a repo profile's layout in the pin's lock, or None (no lock, an
    unknown profile, a profile with no ADR directory such as the meta profile)."""
    if pin.lock is None or profile_name is None:
        return None
    profile = pin.lock.profiles.get(profile_name)
    return None if profile is None else profile.adr_dir


def opened_gates(
    workflow: WorkflowDefinition, contract: DeliveryContract, visits: Mapping[str, int]
) -> frozenset[str]:
    """The merge gates whose pull request a visited step opened: a step with the open-pull-request
    forge action whose outcome leads to the gate."""
    found: set[str] = set()
    for name, count in visits.items():
        node = workflow.nodes.get(name)
        if count > 0 and node is not None and node.forge is not None and node.forge.action:
            found |= {t for t in node.outcomes.values() if t in contract.merge_gates}
    return frozenset(found)


def detect_gates(
    pin: PinnedContract,
    base_branch: str,
    head_branch: str,
    visits: Mapping[str, int] | None,
) -> tuple[str, ...]:
    """The gates this pull request can be (design 3.8): those whose merge target is the base
    branch, whose pull request a step of the ledger's item opened, for a head branch `{kind}/{id}`.
    Callers act only on exactly one. The repository is tied to the item by the caller."""
    contract = pin.contract
    if visits is None:
        return ()
    kind, _, rest = head_branch.partition("/")
    if kind not in contract.kinds or re.fullmatch(contract.item_id.pattern, rest) is None:
        return ()
    opened = opened_gates(pin.workflow, contract, visits)
    out: list[str] = []
    for gate in sorted(opened):
        roles = merge_roles(contract, gate)
        if roles is not None and contract.branches.roles[roles[1]].default == base_branch:
            out.append(gate)
    return tuple(out)


def _verdict(failed: Sequence[tuple[GateConditionType, str]]) -> GateVerdict:
    return GateVerdict(failures=tuple(GateCondition(condition=c, reason=r) for c, r in failed))


def _record_mismatch(facts: GateDecisionFacts, record: AttestRecord) -> list[str]:
    asked = (facts.gate, facts.item_id, facts.repo, facts.pull_request, facts.head)
    if (record.gate, record.initiative, record.repo, record.pull_request, record.head) != asked:
        return ["the attestation is for another gate, item, repository, pull request or head"]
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
    # H' is the one drop commit on H, or H itself when the drop is empty.
    if record.facts_head not in {facts.head_parent, facts.head}:
        out.append("neither H' nor parent(H') is the attested facts-head")
    check = facts.facts_check
    if check is None or (check.node, check.id) != (facts.gate, facts.item_id):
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
    if not facts.reviewers.entries:
        return ["REVIEWERS has no lines"]
    try:
        lines = required_lines(facts.reviewers.entries, facts.changed)
    except ReviewersRefusal as refusal:
        return [str(refusal)]
    role = record.stamp.role if record is not None else None
    out = [
        f"REVIEWERS line {entry.line} ({entry.path}) is not met by its decider's attestation"
        for entry in lines
        if role is None or line_decider(pin.contract, facts.reviewers.repo_role, entry) != role
    ]
    return out + [
        f"blocking line {entry.path} needs threshold {entry.needed}, "
        "which the mandate profile cannot meet"
        for entry in lines
        if entry.needed > 1
    ]


def gate_artifacts(pin: PinnedContract, gate: str, source_role: str) -> tuple[str, ...]:
    """The artifacts a gate's pull request carries: what the steps leading to the gate produce
    (workflow.yaml `produces`), walking back over `outcomes` and stopping at another gate, kept
    to the repo role the gate merges from. prd: the outline, candidates, PRD and readiness papers;
    spec: grounding, spec, work-manifest, questions, ADRs, test cases and review."""
    nodes = pin.workflow.nodes
    seen: set[str] = set()
    todo = [gate]
    while todo:
        current = todo.pop()
        for name, node in nodes.items():
            if name in seen or current not in node.outcomes.values():
                continue
            seen.add(name)
            if name not in pin.contract.merge_gates:
                todo.append(name)
    produced = {artifact for name in seen for artifact in nodes[name].produces}
    return tuple(
        name
        for name, artifact in pin.contract.artifacts.items()
        if name in produced and artifact.role == source_role
    )


_PLACEHOLDER = re.compile(r"\{(\w+)\}")
_FORMS = {"nnnn": "[0-9]{4}", "n": "[0-9]+", "slug": "[a-z0-9]+(?:-[a-z0-9]+)*"}
"""The pin's path-template placeholders that stand for a generated name (contract.yaml:374, 422)."""


def _template_match(template: str, item_id: str, adr_dir: str | None, path: str) -> bool:
    """True when the path is the template filled in for this item, with the declared ADR
    directory (`{adr_dir}`, the repo profile's layout) and generated names only."""
    parts: list[str] = []
    last = 0
    for found in _PLACEHOLDER.finditer(template):
        parts.append(re.escape(template[last : found.start()]))
        key = found.group(1)
        if key == "id":
            parts.append(re.escape(item_id))
        elif key == "adr_dir" and adr_dir is not None and _path_problem(adr_dir) is None:
            parts.append(re.escape(adr_dir.removesuffix("/")))
        elif key in _FORMS:
            parts.append(_FORMS[key])
        else:
            return False
        last = found.end()
    parts.append(re.escape(template[last:]))
    return re.fullmatch("".join(parts), path) is not None


def _scope_problems(
    pin: PinnedContract, facts: GateDecisionFacts, roles: tuple[str, str] | None
) -> list[str]:
    """The whole diff stays within the gate's artifacts rendered for the item (`gate_artifacts`),
    the paths attest.py's re-run keeps when each is one of them (ADRs at spec under the declared
    directory, attest.py:56-58), and a drop that is check.py's own and passes `drop_refusals`.
    Nothing the caller or the author names is trusted as scope."""
    if not facts.changed.complete:
        return ["the pull request's file list is incomplete"]
    printed = facts.facts_check.drop if facts.facts_check is not None else None
    if printed is None or [entry.path for entry in facts.drop] != printed:
        return ["the drop is not the one check.py printed at the facts-head"]
    scope = DropScope(item_id=facts.item_id, superseded_id=facts.superseded_id)
    out = list(drop_refusals(pin, facts.gate, scope, facts.drop, facts.reviewers))
    if roles is None or out:
        return out or ["the gate's includable paths cannot be told"]
    templates = [
        pin.contract.artifacts[name].path for name in gate_artifacts(pin, facts.gate, roles[0])
    ]
    roots = [root for root in (_root(t, facts.item_id) for t in templates) if root is not None]
    attested = facts.re_attest.artifact_paths if facts.re_attest is not None else []
    safe: list[str] = []
    for path in attested:
        problem = _path_problem(path)
        if problem is not None:
            out.append(f"attested path {problem}")
        elif not any(_covers(root, path) for root in roots) and not any(
            _template_match(t, facts.item_id, facts.adr_dir, path) for t in templates
        ):
            out.append(f"attested path {path} is outside the gate's artifacts")
        else:
            safe.append(path)
    paths = [*roots, *safe, *(entry.path for entry in facts.drop)]
    out += [
        f"{path} is outside the gate's includable and drop paths"
        for path in facts.changed.paths
        if not any(_covers(entry, path) for entry in paths)
    ]
    return out


def merge_roles(contract: DeliveryContract, gate: str) -> tuple[str, str] | None:
    """(the repo role a gate merges from, the branch role it merges into), read from its
    `merge` (`meta-into-integration`, contract.yaml:299-330), or None when either is not one the
    contract defines (`any-into-release`)."""
    merge_gate = contract.merge_gates.get(gate)
    if merge_gate is None:
        return None
    source, into, target = merge_gate.merge.partition("-into-")
    if not into or source not in contract.repo_roles or target not in contract.branches.roles:
        return None
    return source, target


def _upstream_problems(facts: GateDecisionFacts, record: AttestRecord | None) -> list[str]:
    upstream = facts.upstream
    if upstream is None or record is None:
        return ["the upstream cannot be checked without its facts and the attestation"]
    if len(record.upstream_heads) != 1:
        return ["the attestation does not name exactly one upstream head"]
    named = record.upstream_heads[0]
    out: list[str] = []
    if named.pull_request != upstream.pull_request:
        out.append("the upstream facts are about another pull request than the one attested")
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
