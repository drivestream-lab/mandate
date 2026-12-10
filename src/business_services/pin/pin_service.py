"""The pin at runtime (RTE-01, ER-09, ER-14): at start Mandate loads the deployment's pin from the
files vendored in config/pins/<tag>/, checks them against pin.lock and reads them with the pin
reader, then checks the hiring manifest against the pin. Any refusal stops the start. Every
later reader of roles, skills, lanes, steps, outcomes, forge policy and gates asks this service.
"""

from pathlib import Path

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.hiring.hiring_manifest_service import HiringManifestService
from src.configs.programme_settings import ProgrammeSettings
from src.engine.hiring.manifest_rules import ManifestRefusedError, check_manifest
from src.engine.pin.pin_lock import CONTRACT_FILE, LOCK_FILE, check_lock, parse_lock
from src.engine.pin.pin_reader import WORKFLOW_FILE, PinRefusedError, read_pin
from src.logging import get_logger
from src.models.hiring_models import LoadedManifest
from src.models.pin_models import Pin

logger = get_logger()


class PinNotLoadedError(RuntimeError):
    """The pin was asked for before the service started."""


class PinService(BaseBusinessService):
    @inject
    def __init__(self, manifests: HiringManifestService) -> None:
        super().__init__()
        self._manifests = manifests
        self._tag = ProgrammeSettings.get_instance().pin
        self._pin: Pin | None = None
        self._loaded: LoadedManifest | None = None

    async def initialize(self) -> None:
        self._pin, self._loaded = self.load()
        logger.info(f"pin {self._pin.version.tag} at {self._pin.version.commit} loaded")
        await super().initialize()

    @property
    def pin(self) -> Pin:
        if self._pin is None:
            raise PinNotLoadedError("the pin is not loaded")
        return self._pin

    @property
    def manifest(self) -> LoadedManifest:
        if self._loaded is None:
            raise PinNotLoadedError("the pin is not loaded")
        return self._loaded

    def load(self) -> tuple[Pin, LoadedManifest]:
        """The deployment's pin and its hiring manifest, or a refusal naming every cause."""
        directory = self._manifests.pin_dir()
        lock = parse_lock(_read(directory / LOCK_FILE).decode("utf-8"))
        contents = {name: _read_optional(directory / name) for name in lock.files}
        check_lock(lock, self._tag, contents)
        workflow = contents[WORKFLOW_FILE]
        contract = contents[CONTRACT_FILE]
        if workflow is None or contract is None:
            raise PinRefusedError("the pin's files are missing")
        pin = read_pin(lock.tag, lock.commit, workflow.decode("utf-8"), contract.decode("utf-8"))
        loaded = self._manifests.load()
        try:
            check_manifest(loaded.manifest, pin)
        except ManifestRefusedError as error:
            raise PinRefusedError(f"the hiring manifest does not fit the pin: {error}") from error
        return pin, loaded


def _read(path: Path) -> bytes:
    content = _read_optional(path)
    if content is None:
        raise PinRefusedError(f"{path} does not read")
    return content


def _read_optional(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except OSError:
        return None
