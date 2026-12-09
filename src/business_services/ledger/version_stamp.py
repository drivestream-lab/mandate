"""The version stamp an initiative's acts are recorded under (ER-05): the pin, the Paperclip build,
Mandate's release and the hiring manifest's hash."""

from src.configs.app_settings import AppSettings
from src.configs.paperclip_settings import PINNED_PAPERCLIP_COMMIT
from src.models.ledger_models import VersionStamp
from src.models.pin_models import Pin


def act_stamp(pin: Pin, manifest_hash: str) -> VersionStamp:
    return VersionStamp(
        pin=f"{pin.version.tag}@{pin.version.commit}",
        paperclip_build=PINNED_PAPERCLIP_COMMIT,
        mandate_release=AppSettings.get_instance().release,
        hiring_manifest_hash=manifest_hash,
    )
