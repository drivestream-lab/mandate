"""Pure rules for engineering readiness. No IO, no clock.

The stage is a fold over its recorded events. A question blocks the stage unless the PM confirmed
that it does not; only a PM answers; a claim about what exists needs a citation; the stage finishes
only when nothing blocks, every difference is confirmed and all five outputs are bound to the PRD
version. Mandate compares these facts and judges none of them.
"""

from collections.abc import Collection, Iterable

from src.models.readiness_models import (
    Citation,
    QUESTION_RECORD_FIELDS,
    DifferenceState,
    GroundedClaim,
    OutputType,
    QuestionState,
    ReadinessEvent,
    ReadinessEventType,
    ReadinessMeasures,
    ReadinessState,
)

_QUESTION_EVENTS = frozenset(
    {
        ReadinessEventType.BLOCKING_PROPOSED,
        ReadinessEventType.BLOCKING_CONFIRMED,
        ReadinessEventType.ANSWERED,
    }
)

__all__ = [
    "answer_refusal",
    "citation_refusal",
    "current_round",
    "effective_blocks",
    "finish_blockers",
    "fold_events",
    "lines_refusal",
    "measures",
    "question_format_refusal",
    "round_past_limit",
    "uncited_claims",
]


def uncited_claims(claims: Iterable[GroundedClaim]) -> tuple[str, ...]:
    """The statements that cite nothing: each is refused, never accepted on trust."""
    return tuple(claim.statement for claim in claims if not claim.citations)


def question_format_refusal(contract_fields: Collection[str]) -> str | None:
    """Why the contract's question record is not the one Mandate keeps, or None."""
    if tuple(contract_fields) != QUESTION_RECORD_FIELDS:
        return (
            f"the contract's question record has fields {tuple(contract_fields)}, "
            f"not {QUESTION_RECORD_FIELDS}"
        )
    return None


def answer_refusal(
    resolver: str | None,
    excluded: frozenset[str],
    people: frozenset[str],
    hired_product_managers: frozenset[str],
) -> str | None:
    """None when the resolver is a configured PM person or an agent hired as product manager on
    the programme and is not excluded (the question's raiser, whoever proposed whether it blocks,
    and every agent hired as principal engineer there). Else why the answer does not count."""
    if resolver is None:
        return "the question was not answered by anyone Mandate can identify"
    if resolver in excluded:
        return f"{resolver} raised or proposed on this, or is a principal engineer, so cannot decide it"
    if resolver not in people and resolver not in hired_product_managers:
        return f"{resolver} does not hold the product manager role, so the answer does not count"
    return None


def citation_refusal(citation: Citation, programme_repos: Collection[str]) -> str | None:
    """Why a citation names nowhere in the programme, or None (the commit, path and lines are read
    from the repository by the caller)."""
    if citation.repo not in programme_repos:
        return f"{citation.repo} is not a repo of the programme"
    return None


def lines_refusal(citation: Citation, text: str) -> str | None:
    """Why the cited lines are not within the file, or None."""
    total = len(text.splitlines())
    start, end = citation.start_line, citation.end_line
    if start is not None and end is not None and start > end:
        return f"line {start} is after line {end}"
    if start is not None and start > total:
        return f"{citation.path} has {total} lines, not {start}"
    if end is not None and end > total:
        return f"{citation.path} has {total} lines, not {end}"
    return None


def effective_blocks(question: QuestionState) -> bool:
    """A question blocks until the PM has confirmed that it does not (fail closed)."""
    return question.confirmed_blocking is not False


def current_round(questions: tuple[QuestionState, ...]) -> int:
    """The round a new question falls in: a new round starts once every question so far is answered."""
    if not questions:
        return 1
    latest = max(q.question.round for q in questions)
    answered = all(q.question.answer is not None for q in questions if q.question.round == latest)
    return latest + 1 if answered else latest


def round_past_limit(round_number: int, max_rounds: int) -> bool:
    return round_number > max_rounds


def fold_events(events: Iterable[ReadinessEvent]) -> ReadinessState:
    """The state the events, in order, leave the stage in. Events not for a known subject are ignored."""
    state = ReadinessState()
    questions: dict[str, QuestionState] = {}
    differences: dict[str, DifferenceState] = {}
    for event in events:
        kind = event.type
        if kind is ReadinessEventType.STARTED:
            state = state.model_copy(update={"started": True})
        elif kind is ReadinessEventType.GROUNDED:
            state = state.model_copy(update={"grounded": True})
        elif kind is ReadinessEventType.QUESTION_RAISED and event.question:
            questions.setdefault(
                event.question.question_id,
                QuestionState(question=event.question, options=event.options),
            )
        elif kind in _QUESTION_EVENTS and event.subject in questions:
            current = questions[event.subject]
            questions[event.subject] = _question_after(current, event)
        elif kind is ReadinessEventType.DIFFERENCE_LISTED and event.difference:
            differences.setdefault(
                event.difference.difference_id, DifferenceState(difference=event.difference)
            )
        elif kind is ReadinessEventType.DIFFERENCE_CONFIRMED and event.subject in differences:
            current_difference = differences[str(event.subject)]
            differences[str(event.subject)] = current_difference.model_copy(
                update={"confirmed": event.flag}
            )
        elif kind is ReadinessEventType.ESCALATED and event.detail:
            state = state.model_copy(
                update={"escalated_rounds": (*state.escalated_rounds, int(event.detail))}
            )
        elif kind is ReadinessEventType.OUTPUTS_BOUND:
            state = state.model_copy(update={"outputs": event.outputs})
        elif kind is ReadinessEventType.FINISHED:
            state = state.model_copy(update={"finished": True})
    return state.model_copy(
        update={
            "questions": tuple(questions.values()),
            "differences": tuple(differences.values()),
        }
    )


def _question_after(current: QuestionState, event: ReadinessEvent) -> QuestionState:
    if event.type is ReadinessEventType.BLOCKING_PROPOSED:
        return current.model_copy(
            update={"proposed_blocking": event.flag, "proposed_by": event.detail}
        )
    if event.type is ReadinessEventType.BLOCKING_CONFIRMED:
        return current.model_copy(
            update={
                "confirmed_blocking": event.flag,
                "question": current.question.model_copy(update={"blocks": bool(event.flag)}),
            }
        )
    if event.type is ReadinessEventType.ANSWERED and current.question.answer is None:
        return current.model_copy(
            update={"question": current.question.model_copy(update={"answer": event.detail})}
        )
    return current


def finish_blockers(state: ReadinessState, prd_version: str) -> tuple[str, ...]:
    """Every reason the stage cannot finish yet; none means it can. Run every time: a stage that
    once finished is finished only while nothing holds it."""
    reasons: list[str] = []
    if not state.started:
        reasons.append("the stage never started on a validated PRD")
    if not state.grounded:
        reasons.append("no grounding report with every claim cited was accepted")
    for item in state.questions:
        if effective_blocks(item) and item.question.answer is None:
            reasons.append(f"blocking question {item.question.question_id} is open")
    for diff in state.differences:
        if diff.confirmed is not True:
            reasons.append(f"difference {diff.difference.difference_id} is not confirmed by the PM")
    bound = {o.type for o in state.outputs if o.prd_version == prd_version}
    for needed in OutputType:
        if needed not in bound:
            reasons.append(f"{needed.value} is not bound to PRD version {prd_version}")
    return tuple(reasons)


def measures(state: ReadinessState) -> ReadinessMeasures:
    """Rounds, questions per round and blocking questions."""
    rounds = max((q.question.round for q in state.questions), default=0)
    per_round = tuple(
        sum(1 for q in state.questions if q.question.round == number)
        for number in range(1, rounds + 1)
    )
    return ReadinessMeasures(
        rounds=rounds,
        questions_per_round=per_round,
        blocking_questions=sum(1 for q in state.questions if effective_blocks(q)),
        escalated_rounds=state.escalated_rounds,
    )
