"""Telling "not configured" from "configured wrongly": a client may be left out only when none of
its settings is set; a half-set configuration is a mistake and must stop the start."""

from pydantic import ValidationError
from pydantic_settings import BaseSettings as PydanticBaseSettings


def none_of_it_set(error: BaseException | None, settings: type[PydanticBaseSettings]) -> bool:
    """True when the validation failure behind `error` is that every required setting of
    `settings` is missing. A single wrong or missing field among others that are set is False."""
    required = {name for name, field in settings.model_fields.items() if field.is_required()}
    while error is not None:
        if isinstance(error, ValidationError):
            problems = error.errors()
            missing = {
                str(problem["loc"][0]) for problem in problems if problem["type"] == "missing"
            }
            return len(problems) == len(missing) and missing == required
        error = error.__cause__ or error.__context__
    return False
