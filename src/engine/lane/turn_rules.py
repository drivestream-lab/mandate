"""Reading an agent's turn on a step's thread, and its teammate's answer (W2-T3 to T5). Pure.

A step is a conversation: the agent may end a turn with a question for the decision's owner and
wait. The turn is read from the thread, never from prose alone: a pending question card the agent
opened (a `not_creator` card a teammate may answer, or a human-only one it should not have used),
or, failing that, a comment that carries the question message's heading. Anything else is not a
question and is left to the step's own end. A teammate's answer is a small JSON object, checked
against the card's own options before Mandate answers the card with it.
"""

import json
import re
from collections.abc import Sequence
from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from src.models.paperclip_models import (
    CardAnswer,
    CardResponseRequest,
    PaperclipCard,
    PaperclipComment,
)

QUESTION_CARD_KIND = "ask_user_questions"
PENDING = "pending"
HUMAN_ONLY = "human_only"
CUSTOM_ANSWER = "other"
"""The option a teammate names to answer in its own words."""
_QUESTION_HEADING = re.compile(r"^\s{0,3}#{1,4}\s*Q\d+\b", re.MULTILINE)
MAX_QUESTION_CHARS = 6_000


class TurnKindType(StrEnum):
    QUESTION_CARD = "question-card"
    """A pending card a teammate may answer."""
    HUMAN_ONLY_CARD = "human-only-card"
    """A pending card only a person may answer: the agent used the wrong tool."""
    QUESTION_COMMENT = "question-comment"
    """A question asked in a comment with no card."""
    OTHER = "other"


class TurnReading(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: TurnKindType
    card: PaperclipCard | None = None
    comment: PaperclipComment | None = None


def read_turn(
    cards: Sequence[PaperclipCard], comments: Sequence[PaperclipComment], asker: str
) -> TurnReading:
    """What the asker's turn left on the thread."""
    pending = [
        card
        for card in cards
        if card.status == PENDING
        and card.kind == QUESTION_CARD_KIND
        and card.created_by_agent_id == asker
    ]
    for card in pending:
        if card.requested_resolver_policy != HUMAN_ONLY:
            return TurnReading(kind=TurnKindType.QUESTION_CARD, card=card)
    if pending:
        return TurnReading(kind=TurnKindType.HUMAN_ONLY_CARD, card=pending[0])
    own = [c for c in comments if c.author_agent_id == asker]
    last = max(own, key=lambda c: (c.created_at is None, c.created_at), default=None)
    if last is not None and _QUESTION_HEADING.search(last.body):
        return TurnReading(kind=TurnKindType.QUESTION_COMMENT, comment=last)
    return TurnReading(kind=TurnKindType.OTHER)


def question_text(reading: TurnReading, comments: Sequence[PaperclipComment], asker: str) -> str:
    """The question as the teammate is shown it: the card's title, prompt and options, and the
    asker's latest comment (the full question message), capped."""
    parts: list[str] = []
    card = reading.card
    if card is not None:
        parts.append(f"Card: {card.title or ''}".strip())
        if card.summary:
            parts.append(card.summary)
        for question in card.payload.questions if card.payload else ():
            parts.append(f"Question `{question.id}`: {question.prompt}")
            parts.extend(f"- option `{o.id}`: {o.label}" for o in question.options)
    own = [c for c in comments if c.author_agent_id == asker]
    last = max(own, key=lambda c: (c.created_at is None, c.created_at), default=None)
    if last is not None:
        parts.append("The asker's question message:\n" + last.body)
    return "\n".join(parts)[:MAX_QUESTION_CHARS]


class TeammateAnswer(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    option: str
    why: str
    text: str = ""


def parse_answer(raw: str | None) -> TeammateAnswer | str:
    """The teammate's answer document, or why it cannot be used."""
    if not raw:
        return "the teammate left no answer document"
    match = re.search(r"\{.*\}", raw, re.DOTALL)
    try:
        loaded = json.loads(match.group(0) if match else raw)
        answer = TeammateAnswer.model_validate(loaded)
    except (ValueError, TypeError):
        return "the answer is not a JSON object with option and why"
    if not answer.why.strip():
        return "the answer gives no why"
    return answer


def card_response(
    card: PaperclipCard, answer: TeammateAnswer, by: str
) -> CardResponseRequest | str:
    """The card's response for this answer: a named option of the card's (first) question, or the
    teammate's own words where the card takes them. Anything else is refused by name."""
    questions = card.payload.questions if card.payload else ()
    if not questions:
        return "the card holds no question to answer"
    question = questions[0]
    ids = {o.id for o in question.options}
    summary = f"{by}: {answer.option}. Why: {answer.why}"[:4000]
    if answer.option in ids:
        return CardResponseRequest(
            answers=(CardAnswer(question_id=question.id, option_ids=(answer.option,)),),
            summary_markdown=summary,
        )
    custom = next((o.id for o in question.options if "custom" in o.id or "other" in o.id), None)
    if answer.option == CUSTOM_ANSWER and answer.text.strip() and custom is not None:
        return CardResponseRequest(
            answers=(
                CardAnswer(question_id=question.id, option_ids=(custom,), other_text=answer.text),
            ),
            summary_markdown=summary,
        )
    return f"option {answer.option} is not one of the card's options {sorted(ids)}"
