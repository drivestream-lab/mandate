"""A step is a conversation (W2-T3 to T5): an ended turn is read from the thread, and a teammate's
answer becomes the card's response only when it is one of the card's options."""

from datetime import UTC, datetime, timedelta

import pytest

from src.engine.lane.turn_rules import (
    TurnKindType,
    answer_summary,
    asker_recommendation,
    card_response,
    option_ids,
    parse_answer,
    question_text,
    read_turn,
)
from src.models.paperclip_models import PaperclipCard, PaperclipComment

pytestmark = pytest.mark.req("REQ-23")

_T0 = datetime(2026, 12, 4, tzinfo=UTC)


def _card(policy: str = "not_creator", status: str = "pending", by: str = "asker") -> PaperclipCard:
    return PaperclipCard.model_validate(
        {
            "id": "c1", "kind": "ask_user_questions", "status": status,
            "requestedResolverPolicy": policy, "title": "Q1 of 2: shape", "createdByAgentId": by,
            "payload": {"questions": [{"id": "shape", "prompt": "Which shape?", "options": [
                {"id": "A", "label": "A: GET /items?q="}, {"id": "B", "label": "B: /items/search"},
                {"id": "paperclip_custom_answer", "label": "Your own words"},
            ]}]},
        }
    )  # fmt: skip


def _comment(body: str, by: str = "asker", seconds: int = 0) -> PaperclipComment:
    return PaperclipComment(
        id=f"m{seconds}", issue_id="i", body=body, author_agent_id=by,
        created_at=_T0 + timedelta(seconds=seconds),
    )  # fmt: skip


def test_a_pending_not_creator_card_is_a_question_a_teammate_may_answer() -> None:
    reading = read_turn([_card()], [], "asker")
    assert reading.kind is TurnKindType.QUESTION_CARD and reading.card is not None


def test_a_human_only_card_is_sent_back_and_others_cards_are_not_the_askers() -> None:
    assert read_turn([_card("human_only")], [], "asker").kind is TurnKindType.HUMAN_ONLY_CARD
    assert read_turn([_card(by="someone")], [], "asker").kind is TurnKindType.OTHER
    assert read_turn([_card(status="answered")], [], "asker").kind is TurnKindType.OTHER


def test_a_question_in_a_comment_counts_only_with_the_question_heading() -> None:
    asked = [
        _comment("progress", seconds=1),
        _comment("## Q1 of 2 — Which shape?\nA or B", seconds=2),
    ]
    assert read_turn([], asked, "asker").kind is TurnKindType.QUESTION_COMMENT
    assert read_turn([], [_comment("Outline written.")], "asker").kind is TurnKindType.OTHER


def test_the_teammate_sees_the_cards_options_and_the_askers_message() -> None:
    comments = [_comment("## Q1 of 2 — Which shape?\nfull body", seconds=3)]
    text = question_text(read_turn([_card()], comments, "asker"), comments, "asker")
    assert "option `A`: A: GET /items?q=" in text and "full body" in text


def test_only_one_of_the_cards_options_or_own_words_answers_the_card() -> None:
    answer = parse_answer('{"option": "A", "why": "the brief keeps /items"}')
    assert not isinstance(answer, str)
    response = card_response(_card(), answer, answer_summary("T", answer, "A"))
    assert not isinstance(response, str)
    assert response.answers[0].question_id == "shape" and response.answers[0].option_ids == ("A",)
    assert (
        response.summary_markdown is not None
        and "Why: the brief keeps /items" in response.summary_markdown
    )
    own = parse_answer('{"option": "other", "text": "prefix match", "why": "short names"}')
    assert not isinstance(own, str)
    custom = card_response(_card(), own, answer_summary("x", own, None))
    assert not isinstance(custom, str) and custom.answers[0].other_text == "prefix match"
    wrong = parse_answer('{"option": "Z", "why": "w"}')
    assert not isinstance(wrong, str)
    assert "not one of the card's options" in str(card_response(_card(), wrong, "x"))


def test_the_recommendation_is_read_and_every_other_option_needs_a_why_not() -> None:
    comments = [_comment("## Q1 of 2 — shape\n**Recommendation:** B\n**Why:** names", seconds=4)]
    reading = read_turn([_card()], comments, "asker")
    assert asker_recommendation(reading, comments, "asker") == "B"
    assert option_ids(_card()) == ("A", "B")
    partial = parse_answer('{"option": "A", "why": "fits", "why_not": {}}', ("A", "B"))
    assert partial == "the answer gives no why_not for B"
    full = parse_answer(
        '{"option": "A", "agrees_with_recommendation": false, "why": "fits",'
        ' "why_not": {"B": "a new endpoint adds surface"}}',
        ("A", "B"),
    )
    assert not isinstance(full, str)
    text = answer_summary("T", full, "B")
    assert text.startswith("T: A (differs from the recommended B). Why: fits")
    assert "Why not B: a new endpoint adds surface" in text


def test_an_unusable_answer_is_refused_by_name() -> None:
    assert parse_answer(None) == "the teammate left no answer document"
    assert "not a JSON object" in str(parse_answer("B, obviously"))
    assert parse_answer('{"option": "B", "why": " "}') == "the answer gives no why"
