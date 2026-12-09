"""The lifecycle every infra service has: open resources, close them, probe them."""

import abc


class BaseInfraService(abc.ABC):
    """An infra service owns a long-lived resource (a pool, a client)."""

    @abc.abstractmethod
    async def initialize(self) -> None:
        """Open the resource; raise when it cannot be opened."""

    @abc.abstractmethod
    async def close(self) -> None:
        """Release the resource."""

    @abc.abstractmethod
    async def health_check(self) -> bool:
        """True when the resource answers."""
