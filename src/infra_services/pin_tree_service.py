"""The pinned skills release as a checkout the pin's scripts run from (design 2, 5.1, 5.4).

One owner for every caller (the step runner's check.py, the gate's attest.py): `pin_tree()` clones
the repo at the commit Mandate's own settings name into a cache folder, verifies that HEAD is that
commit and that the tree has no change (tracked, untracked or ignored: scripts import their
siblings, so any extra file is code inside the judge), and refuses otherwise (ER-09). A folder that
verifies is reused. Two callers never clone at once. A token reaches git only through an
environment header, never a URL, a command line or a log.
"""

import asyncio
import base64
import os
import shutil
import tempfile
from pathlib import Path

from src.configs.pin_tree_settings import PinTreeSettings
from src.infra_services.base_infra_service import BaseInfraService
from src.models.pin_script_models import PinTree


class PinTreeRefusedError(RuntimeError):
    """The pin tree cannot be trusted: the stop is ER-09, never a fallback. The message names the
    cause and never a token."""


class PinTreeService(BaseInfraService):
    def __init__(self, settings: PinTreeSettings | None = None) -> None:
        self._settings = settings if settings is not None else PinTreeSettings.get_instance()
        self._lock = asyncio.Lock()

    async def initialize(self) -> None:
        return None

    async def close(self) -> None:
        return None

    async def health_check(self) -> bool:
        return True

    async def pin_tree(self) -> PinTree:
        """The verified checkout at the pinned commit; cloned when it is not cached yet."""
        cache, commit, repo = (
            self._settings.cache_dir, self._settings.commit, self._settings.repo
        )  # fmt: skip
        if cache is None or commit is None or repo is None:
            raise PinTreeRefusedError(
                "the pin tree is not configured (PIN_TREE_REPO, PIN_TREE_COMMIT, PIN_TREE_CACHE_DIR)"
            )
        async with self._lock:
            target = cache / commit
            if target.exists():
                await self._verify(target, commit)
            else:
                await self._clone(target, cache, commit, repo)
            return PinTree(root=target, commit=commit)

    async def _clone(self, target: Path, cache: Path, commit: str, repo: str) -> None:
        cache.mkdir(parents=True, exist_ok=True)
        remote = f"{self._settings.remote_base.rstrip('/')}/{repo}.git"
        work = Path(tempfile.mkdtemp(prefix="clone-", dir=cache))
        try:
            await self._git(
                cache,
                "clone",
                "--quiet",
                "--no-checkout",
                remote,
                str(work / "t"),
            )
            await self._git(work / "t", "checkout", "--quiet", "--detach", commit)
            await self._verify(work / "t", commit)
            os.rename(work / "t", target)
        except PinTreeRefusedError:
            raise
        except OSError as error:
            raise PinTreeRefusedError(f"the pin tree cannot be placed: {error.strerror}") from error
        finally:
            shutil.rmtree(work, ignore_errors=True)

    async def _verify(self, root: Path, commit: str) -> None:
        head = (await self._git(root, "rev-parse", "HEAD")).strip()
        if head != commit:
            raise PinTreeRefusedError("the pin tree is not at the pinned commit")
        state = await self._git(root, "status", "--porcelain", "--ignored", "--untracked-files=all")
        if state.strip():
            raise PinTreeRefusedError("the pin tree has changes against the pinned commit")

    def _token(self) -> str | None:
        path = self._settings.token_file
        if path is None:
            return None
        try:
            return path.read_text("utf-8").strip() or None
        except OSError as error:
            raise PinTreeRefusedError("the pin tree token file cannot be read") from error

    async def _git(self, cwd: Path, *args: str) -> str:
        env = {
            **{k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": "safe.directory",
            "GIT_CONFIG_VALUE_0": "*",
        }
        token = self._token() if args[0] == "clone" else None
        if token:
            basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
            env.update(
                GIT_CONFIG_COUNT="2",
                GIT_CONFIG_KEY_1="http.extraHeader",
                GIT_CONFIG_VALUE_1=f"Authorization: Basic {basic}",
            )
        try:
            process = await asyncio.create_subprocess_exec(
                "git", *args, cwd=cwd, env=env,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            )  # fmt: skip
        except OSError as error:
            raise PinTreeRefusedError(f"git cannot be started: {error.strerror}") from error
        try:
            out, _ = await asyncio.wait_for(
                process.communicate(), timeout=self._settings.git_timeout_seconds
            )
        except TimeoutError as error:
            process.kill()
            raise PinTreeRefusedError(f"git {args[0]} timed out") from error
        if process.returncode != 0:
            raise PinTreeRefusedError(f"git {args[0]} did not succeed")
        return out.decode("utf-8", errors="replace")
