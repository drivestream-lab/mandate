"""One Paperclip client per company: Mandate's own agent in that company, with its own key."""

from pathlib import Path

from src.configs.fleet_settings import FleetSettings
from src.configs.paperclip_settings import PaperclipSettings
from src.infra_services.paperclip_service import PaperclipService
from src.models.fleet_models import ProgrammeRecord


def company_client(settings: FleetSettings, programme: ProgrammeRecord) -> PaperclipService:
    """A client acting as the programme's Delivery Coordinator. It is not initialised: the caller
    calls initialize(), which reads the key file and checks the release. A programme with no
    coordinator yet has no client."""
    if programme.coordinator_agent_id is None or programme.coordinator_key_file is None:
        raise ValueError(f"{programme.programme} has no coordinator yet")
    return PaperclipService(
        PaperclipSettings(
            base_url=settings.paperclip_base_url,
            company_id=programme.company_id,
            agent_id=programme.coordinator_agent_id,
            token_file=Path(programme.coordinator_key_file),
        )
    )
