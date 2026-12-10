"""What the operator sees (OPS-02, OPS-03): a ledger entry shows who authorised the act, and a
stopped initiative's tree is left with no open issue."""

from datetime import UTC, datetime

import pytest

from src.engine.intake.intake_rules import left_open
from src.models.ledger_models import LedgerEntryType, StoredLedgerEntry, VersionStamp
from src.models.operator_models import LedgerEntryView
from src.models.paperclip_models import Issue, IssueStatusType

_AT = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)


def _entry(entry_type: LedgerEntryType, authoriser: str | None) -> StoredLedgerEntry:
    return StoredLedgerEntry(
        idempotency_key="k",
        entry_type=entry_type,
        programme="mandate-sandbox",
        initiative="INIT-MANDATE-6ED215",
        step="prd-pr-action",
        actor="forge-app",
        authoriser=authoriser,
        version_stamp=VersionStamp(pin="v3.0.0-rc.7", paperclip_build="b", mandate_release="r"),
        payload={"root_issue_id": "root"},
        previous_hash="0" * 64,
        entry_hash="1" * 64,
        sequence=381,
        recorded_at=_AT,
    )


@pytest.mark.req("OPS-02")
def test_the_view_shows_who_authorised_the_act() -> None:
    view = LedgerEntryView.of(_entry(LedgerEntryType.PULL_REQUEST_OPENED, "7ac7fb20"))
    assert view.authoriser == "7ac7fb20"
    assert view.model_dump(mode="json")["authoriser"] == "7ac7fb20"
    assert view.sequence == 381 and view.payload == {"root_issue_id": "root"}


def test_an_entry_without_an_authoriser_shows_none() -> None:
    view = LedgerEntryView.of(_entry(LedgerEntryType.STEP_OPENED, None))
    assert "authoriser" in view.model_dump(mode="json")
    assert view.authoriser is None


def _issue(status: IssueStatusType) -> Issue:
    return Issue(
        id=status.value,
        company_id="c",
        identifier="MAN-1",
        title="t",
        status=status,
        created_at=_AT,
    )


@pytest.mark.req("OPS-03")
def test_a_stop_leaves_nothing_open_under_the_root() -> None:
    issues = [_issue(s) for s in IssueStatusType]
    assert {i.status for i in left_open(issues)} == {
        IssueStatusType.BACKLOG,
        IssueStatusType.TODO,
        IssueStatusType.IN_PROGRESS,
        IssueStatusType.IN_REVIEW,
        IssueStatusType.BLOCKED,
    }
