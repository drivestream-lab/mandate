"""Typed application errors, answered by the API as one error envelope."""


class BaseAppException(Exception):
    """An error the API answers with its own status and code."""

    def __init__(self, code: str, message: str, status_code: int = 500) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
