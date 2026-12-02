"""The outbox transport of a deployment that has no destination wired: every delivery fails closed."""

from src.business_services.outbox.outbox_dispatch_service import OutboxDeliveryError
from src.models.outbox_models import OutboxMessage


class UnwiredOutboxTransportService:
    """Refuses every message, so the dispatcher keeps it and retries; nothing is dropped or faked."""

    async def deliver(self, message: OutboxMessage) -> None:
        raise OutboxDeliveryError("no outbox transport is wired in this deployment")
