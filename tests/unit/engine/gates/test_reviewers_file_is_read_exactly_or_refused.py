"""REVIEWERS is Launchpad's format read as ASCII; anything else that could hide a blocking line
is refused, and a blocking line that protects everything is refused."""

import pytest

from src.engine.gates.reviewers_rules import ReviewersRefusal, parse_reviewers
from src.models.reviewers_models import ReviewerModeType
from tests.unit.engine.gates.reviewers_support import ORG, SANDBOX

_TEAM = "@drivestream-lab/platform-engineer"


@pytest.mark.req("REQ-121")
def test_the_sandbox_file_parses_with_a_trailing_advisory_catch_all() -> None:
    entries = parse_reviewers(SANDBOX, ORG)
    assert [item.mode for item in entries].count(ReviewerModeType.BLOCKING) == 4
    assert entries[-1].path == "*" and entries[-1].mode is ReviewerModeType.ADVISORY


@pytest.mark.req("REQ-121")
@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"\xef\xbb\xbfdocs/ " + _TEAM.encode() + b" blocking\n",
        "docs/é/ @drivestream-lab/t blocking\n".encode(),
        b"docs/\t@drivestream-lab/t blocking\n",
        b"docs/ @drivestream-lab/t blocking\rx\n",
        b"docs/ @drivestream-lab/t blocking\x00\n",
        b"docs/ @drivestream-lab/t blocking\x0b\n",
        b"docs/ @drivestream-lab/t\n",
        b"docs/ @drivestream-lab/t block\n",
        b"docs/ @other-org/t blocking\n",
        b"docs/ @drivestream-lab/t blocking threshold=0\n",
        b"docs/ @drivestream-lab/t blocking threshold=101\n",
        b"docs/ @drivestream-lab/t blocking threshold=1.5\n",
        b"docs/ @drivestream-lab/t blocking\ndocs/ @DRIVESTREAM-LAB/T blocking\n",
        b"!docs/ @drivestream-lab/t blocking\n",
        b"docs/[ab]/ @drivestream-lab/t blocking\n",
        b"docs\\x/ @drivestream-lab/t blocking\n",
        b"docs** @drivestream-lab/t blocking\n",
        b"a" * (64 * 1024 + 1),
    ],
)
def test_a_file_that_could_be_misread_is_refused(content: bytes) -> None:
    with pytest.raises(ReviewersRefusal):
        parse_reviewers(content, ORG)


@pytest.mark.req("REQ-121")
@pytest.mark.parametrize("pattern", ["*", "**", "/**", "**/*", "**/**", "/**/*", "/**/**"])
def test_a_blocking_line_that_matches_every_path_is_refused(pattern: str) -> None:
    with pytest.raises(ReviewersRefusal, match="catch-all"):
        parse_reviewers(f"{pattern} {_TEAM} blocking\n".encode(), ORG)


@pytest.mark.req("REQ-121")
@pytest.mark.parametrize("pattern", ["*", "**/*", "docs/"])
def test_an_advisory_catch_all_is_allowed(pattern: str) -> None:
    assert parse_reviewers(f"{pattern} {_TEAM} advisory\n".encode(), ORG)


@pytest.mark.req("REQ-121")
def test_a_crlf_file_and_an_advisory_threshold_of_any_size_are_accepted() -> None:
    content = b"docs/ @drivestream-lab/t blocking threshold=2\r\nx/ @a threshold=0 advisory\r\n"
    content = content.replace(b"@a threshold=0 advisory", b"@a advisory threshold=0")
    entries = parse_reviewers(content, ORG)
    assert entries[0].needed == 2 and entries[1].threshold is None


@pytest.mark.req("REQ-121")
def test_a_comment_may_hold_text_outside_ascii_as_the_sandbox_header_does() -> None:
    content = "# REVIEWERS \u2014 CODEOWNERS format\ndocs/ @drivestream-lab/t blocking\n".encode()
    assert len(parse_reviewers(content, ORG)) == 1
