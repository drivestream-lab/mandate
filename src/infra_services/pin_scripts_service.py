"""Runs the pinned release's scripts: check.py, attest.py and board_plan.py (design 2.3, 5.1).

Each run is `python3 -I -B <pin>/scripts/<script> ...` as an argument list (no shell), in the desk
(-B because -I ignores PYTHONDONTWRITEBYTECODE, and a __pycache__ in the pin folder would fail its
own clean-tree check on the next run), with a time limit and a minimal environment: no
inherited token of any kind. The pin folder must be a git checkout at the commit the programme is pinned to, or nothing runs. attest.py's gh calls get
the gate App's token only when the caller supplies one. The run is returned as it ended; the
engine's pin-script rules decide whether to trust it.
"""

import asyncio
import contextlib
import os
import signal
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

    async def _drain(self, stream: asyncio.StreamReader | None) -> tuple[bytes, bool]:
        """Read a stream to its end, keeping at most `max_output_bytes`; the rest is discarded and
        reported as truncated."""
        kept = bytearray()
        truncated = False
        limit = self._settings.max_output_bytes
        while stream is not None:
            chunk = await stream.read(65536)
            if not chunk:
                break
            room = limit - len(kept)
            kept += chunk[: max(room, 0)]
            truncated = truncated or len(chunk) > room
        return bytes(kept), truncated

    async def _exec(
        self, argv: list[str], cwd: Path, env: dict[str, str], name: str
    ) -> tuple[int, str, str, bool]:
        try:
            process = await asyncio.create_subprocess_exec(
                *argv, cwd=cwd, env=env,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                start_new_session=True,
            )  # fmt: skip
        except OSError as error:
            raise PinScriptsError(f"{name} cannot be started: {error.strerror}") from error
        try:
            async with asyncio.timeout(self._settings.timeout_seconds):
                (out, out_cut), (err, err_cut), _ = await asyncio.gather(
                    self._drain(process.stdout), self._drain(process.stderr), process.wait()
                )
        except TimeoutError as error:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)  # the script and anything it started
            await process.wait()
            raise PinScriptsError(f"{name} timed out") from error
        return (
            process.returncode if process.returncode is not None else -1,
            out.decode("utf-8", errors="replace"),
            err.decode("utf-8", errors="replace"),
            out_cut or err_cut,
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
            git = ["git", "-C", str(pin.root)]
            code, head, _, _ = await self._exec([*git, "rev-parse", "HEAD"], pin.root, env, "git")
            if code != 0 or head.strip() != pin.commit:
                raise PinScriptsError("the pin folder is not a checkout at the pinned commit")
            # Scripts import their siblings, so an untracked or ignored file is code that would
            # run inside the judge: the folder must be exactly the commit.
            code, state, _, _ = await self._exec(
                [*git, "status", "--porcelain", "--ignored", "--untracked-files=all"],
                pin.root, env, "git",
            )  # fmt: skip
            if code != 0 or state.strip():
                raise PinScriptsError("the pin folder has changes against the pinned commit")
            code, out, err, truncated = await self._exec(
                [self._settings.python, "-I", "-B", str(entry), *args],
                cwd,
                self.environment(home, token),
                script.value,
            )
        return ScriptRun(script=script, exit_code=code, stdout=out, stderr=err, truncated=truncated)
