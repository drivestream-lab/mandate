"""Pure rules for desks: reading porcelain -z output and check.py's output."""

from pydantic import ValidationError

from src.models.desk_models import CheckResult, CheckUsageRefusal, PorcelainEntry

USAGE_EXIT_CODE = 2


class CheckOutputError(ValueError):
    """check.py printed something that is not its schema_version 1 JSON."""


def parse_porcelain_z(raw: str) -> list[PorcelainEntry]:
    """Entries of `git status --porcelain=v1 -z`. Never strips: the first column may be a space."""
    entries: list[PorcelainEntry] = []
    fields = raw.split("\0")
    index = 0
    while index < len(fields):
        field = fields[index]
        index += 1
        if not field:
            continue
        if len(field) < 4 or field[2] != " ":
            raise ValueError(f"not a porcelain entry: {field!r}")
        code, path = field[:2], field[3:]
        original: str | None = None
        if code[0] in "RC" or code[1] in "RC":
            if index >= len(fields) or not fields[index]:
                raise ValueError(f"a rename without its source: {field!r}")
            original = fields[index]
            index += 1
        entries.append(PorcelainEntry(code=code, path=path, original_path=original))
    return entries


def read_check_output(exit_code: int, stdout: str, stderr: str) -> CheckResult | CheckUsageRefusal:
    """check.py's run, typed: its JSON on exit 0 or 1, a usage refusal on exit 2."""
    if exit_code == USAGE_EXIT_CODE:
        return CheckUsageRefusal(message=(stdout.strip() or stderr.strip())[:500])
    if exit_code not in (0, 1):
        raise CheckOutputError(f"check.py exited {exit_code}: {stderr.strip()[-300:]}")
    try:
        result = CheckResult.model_validate_json(stdout)
    except ValidationError as error:
        raise CheckOutputError(f"check.py printed an unknown shape: {error}") from error
    if (exit_code == 0) != (result.verdict.value == "PASS"):
        raise CheckOutputError(f"check.py exited {exit_code} with verdict {result.verdict}")
    return result
