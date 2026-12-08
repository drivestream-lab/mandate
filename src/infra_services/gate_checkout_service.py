"""A clean checkout of one commit for the pin's scripts to run on, removed after use.

attest.py and check.py read the working tree and refuse a dirty one, so the gate never runs them
on a desk an agent has used: it clones the repo, fetches the named commits and checks the head
out detached, in a folder of its own. The token reaches git through an environment header only,
never a command line, a URL or a log.
"""

import asyncio
import base64
import os
import shutil
import tempfile
from collections.abc import AsyncGenerator, Sequence
from contextlib import asynccontextmanager
from pathlib import Path

from src.configs.gate_checkout_settings import GateCheckoutSettings
from src.infra_services.base_infra_service import BaseInfraService


class GateCheckoutError(RuntimeError):
    """A git command of the checkout failed; the message names the command, never a token."""


class GateCheckoutService(BaseInfraService):
    def __init__(self, settings: GateCheckoutSettings | None = None) -> None:
        self._settings = settings if settings is not None else GateCheckoutSettings.get_instance()

    async def initialize(self) -> None:
        return None

    async def close(self) -> None:
        return None

    async def health_check(self) -> bool:
        return True

    @asynccontextmanager
    async def at(
        self, owner: str, repo: str, head: str, also: Sequence[str], token: str | None
    ) -> AsyncGenerator[Path]:
        """A clean checkout of `head` (detached), with the commits `also` fetched, in a new
        folder that is removed when the block ends, whatever happens in it."""
        for value in (owner, repo, head, *also):
            if not value or value.startswith("-"):
                raise GateCheckoutError("an argument is empty or starts with a dash")
        if "/" in owner or "/" in repo:
            raise GateCheckoutError("an owner or repo name is not a plain name")
        self._settings.root.mkdir(parents=True, exist_ok=True)
        folder = Path(tempfile.mkdtemp(prefix="gate-", dir=self._settings.root))
        try:
            remote = f"{self._settings.remote_base.rstrip('/')}/{owner}/{repo}.git"
            await self._git(folder, token, "init", "--quiet")
            await self._git(folder, token, "remote", "add", "origin", remote)
            for sha in (head, *also):
                await self._git(folder, token, "fetch", "--quiet", "origin", sha)
            await self._git(folder, token, "checkout", "--quiet", "--detach", head)
            yield folder
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    async def _git(self, cwd: Path, token: str | None, *args: str) -> str:
        env = {
            **{k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": "safe.directory",
            "GIT_CONFIG_VALUE_0": "*",
        }
        if token:
            basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
            env.update(
                GIT_CONFIG_COUNT="2",
                GIT_CONFIG_KEY_1="http.extraHeader",
                GIT_CONFIG_VALUE_1=f"Authorization: Basic {basic}",
            )
        process = await asyncio.create_subprocess_exec(
            "git", *args, cwd=cwd, env=env,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )  # fmt: skip
        try:
            out, err = await asyncio.wait_for(
                process.communicate(), timeout=self._settings.git_timeout_seconds
            )
        except TimeoutError as error:
            process.kill()
            raise GateCheckoutError(f"git {args[0]} timed out") from error
        if process.returncode != 0:
            detail = err.decode("utf-8", errors="replace").strip().splitlines()[-1:] or [""]
            raise GateCheckoutError(f"git {args[0]} failed: {detail[0][:200]}")
        return out.decode("utf-8", errors="replace")
