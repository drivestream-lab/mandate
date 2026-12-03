"""Gives a worker its Paperclip identity once a company has a Delivery Coordinator.

Mandate's own agent in a company is the Coordinator onboarding creates, with its key in the
coordinator key store; a worker started before any onboarding has no static identity to read. It
starts anyway, and this binds the client to the first enrolled company's Coordinator as soon as
onboarding has stored the agent and a usable key. Until then it logs that it waits, and the work
that needs Paperclip fails (and is retried) instead of the worker crashing.

One identity is bound: a second company's Coordinator is named in the log and left for the
per-company client registry (the lane serves one company at a time)."""

import asyncio
from pathlib import Path

from injector import NoInject, inject

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.fleet.key_file import key_file_usable
from src.configs.fleet_settings import FleetSettings
from src.configs.paperclip_settings import PaperclipSettings
from src.database.postgres.repository.fleet.fleet_repository import FleetRepository
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.logging import get_logger

logger = get_logger()


class CoordinatorBindingService(BaseBusinessService):
    @inject
    def __init__(
        self,
        paperclip: PaperclipService,
        postgres: PostgresService,
        fleet: FleetRepository,
        settings: NoInject[FleetSettings | None] = None,
    ) -> None:
        super().__init__()
        self._paperclip = paperclip
        self._postgres = postgres
        self._fleet = fleet
        self._settings = settings

    def _fleet_settings(self) -> FleetSettings:
        return self._settings if self._settings is not None else FleetSettings.get_instance()

    async def bind_once(self) -> bool:
        """Bind the client to an enrolled Coordinator when there is one with a usable key.
        True when the client has an identity afterwards."""
        if self._paperclip.is_initialised:
            return True
        async with self._postgres.get_session() as session:
            programmes = await self._fleet.coordinated_programmes(session)
        usable = [
            p
            for p in programmes
            if p.coordinator_key_file is not None and key_file_usable(Path(p.coordinator_key_file))
        ]
        if not usable:
            logger.info("waiting for an enrolled Delivery Coordinator", enrolled=len(programmes))
            return False
        chosen = usable[0]
        others = {p.company_id for p in usable} - {chosen.company_id}
        if others:
            logger.warning(
                "more than one company has a Coordinator; serving the first only",
                served=chosen.company_id,
                left=sorted(others),
            )
        assert chosen.coordinator_agent_id is not None and chosen.coordinator_key_file is not None
        await self._paperclip.bind(
            PaperclipSettings(
                base_url=self._fleet_settings().paperclip_base_url,
                company_id=chosen.company_id,
                agent_id=chosen.coordinator_agent_id,
                token_file=Path(chosen.coordinator_key_file),
            )
        )
        logger.info(
            "bound to the Delivery Coordinator",
            programme=chosen.programme,
            company=chosen.company_id,
        )
        return True

    async def run(self, poll_seconds: float = 10.0) -> None:
        """Poll until bound. A failure to bind (a key the release refuses) is logged and retried."""
        while True:
            try:
                if await self.bind_once():
                    return
            except Exception as error:  # logged, retried: a worker that waits is not a crashed one
                logger.error("binding the Delivery Coordinator failed", error=str(error))
            await asyncio.sleep(poll_seconds)
