"""Which desks a programme has and what each must look like. Pure: no IO.

A desk is one Paperclip project per programme repo whose primary workspace is that repo's shared
checkout (<root>/<programme>/<repo>), so an issue filed in the project runs its agent in that
folder. The repos are the launchpad harness config's (`config/harness-<org>.yaml`, `repos:`), with
the meta repo always among them.
"""

from pathlib import PurePosixPath
from typing import cast

import yaml
from pydantic import BaseModel, ConfigDict

from src.models.provisioning_models import DeskProject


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
