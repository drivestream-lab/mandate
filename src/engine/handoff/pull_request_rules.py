"""The pull request Mandate opens at an open_pr node (HND-04, ADR-007). Pure.

The title is the one the step's handoff named (`handoff.forge.title`, which the pin requires);
the body is Mandate's: the artifact it carries, the changes on the branch, the check that passed
and who authorised it, so the pull request explains itself without a body file in the repo.
"""

_EXCERPT_LINES = 60


def pull_request_body(
    initiative: str,
    artifact_path: str,
    artifact_text: str,
    changes: list[tuple[str, str]],
    check_line: str,
    authoriser: str,
    reason: str,
) -> str:
    lines = artifact_text.strip().splitlines()
    excerpt = lines[:_EXCERPT_LINES]
    if len(lines) > _EXCERPT_LINES:
        excerpt.append(f"... ({len(lines) - _EXCERPT_LINES} more lines in `{artifact_path}`)")
    body = [
        f"Initiative **{initiative}**. Opened by Mandate's forge App, on the authorisation below.",
        "",
        f"## The artifact: `{artifact_path}`",
        "",
        *(f"> {line}" if line else ">" for line in excerpt),
        "",
        "## Changes on the branch",
        "",
        *(f"- {status}: `{name}`" for status, name in changes),
        "",
        "## Checks",
        "",
        f"- {check_line}",
        "",
        "## Authorised by",
        "",
        f"{authoriser}: {reason}",
    ]
    return "\n".join(body)
