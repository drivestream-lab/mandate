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
from datetime import datetime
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


def comment_of_this_turn(
    comments: Sequence[PaperclipComment], asker: str, turn_started_at: datetime | None
) -> PaperclipComment | None:
    """The asker's last comment posted in the turn that just ended: one created at or after that
    run began. A comment from an earlier turn (a question already answered) is never read again,
    and neither is one with no time; None when the turn posted nothing."""
    if turn_started_at is None:
        return None
    new = [
        c
        for c in comments
        if c.author_agent_id == asker
        and c.created_at is not None
        and c.created_at >= turn_started_at
    ]
    return max(new, key=lambda c: c.created_at or turn_started_at, default=None)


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
    """A teammate's answer: its choice, whether it agrees with the asker's recommendation, why
    this option, and why not each of the others."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    option: str
    why: str
    text: str = ""
    agrees_with_recommendation: bool | None = None
    why_not: dict[str, str] = {}
    for_person: bool = False
    """The teammate judged this a person's decision: `option` is its recommendation, not a
    choice, and Mandate takes the question to a person."""


def parse_answer(raw: str | None) -> TeammateAnswer | str:
    """The teammate's answer document, or why it is not one. Only its form is checked: Mandate
    judges none of its reasons."""
    if not raw:
        return "the teammate left no answer document"
    match = re.search(r"\{.*\}", raw, re.DOTALL)
    try:
        loaded = json.loads(match.group(0) if match else raw)
        return TeammateAnswer.model_validate(loaded)
    except (ValueError, TypeError):
        return "the answer is not the JSON object the persona describes"


def answer_summary(by: str, answer: TeammateAnswer) -> str:
    """The card's response text: the teammate's own words, verbatim, with who gave them."""
    stated = answer.agrees_with_recommendation
    stance = (
        ""
        if stated is None
        else (
            " (agrees with the recommendation)"
            if stated
            else " (disagrees with the recommendation)"
        )
    )
    lines = [f"{by}: {answer.option}{stance}. Why: {answer.why}"]
    lines += [f"Why not {o}: {reason}" for o, reason in sorted(answer.why_not.items())]
    return "\n".join(lines)[:4000]


def takes_own_words(card: PaperclipCard | None) -> bool:
    """Whether the card's first question offers an own-words option."""
    questions = card.payload.questions if card and card.payload else ()
    return bool(questions) and any(
        "custom" in o.id or o.id == CUSTOM_ANSWER for o in questions[0].options
    )


def option_ids(card: PaperclipCard | None) -> tuple[str, ...]:
    """The ids of the card's first question's options, without the own-words option."""
    questions = card.payload.questions if card and card.payload else ()
    if not questions:
        return ()
    return tuple(
        o.id for o in questions[0].options if "custom" not in o.id and o.id != CUSTOM_ANSWER
    )


def card_response(
    card: PaperclipCard, answer: TeammateAnswer, summary: str
) -> CardResponseRequest | str:
    """The card's response for this answer: a named option of the card's (first) question, or the
    teammate's own words where the card takes them. Anything else is refused by name."""
    questions = card.payload.questions if card.payload else ()
    if not questions:
        return "the card holds no question to answer"
    question = questions[0]
    ids = {o.id for o in question.options}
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


_RECOMMENDATION = re.compile(r"Recommendation\W+([A-Za-z0-9][\w-]*)")


def recommended_option(
    card: PaperclipCard | None, comments: Sequence[PaperclipComment], asker: str
) -> str | None:
    """The option the skill recommends for this question, as the asker wrote it: from the card's
    prompt, else the asker's latest comment (`**Recommendation:** A`). On a card it must be one
    of the card's options; None when no recommendation can be read."""
    ids = option_ids(card)
    texts: list[str] = []
    questions = card.payload.questions if card and card.payload else ()
    if questions:
        texts.append(questions[0].prompt)
    own = [c for c in comments if c.author_agent_id == asker]
    own.sort(key=lambda c: (c.created_at is None, c.created_at), reverse=True)
    texts += [c.body for c in own]
    for text in texts:
        found = _RECOMMENDATION.search(text)
        if found and (not ids or found.group(1) in ids):
            return found.group(1)
    return None
