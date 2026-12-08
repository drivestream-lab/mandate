"""The port runs the pin's own check.py, attest.py and board_plan.py (prayog-skills rc.7 copied under
tests/fixtures/pin-scripts, see SOURCE.txt) on git repositories made in a temporary folder, and the
engine's rules read what they printed. No fakes: the scripts are the real ones."""

import asyncio
import json
import os
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

import pytest

from src.business_services.lane.pin_scripts import PinScriptsError
from src.configs.pin_scripts_settings import PinScriptsSettings
from src.engine.lane.pin_script_rules import (
    PinScriptRefusalType,
    PinScriptRefusedError,
    attest_record,
    trusted_board_plan,
    trusted_check,
)
from src.infra_services.pin_scripts_service import SubprocessPinScripts
from src.models.pin_script_models import CheckExpectation, CheckVerdictType, PinTree

pytestmark = pytest.mark.req("REQ-23")

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "pin-scripts"
ITEM = "INIT-FX-030"
GATE = CheckExpectation(
    node="prd", id=ITEM, kind="gate", validator="prd_gate.py", outcomes=frozenset({"pass"})
)


def _git(cwd: Path, *args: str) -> str:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=cwd, check=True, capture_output=True, text=True, env=env,
    ).stdout.strip()  # fmt: skip


def _repo(source: Path, target: Path) -> str:
    shutil.copytree(source, target)
    _git(target, "init", "-q", "-b", "develop")
    _git(target, "remote", "add", "origin", "https://github.com/org/meta.git")
    _git(target, "add", ".")
    _git(target, "commit", "-qm", "fixture")
    return _git(target, "rev-parse", "HEAD")


@pytest.fixture
def pin(tmp_path: Path) -> PinTree:
    unpacked = tmp_path / "unpacked"
    with tarfile.open(FIXTURES / "pin-rc7.tar.gz") as archive:
        archive.extractall(unpacked, filter="data")
    return PinTree(root=tmp_path / "pin", commit=_repo(unpacked / "pin", tmp_path / "pin"))


@pytest.fixture
def good(tmp_path: Path) -> tuple[Path, str]:
    return tmp_path / "good", _repo(FIXTURES / "desk-good", tmp_path / "good")


@pytest.fixture
def bad(tmp_path: Path) -> tuple[Path, str]:
    return tmp_path / "bad", _repo(FIXTURES / "desk-bad", tmp_path / "bad")


def _scripts() -> SubprocessPinScripts:
    return SubprocessPinScripts(PinScriptsSettings(timeout_seconds=60))


async def test_a_passing_gate_is_trusted(pin: PinTree, good: tuple[Path, str]) -> None:
    desk, head = good
    run = await _scripts().check(pin, "prd", ITEM, desk, head)
    result = trusted_check(run, GATE)
    assert result.verdict is CheckVerdictType.PASS and result.outcome == "pass"
    assert "docs/readiness/INIT-FX-030/" in result.drop


async def test_a_second_run_finds_the_pin_folder_as_clean_as_the_first(
    pin: PinTree, good: tuple[Path, str]
) -> None:
    """The scripts leave no bytecode in the pin folder (`-I` ignores the environment switch), or
    the folder's own clean-tree check would refuse every run after the first."""
    desk, head = good
    for _ in range(2):
        trusted_check(await _scripts().check(pin, "prd", ITEM, desk, head), GATE)


async def test_a_failing_gate_is_trusted_as_a_failure_with_findings(
    pin: PinTree, bad: tuple[Path, str]
) -> None:
    desk, _ = bad
    result = trusted_check(await _scripts().check(pin, "prd", ITEM, desk, None), GATE)
    assert result.verdict is CheckVerdictType.FAIL
    assert result.drop == [] and {f.code for f in result.findings} >= {"prd-lint"}


async def test_the_result_is_refused_when_another_node_was_asked_for(
    pin: PinTree, good: tuple[Path, str]
) -> None:
    run = await _scripts().check(pin, "prd", ITEM, good[0], None)
    with pytest.raises(PinScriptRefusedError) as raised:
        trusted_check(run, GATE.model_copy(update={"validator": "spec_gate.py"}))
    assert raised.value.reason is PinScriptRefusalType.NOT_WHAT_WAS_ASKED


async def test_an_unknown_node_is_exit_two_and_refused(
    pin: PinTree, good: tuple[Path, str]
) -> None:
    run = await _scripts().check(pin, "no-such-node", ITEM, good[0], None)
    assert run.exit_code == 2
    with pytest.raises(PinScriptRefusedError) as raised:
        trusted_check(run, GATE)
    assert raised.value.reason is PinScriptRefusalType.USAGE_ERROR


async def test_attest_without_gh_is_refused_whatever_the_machine_has(
    pin: PinTree, good: tuple[Path, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """attest.py calls gh, so it needs gh on the child's PATH (the deployed image must carry it:
    its happy path is proved in the gate journeys). Here gh is deliberately absent."""
    desk, head = good
    bare = tmp_path / "bare-path"
    bare.mkdir()
    for name in ("git", "python3"):
        found = shutil.which(name)
        assert found is not None
        (bare / name).symlink_to(found)
    monkeypatch.setenv("PATH", str(bare))
    run = await _scripts().attest(pin, "prd", ITEM, desk, 7, head, "mandate", [], None)
    assert run.exit_code == 1 and "gh" in run.stderr
    with pytest.raises(PinScriptRefusedError) as raised:
        attest_record(run, "prd", ITEM, 7, head)
    assert raised.value.reason is PinScriptRefusalType.UNEXPECTED_EXIT
    assert "gh" not in str(raised.value)


async def test_the_board_plan_is_read_for_the_prd_gate(
    pin: PinTree, good: tuple[Path, str]
) -> None:
    desk, _ = good
    run = await _scripts().board_plan(
        pin, ITEM, desk / "docs/prd" / f"{ITEM}.md", [], ["prd"], False
    )
    plan = trusted_board_plan(run, ITEM)
    assert [ticket.key for ticket in plan.tickets] == [ITEM]
    assert plan.tickets[0].body.startswith(f"<!-- prayog-board: {ITEM} -->")


async def test_nothing_runs_from_a_folder_that_is_not_the_pin(
    pin: PinTree, good: tuple[Path, str], tmp_path: Path
) -> None:
    other = PinTree(root=pin.root, commit="0" * 40)
    with pytest.raises(PinScriptsError, match="pinned commit"):
        await _scripts().check(other, "prd", ITEM, good[0], None)
    (pin.root / "scripts" / "check.py").write_text("print('changed')\n")
    with pytest.raises(PinScriptsError, match="changes against"):
        await _scripts().check(pin, "prd", ITEM, good[0], None)


async def test_an_argument_that_reads_as_a_flag_is_not_passed(
    pin: PinTree, good: tuple[Path, str]
) -> None:
    with pytest.raises(PinScriptsError, match="dash"):
        await _scripts().check(pin, "prd", "--json", good[0], None)
    with pytest.raises(PinScriptsError, match="dash"):
        await _scripts().check(pin, "prd", ITEM, good[0], "--repo")


async def test_the_scripts_do_not_see_the_callers_tokens(
    pin: PinTree, good: tuple[Path, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", "caller-secret")
    monkeypatch.setenv("GH_TOKEN", "caller-secret")
    scripts = _scripts()
    assert "GITHUB_TOKEN" not in scripts.environment("/h", None)
    assert "GH_TOKEN" not in scripts.environment("/h", None)
    assert scripts.environment("/h", "gate-app")["GH_TOKEN"] == "gate-app"


def _state_of(pid: int) -> str | None:
    """The process state letter (Z is a zombie: dead, not yet reaped), or None when it is gone."""
    stat = Path(f"/proc/{pid}/stat")  # Linux; the state follows the command's closing bracket
    if stat.parent.parent.is_dir() and Path("/proc/self/stat").exists():
        try:
            return stat.read_text().rpartition(")")[2].split()[0]
        except FileNotFoundError:
            return None
    shown = subprocess.run(
        ["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True, check=False
    ).stdout.strip()
    return shown[:1] or None


def _tiny_pin(tmp_path: Path, script: str) -> PinTree:
    """A pin folder whose check.py is the given program: a real child process through the port."""
    root = tmp_path / "tiny"
    (root / "scripts").mkdir(parents=True)
    (root / "scripts" / "check.py").write_text(script)
    _git(root, "init", "-q", "-b", "develop")
    _git(root, "add", ".")
    _git(root, "commit", "-qm", "tiny")
    return PinTree(root=root, commit=_git(root, "rev-parse", "HEAD"))


async def test_an_untracked_file_in_the_pin_is_refused_before_anything_runs(
    pin: PinTree, good: tuple[Path, str]
) -> None:
    (pin.root / "scripts" / "planted.py").write_text("raise SystemExit(0)\n")
    with pytest.raises(PinScriptsError, match="changes against"):
        await _scripts().check(pin, "prd", ITEM, good[0], None)


async def test_an_ignored_file_in_the_pin_is_refused(pin: PinTree, good: tuple[Path, str]) -> None:
    (pin.root / ".gitignore").write_text("*.pyc\n")
    _git(pin.root, "add", ".")
    _git(pin.root, "commit", "-qm", "ignore")
    moved = PinTree(root=pin.root, commit=_git(pin.root, "rev-parse", "HEAD"))
    (pin.root / "scripts" / "hidden.pyc").write_text("x")
    with pytest.raises(PinScriptsError, match="changes against"):
        await _scripts().check(moved, "prd", ITEM, good[0], None)


async def test_the_child_has_no_token_and_not_the_users_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", "caller-secret")
    monkeypatch.setenv("GH_TOKEN", "caller-secret")
    program = "import os, json\nprint(json.dumps(dict(os.environ)))\n"
    run = await _scripts().check(_tiny_pin(tmp_path, program), "n", "i", tmp_path, None)
    seen = json.loads(run.stdout)
    assert "GITHUB_TOKEN" not in seen and "GH_TOKEN" not in seen
    assert "caller-secret" not in run.stdout
    assert seen["HOME"] != os.environ.get("HOME") and seen["HOME"].startswith(tempfile.gettempdir())


async def test_a_script_that_outlives_the_limit_is_killed_with_what_it_started(
    tmp_path: Path,
) -> None:
    marker = tmp_path / "child.pid"
    program = (
        "import subprocess, sys, time\n"
        "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
        f"open({str(marker)!r}, 'w').write(str(child.pid))\n"
        "time.sleep(60)\n"
    )
    short = SubprocessPinScripts(PinScriptsSettings(timeout_seconds=2))
    with pytest.raises(PinScriptsError, match=r"check\.py timed out"):
        await short.check(_tiny_pin(tmp_path, program), "n", "i", tmp_path, None)
    child = int(marker.read_text())
    for _ in range(50):
        if _state_of(child) in (None, "Z"):  # gone, or killed and not yet reaped (no init)
            return
        await asyncio.sleep(0.1)
    raise AssertionError(f"the script's own child was left running (state {_state_of(child)})")


async def test_output_over_the_cap_is_kept_to_the_cap_and_marked(tmp_path: Path) -> None:
    program = "import sys\nsys.stdout.write('x' * 500000)\n"
    capped = SubprocessPinScripts(PinScriptsSettings(max_output_bytes=1000))
    run = await capped.check(_tiny_pin(tmp_path, program), "n", "i", tmp_path, None)
    assert run.truncated and len(run.stdout) == 1000
    with pytest.raises(PinScriptRefusedError) as raised:
        trusted_check(run, GATE)
    assert raised.value.reason is PinScriptRefusalType.OUTPUT_TRUNCATED
