"""The forge prepares the desk a node's `profile` names, on the work branch the contract renders, and
the pin's own check.py runs there through the port (design 4, 5.1), with real git on bare origins in
a temporary folder and the real rc.7 scripts from the pin fixture. The service repo's desk has the
meta desk beside it, which the pin's gates read as `../<meta>/docs/prd/{id}.md`."""

import json
import os
import shutil
import subprocess
import tarfile
from pathlib import Path

import pytest

from src.configs.desk_settings import DeskSettings
from src.configs.pin_scripts_settings import PinScriptsSettings
from src.engine.fleet.desk_rules import (
    DeskKindType,
    DeskRefusalType,
    DeskRefusedError,
    upstream_artifact_paths,
    work_branch,
)
from src.engine.lane.pin_script_rules import trusted_check
from src.infra_services.desk_service import MAX_READ_BYTES, DeskService, NodeDesk
from src.infra_services.pin_scripts_service import SubprocessPinScripts
from src.models.contract_models import DeliveryContract, WorkflowDefinition
from src.models.pin_script_models import CheckExpectation, CheckVerdictType, PinTree
from tests.unit.engine.workflows.step_support import CONTRACT_TEXT, WORKFLOW_TEXT
from src.engine.workflows.contract_rules import parse_contract, parse_workflow

pytestmark = pytest.mark.req("REQ-23")

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "pin-scripts"
ITEM = "INIT-FX-030"
PRD_GATE = CheckExpectation(
    node="prd", id=ITEM, kind="gate", validator="prd_gate.py", outcomes=frozenset({"pass"})
)
REPORT = (
    "## manifest\n\n```json\n"
    '{"prd_source": {"repo": "org/meta", "via": "clone", "sha": "' + "a" * 40 + '"}}\n```\n'
)


def _git(cwd: Path, *args: str) -> str:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    return subprocess.run(
        ["git", "-c", "protocol.file.allow=always", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=cwd, check=True, capture_output=True, text=True, env=env,
    ).stdout.strip()  # fmt: skip


def _origin(tmp: Path, name: str, files: dict[str, str] | Path) -> None:
    """origin/org/<name>.git with a develop branch holding `files` (or a copy of a folder)."""
    bare = tmp / "remotes" / "org" / f"{name}.git"
    bare.parent.mkdir(parents=True, exist_ok=True)
    _git(tmp, "init", "-q", "--bare", "-b", "develop", str(bare))
    work = tmp / "seed" / name
    if isinstance(files, Path):
        shutil.copytree(files, work)
    else:
        work.mkdir(parents=True)
        for rel, text in files.items():
            (work / rel).parent.mkdir(parents=True, exist_ok=True)
            (work / rel).write_text(text)
    _git(work, "init", "-q", "-b", "develop")
    _git(work, "add", ".")
    _git(work, "commit", "-qm", "seed")
    _git(work, "push", "-q", str(bare), "develop")


def _service(tmp: Path, meta_profile: str | None = "meta-pm") -> DeskService:
    return DeskService(
        DeskSettings(
            root=tmp / "desks", remote_base=f"file://{tmp / 'remotes'}", meta_profile=meta_profile
        )
    )


def _svc(tmp: Path, snapshot: str | None, profile: bool = True) -> None:
    files = {"README.md": "svc\n"}
    if profile:
        files[".harness/profile.yaml"] = "profile: python-backend\n"
    if snapshot is not None:
        files[f"docs/grounding/{ITEM}/prd.md"] = snapshot
        files[f"docs/grounding/{ITEM}/report.md"] = REPORT
    _origin(tmp, "svc", files)


def _prd() -> str:
    return (FIXTURES / "desk-good" / "docs" / "prd" / f"{ITEM}.md").read_text()


@pytest.fixture
def pin(tmp_path: Path) -> PinTree:
    unpacked = tmp_path / "unpacked"
    with tarfile.open(FIXTURES / "pin-rc7.tar.gz") as archive:
        archive.extractall(unpacked, filter="data")
    root = tmp_path / "pin"
    shutil.copytree(unpacked / "pin", root)
    _git(root, "init", "-q", "-b", "develop")
    _git(root, "add", ".")
    _git(root, "commit", "-qm", "pin")
    return PinTree(root=root, commit=_git(root, "rev-parse", "HEAD"))


@pytest.fixture
def pinned() -> tuple[DeliveryContract, WorkflowDefinition]:
    return parse_contract(CONTRACT_TEXT), parse_workflow(WORKFLOW_TEXT)


async def _prepare(
    service: DeskService,
    pinned: tuple[DeliveryContract, WorkflowDefinition],
    node: str,
    item: str = ITEM,
) -> NodeDesk:
    contract, workflow = pinned
    return await service.prepare_node_desk(
        contract, workflow, node, "initiative", item, "prog", "org", "meta", "svc", "develop"
    )


async def test_the_pm_lane_gets_the_meta_desk_on_the_rendered_work_branch_and_its_gate_passes(
    tmp_path: Path, pin: PinTree, pinned: tuple[DeliveryContract, WorkflowDefinition]
) -> None:
    _origin(tmp_path, "meta", FIXTURES / "desk-good")
    service = _service(tmp_path)
    desk = await _prepare(service, pinned, "write-prd")
    assert desk.kind is DeskKindType.META and desk.meta_path is None
    assert desk.branch == f"initiative/{ITEM}"
    assert _git(desk.path, "rev-parse", "--abbrev-ref", "HEAD") == desk.branch
    scripts = SubprocessPinScripts(PinScriptsSettings(timeout_seconds=60))
    run = await service.check(scripts, pin, "prd", ITEM, desk)
    result = trusted_check(run, PRD_GATE)
    assert result.verdict is CheckVerdictType.PASS and result.outcome == "pass"


async def test_the_spec_lane_gets_a_service_desk_with_the_meta_desk_beside_it(
    tmp_path: Path, pin: PinTree, pinned: tuple[DeliveryContract, WorkflowDefinition]
) -> None:
    _origin(tmp_path, "meta", FIXTURES / "desk-good")
    _svc(tmp_path, _prd())
    service = _service(tmp_path)
    desk = await _prepare(service, pinned, "ground-prd")
    assert desk.kind is DeskKindType.APP and desk.path.name == "svc"
    assert desk.meta_path is not None and desk.meta_path == desk.path.parent / "meta"
    assert (desk.meta_path / "docs" / "prd" / f"{ITEM}.md").is_file()
    scripts = SubprocessPinScripts(PinScriptsSettings(timeout_seconds=60))
    run = await service.check(scripts, pin, "ground-prd", ITEM, desk)
    messages = [f["message"] for f in json.loads(run.stdout)["findings"]]
    assert not any(m.startswith(("stale-prd", "ungrounded-prd")) for m in messages)


async def test_the_pin_reads_the_meta_desk_beside_the_service_desk(
    tmp_path: Path, pin: PinTree, pinned: tuple[DeliveryContract, WorkflowDefinition]
) -> None:
    _origin(tmp_path, "meta", FIXTURES / "desk-good")
    _svc(tmp_path, _prd() + "\nchanged after the meta PRD\n")
    service = _service(tmp_path)
    desk = await _prepare(service, pinned, "ground-prd")
    scripts = SubprocessPinScripts(PinScriptsSettings(timeout_seconds=60))
    run = await service.check(scripts, pin, "ground-prd", ITEM, desk)
    messages = [f["message"] for f in json.loads(run.stdout)["findings"]]
    assert any(m.startswith("stale-prd") for m in messages)


async def test_a_node_whose_profile_the_workflow_does_not_know_is_refused_by_name(
    tmp_path: Path, pinned: tuple[DeliveryContract, WorkflowDefinition]
) -> None:
    with pytest.raises(DeskRefusedError) as raised:
        await _prepare(_service(tmp_path), pinned, "no-such-node")
    assert raised.value.refusal is DeskRefusalType.UNKNOWN_PROFILE
    with pytest.raises(DeskRefusedError) as unset:
        await _prepare(_service(tmp_path, meta_profile=None), pinned, "write-prd")
    assert unset.value.refusal is DeskRefusalType.NO_META_PROFILE


async def test_a_service_desk_is_refused_when_the_prd_is_not_on_the_meta_repo(
    tmp_path: Path, pinned: tuple[DeliveryContract, WorkflowDefinition]
) -> None:
    _origin(tmp_path, "meta", {"README.md": "meta\n"})
    _svc(tmp_path, None)
    with pytest.raises(DeskRefusedError) as raised:
        await _prepare(_service(tmp_path), pinned, "ground-prd")
    assert raised.value.refusal is DeskRefusalType.PRD_NOT_ON_META
    assert f"docs/prd/{ITEM}.md" in raised.value.detail


async def test_a_service_desk_is_refused_without_the_repos_profile_file(
    tmp_path: Path, pinned: tuple[DeliveryContract, WorkflowDefinition]
) -> None:
    _origin(tmp_path, "meta", FIXTURES / "desk-good")
    _svc(tmp_path, None, profile=False)
    with pytest.raises(DeskRefusedError) as raised:
        await _prepare(_service(tmp_path), pinned, "ground-prd")
    assert raised.value.refusal is DeskRefusalType.NO_REPO_PROFILE


def test_a_branch_is_rendered_from_the_contract_and_a_bad_name_is_refused(
    pinned: tuple[DeliveryContract, WorkflowDefinition],
) -> None:
    contract, _ = pinned
    assert work_branch(contract, "initiative", ITEM) == f"initiative/{ITEM}"
    bad_ids = ("a b", "-flag", ".x", "a..b", "x.lock", "x.", "a@{b", "a/b", "ab\n", "a\x01b", "")
    for item in bad_ids:
        with pytest.raises(DeskRefusedError) as raised:
            work_branch(contract, "initiative", item)
        assert raised.value.refusal is DeskRefusalType.BAD_BRANCH, item
    with pytest.raises(DeskRefusedError) as unknown:
        work_branch(contract, "../x", ITEM)
    assert unknown.value.refusal is DeskRefusalType.UNKNOWN_KIND


def test_every_branch_name_the_rules_accept_is_one_git_accepts(
    pinned: tuple[DeliveryContract, WorkflowDefinition],
) -> None:
    contract, _ = pinned
    for item in (ITEM, "a.b", "A-1_2"):
        branch = work_branch(contract, "initiative", item)
        subprocess.run(["git", "check-ref-format", "--branch", branch], check=True)


async def test_a_meta_profile_no_node_uses_is_refused_not_read_as_every_node_an_app_desk(
    tmp_path: Path, pinned: tuple[DeliveryContract, WorkflowDefinition]
) -> None:
    with pytest.raises(DeskRefusedError) as raised:
        await _prepare(_service(tmp_path, meta_profile="no-such-profile"), pinned, "write-prd")
    assert raised.value.refusal is DeskRefusalType.UNKNOWN_META_PROFILE


def test_a_root_gate_whose_artifact_the_contract_lacks_is_refused_not_skipped(
    pinned: tuple[DeliveryContract, WorkflowDefinition],
) -> None:
    contract, _ = pinned
    assert upstream_artifact_paths(contract, ITEM) == (f"docs/prd/{ITEM}.md",)
    lacking = contract.model_copy(
        update={"artifacts": {k: v for k, v in contract.artifacts.items() if k != "prd"}}
    )
    with pytest.raises(DeskRefusedError) as raised:
        upstream_artifact_paths(lacking, ITEM)
    assert raised.value.refusal is DeskRefusalType.PRD_NOT_ON_META


async def test_a_prd_over_the_read_limit_is_still_on_meta(
    tmp_path: Path, pinned: tuple[DeliveryContract, WorkflowDefinition]
) -> None:
    big = {f"docs/prd/{ITEM}.md": "x" * (MAX_READ_BYTES + 1), "README.md": "meta\n"}
    _origin(tmp_path, "meta", big)
    _svc(tmp_path, None)
    desk = await _prepare(_service(tmp_path), pinned, "ground-prd")
    assert desk.meta_path is not None and desk.meta_path.is_dir()


async def _busy_meta(tmp_path: Path, pinned: tuple[DeliveryContract, WorkflowDefinition]) -> Path:
    """A pm step's meta desk on the item's branch, then a service desk wanted for another item."""
    _origin(tmp_path, "meta", FIXTURES / "desk-good")
    _svc(tmp_path, _prd())
    desk = await _prepare(_service(tmp_path), pinned, "write-prd")
    return desk.path


@pytest.mark.parametrize(
    "what", ["uncommitted changes", "untracked files", "commits not on origin"]
)
async def test_a_service_desk_never_resets_a_meta_desk_that_holds_a_steps_unsaved_work(
    tmp_path: Path, pinned: tuple[DeliveryContract, WorkflowDefinition], what: str
) -> None:
    meta = await _busy_meta(tmp_path, pinned)
    work = meta / "work.md"
    if what == "uncommitted changes":
        (meta / f"docs/prd/{ITEM}.md").write_text("edited\n")
        kept = meta / f"docs/prd/{ITEM}.md"
    elif what == "untracked files":
        work.write_text("draft\n")
        kept = work
    else:
        work.write_text("committed\n")
        _git(meta, "add", ".")
        _git(meta, "commit", "-qm", "local")
        kept = work
    before = kept.read_text()
    with pytest.raises(DeskRefusedError) as raised:
        await _prepare(_service(tmp_path), pinned, "ground-prd", item="INIT-FX-031")
    assert raised.value.refusal is DeskRefusalType.DESK_BUSY and what in raised.value.detail
    assert kept.read_text() == before
    assert _git(meta, "rev-parse", "--abbrev-ref", "HEAD") == f"initiative/{ITEM}"


async def test_a_clean_pushed_meta_desk_on_another_branch_is_free_to_prepare(
    tmp_path: Path, pinned: tuple[DeliveryContract, WorkflowDefinition]
) -> None:
    await _busy_meta(tmp_path, pinned)
    desk = await _prepare(_service(tmp_path), pinned, "ground-prd")
    assert desk.meta_path is not None
    assert _git(desk.meta_path, "rev-parse", "--abbrev-ref", "HEAD") == "develop"
