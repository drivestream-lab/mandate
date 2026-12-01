"""The supported pattern subset against a golden table, and which blocking lines a change
needs: the last matching blocking line only, every blocking line when the change cannot be
listed in full or edits who reviews."""

import pytest

from src.engine.gates.reviewers_rules import (
    advisory_matches,
    edits_reviewers,
    parse_reviewers,
    ReviewersRefusal,
    path_matches,
    required_lines,
)
from src.models.reviewers_models import ChangedFiles
from tests.unit.engine.gates.reviewers_support import ORG, SANDBOX

_GOLDEN = [
    ("docs/prd/", "docs/prd/x.md", True),
    ("docs/prd/", "docs/prd", False),
    ("docs/prd", "docs/prd", True),
    ("docs/prd", "docs/prd/x.md", True),
    ("docs/prd/", "x/docs/prd/y.md", False),
    ("docs/*", "docs/a.md", True),
    ("docs/*", "docs", False),
    ("*.md", "a/b/c.md", True),
    ("/*.md", "c.md", True),
    ("/*.md", "a/c.md", False),
    ("**/x", "a/b/x", True),
    ("a/**", "a/b/c", True),
    ("a/**", "a", False),
    ("a/**/c", "a/c", True),
    ("a/**/c", "a/b/d/c", True),
    ("build", "src/build/out.o", True),
    ("?.txt", "a.txt", True),
    ("?.txt", "ab.txt", False),
    ("Docs/PRD/", "docs/prd/x.md", True),
    (".github/workflows/", ".github/workflows/ci.yml", True),
    ("**", "docs/prd/a\nb.md", True),
    ("**", "docs/prd/a\tb.md", True),
    ("**", "docs/prd/a\rb.md", True),
    ("**", "docs/prd/a\u2028b.md", True),
    ("**/x.md", "a\nb/x.md", True),
    ("**/x.md", "a/x.md\n", False),
    ("docs/**/x.md", "docs/a\nb/x.md", True),
    ("docs/prd/", "docs/prd/a\nb.md", True),
    ("docs/*.md", "docs/a\nb.md", True),
]


@pytest.mark.req("REQ-121")
@pytest.mark.parametrize(("pattern", "path", "expected"), _GOLDEN)
def test_a_pattern_covers_what_codeowners_covers_and_never_less(
    pattern: str, path: str, expected: bool
) -> None:
    assert path_matches(pattern, path) is expected


def _changed(*paths: str, complete: bool = True) -> ChangedFiles:
    return ChangedFiles(paths=paths, complete=complete)


@pytest.mark.req("REQ-121")
def test_an_advisory_line_after_blocking_lines_never_unblocks_a_path() -> None:
    entries = parse_reviewers(SANDBOX, ORG)
    lines = required_lines(entries, _changed("docs/prd/x.md", "README.md"))
    assert [item.path for item in lines] == ["docs/prd/"]
    assert [item.path for item in advisory_matches(entries, _changed("README.md"))] == ["*"]


@pytest.mark.req("REQ-121")
def test_only_the_last_matching_blocking_line_is_required() -> None:
    content = b"docs/ @drivestream-lab/a blocking\ndocs/prd/ @drivestream-lab/b blocking\n"
    entries = parse_reviewers(content, ORG)
    assert [i.owner for i in required_lines(entries, _changed("docs/prd/x.md"))] == [
        "@drivestream-lab/b"
    ]
    assert len(required_lines(entries, _changed("docs/a.md", "docs/prd/x.md"))) == 2


@pytest.mark.req("REQ-121")
@pytest.mark.parametrize(
    "paths",
    [
        ("REVIEWERS",),
        ("reviewers",),
        (".github/CODEOWNERS",),
        ("docs/codeowners",),
        ("CODEOWNERS",),
    ],
)
def test_editing_who_reviews_needs_every_blocking_line(paths: tuple[str, ...]) -> None:
    entries = parse_reviewers(SANDBOX, ORG)
    assert edits_reviewers(paths)
    assert len(required_lines(entries, _changed(*paths))) == 4


@pytest.mark.req("REQ-121")
def test_a_rename_into_or_out_of_a_blocking_path_counts_both_names() -> None:
    entries = parse_reviewers(SANDBOX, ORG)
    assert required_lines(entries, _changed("docs/prd/a.md", "notes/a.md"))


@pytest.mark.req("REQ-121")
def test_a_listing_that_may_be_short_needs_every_blocking_line() -> None:
    entries = parse_reviewers(SANDBOX, ORG)
    assert len(required_lines(entries, _changed("README.md", complete=False))) == 4


@pytest.mark.req("REQ-121")
@pytest.mark.parametrize(
    "name", ["a\nb.md", "a\tb.md", "a\rb.md", "a\x00b.md", "a\u2028b.md", "a\u2029b.md"]
)
def test_a_changed_path_no_pattern_can_name_fails_closed_when_a_blocking_line_exists(
    name: str,
) -> None:
    entries = parse_reviewers(SANDBOX, ORG)
    with pytest.raises(ReviewersRefusal):
        required_lines(entries, _changed(f"docs/prd/{name}"))
    advisory_only = parse_reviewers(b"* @drivestream-lab/t advisory\n", ORG)
    assert required_lines(advisory_only, _changed(f"docs/prd/{name}")) == ()
