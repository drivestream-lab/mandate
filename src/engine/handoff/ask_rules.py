"""The question `ask` opens for an owner, and whom it may go to (HND-05). Pure.

A question goes to its owner as the pin names it: either a decision kind of the contract, whose
owner role's owner-stance persona answers, or a persona that owns or decides (an owner, a lane's
decider). Builders, judges and the coordinator own no decision, so nobody asks them.
"""

from src.engine.pin.pin_routes import PinRouteError
from src.engine.routing.step_rules import decision_owner
from src.models.hiring_models import HiringManifest, StanceType
from src.models.pin_models import Pin

QUESTION_PREFIX = "Question from "
_ANSWERING_STANCES = (StanceType.OWNER, StanceType.DECIDER)


class OwnerRefusedError(ValueError):
    """The named owner is neither a decision kind nor a persona that owns decisions."""


def question_owner(pin: Pin, manifest: HiringManifest, owner: str) -> str:
    """The persona a question to `owner` goes to: a decision kind's owner, or the persona."""
    if owner in pin.contract.decision_kinds:
        try:
            return decision_owner(pin, manifest, owner)
        except PinRouteError as error:
            raise OwnerRefusedError(str(error)) from error
    persona = manifest.personas.get(owner)
    if persona is not None and persona.stance in _ANSWERING_STANCES:
        return owner
    answering = sorted(n for n, p in manifest.personas.items() if p.stance in _ANSWERING_STANCES)
    kinds = sorted(pin.contract.decision_kinds)
    raise OwnerRefusedError(
        f"{owner} owns no decision. Name a decision kind ({', '.join(kinds)}) or an owner "
        f"persona ({', '.join(answering)})."
    )


def question_title(asking_identifier: str, question: str, limit: int = 120) -> str:
    first = question.strip().splitlines()[0] if question.strip() else "question"
    return f"{QUESTION_PREFIX}{asking_identifier}: {first}"[:limit]


def in_initiative(initiative: str, root_title: str) -> bool:
    """Whether a tree's root is the initiative's (Mandate titles a root `<id>: <title>`)."""
    return root_title.startswith(f"{initiative}: ")


def question_body(
    question: str, options: list[str], asker: str, step: str, kind: str | None = None
) -> str:
    lines = [question.strip(), "", f"Asked by {asker} at step {step}, through Mandate's `ask`."]
    if kind is not None:
        lines.append(f"Decision kind: {kind}. The decision is yours as its owner.")
    if options:
        lines.extend(["", "Options:", *(f"- {option}" for option in options)])
    lines.extend(["", "Answer with your decision comment, then finish this issue."])
    return "\n".join(lines)


def block_lines(open_questions: list[tuple[str, str]]) -> list[str]:
    """What the asker does next: block its issue on every question still open, then end the turn.
    Each pair is (issue id, identifier); a step that asked twice waits on both."""
    ids = ", ".join(issue_id for issue_id, _ in open_questions)
    names = ", ".join(identifier for _, identifier in open_questions)
    return [
        f"Block your issue on {names}: set its status to blocked with blockedByIssueIds "
        f"[{ids}] (every question you still wait on), then end the turn. Paperclip wakes you "
        "when the owners finish them; read their decision comments then."
    ]
