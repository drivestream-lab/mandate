"""Escalation: what a person is asked when the walk cannot go on by itself.

Mandate states the facts and offers only the actions it can carry out from the item's state; an
agent writes the recommendation, with why the chosen option and why not the others. The person
picks an option, or writes their own decision, on a card on the item's issue. Nothing here names a
node, skill or outcome of the pin: the nodes offered are the ones this item has visited.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum

from src.engine.lane.turn_rules import CUSTOM_ANSWER, TeammateAnswer

ESCALATION_QUESTION = "how-to-go-on"
RERUN = "rerun"
CANCEL = "cancel"
BACK_PREFIX = "back-"
MAX_BACK_OPTIONS = 2
"""Earlier steps offered to go back to: the latest ones the item visited."""


class EscalationActionType(StrEnum):
    RERUN = "rerun"
    BACK = "back"
    DECIDE = "decide"
    CANCEL = "cancel"


@dataclass(frozen=True)
class EscalationOption:
    id: str
    label: str


@dataclass(frozen=True)
class EscalationChoice:
    action: EscalationActionType
    node: str | None = None
    words: str | None = None


def escalation_options(node: str, visited: Iterable[str]) -> tuple[EscalationOption, ...]:
    """The actions Mandate can carry out for an item waiting at `node`: run it again from its
    checkpoint, go back to a step it visited before, take a person's own decision as the step's
    input, or cancel. `visited` is the nodes in the order the item first reached them."""
    earlier = [n for n in dict.fromkeys(visited) if n != node][-MAX_BACK_OPTIONS:]
    options = [
        EscalationOption(RERUN, f"Run {node} again, from what is committed on the branch"),
        *(
            EscalationOption(
                f"{BACK_PREFIX}{n}", f"Go back to {n} and walk on from there with the papers so far"
            )
            for n in reversed(earlier)
        ),
        EscalationOption(CANCEL, "Cancel the initiative; its branch and papers stay as the record"),
    ]
    return tuple(options)


def own_words_option(node: str) -> EscalationOption:
    return EscalationOption(
        CUSTOM_ANSWER, f"Your own decision, written in the box: it goes to {node} as its input"
    )


def escalation_prompt(
    initiative: str,
    node: str,
    reason: str,
    recent: Iterable[str],
    options: Iterable[EscalationOption],
    recommendation: TeammateAnswer | None,
    recommender: str | None,
) -> str:
    """The card's text: what happened, where things stand, the options and the recommendation
    (the agent's words, verbatim)."""
    lines = [
        f"**What happened:** {initiative} cannot go on at {node} by itself: {reason}",
        "",
        "**Where things stand** (latest moves):",
        *(f"- {move}" for move in recent),
        "",
        "**Options:**",
        *(f"- **{o.id}**: {o.label}" for o in options),
    ]
    if recommendation is None:
        lines += ["", "No recommendation: the teammate asked gave none Mandate could use."]
    else:
        lines += [
            "",
            f"**Recommended by {recommender}: {recommendation.option}.**",
            f"Why: {recommendation.why}",
        ]
        if recommendation.why_not:
            why_not = "; ".join(f"{k}: {v}" for k, v in recommendation.why_not.items())
            lines.append(f"Why not the others: {why_not}")
        if recommendation.text:
            lines.append(f"In their words: {recommendation.text}")
    lines += ["", "Pick an option, or write your own decision. The walk goes on when you answer."]
    return "\n".join(lines)


def escalation_choice(
    option_ids: Iterable[str], other_text: str | None, offered: Mapping[str, EscalationOption]
) -> EscalationChoice | None:
    """What the person chose on the card, or None when the answer names nothing offered."""
    chosen = next(iter(option_ids), None)
    if chosen == CUSTOM_ANSWER:
        words = (other_text or "").strip()
        return EscalationChoice(EscalationActionType.DECIDE, words=words) if words else None
    if chosen is None or chosen not in offered:
        return None
    if chosen == RERUN:
        return EscalationChoice(EscalationActionType.RERUN)
    if chosen == CANCEL:
        return EscalationChoice(EscalationActionType.CANCEL)
    if chosen.startswith(BACK_PREFIX):
        return EscalationChoice(EscalationActionType.BACK, node=chosen.removeprefix(BACK_PREFIX))
    return None
