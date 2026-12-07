"""Runs the pinned release's scripts: check.py, attest.py and board_plan.py (design 2.3, 5.1).

Each run is `python3 -I <pin>/scripts/<script> ...` as an argument list (no shell), in the desk,
with a time limit and a minimal environment: no inherited token of any kind. The pin folder must be
a git checkout at the commit the programme is pinned to, or nothing runs. attest.py's gh calls get
the gate App's token only when the caller supplies one. The run is returned as it ended; the
engine's pin-script rules decide whether to trust it.
"""

import asyncio
import os
import tempfile
from collections.abc import Sequence
from pathlib import Path

from src.business_services.lane.pin_scripts import PinScriptsError
from src.configs.pin_scripts_settings import PinScriptsSettings
from src.infra_services.base_infra_service import BaseInfraService
from src.models.pin_script_models import PinScriptType, PinTree, ScriptRun

_PASSED_ON = ("PATH", "LANG", "LC_ALL", "TMPDIR")


def _plain(*values: str) -> None:
    """A value given to a script is never empty and never reads as a flag."""
    if any(not value or value.startswith("-") for value in values):
        raise PinScriptsError("an argument is empty or starts with a dash")


class SubprocessPinScripts(BaseInfraService):
    def __init__(self, settings: PinScriptsSettings | None = None) -> None:
        self._settings = settings if settings is not None else PinScriptsSettings.get_instance()

    async def initialize(self) -> None:
        return None

    async def close(self) -> None:
        return None

    async def health_check(self) -> bool:
        return True

    async def check(
        self, pin: PinTree, node: str, item_id: str, desk: Path, ref: str | None
    ) -> ScriptRun:
        _plain(node, item_id, *([ref] if ref is not None else []))
        args = [node, item_id, "--repo", str(desk)]
        if ref is not None:
            args += ["--ref", ref]
        return await self._run(pin, PinScriptType.CHECK, [*args, "--json"], desk, None)

    async def attest(
        self,
        pin: PinTree,
        gate: str,
        item_id: str,
        desk: Path,
        pull_request: int,
        facts_ref: str,
        profile: str,
        upstream: Sequence[str],
        token: str | None,
    ) -> ScriptRun:
        _plain(gate, item_id, facts_ref, profile, *upstream)
        args = [gate, item_id, "--pr", str(pull_request), "--facts-ref", facts_ref]
        args += ["--repo", str(desk), "--profile", profile]
        for entry in upstream:
            args += ["--upstream", entry]
        return await self._run(pin, PinScriptType.ATTEST, args, desk, token)

    async def board_plan(
        self,
        pin: PinTree,
        item_id: str,
        prd: Path,
        manifests: Sequence[tuple[Path, str]],
        reached: Sequence[str],
        stopped: bool,
    ) -> ScriptRun:
        _plain(item_id, *(repo for _, repo in manifests), *reached)
        args = ["--id", item_id, "--prd", str(prd)]
        for manifest, repo in manifests:
            args += ["--manifest", str(manifest), "--repo", repo]
        args += ["--reached", ",".join(reached)]
        if stopped:
            args.append("--stopped")
        return await self._run(pin, PinScriptType.BOARD_PLAN, args, prd.parent, None)

    def environment(self, home: str, token: str | None) -> dict[str, str]:
        env = {name: os.environ[name] for name in _PASSED_ON if name in os.environ}
        env.update(
            HOME=home,
            PYTHONDONTWRITEBYTECODE="1",
            GIT_TERMINAL_PROMPT="0",
            GH_PROMPT_DISABLED="1",
            GIT_CONFIG_COUNT="1",
            GIT_CONFIG_KEY_0="safe.directory",
            GIT_CONFIG_VALUE_0="*",
        )
        if token:
            env["GH_TOKEN"] = token
        return env

    async def _exec(self, argv: list[str], cwd: Path, env: dict[str, str]) -> tuple[int, str, str]:
        try:
            process = await asyncio.create_subprocess_exec(
                *argv, cwd=cwd, env=env,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            )  # fmt: skip
        except OSError as error:
            raise PinScriptsError(f"{argv[0]} cannot be started: {error.strerror}") from error
        try:
            out, err = await asyncio.wait_for(
                process.communicate(), timeout=self._settings.timeout_seconds
            )
        except TimeoutError as error:
            process.kill()
            await process.wait()
            raise PinScriptsError(f"{Path(argv[-1]).name} timed out") from error
        limit = self._settings.max_output_bytes
        return (
            process.returncode if process.returncode is not None else -1,
            out[:limit].decode("utf-8", errors="replace"),
            err[:limit].decode("utf-8", errors="replace"),
        )

    async def _run(
        self,
        pin: PinTree,
        script: PinScriptType,
        args: list[str],
        cwd: Path,
        token: str | None,
    ) -> ScriptRun:
        entry = pin.root / "scripts" / script.value
        if not entry.is_file():
            raise PinScriptsError(f"the pin has no scripts/{script.value}")
        with tempfile.TemporaryDirectory(prefix="pin-scripts-home-") as home:
            env = self.environment(home, None)
            for git_args, cause in (
                (["rev-parse", "HEAD"], "is not a checkout at the pinned commit"),
                (["diff", "--quiet", "HEAD"], "has changes against the pinned commit"),
            ):
                code, head, _ = await self._exec(
                    ["git", "-C", str(pin.root), *git_args], pin.root, env
                )
                if code != 0 or (git_args[0] == "rev-parse" and head.strip() != pin.commit):
                    raise PinScriptsError(f"the pin folder {cause}")
            code, out, err = await self._exec(
                [self._settings.python, "-I", str(entry), *args],
                cwd,
                self.environment(home, token),
            )
        return ScriptRun(script=script, exit_code=code, stdout=out, stderr=err)
