"""By policy, Mandate answers a question with the recommendation the skill wrote in it: read
from the card's prompt, else the asker's comment, and only ever one of the card's options."""

from src.engine.lane.turn_rules import recommended_option
from src.models.paperclip_models import PaperclipCard, PaperclipComment


def _card(prompt: str, ids: tuple[str, ...] = ("A", "B", "C")) -> PaperclipCard:
    return PaperclipCard.model_validate(
        {
            "id": "c1", "kind": "ask_user_questions", "status": "pending",
            "payload": {"questions": [
                {"id": "q1", "prompt": prompt, "options": [{"id": i, "label": i} for i in ids]}
            ]},
        }
    )  # fmt: skip


def _comment(body: str, author: str = "asker") -> PaperclipComment:
    return PaperclipComment.model_validate(
        {"id": "m1", "issueId": "i1", "body": body, "authorAgentId": author}
    )


def test_the_card_prompt_names_the_recommendation() -> None:
    card = _card("Which shape? Recommendation: B, because it keeps storage as is.")
    assert recommended_option(card, [], "asker") == "B"


def test_the_question_comment_names_it_when_the_card_does_not() -> None:
    card = _card("Which shape?")
    comments = [_comment("## Q1\n\n**Recommendation:** C\n\nWhy: smallest change")]
    assert recommended_option(card, comments, "asker") == "C"


def test_a_recommendation_that_is_not_an_option_or_from_someone_else_is_not_read() -> None:
    assert recommended_option(_card("Recommendation: Z"), [], "asker") is None
    other = [_comment("**Recommendation:** A", author="someone-else")]
    assert recommended_option(_card("Which shape?"), other, "asker") is None
