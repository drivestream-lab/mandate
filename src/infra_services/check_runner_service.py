"""CheckRunnerService: runs the pin's check.py for a step on a desk and types what it says
(ADR-007), ported from the earlier build's pin-scripts runner.

check.py is the desk's own prayog-skills submodule, which must be checked out at the pinned commit,
or nothing runs. It runs as `python3 -I -B prayog-skills/scripts/check.py <step> <id> --json` in the
desk, with a time limit, a capped output and a minimal environment holding no token.
"""

import os
import tempfile
import time
from pathlib import Path

from injector import inject

from src.configs.desk_settings import DeskSettings
from src.engine.desk.desk_rules import read_check_output
from src.engine.pin.pin_reader import KNOWN_PINS
from src.infra_services.base_infra_service import BaseInfraService
from src.infra_services.process_runner import ProcessTimeoutError, run_process
from src.models.desk_models import CheckResult, CheckRun, Desk

CHECK_SCRIPT = Path("prayog-skills/scripts/check.py")
_PASSED_ON = ("PATH", "LANG", "LC_ALL", "TMPDIR")


class CheckRunnerError(RuntimeError):
    """check.py could not be run, or printed something that is not its JSON."""


class CheckRunnerService(BaseInfraService):
    @inject
    def __init__(self) -> None:
        self._settings = DeskSettings.get_instance()
        self._home = tempfile.mkdtemp(prefix="mandate-check-home-")

    async def initialize(self) -> None:
        return None

    async def close(self) -> None:
        return None

    async def health_check(self) -> bool:
        return True

    async def run_check(self, desk: Desk, step: str, initiative: str) -> CheckRun:
        for value in (step, initiative):
            if not value or value.startswith("-"):
                raise CheckRunnerError(f"{value!r} is empty or reads as a flag")
        await self._require_pinned_scripts(desk.path)
        started = time.monotonic()
        try:
            ran = await run_process(
                ["python3", "-I", "-B", str(CHECK_SCRIPT), step, initiative, "--json"],
                desk.path,
                self._environment(),
                self._settings.check_timeout_seconds,
                self._settings.max_output_bytes,
            )
        except ProcessTimeoutError as error:
            raise CheckRunnerError(str(error)) from error
        duration_ms = int((time.monotonic() - started) * 1000)
        if ran.truncated:
            raise CheckRunnerError("check.py printed more than the output cap")
        try:
            read = read_check_output(ran.exit_code, ran.stdout, ran.stderr)
        except ValueError as error:
            raise CheckRunnerError(str(error)) from error
        if isinstance(read, CheckResult):
            return CheckRun(result=read, usage_refusal=None, duration_ms=duration_ms)
        return CheckRun(result=None, usage_refusal=read, duration_ms=duration_ms)

    async def _require_pinned_scripts(self, desk: Path) -> None:
        submodule = desk / CHECK_SCRIPT.parts[0]
        ran = await run_process(
            ["git", "-C", str(submodule), "rev-parse", "HEAD"],
            desk,
            {**self._environment(), "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull},
            self._settings.git_timeout_seconds,
            self._settings.max_output_bytes,
        )
        commit = ran.stdout.strip()
        if ran.exit_code != 0 or commit not in {pin.commit for pin in KNOWN_PINS.values()}:
            raise CheckRunnerError(
                f"the desk's prayog-skills is at {commit or 'nothing'}, not a known pin; not run"
            )

    def _environment(self) -> dict[str, str]:
        env = {name: os.environ[name] for name in _PASSED_ON if name in os.environ}
        env.update(HOME=self._home, PYTHONDONTWRITEBYTECODE="1", GIT_TERMINAL_PROMPT="0")
        env.update(GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="safe.directory", GIT_CONFIG_VALUE_0="*")
        return env
