"""A blocking REVIEWERS line owned by Mandate's merge App (`@name[bot]`) is met by that App's sign,
because the App signs only after the deciding role's recorded approve of exactly that head. It is
met only when the owner holds the gate and the signer is that App. With no signer yet (the check
Mandate runs before it may sign) the line does not stop the sign; the merge-time check always knows
the signer and requires it to be the owner. A stopgap until rc.7's `reviewer_met_by`."""

import pytest

from src.engine.gates.reviewers_rules import met_by_signing_app, parse_reviewers
from src.models.reviewers_models import ReviewerEntry, ReviewerModeType
from tests.unit.engine.gates.reviewers_support import ORG

pytestmark = pytest.mark.req("REQ-121")

_APP = "mandate-test[bot]"
_HOLDERS = frozenset({"Mandate-Test[bot]"})


def _line(owner: str) -> ReviewerEntry:
    return ReviewerEntry(line=1, path="docs/prd/", owner=owner, mode=ReviewerModeType.BLOCKING)


def test_an_app_owner_parses_as_a_login() -> None:
    entries = parse_reviewers(b"docs/prd/ @mandate-test[bot] blocking\n", ORG)
    assert [(e.owner, e.team_slug, e.mode) for e in entries] == [
        ("@mandate-test[bot]", None, ReviewerModeType.BLOCKING)
    ]


def test_the_owning_app_that_holds_the_gate_meets_the_line_by_signing() -> None:
    assert met_by_signing_app(_line(f"@{_APP}"), _HOLDERS, _APP)
    assert met_by_signing_app(_line(f"@{_APP}"), _HOLDERS, "MANDATE-TEST[bot]")


def test_before_signing_the_line_does_not_stop_the_sign() -> None:
    assert met_by_signing_app(_line(f"@{_APP}"), _HOLDERS, "")


def test_another_signer_does_not_meet_it() -> None:
    assert not met_by_signing_app(_line(f"@{_APP}"), _HOLDERS, "mandate-test-2[bot]")
    assert not met_by_signing_app(_line(f"@{_APP}"), _HOLDERS, "nikd10x")


def test_an_app_that_does_not_hold_the_gate_never_meets_it() -> None:
    assert not met_by_signing_app(_line("@other-app[bot]"), _HOLDERS, "other-app[bot]")
    assert not met_by_signing_app(_line("@other-app[bot]"), _HOLDERS, "")


def test_a_person_or_a_team_line_is_never_met_by_a_sign() -> None:
    assert not met_by_signing_app(
        _line("@mandate-test"), frozenset({"mandate-test"}), "mandate-test"
    )
    team = _line("@drivestream-lab/platform-engineer")
    assert not met_by_signing_app(team, frozenset({"platform-engineer"}), "")
