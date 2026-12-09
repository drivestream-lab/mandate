"""Typed application errors, answered by the API as one error envelope."""


class BaseAppException(Exception):
    """An error the API answers with its own status and code."""

    def __init__(self, code: str, message: str, status_code: int = 500) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


class UnauthorizedError(BaseAppException):
    def __init__(self) -> None:
        super().__init__("UNAUTHORIZED", "the operator token is missing or wrong", 401)


class InitiativeNotFoundError(BaseAppException):
    def __init__(self, initiative: str) -> None:
        super().__init__("INITIATIVE_NOT_FOUND", f"no initiative workflow for {initiative}", 404)


class TriggerRefusedError(BaseAppException):
    def __init__(self, message: str) -> None:
        super().__init__("TRIGGER_REFUSED", message, 409)


class ProgrammeNotFoundError(BaseAppException):
    def __init__(self, programme: str) -> None:
        super().__init__("PROGRAMME_NOT_FOUND", f"this deployment does not serve {programme}", 404)
