"""The lifecycle every business service has; it holds no resources of its own."""

import abc


class BaseBusinessService(abc.ABC):  # noqa: B024 (a base with lifecycle defaults only)
    """A use case; collaborators are injected in __init__."""

    def __init__(self) -> None:
        self._initialized = False

    async def initialize(self) -> None:
        """Mark the service started."""
        self._initialized = True

    async def close(self) -> None:
        """Mark the service stopped."""
        self._initialized = False

    async def health_check(self) -> bool:
        """True once started."""
        return self._initialized
