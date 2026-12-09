"""The version stamp every hiring act is recorded under (ER-05): the pin, the Paperclip build,
Mandate's release and the hiring manifest's hash (HIR-01)."""

from src.configs.app_settings import AppSettings
from src.configs.paperclip_settings import PINNED_PAPERCLIP_COMMIT
from src.configs.programme_settings import ProgrammeSettings
from src.models.ledger_models import VersionStamp


def hire_stamp(manifest_hash: str) -> VersionStamp:
    return VersionStamp(
        pin=ProgrammeSettings.get_instance().pin,
        paperclip_build=PINNED_PAPERCLIP_COMMIT,
        mandate_release=AppSettings.get_instance().release,
        hiring_manifest_hash=manifest_hash,
    )
