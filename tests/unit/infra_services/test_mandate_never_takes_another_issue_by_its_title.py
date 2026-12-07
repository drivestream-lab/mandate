"""Every issue Mandate files is its own: the create body always asks the pinned Paperclip not to
return an existing open issue of the same title (its `recent_open_title` de-duplication), so
another item's issue never silently becomes this item's. Replays still match by idempotency key."""

import json

import pytest

from src.models.paperclip_models import IssueRequest

pytestmark = pytest.mark.req("REQ-40")


def test_an_issue_create_always_allows_a_duplicate_title() -> None:
    body = json.loads(
        IssueRequest(
            title="Initiative INIT-MANDATE-001", description="d", idempotency_key="k"
        ).to_json()
    )
    assert body["allowDuplicate"] is True
    assert body["idempotencyKey"] == "k"


def test_the_flag_cannot_be_turned_off() -> None:
    with pytest.raises(ValueError):
        IssueRequest.model_validate(
            {"title": "t", "description": "d", "idempotency_key": "k", "allow_duplicate": False}
        )
