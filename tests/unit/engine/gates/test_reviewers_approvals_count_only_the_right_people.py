"""Who counts for a blocking line: the latest counted review of each person on this head, a
member of the owner, never an author; thresholds count distinct deciders; an identity that
cannot be resolved fails closed."""

import pytest

from src.engine.gates.reviewers_rules import (
    approving_people,
    author_set,
    decisions_to_record,
    missing_approvals,
)
from src.models.reviewers_models import (
    Account,
    Authorship,
    AuthorSet,
    CommitFact,
    ReviewerEntry,
    ReviewerModeType,
    TeamMembers,
)
from src.models.signoff_models import ReviewerKindType, ReviewStateType
from tests.unit.engine.gates.reviewers_support import HEAD, OLD_HEAD, review

_CHANGES = ReviewStateType.CHANGES_REQUESTED
_NO_AUTHORS = AuthorSet(account_ids=frozenset(), agent_ids=frozenset())


def _line(threshold: int | None = None, owner: str = "@drivestream-lab/pe") -> ReviewerEntry:
    return ReviewerEntry(
        line=1, path="docs/", owner=owner, mode=ReviewerModeType.BLOCKING, threshold=threshold
    )


def _team(*members: int) -> TeamMembers:
    return TeamMembers(team_id=1, slug="pe", member_ids=frozenset(members))


@pytest.mark.req("REQ-121")
def test_an_approval_of_an_older_head_or_a_later_change_request_does_not_count() -> None:
    assert approving_people([review(1, 7, commit=OLD_HEAD)], HEAD) == frozenset()
    assert approving_people([review(1, 7), review(2, 7, _CHANGES, OLD_HEAD)], HEAD) == frozenset()
    assert approving_people([review(1, 7, _CHANGES), review(2, 7)], HEAD) == {7}


@pytest.mark.req("REQ-121")
def test_a_comment_does_not_cancel_an_approval_and_a_dismissal_does() -> None:
    assert approving_people([review(1, 7), review(2, 7, ReviewStateType.COMMENTED)], HEAD) == {7}
    assert approving_people([review(1, 7), review(2, 7, ReviewStateType.DISMISSED)], HEAD) == set()
    assert approving_people([review(1, 7, ReviewStateType.PENDING)], HEAD) == set()
    assert approving_people([review(1, 7, kind=ReviewerKindType.BOT)], HEAD) == set()


@pytest.mark.req("REQ-121")
def test_review_order_is_the_review_id_not_the_list_order() -> None:
    assert approving_people([review(2, 7), review(1, 7, _CHANGES)], HEAD) == {7}


@pytest.mark.req("REQ-121")
def test_a_member_satisfies_the_line_and_a_stranger_does_not() -> None:
    assert (
        missing_approvals(_line(), _team(7), None, frozenset({7}), frozenset(), _NO_AUTHORS) is None
    )
    assert missing_approvals(_line(), _team(7), None, frozenset({8}), frozenset(), _NO_AUTHORS)


@pytest.mark.req("REQ-121")
def test_the_threshold_counts_distinct_people() -> None:
    team = _team(7, 8, 9)
    assert missing_approvals(_line(2), team, None, frozenset({7}), frozenset(), _NO_AUTHORS)
    assert (
        missing_approvals(_line(2), team, None, frozenset({7, 8}), frozenset(), _NO_AUTHORS) is None
    )


@pytest.mark.req("REQ-121")
def test_an_author_who_is_a_team_member_never_decides() -> None:
    authors = AuthorSet(account_ids=frozenset({7}), agent_ids=frozenset())
    assert missing_approvals(_line(), _team(7), None, frozenset({7}), frozenset(), authors)


@pytest.mark.req("REQ-121")
def test_an_unresolvable_team_fails_the_line() -> None:
    assert missing_approvals(_line(), None, None, frozenset({7}), frozenset(), _NO_AUTHORS)


@pytest.mark.req("REQ-121")
def test_a_login_owner_is_satisfied_by_that_account_only() -> None:
    line = _line(owner="@alice")
    assert (
        missing_approvals(line, None, 7, frozenset({7}), frozenset({"agent"}), _NO_AUTHORS) is None
    )
    assert missing_approvals(line, None, None, frozenset({7}), frozenset({"agent"}), _NO_AUTHORS)


@pytest.mark.req("REQ-121")
def test_a_team_member_and_an_agent_are_distinct_deciders_and_each_counts_once() -> None:
    both = missing_approvals(
        _line(2), _team(7), None, frozenset({7}), frozenset({"agent"}), _NO_AUTHORS
    )
    assert both is None
    twice = missing_approvals(
        _line(2), _team(7), None, frozenset({7}), frozenset({"agent"}), _NO_AUTHORS
    )
    assert twice is None
    assert missing_approvals(
        _line(2), _team(), None, frozenset(), frozenset({"agent"}), _NO_AUTHORS
    )


@pytest.mark.req("REQ-121")
def test_an_agent_that_produced_the_change_does_not_decide_it() -> None:
    authors = AuthorSet(account_ids=frozenset(), agent_ids=frozenset({"agent"}))
    assert missing_approvals(_line(), _team(), None, frozenset(), frozenset({"agent"}), authors)


def _commit(author: Account | None, committer: Account | None, message: str = "m") -> CommitFact:
    return CommitFact(
        author=author,
        committer=committer,
        author_is_app=author is None and message == "app",
        committer_is_app=committer is None and message == "app",
        message=message,
    )


@pytest.mark.req("REQ-121")
def test_the_author_set_holds_the_opener_commit_people_trailers_and_producers() -> None:
    mail = "Co-authored-by: Pat <42+pat@users.noreply.github.com>"
    found = author_set(
        Authorship(
            opener=Account(account_id=1, login="o"),
            commits=(
                _commit(Account(account_id=2, login="a"), Account(account_id=3, login="c"), mail),
            ),
            complete=True,
        ),
        frozenset({"agent"}),
    )
    assert found.account_ids == {1, 2, 3, 42} and found.agent_ids == {"agent"}
    assert found.unresolved is None


@pytest.mark.req("REQ-121")
@pytest.mark.parametrize(
    "authorship",
    [
        Authorship(opener=None, commits=(), complete=True),
        Authorship(opener=Account(account_id=1, login="o"), commits=(), complete=False),
        Authorship(
            opener=Account(account_id=1, login="o"),
            commits=(_commit(None, None, "x"),),
            complete=True,
        ),
        Authorship(
            opener=Account(account_id=1, login="o"),
            commits=(_commit(None, None, "Co-authored-by: A <a@example.com>"),),
            complete=True,
        ),
    ],
)
def test_an_identity_that_cannot_be_resolved_is_named(authorship: Authorship) -> None:
    assert author_set(authorship, frozenset()).unresolved is not None


@pytest.mark.req("REQ-121")
def test_app_carriers_are_not_authors_and_not_unresolved() -> None:
    found = author_set(
        Authorship(
            opener=None, opener_is_app=True, commits=(_commit(None, None, "app"),), complete=True
        ),
        frozenset(),
    )
    assert found.unresolved is None and found.account_ids == frozenset()


@pytest.mark.req("REQ-121")
def test_only_reviews_after_the_last_recorded_one_are_recorded_so_a_withdrawal_stands() -> None:
    reviews = [review(1, 7, _CHANGES), review(2, 7), review(3, 8, _CHANGES)]
    assert [(r.review_id, c) for r, c in decisions_to_record(reviews, {})] == [
        (1, "no"),
        (2, "approve"),
        (3, "no"),
    ]
    assert [(r.review_id, c) for r, c in decisions_to_record(reviews, {7: 2})] == [(3, "no")]
    assert decisions_to_record([review(1, 7, ReviewStateType.COMMENTED)], {}) == ()


@pytest.mark.req("REQ-121")
def test_unreadable_membership_counts_no_person_but_a_bound_agent_still_counts() -> None:
    cause = "GitHub answered 404 for /orgs/o/teams/pe"
    satisfied = missing_approvals(
        _line(), None, None, frozenset({7}), frozenset({"agent"}), _NO_AUTHORS, cause
    )
    assert satisfied is None


@pytest.mark.req("REQ-121")
def test_unreadable_membership_and_no_agent_fails_naming_the_cause() -> None:
    cause = "GitHub answered 404 for /orgs/o/teams/pe"
    reason = missing_approvals(_line(), None, None, frozenset({7}), frozenset(), _NO_AUTHORS, cause)
    assert reason is not None and "404" in reason and "no person counts" in reason
