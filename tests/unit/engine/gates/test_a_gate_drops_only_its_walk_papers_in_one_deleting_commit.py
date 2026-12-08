"""The drop allow-list and the drop commit's shape (design 5.4 steps 2 and 4, section 10)."""

import pytest

from src.engine.gates.merge_gate_rules import (
    drop_commit_refusals,
    drop_refusals,
    gate_drop_points,
)
from src.engine.gates.reviewers_rules import parse_reviewers
from src.models.merge_gate_models import DiffEntry, DiffStatusType, DropCommit, DropEntry, DropScope
from tests.unit.engine.gates.merge_gate_support import H, H_PRIME, ITEM, PIN, REVIEWERS
from tests.unit.engine.gates.reviewers_support import ORG, SANDBOX

pytestmark = pytest.mark.req("REQ-63")

SCOPE = DropScope(item_id=ITEM, superseded_id="INIT-3")
OTHER = "3" * 40


def refused(gate: str, *paths: str, symlink: bool = False) -> tuple[str, ...]:
    entries = [DropEntry(path=path, is_symlink=symlink) for path in paths]
    role = "service" if gate == "spec" else "meta"
    reviewers = REVIEWERS.model_copy(update={"repo_role": role})
    return drop_refusals(PIN, gate, SCOPE, entries, reviewers)


def test_the_prd_gate_also_clears_what_promote_left_and_the_spec_gate_only_its_own() -> None:
    assert set(gate_drop_points(PIN, "prd")) == {"promote", "prd-gate"}
    assert gate_drop_points(PIN, "spec") == ("spec-gate",)


def test_what_prd_gate_py_prints_is_allowed_and_an_empty_drop_too() -> None:
    printed = (
        f"docs/readiness/{ITEM}/",
        f"docs/readiness/{ITEM}/report.md",
        f"docs/prd/{ITEM}/",
        f"docs/prd/{ITEM}/2.md",
        f"docs/outline/{ITEM}.md",
        "docs/prd/INIT-3.md",
    )
    assert refused("prd", *printed) == ()
    assert refused("prd") == ()


@pytest.mark.parametrize(
    "path",
    [
        f"docs/prd/{ITEM}.md",  # the live PRD stays until closure
        "docs/prd/INIT-4.md",  # not the superseded one
        "docs/prd/",
        "docs/readiness/",  # every initiative's readiness papers
        "docs/outline/",
        "docs/readiness/INIT-9/report.md",  # another item's
        f"docs/grounding/{ITEM}/report.md",  # the spec gate's, not this one's
        "README.md",
    ],
)
def test_a_path_outside_the_gates_drop_artifacts_is_refused(path: str) -> None:
    assert refused("prd", path) != ()


def test_a_folder_holding_a_kept_artifact_is_refused() -> None:
    assert refused("spec", f"docs/spec/{ITEM}/questions.md") == ()
    assert refused("spec", f"docs/spec/{ITEM}/") != ()


@pytest.mark.parametrize(
    "path",
    [
        f"docs/readiness/{ITEM}/../../prd/{ITEM}.md",
        f"/docs/readiness/{ITEM}/report.md",
        f"docs/readiness/{ITEM}/./report.md",
        f"docs/readiness/{ITEM}\\report.md",
        f"docs//readiness/{ITEM}/report.md",
    ],
)
def test_dot_dot_absolute_and_malformed_paths_are_refused(path: str) -> None:
    assert refused("prd", path) != ()


def test_a_symlink_is_refused() -> None:
    assert refused("prd", f"docs/outline/{ITEM}.md", symlink=True) != ()


def test_a_path_a_blocking_line_of_another_decider_protects_is_refused() -> None:
    # docs/prd/ and docs/outline/ are the prd decider's own lines (met by its attestation); a
    # blocking line the contract gives no decider, or another one, protects what it covers.
    extra = b"docs/readiness/ @drivestream-lab/platform-engineer blocking\n"
    guarded = REVIEWERS.model_copy(update={"entries": parse_reviewers(SANDBOX + extra, ORG)})
    entries = [DropEntry(path=f"docs/readiness/{ITEM}/report.md", is_symlink=False)]
    assert drop_refusals(PIN, "prd", SCOPE, entries, guarded) != ()
    assert drop_refusals(PIN, "prd", SCOPE, entries, REVIEWERS) == ()
    assert refused("prd", "REVIEWERS") != ()


def test_an_item_superseding_itself_is_refused() -> None:
    itself = DropScope(item_id=ITEM, superseded_id=ITEM)
    entries = [DropEntry(path=f"docs/prd/{ITEM}.md", is_symlink=False)]
    assert drop_refusals(PIN, "prd", itself, entries, REVIEWERS) != ()
    assert drop_refusals(PIN, "prd", itself, [], REVIEWERS) != ()


def test_a_line_counts_as_the_gates_own_only_when_one_decider_is_bound_to_it() -> None:
    meta = PIN.contract.github.reviewers["meta"]
    doubled = (*meta, meta[1].model_copy(update={"decider": "release-decider"}))
    github = PIN.contract.github.model_copy(
        update={"reviewers": {**PIN.contract.github.reviewers, "meta": doubled}}
    )
    pin = PIN.model_copy(update={"contract": PIN.contract.model_copy(update={"github": github})})
    entries = [DropEntry(path=f"docs/prd/{ITEM}/2.md", is_symlink=False)]
    assert drop_refusals(PIN, "prd", SCOPE, entries, REVIEWERS) == ()
    assert drop_refusals(pin, "prd", SCOPE, entries, REVIEWERS) != ()


def test_an_unknown_gate_or_an_item_id_the_contract_refuses_is_refused() -> None:
    assert refused("outline", f"docs/outline/{ITEM}.md") != ()
    bad = DropScope(item_id="../x")
    assert drop_refusals(PIN, "prd", bad, [], REVIEWERS) != ()


def commit(
    *changes: DiffEntry, pull: str = H_PRIME, parent: str = H, complete: bool = True
) -> DropCommit:
    return DropCommit(
        pull_head=pull,
        drop_head=H_PRIME,
        drop_parent=parent,
        facts_head=H,
        changes=changes,
        complete=complete,
    )


DROP = (f"docs/readiness/{ITEM}/", f"docs/outline/{ITEM}.md")
GONE = DiffEntry(path=f"docs/readiness/{ITEM}/report.md", status=DiffStatusType.REMOVED)


def test_one_deleting_commit_on_h_under_the_drop_entries_is_the_drop() -> None:
    assert drop_commit_refusals(commit(GONE), DROP) == ()


@pytest.mark.parametrize(
    "shape",
    [
        commit(GONE, pull=OTHER),  # head is not H'
        commit(GONE, parent=OTHER),  # parent is not H
        commit(),  # deletes nothing
        commit(GONE, complete=False),  # the listing is incomplete
        commit(DiffEntry(path=f"docs/outline/{ITEM}.md", status=DiffStatusType.MODIFIED)),
        commit(DiffEntry(path=f"docs/outline/{ITEM}.md", status=DiffStatusType.ADDED)),
        commit(DiffEntry(path=f"docs/outline/{ITEM}.md", status=DiffStatusType.RENAMED)),
        commit(DiffEntry(path=f"docs/prd/{ITEM}.md", status=DiffStatusType.REMOVED)),
    ],
)
def test_any_other_shape_is_refused(shape: DropCommit) -> None:
    assert drop_commit_refusals(shape, DROP) != ()


def test_an_empty_drop_leaves_h_prime_equal_to_h() -> None:
    same = DropCommit(
        pull_head=H, drop_head=H, drop_parent=OTHER, facts_head=H, changes=(), complete=True
    )
    assert drop_commit_refusals(same, ()) == ()
    assert drop_commit_refusals(commit(GONE), ()) != ()
