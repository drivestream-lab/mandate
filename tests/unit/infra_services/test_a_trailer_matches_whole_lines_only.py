"""A replayed commit is found by its exact trailer: visit 1 is never visit 12."""

import pytest

from src.infra_services.github_forge_service import commit_trailer, message_has_trailer

pytestmark = pytest.mark.req("REQ-23")


def test_visit_one_does_not_match_visit_twelve() -> None:
    twelve = f"write-prd: ab\n\n{commit_trailer('wi', 'write-prd', 12)}"
    assert not message_has_trailer(twelve, commit_trailer("wi", "write-prd", 1))
    assert message_has_trailer(twelve, commit_trailer("wi", "write-prd", 12))
    assert not message_has_trailer(twelve, commit_trailer("wi", "write", 12))
    assert not message_has_trailer(twelve, commit_trailer("w", "write-prd", 12))
