"""A programme has one desk per repo (W2-T1): a Paperclip project whose primary workspace is the
repo's shared checkout. The repos are the harness config's, the meta repo first; a project that
drifted is named by what drifted."""

import pytest

from src.engine.fleet.desk_rules import (
    desk_drift,
    desk_specs,
    harness_config_path,
    harness_repos,
    programme_org,
)
from src.models.provisioning_models import DeskProject, DeskWorkspace

pytestmark = pytest.mark.req("REQ-23")

_HARNESS = """apiVersion: launchpad/v1
kind: HarnessConfig
org: drivestream-lab
repos:
  mandate-sandbox-meta: meta-pm
  mandate-sandbox-svc: python-backend
"""


def test_the_repos_come_from_the_harness_config_and_the_meta_repo_is_first() -> None:
    assert harness_config_path("drivestream-lab") == "config/harness-drivestream-lab.yaml"
    assert programme_org("org: drivestream-lab\n") == "drivestream-lab"
    repos = harness_repos(_HARNESS)
    assert repos == ("mandate-sandbox-meta", "mandate-sandbox-svc")
    specs = desk_specs("mandate-sandbox", "mandate-sandbox-meta", repos, "/desk", "org", "develop")
    assert [s.repo for s in specs] == ["mandate-sandbox-meta", "mandate-sandbox-svc"]
    assert specs[0].cwd == "/desk/mandate-sandbox/mandate-sandbox-meta" and specs[0].primary_repo
    assert specs[1].repo_url == "https://github.com/org/mandate-sandbox-svc"


def test_without_a_harness_config_the_meta_repo_still_has_its_desk() -> None:
    assert harness_repos(None) == () and harness_repos("repos: []\n") == ()
    specs = desk_specs("p", "meta", (), "/desk", "org", "develop")
    assert [s.repo for s in specs] == ["meta"]


def test_a_desk_that_drifted_is_named_by_what_drifted() -> None:
    (spec,) = desk_specs("p", "meta", (), "/desk", "org", "develop")
    assert desk_drift(spec, None) == ("missing",)
    good = DeskProject(
        id="p1", name="meta",
        workspaces=(DeskWorkspace(id="w1", cwd=spec.cwd, repo_url=spec.repo_url, repo_ref="develop", is_primary=True),),
    )  # fmt: skip
    assert desk_drift(spec, good) == ()
    moved = good.model_copy(
        update={"workspaces": (good.workspaces[0].model_copy(update={"cwd": "/elsewhere"}),)}
    )
    assert desk_drift(spec, moved) == ("cwd",)
    assert desk_drift(spec, DeskProject(id="p2", name="meta")) == ("no primary workspace",)
