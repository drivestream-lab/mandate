"""Loads the hiring manifest of the deployment's pin (HIR-01): config/pins/<pin>/hiring.yaml and
every file it names, validated, with its hash. A manifest that does not load stops the hire."""

from pathlib import Path

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.configs.hiring_settings import HiringSettings
from src.configs.programme_settings import ProgrammeSettings
from src.engine.hiring.manifest_rules import (
    MANIFEST_FILE,
    ManifestRefusedError,
    load_manifest,
    parse_manifest,
)
from src.models.hiring_models import LoadedManifest


class HiringManifestService(BaseBusinessService):
    @inject
    def __init__(self) -> None:
        super().__init__()
        self._settings = HiringSettings.get_instance()
        self._pin = ProgrammeSettings.get_instance().pin

    def pin_dir(self) -> Path:
        return Path(self._settings.config_dir) / self._pin

    def load(self) -> LoadedManifest:
        """The manifest of the deployment's pin, or a refusal naming its cause."""
        directory = self.pin_dir()
        text = _read(directory / MANIFEST_FILE)
        manifest = parse_manifest(text)
        if manifest.pin != self._pin:
            raise ManifestRefusedError(f"{directory}/{MANIFEST_FILE} is for {manifest.pin}")
        texts = {path: _read(directory / path) for path in manifest.files()}
        return load_manifest(text, texts)


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError as error:
        raise ManifestRefusedError(f"{path} does not read: {error}") from error
