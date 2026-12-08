"""Step 0 of the sign, the interrupted-sign rule, epochs, once-keys and dismissal as final
(design w2-r6b-gate-wiring 3.4 and 3.7), from plain values: the live races these guard cannot be
produced on demand, so the pure rules are tested directly."""

from datetime import UTC, datetime, timedelta

import pytest

from src.engine.gates.gate_sign_rules import (
    drop_commit_failure,
    hand_dismissed_review,
    advance_key,
    anchor_for,
    body_digest,
    closed_refusal,
    current_epoch,
    decision_refusals,
    dismissed_signed_review,
    resume_claim_key,
    resume_point,
    scan_problems,
    scan_since,
    sign_entry_of,
    sign_resume_action,
    signing_key,
    startup_permission_problems,
)
from src.models.gate_sign_models import (
    GateDecision,
    GateStep,
    GateStepType,
    ResumeType,
    SignActionType,
)
from src.models.merge_gate_models import PushScan, TimelineEvent
from src.models.signoff_models import PullReview, ReviewerKindType, ReviewStateType
from tests.unit.engine.gates.merge_gate_support import GATE_APP, H, H_PRIME

pytestmark = pytest.mark.req("REQ-63")

T0 = datetime(2026, 12, 8, 9, 0, tzinfo=UTC)
OTHER = "3" * 40


def at(seconds: int) -> datetime:
    return T0 + timedelta(seconds=seconds)


def step(kind: GateStepType, head: str = H_PRIME, epoch: int = 0, **more: object) -> GateStep:
    fields: dict[str, object] = {
        "repo": "r",
        "pull_request": 5,
        "gate": "prd",
        "step": kind,
        "head": head,
        "epoch": epoch,
        "once_key": None,
        "anchor_id": 10,
        "anchor_at": at(10),
    }
    fields.update(more)
    return GateStep.model_validate(fields)


def event(event_id: int, kind: str, seconds: int) -> TimelineEvent:
    return TimelineEvent(event_id=event_id, kind=kind, created_at=at(seconds))


def review(
    review_id: int, state: ReviewStateType, body: str = "b", who: str = GATE_APP
) -> PullReview:
    return PullReview(
        review_id=review_id,
        reviewer=who,
        reviewer_kind=ReviewerKindType.BOT,
        state=state,
        commit_id=H_PRIME,
        body=body,
        submitted_at=at(review_id),
        edited=False,
    )


def test_nothing_recorded_or_an_advance_last_is_a_fresh_sign() -> None:
    assert resume_point([], H, [], True).kind is ResumeType.FRESH
    done = [step(GateStepType.SIGNING), step(GateStepType.RESTARTED, once_key="k")]
    assert resume_point(done, H, [], True).kind is ResumeType.FRESH


def test_a_recorded_step_on_the_same_head_with_a_quiet_timeline_goes_on_after_it() -> None:
    steps = [step(GateStepType.DROP_COMMITTED), step(GateStepType.SIGNING)]
    point = resume_point(steps, H_PRIME, [event(9, "labeled", 5)], True)
    assert point.kind is ResumeType.CONTINUE and point.after is GateStepType.SIGNING


@pytest.mark.parametrize(
    ("head", "events", "complete", "named"),
    [
        (OTHER, [], True, "not the recorded"),
        (H_PRIME, [event(11, "head_ref_force_pushed", 20)], True, "head_ref_force_pushed"),
        (H_PRIME, [event(12, "a_new_kind", 20)], True, "does not know"),
        (H_PRIME, [], False, "not read to its end"),
    ],
)
def test_a_moved_head_a_push_event_an_unknown_kind_or_a_short_timeline_restarts_at_step_one(
    head: str, events: list[TimelineEvent], complete: bool, named: str
) -> None:
    point = resume_point([step(GateStepType.SIGNING)], head, events, complete)
    assert point.kind is ResumeType.RESTART and named in point.reason


def test_an_event_is_after_the_anchor_by_id_or_by_github_time() -> None:
    old = event(5, "labeled", 1)
    by_id = event(11, "labeled", 5)
    by_time = event(8, "labeled", 30)  # a lower id with a later GitHub time still counts
    assert scan_since([old, by_id, by_time], 10, at(10)) == (by_id, by_time)
    assert scan_since([old], 10, None) == ()


def test_a_push_class_event_is_named_and_a_known_benign_kind_is_not() -> None:
    assert scan_problems(PushScan(events=(event(1, "commented", 1),), complete=True)) == ()
    assert scan_problems(PushScan(events=(event(1, "reopened", 1),), complete=True))


def test_an_anchor_is_the_highest_event_before_the_approve_or_the_pull_requests_creation() -> None:
    events = [event(3, "labeled", 3), event(7, "commented", 7), event(9, "reviewed", 20)]
    assert anchor_for(events, at(0), at(10)) == (7, at(7))
    assert anchor_for(events, at(0), None) == (9, at(20))
    assert anchor_for([], at(0), at(10)) == (0, at(0))


def test_the_epoch_counts_advances_and_each_advance_has_its_own_key_per_epoch() -> None:
    steps = [
        step(GateStepType.SIGNING),
        step(GateStepType.APPROVE_RETRACTED, once_key="a"),
        step(GateStepType.RESTARTED, epoch=1, once_key="b"),
        step(GateStepType.EVALUATED),
    ]
    assert current_epoch(steps) == 2
    assert advance_key("r", 5, "prd", 0) != advance_key("r", 5, "prd", 1)
    assert signing_key("r", 5, "prd", H_PRIME, 0) != signing_key("r", 5, "prd", H_PRIME, 2)
    assert resume_claim_key("r", 5, "prd", H_PRIME, 0, 1) != resume_claim_key(
        "r", 5, "prd", H_PRIME, 0, 2
    )


def test_a_head_a_dismissal_or_an_abandoned_sign_closed_is_never_signed_again() -> None:
    dismissed = [step(GateStepType.SIGNED, review_id=3), step(GateStepType.APPROVE_DISMISSED)]
    assert closed_refusal(dismissed, H_PRIME) is not None
    assert closed_refusal(dismissed, OTHER) is None  # a new head is signed
    assert closed_refusal([step(GateStepType.SIGN_ABANDONED)], H_PRIME) is not None
    retracted = [step(GateStepType.APPROVE_RETRACTED, once_key="k")]
    assert closed_refusal(retracted, H_PRIME) is None  # Mandate's own take-back may be signed again


def test_an_interrupted_sign_adopts_one_matching_approve_and_posts_when_there_is_none() -> None:
    body = "attestation: x"
    digest = body_digest(body)
    assert sign_resume_action([], GATE_APP, H_PRIME, digest).kind is SignActionType.POST
    adopt = sign_resume_action(
        [review(4, ReviewStateType.APPROVED, body)], GATE_APP, H_PRIME, digest
    )
    assert adopt.kind is SignActionType.ADOPT and adopt.review_id == 4
    stranger = review(5, ReviewStateType.APPROVED, "other", who="someone")
    assert sign_resume_action([stranger], GATE_APP, H_PRIME, digest).kind is SignActionType.POST


def test_a_differing_several_or_dismissed_review_of_the_gate_app_abandons_the_sign() -> None:
    body = "attestation: x"
    digest = body_digest(body)
    same = review(4, ReviewStateType.APPROVED, body)
    for reviews in (
        [review(4, ReviewStateType.APPROVED, "different")],
        [same, review(5, ReviewStateType.APPROVED, body)],
        [same, review(6, ReviewStateType.APPROVED, "different")],
        [review(4, ReviewStateType.DISMISSED, body)],
    ):
        assert sign_resume_action(reviews, GATE_APP, H_PRIME, digest).kind is SignActionType.ABANDON


def test_the_sign_entry_is_current_until_an_advance_comes_after_it() -> None:
    signed = step(GateStepType.SIGNED, review_id=7)
    entry = sign_entry_of([signed])
    assert entry is not None and entry.review_id == 7 and entry.current
    later = [signed, step(GateStepType.RESTARTED, once_key="k")]
    again = sign_entry_of(later)
    assert again is not None and not again.current
    assert sign_entry_of([step(GateStepType.SIGNING)]) is None


def test_only_the_current_signed_review_that_github_shows_dismissed_is_a_dismissal() -> None:
    steps = [step(GateStepType.SIGNED, review_id=7)]
    assert dismissed_signed_review(steps, [review(7, ReviewStateType.DISMISSED)]) == 7
    assert dismissed_signed_review(steps, [review(7, ReviewStateType.APPROVED)]) is None
    old = steps + [step(GateStepType.RESTARTED, once_key="k")]
    assert dismissed_signed_review(old, [review(7, ReviewStateType.DISMISSED)]) is None


def test_the_decision_must_be_the_deciders_approve_of_this_head_with_what_it_was_shown() -> None:
    good = GateDecision(
        head=H, approve=True, superseded_id="INIT-3", drop=("a",), accepted_risks=()
    )
    assert decision_refusals(good, H, "INIT-3", ("a",)) == ()
    assert decision_refusals(None, H, None, ()) != ()
    assert len(decision_refusals(good.model_copy(update={"head": OTHER}), H, "INIT-3", ("a",))) == 1
    assert (
        len(decision_refusals(good.model_copy(update={"approve": False}), H, "INIT-3", ("a",))) == 1
    )
    assert len(decision_refusals(good, H, "INIT-4", ("a",))) == 1
    assert len(decision_refusals(good, H, "INIT-3", ("b",))) == 1


def test_a_configured_app_that_lacks_a_permission_stops_the_start_and_an_unreadable_one_too() -> (
    None
):
    assert startup_permission_problems(None, None, ()) == ()
    problems = startup_permission_problems({}, None, ())
    assert problems and all(p.startswith("the forge App") for p in problems)
    gate_problems = startup_permission_problems(None, {}, ())
    assert gate_problems and all(p.startswith("the gate App") for p in gate_problems)
    assert startup_permission_problems(None, None, ("gate",)) == (
        "the gate App's permissions cannot be read",
    )


def test_a_stale_dismissal_after_a_push_is_a_restart_and_a_hand_dismissal_without_one_closes_the_head() -> (
    None
):
    steps = [step(GateStepType.SIGNED, review_id=7)]
    dismissed = [review(7, ReviewStateType.DISMISSED)]
    # GitHub dismissed the Approve because the head moved: the resume point is a restart, so it
    # is not read as a person's dismissal.
    pushed = resume_point(steps, OTHER, [], True)
    assert pushed.kind is ResumeType.RESTART
    assert hand_dismissed_review(pushed, steps, dismissed) is None
    # The same push event with the head back on H' (a returned head) is a restart too.
    returned = resume_point(steps, H_PRIME, [event(11, "head_ref_force_pushed", 20)], True)
    assert returned.kind is ResumeType.RESTART
    assert hand_dismissed_review(returned, steps, dismissed) is None
    # A dismissal with the head unmoved and a quiet timeline is a person's: final.
    quiet = resume_point(steps, H_PRIME, [], True)
    assert quiet.kind is ResumeType.CONTINUE
    assert hand_dismissed_review(quiet, steps, dismissed) == 7
    assert hand_dismissed_review(quiet, steps, [review(7, ReviewStateType.APPROVED)]) is None


def test_a_drop_commit_that_github_refuses_signs_nothing_and_says_why() -> None:
    moved = drop_commit_failure(422, "GitHub answered 422 for the ref")
    assert "head moved" in moved and "422" in moved
    other = drop_commit_failure(500, "boom")
    assert "head moved" not in other and "could not be committed" in other
    assert "could not be committed" in drop_commit_failure(None, "unreadable")
