"""The cleanup removes exactly the leftovers of earlier waves, rewrites only the two documents
that described the removed folders, and has nothing to do on a repository that is already clean."""

import pytest

from tests.verify.sandbox_cleanup import (
    META,
    SVC,
    agents_text_now,
    readme_text_now,
    removals,
)

_SVC_TREE = (
    ".github/workflows/ci.yml",
    ".github/workflows/policy-branch-name.yml",
    ".github/workflows/walking-skeleton-082cddb358.yml",
    "walking-skeleton-583d2733e5.txt",
    "src/business_services/toy_greeting_e8bbb2a5d4.py",
    "README.md",
)
_META_TREE = (
    "README.md",
    "mandate-merges.txt",
    "prd/README.md",
    "prd/toy-prd-082cddb358.md",
    "work/INIT-EXAMPLE-001.yaml",
    "docs/prd/.gitkeep",
    "config/programme.yaml",
)


@pytest.mark.req("REQ-68")
def test_only_the_skeleton_files_of_each_repository_are_removed() -> None:
    assert removals(SVC, _SVC_TREE) == (
        ".github/workflows/walking-skeleton-082cddb358.yml",
        "walking-skeleton-583d2733e5.txt",
    )
    assert removals(META, _META_TREE) == (
        "mandate-merges.txt",
        "prd/README.md",
        "prd/toy-prd-082cddb358.md",
        "work/INIT-EXAMPLE-001.yaml",
    )


@pytest.mark.req("REQ-68")
def test_a_repository_already_clean_has_nothing_to_remove() -> None:
    assert removals(SVC, ("README.md", ".github/workflows/ci.yml")) == ()
    assert removals(META, ("README.md", "docs/prd/.gitkeep")) == ()
    with pytest.raises(ValueError):
        removals("another-repo", ())


@pytest.mark.req("REQ-68")
def test_the_documents_stop_naming_the_removed_folders_and_a_second_pass_changes_nothing() -> None:
    readme = (
        "5. PM work in `prd/`, `work/` → push to `develop`\n(preserves `prd/`, `work/`, `config/`)"
    )
    agents = "- PRDs: `prd/`\n- Reports and impact maps: `prd/reports/`\n- Other: `config/`"
    for text, convert in ((readme, readme_text_now), (agents, agents_text_now)):
        once = convert(text)
        assert "`prd/`" not in once and "`work/`" not in once and "prd/reports" not in once
        assert convert(once) == once
