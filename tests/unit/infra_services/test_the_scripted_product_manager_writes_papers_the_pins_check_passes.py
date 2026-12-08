"""Every paper the lane journeys' scripted product manager writes passes the pin's own check.py for
the node that asked for it, with the outcome the agent's handoff says. The pin's scripts are the real
ones (tests/fixtures/pin-scripts); the papers are the pin's good fixtures (tests/agents/pm_papers).
"""

import os
import subprocess
import tarfile
from pathlib import Path

import pytest

from src.configs.pin_scripts_settings import PinScriptsSettings
from src.engine.lane.pin_script_rules import trusted_check
from src.infra_services.pin_scripts_service import SubprocessPinScripts
from src.models.pin_script_models import CheckExpectation, CheckVerdictType, PinTree

pytestmark = pytest.mark.req("REQ-23")

_PINS = Path(__file__).resolve().parents[2] / "fixtures" / "pin-scripts"
_PAPERS = Path(__file__).resolve().parents[2] / "agents" / "pm_papers"
ITEM = "INIT-MANDATE-007"
_VALIDATORS = {
    "write-outline": "outline_lint.py",
    "write-prd": "prd_lint.py",
    "run-readiness": "readiness_lint.py",
}
_OUTLINE = ("outline.md", f"docs/outline/{ITEM}.md")
_ONE = ("candidate-1.md", f"docs/prd/{ITEM}/1.md")
_TWO = ("candidate-2.md", f"docs/prd/{ITEM}/2.md")


def _readiness(n: int) -> list[tuple[str, str]]:
    return [
        (f"readiness-{n}-report.md", f"docs/readiness/{ITEM}/report.md"),
        (f"readiness-{n}-questions.md", f"docs/readiness/{ITEM}/questions.md"),
    ]


_STAGES = [
    ("write-outline", [_OUTLINE], "pass"),
    ("write-prd", [_OUTLINE, _ONE], "pass"),
    ("run-readiness", [_OUTLINE, _ONE, *_readiness(1)], "needs-input"),
    ("run-readiness", [_OUTLINE, _ONE, *_readiness(2)], "pass"),
    ("write-prd", [_OUTLINE, _ONE, *_readiness(2), _TWO], "pass"),
    ("run-readiness", [_OUTLINE, _ONE, _TWO, *_readiness(3)], "pass"),
    (
        "write-prd",
        [_OUTLINE, _ONE, _TWO, *_readiness(3), ("prd.md", f"docs/prd/{ITEM}.md")],
        "promoted",
    ),
]


def _git(cwd: Path, *args: str) -> str:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=cwd, check=True, capture_output=True, text=True, env=env,
    ).stdout.strip()  # fmt: skip


def _commit(folder: Path) -> str:
    _git(folder, "init", "-q", "-b", "develop")
    _git(folder, "remote", "add", "origin", "https://github.com/org/meta.git")
    _git(folder, "add", ".")
    _git(folder, "commit", "-qm", "fixture")
    return _git(folder, "rev-parse", "HEAD")


@pytest.fixture
def pin(tmp_path: Path) -> PinTree:
    unpacked = tmp_path / "unpacked"
    with tarfile.open(_PINS / "pin-rc7.tar.gz") as archive:
        archive.extractall(unpacked, filter="data")
    return PinTree(root=unpacked / "pin", commit=_commit(unpacked / "pin"))


@pytest.mark.parametrize(("node", "papers", "outcome"), _STAGES)
async def test_a_paper_the_scripted_product_manager_writes_passes_the_pins_check(
    pin: PinTree, tmp_path: Path, node: str, papers: list[tuple[str, str]], outcome: str
) -> None:
    desk = tmp_path / "desk"
    for source, path in papers:
        target = desk / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text((_PAPERS / source).read_text("utf-8").replace("@ID@", ITEM), "utf-8")
    head = _commit(desk)
    scripts = SubprocessPinScripts(PinScriptsSettings(timeout_seconds=60))
    asked = CheckExpectation(
        node=node, id=ITEM, kind="step", validator=_VALIDATORS[node], outcomes=frozenset({outcome})
    )
    result = trusted_check(await scripts.check(pin, node, ITEM, desk, head), asked)
    assert result.verdict is CheckVerdictType.PASS, result.findings
    assert result.outcome == outcome
