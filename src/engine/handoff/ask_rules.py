"""The question `ask` opens for an owner (HND-05). Pure."""


def question_body(question: str, options: list[str], asker: str, step: str) -> str:
    lines = [question.strip(), "", f"Asked by {asker} at step {step}, through Mandate's `ask`."]
    if options:
        lines.extend(["", "Options:", *(f"- {option}" for option in options)])
    lines.extend(["", "Answer with your decision comment, then finish this issue."])
    return "\n".join(lines)
