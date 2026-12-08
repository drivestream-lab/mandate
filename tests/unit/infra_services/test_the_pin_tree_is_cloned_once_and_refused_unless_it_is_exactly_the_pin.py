"""The pin tree service clones the pinned commit into its cache, reuses a folder that verifies, and
refuses (ER-09) a folder that is at another commit or has any change. Real git on local repos."""

import asyncio
import os
import subprocess
from pathlib import Path

import pytest

from src.configs.pin_tree_settings import PinTreeSettings
from src.infra_services.pin_tree_service import PinTreeRefusedError, PinTreeService

pytestmark = pytest.mark.req("REQ-23")


def _git(cwd: Path, *args: str) -> str:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=cwd, check=True, capture_output=True, text=True, env=env,
    ).stdout.strip()  # fmt: skip


@pytest.fixture
def remote(tmp_path: Path) -> tuple[Path, str, str]:
    """A repo `org/skills` with two commits; returns the remote base, the first and the second."""
    repo = tmp_path / "remote" / "org" / "skills.git"
    repo.mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "main")
    (repo / "scripts").mkdir()
    (repo / "scripts" / "check.py").write_text("print(1)\n", "utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "one")
    first = _git(repo, "rev-parse", "HEAD")
    (repo / "scripts" / "check.py").write_text("print(2)\n", "utf-8")
    _git(repo, "commit", "-qam", "two")
    return tmp_path / "remote", first, _git(repo, "rev-parse", "HEAD")


def _service(tmp_path: Path, base: Path, commit: str) -> PinTreeService:
    return PinTreeService(
        PinTreeSettings(
            repo="org/skills", commit=commit, cache_dir=tmp_path / "cache", remote_base=str(base)
        )
    )


async def test_the_pinned_commit_is_cloned_and_a_second_call_reuses_it(
    tmp_path: Path, remote: tuple[Path, str, str]
) -> None:
    base, first, _ = remote
    service = _service(tmp_path, base, first)
    one, two = await asyncio.gather(service.pin_tree(), service.pin_tree())
    assert one == two and one.commit == first
    assert (one.root / "scripts" / "check.py").read_text("utf-8") == "print(1)\n"
    assert _git(one.root, "rev-parse", "HEAD") == first
    assert await service.pin_tree() == one


@pytest.mark.parametrize("change", ["edit", "untracked", "ignored"])
async def test_a_cached_folder_with_any_change_is_refused(
    tmp_path: Path, remote: tuple[Path, str, str], change: str
) -> None:
    base, first, _ = remote
    service = _service(tmp_path, base, first)
    tree = await service.pin_tree()
    if change == "edit":
        (tree.root / "scripts" / "check.py").write_text("evil\n", "utf-8")
    elif change == "untracked":
        (tree.root / "scripts" / "extra.py").write_text("evil\n", "utf-8")
    else:
        (tree.root / ".git" / "info" / "exclude").write_text("*.pyc\n", "utf-8")
        (tree.root / "scripts" / "x.pyc").write_text("evil\n", "utf-8")
    with pytest.raises(PinTreeRefusedError):
        await service.pin_tree()


async def test_a_cached_folder_at_another_commit_is_refused(
    tmp_path: Path, remote: tuple[Path, str, str]
) -> None:
    base, first, second = remote
    service = _service(tmp_path, base, first)
    tree = await service.pin_tree()
    _git(tree.root, "checkout", "-q", "--detach", second)
    with pytest.raises(PinTreeRefusedError):
        await service.pin_tree()


async def test_a_commit_the_remote_does_not_have_is_refused_and_leaves_nothing_cached(
    tmp_path: Path, remote: tuple[Path, str, str]
) -> None:
    base, _, _ = remote
    service = _service(tmp_path, base, "0" * 40)
    with pytest.raises(PinTreeRefusedError):
        await service.pin_tree()
    assert not (tmp_path / "cache" / ("0" * 40)).exists()
    assert list((tmp_path / "cache").iterdir()) == []


async def test_a_service_without_its_settings_refuses_and_never_guesses() -> None:
    with pytest.raises(PinTreeRefusedError):
        await PinTreeService(PinTreeSettings()).pin_tree()
