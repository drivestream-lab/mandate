"""The forge prepares the shared desk and reads what the agent changed (W2-T2), with real git on
real repositories in a temporary folder: a bare origin with a develop branch and a submodule, and a
second clone that plays the forge App's commits."""

import os
import subprocess
from pathlib import Path

import pytest

from src.configs.desk_settings import DeskSettings
from src.infra_services.desk_service import DeskError, DeskService

pytestmark = pytest.mark.req("REQ-23")

_ENV = ["-c", "protocol.file.allow=always", "-c", "user.name=t", "-c", "user.email=t@t"]


def _git(cwd: Path, *args: str) -> str:
    # A git hook runs these tests with GIT_DIR and friends set; they must never reach this git.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    return subprocess.run(
        ["git", *_ENV, *args], cwd=cwd, check=True, capture_output=True, text=True, env=env
    ).stdout


def _origin(tmp: Path) -> Path:
    """origin/org/meta.git with develop (README, docs/), and a submodule skills.git."""
    remotes = tmp / "remotes" / "org"
    remotes.mkdir(parents=True)
    work = tmp / "seed"
    for name in ("skills", "meta"):
        _git(tmp, "init", "-q", "--bare", "-b", "develop", str(remotes / f"{name}.git"))
    _git(tmp, "clone", "-q", str(remotes / "skills.git"), str(work / "skills"))
    (work / "skills" / "VERSION").write_text("3.0.0-rc.6\n")
    _git(work / "skills", "add", ".")
    _git(work / "skills", "commit", "-qm", "skills")
    _git(work / "skills", "push", "-q", "origin", "HEAD:develop")
    _git(tmp, "clone", "-q", str(remotes / "meta.git"), str(work / "meta"))
    (work / "meta" / "README.md").write_text("meta\n")
    _git(work / "meta", "submodule", "add", "-q", str(remotes / "skills.git"), "prayog-skills")
    _git(work / "meta", "add", ".")
    _git(work / "meta", "commit", "-qm", "meta")
    _git(work / "meta", "push", "-q", "origin", "HEAD:develop")
    return tmp / "remotes"


def _service(tmp: Path) -> DeskService:
    return DeskService(DeskSettings(root=tmp / "desks", remote_base=f"file://{tmp / 'remotes'}"))


async def test_a_first_prepare_clones_develop_into_the_items_branch_with_submodules(
    tmp_path: Path,
) -> None:
    _origin(tmp_path)
    service = _service(tmp_path)
    head = await service.prepare("prog", "org", "meta", "develop", "lane/ab-12")
    desk = service.path("prog", "meta")
    assert _git(desk, "rev-parse", "--abbrev-ref", "HEAD").strip() == "lane/ab-12"
    assert _git(desk, "rev-parse", "HEAD").strip() == head
    assert (desk / "prayog-skills" / "VERSION").read_text() == "3.0.0-rc.6\n"


async def test_the_agents_changes_are_read_written_and_deleted(tmp_path: Path) -> None:
    _origin(tmp_path)
    service = _service(tmp_path)
    await service.prepare("prog", "org", "meta", "develop", "lane/ab-12")
    desk = service.path("prog", "meta")
    (desk / "docs" / "outline").mkdir(parents=True)
    (desk / "docs" / "outline" / "ab-12.md").write_text("# outline\n")
    (desk / "README.md").unlink()
    changes = await service.changes("prog", "meta")
    assert changes.files == {"docs/outline/ab-12.md": "# outline\n"}
    assert changes.deleted == ("README.md",)


async def test_the_next_prepare_takes_the_forge_apps_commit_and_drops_leftovers(
    tmp_path: Path,
) -> None:
    remotes = _origin(tmp_path)
    service = _service(tmp_path)
    await service.prepare("prog", "org", "meta", "develop", "lane/ab-12")
    desk = service.path("prog", "meta")
    (desk / "stray.md").write_text("left behind\n")
    # The forge App commits the step's file to the item's branch on the remote.
    forge = tmp_path / "forge"
    _git(tmp_path, "clone", "-q", str(remotes / "org" / "meta.git"), str(forge))
    _git(forge, "checkout", "-qb", "lane/ab-12")
    (forge / "docs.md").write_text("committed by the App\n")
    _git(forge, "add", ".")
    _git(forge, "commit", "-qm", "write-outline: ab-12")
    _git(forge, "push", "-q", "origin", "lane/ab-12")
    tip = _git(forge, "rev-parse", "HEAD").strip()
    assert await service.prepare("prog", "org", "meta", "develop", "lane/ab-12") == tip
    assert (desk / "docs.md").read_text() == "committed by the App\n"
    assert not (desk / "stray.md").exists()
    assert (await service.changes("prog", "meta")).files == {}


async def test_an_inherited_git_dir_never_points_the_desk_at_another_repository(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _origin(tmp_path)
    decoy = tmp_path / "decoy.git"
    _git(tmp_path, "init", "-q", "--bare", str(decoy))
    monkeypatch.setenv("GIT_DIR", str(decoy))
    service = _service(tmp_path)
    await service.prepare("prog", "org", "meta", "develop", "lane/ab-12")
    desk = service.path("prog", "meta")
    assert (desk / "README.md").exists()
    assert _git(decoy, "for-each-ref").strip() == ""


async def test_a_name_that_is_not_plain_is_refused_and_a_failed_git_names_the_command(
    tmp_path: Path,
) -> None:
    service = _service(tmp_path)
    with pytest.raises(DeskError, match="not a plain name"):
        service.path("prog", "../etc")
    with pytest.raises(DeskError, match="git clone failed"):
        await service.prepare("prog", "org", "missing", "develop", "lane/x")
    assert not DeskService(DeskSettings()).enabled
