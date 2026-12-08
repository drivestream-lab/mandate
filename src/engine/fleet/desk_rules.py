"""Which desks a programme has and what each must look like. Pure: no IO.

A desk is one Paperclip project per programme repo whose primary workspace is that repo's shared
checkout (<root>/<programme>/<repo>), so an issue filed in the project runs its agent in that
folder. The repos are the launchpad harness config's (`config/harness-<org>.yaml`, `repos:`), with
the meta repo always among them.
"""

import re
from enum import StrEnum
from pathlib import PurePosixPath
from typing import cast

import yaml
from pydantic import BaseModel, ConfigDict

from src.models.contract_models import DeliveryContract, WorkflowDefinition
from src.models.provisioning_models import DeskProject

_PLAIN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


class DeskRefusalType(StrEnum):
    """Why a desk is not prepared for a node. Each is a name in the step's reason."""

    UNKNOWN_PROFILE = "unknown-profile"
    BAD_BRANCH = "bad-branch"
    NO_META_PROFILE = "no-meta-profile"
    PRD_NOT_ON_META = "prd-not-on-meta"
    NO_REPO_PROFILE = "no-repo-profile"
    UNKNOWN_META_PROFILE = "unknown-meta-profile"
    UNKNOWN_KIND = "unknown-kind"
    DESK_BUSY = "desk-busy"

    @property
    def transient(self) -> bool:
        """True when the same call may succeed later with nobody's input; every other refusal is
        permanent (the branch, the kind, a profile or a paper will not change by waiting)."""
        return self in TRANSIENT_REFUSALS


TRANSIENT_REFUSALS = frozenset({DeskRefusalType.DESK_BUSY})
"""Transient: desk-busy (another step's work is on the folder until it is committed or reset).
Permanent: unknown-profile, bad-branch, no-meta-profile, prd-not-on-meta, no-repo-profile,
unknown-meta-profile, unknown-kind."""


class DeskWaitType(StrEnum):
    WAIT = "wait"
    """Transient and inside the bound: another step may still legitimately hold the desk."""
    STOP_BUSY = "stop-busy"
    """Transient past the bound: nothing can still be holding it, so a person must look."""
    STOP_REFUSED = "stop-refused"
    """Permanent: waiting changes nothing."""


def desk_wait_decision(
    transient: bool, waited_seconds: float, limit_seconds: float
) -> DeskWaitType:
    """What an item does when a block could not get its desk. The limit is how long a desk can
    legitimately be held plus a margin: one block's own activity timeout, which ends any hold (the
    prepare lock is released when the activity ends or is cancelled), plus `desk_margin_seconds`."""
    if not transient:
        return DeskWaitType.STOP_REFUSED
    return DeskWaitType.WAIT if waited_seconds < limit_seconds else DeskWaitType.STOP_BUSY


class DeskBusyError(Exception):
    """A block could not start because its desk is busy or a git command on it failed (transient):
    nothing ran. The block's activity returns it as a result; the workflow waits and runs it again.
    """


class DeskRefusedError(Exception):
    """A desk is refused by name; the detail says what was found."""

    def __init__(self, refusal: DeskRefusalType, detail: str) -> None:
        super().__init__(f"{refusal.value}: {detail}")
        self.refusal = refusal
        self.detail = detail


class DeskKindType(StrEnum):
    """The meta repo's desk, or a service repo's desk (which has the meta desk beside it)."""

    META = "meta"
    APP = "app"


class DeskSpec(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    repo: str
    cwd: str
    repo_url: str
    ref: str
    primary_repo: bool


def programme_org(text: str) -> str:
    """The `org` of a programme config, or "" when it has none."""
    loaded: object = yaml.safe_load(text)
    if not isinstance(loaded, dict):
        return ""
    return str(cast(dict[str, object], loaded).get("org") or "")


def harness_config_path(org: str) -> str:
    return f"config/harness-{org}.yaml"


def harness_repos(text: str | None) -> tuple[str, ...]:
    """The repos the harness config lists, in its order; none when it is absent or lists none."""
    if not text:
        return ()
    loaded: object = yaml.safe_load(text)
    if not isinstance(loaded, dict):
        return ()
    repos: object = cast(dict[str, object], loaded).get("repos")
    if not isinstance(repos, dict):
        return ()
    return tuple(str(name) for name in cast(dict[str, object], repos))


def desk_specs(
    programme: str, meta_repo: str, repos: tuple[str, ...], root: str, owner: str, base: str
) -> tuple[DeskSpec, ...]:
    """One desk per repo, the meta repo first."""
    names = (meta_repo, *(r for r in repos if r != meta_repo))
    return tuple(
        DeskSpec(
            repo=name,
            cwd=str(PurePosixPath(root) / programme / name),
            repo_url=f"https://github.com/{owner}/{name}",
            ref=base,
            primary_repo=name == meta_repo,
        )
        for name in names
    )


def desk_drift(spec: DeskSpec, project: DeskProject | None) -> tuple[str, ...]:
    """What a desk project holds that differs from its spec; `missing` when it does not exist."""
    if project is None:
        return ("missing",)
    primary = project.primary
    if primary is None:
        return ("no primary workspace",)
    found: list[str] = []
    for field, held, wanted in (
        ("cwd", primary.cwd, spec.cwd),
        ("repo_url", primary.repo_url, spec.repo_url),
        ("repo_ref", primary.repo_ref, spec.ref),
    ):
        if held != wanted:
            found.append(field)
    return tuple(found)


def desk_kind(workflow: WorkflowDefinition, node_id: str, meta_profile: str | None) -> DeskKindType:
    """The desk a node works on, from the node's `profile`: `meta_profile` (Mandate's setting) is
    the meta repo's, any other profile the workflow's nodes name is a service repo's. A node with
    no profile, or one the workflow does not know, is refused by name."""
    node = workflow.nodes.get(node_id)
    profile = node.profile if node is not None else None
    known = {n.profile for n in workflow.nodes.values() if n.profile}
    if profile is None or profile not in known:
        raise DeskRefusedError(
            DeskRefusalType.UNKNOWN_PROFILE, f"node {node_id} has no profile of this workflow"
        )
    if not meta_profile:
        raise DeskRefusedError(DeskRefusalType.NO_META_PROFILE, "DESK_META_PROFILE is not set")
    if meta_profile not in known:
        raise DeskRefusedError(
            DeskRefusalType.UNKNOWN_META_PROFILE,
            f"DESK_META_PROFILE {meta_profile} is a profile no node of this workflow uses",
        )
    return DeskKindType.META if profile == meta_profile else DeskKindType.APP


def _git_safe_name(name: str) -> bool:
    """A plain name that git also accepts inside a branch name: no `..`, `@{`, trailing dot or
    `.lock`, no component starting with a dot or dash (the first character is checked by the
    plain pattern, the rest cannot contain `/`)."""
    return bool(
        _PLAIN.fullmatch(name)
        and ".." not in name
        and "@{" not in name
        and not name.endswith((".", ".lock"))
    )


def work_branch(contract: DeliveryContract, kind: str, item_id: str) -> str:
    """The item's work branch from `branches.work` (`{kind}/{id}`, the only shape the contract
    rules accept). The kind must be one of the contract's kinds; kind and id must be names git
    accepts in a branch, and a template left unfilled is refused."""
    if kind not in contract.kinds:
        raise DeskRefusedError(
            DeskRefusalType.UNKNOWN_KIND, f"{kind} is not a kind of the contract"
        )
    if not _git_safe_name(kind) or not _git_safe_name(item_id):
        raise DeskRefusedError(
            DeskRefusalType.BAD_BRANCH, "kind and id must be names git accepts in a branch"
        )
    branch = contract.branches.work.replace("{kind}", kind).replace("{id}", item_id)
    if "{" in branch or "}" in branch:
        raise DeskRefusedError(DeskRefusalType.BAD_BRANCH, "the work branch template is not filled")
    return branch


def upstream_artifact_paths(contract: DeliveryContract, item_id: str) -> tuple[str, ...]:
    """Where the meta repo holds the paper a service repo's first gate reads from upstream: the
    artifact of each gate that another gate names as its `upstream` and that has none itself (the
    PRD, the root of the chain), with the item's id filled in. A root gate whose artifact the
    contract lacks is refused, not skipped."""
    names = sorted(
        {g.upstream for g in contract.merge_gates.values() if g.upstream}
        & {name for name, g in contract.merge_gates.items() if not g.upstream}
    )
    missing = [name for name in names if name not in contract.artifacts]
    if missing:
        raise DeskRefusedError(
            DeskRefusalType.PRD_NOT_ON_META, f"the contract has no artifact {', '.join(missing)}"
        )
    return tuple(contract.artifacts[name].path.replace("{id}", item_id) for name in names)


def profile_names_a_profile(text: str) -> bool:
    """`.harness/profile.yaml` carries the top-level `profile:` key launchpad writes (the pin's
    scripts read that line to find the repo's layout)."""
    return any(
        line.startswith("profile:") and line.partition(":")[2].strip() for line in text.splitlines()
    )
