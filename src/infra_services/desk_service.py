"""The desk: one shared checkout per programme repo, which the forge prepares and reads (W2-T2).

Preparing a desk is a forge activity, like a commit or a pull request: before a step the forge
brings the checkout to a clean base branch, puts the item's branch at its latest commit (the forge
App's commits included), initialises the submodules and hands the folder to the agents' user. After
the step it reads what the agent changed. The agent never runs git for this, and only the forge
App writes to GitHub. Git runs as a subprocess with a time limit; a token, when the repo needs one,
reaches git through an environment header and is never logged or put on a command line.
"""

import asyncio
import base64
import os
from dataclasses import dataclass
from pathlib import Path

from src.configs.desk_settings import DeskSettings
from src.infra_services.base_infra_service import BaseInfraService
from src.logging import get_logger

logger = get_logger()

MAX_READ_BYTES = 200_000


class DeskError(RuntimeError):
    """A git command on the desk failed; the message names the command, never a token."""


@dataclass(frozen=True)
class DeskChanges:
    """What the agent changed on the desk since the prepare: written files with their text, and
    deleted paths. Files over the read limit are listed by path in `too_large`."""

    files: dict[str, str]
    deleted: tuple[str, ...]
    too_large: tuple[str, ...]


class DeskService(BaseInfraService):
    def __init__(self, settings: DeskSettings | None = None) -> None:
        self._settings = settings if settings is not None else DeskSettings.get_instance()

    async def initialize(self) -> None:
        return None

    async def close(self) -> None:
        return None

    async def health_check(self) -> bool:
        return self.enabled

    @property
    def enabled(self) -> bool:
        return self._settings.root is not None

    def path(self, programme: str, repo: str) -> Path:
        """The desk of one programme repo: <root>/<programme>/<repo>."""
        if self._settings.root is None:
            raise DeskError("desks are not configured (DESK_ROOT)")
        for part in (programme, repo):
            if not part or "/" in part or part in (".", ".."):
                raise DeskError("a programme or repo name is not a plain name")
        return self._settings.root / programme / repo

    async def prepare(
        self,
        programme: str,
        owner: str,
        repo: str,
        base: str,
        branch: str,
        token: str | None = None,
    ) -> str:
        """Bring the desk to a clean `base`, then to `branch` at its latest remote commit (or a new
        branch from `base` when it has none), with submodules, owned by the agents' user. Returns
        the head commit. Anything left in the folder from an earlier step is discarded: the forge
        committed what counted before this step."""
        desk = self.path(programme, repo)
        remote = f"{self._settings.remote_base.rstrip('/')}/{owner}/{repo}.git"
        if not (desk / ".git").exists():
            desk.parent.mkdir(parents=True, exist_ok=True)
            await self._git(desk.parent, token, "clone", "--quiet", remote, desk.name)
        await self._git(desk, token, "fetch", "--quiet", "--prune", "origin")
        await self._git(desk, token, "reset", "--quiet", "--hard")
        await self._git(desk, token, "clean", "-ffdxq")
        await self._git(desk, token, "checkout", "--quiet", "-B", base, f"origin/{base}")
        has_branch = await self._has_remote_branch(desk, token, branch)
        start = f"origin/{branch}" if has_branch else f"origin/{base}"
        await self._git(desk, token, "checkout", "--quiet", "-B", branch, start)
        await self._git(desk, token, "submodule", "--quiet", "update", "--init", "--recursive")
        await self._git(desk, token, "clean", "-ffdxq")
        head = (await self._git(desk, token, "rev-parse", "HEAD")).strip()
        await self._hand_over(desk)
        return head

    async def changes(self, programme: str, repo: str) -> DeskChanges:
        """What changed in the working tree since the last prepare (tracked and untracked)."""
        desk = self.path(programme, repo)
        raw = await self._git(desk, None, "status", "--porcelain=v1", "-z", "--untracked-files=all")
        files: dict[str, str] = {}
        deleted: list[str] = []
        large: list[str] = []
        entries = raw.split("\0")
        index = 0
        while index < len(entries):
            entry = entries[index]
            index += 1
            if len(entry) < 4:
                continue
            code, path = entry[:2], entry[3:]
            if code[0] == "R":  # a rename names the source next
                index += 1
            if "D" in code:
                deleted.append(path)
                continue
            target = desk / path
            if not target.is_file():
                continue
            if target.stat().st_size > MAX_READ_BYTES:
                large.append(path)
                continue
            files[path] = target.read_text("utf-8", errors="replace")
        return DeskChanges(files=files, deleted=tuple(sorted(deleted)), too_large=tuple(large))

    def read_file(self, programme: str, repo: str, path: str) -> str | None:
        """A file of the desk as it is now, or None when it is not there or is too large. The
        path must stay inside the desk."""
        desk = self.path(programme, repo).resolve()
        target = (desk / path).resolve()
        if desk not in target.parents or not target.is_file():
            return None
        if target.stat().st_size > MAX_READ_BYTES:
            return None
        return target.read_text("utf-8", errors="replace")

    async def _has_remote_branch(self, desk: Path, token: str | None, branch: str) -> bool:
        out = await self._git(desk, token, "branch", "--remotes", "--list", f"origin/{branch}")
        return bool(out.strip())

    async def _hand_over(self, desk: Path) -> None:
        uid, gid = self._settings.owner_uid, self._settings.owner_gid
        if uid is None:
            return
        wanted_gid = gid if gid is not None else -1
        for path in [desk, *desk.rglob("*")]:
            try:
                held = path.lstat()
                if held.st_uid == uid and (gid is None or held.st_gid == gid):
                    continue
                os.chown(path, uid, wanted_gid, follow_symlinks=False)
            except (FileNotFoundError, PermissionError):
                # A file another process made (Paperclip's server runs as root) stays as it is:
                # git replaces such files through their folder, which the agents' user owns.
                continue

    async def _git(self, cwd: Path, token: str | None, *args: str) -> str:
        # Inherited GIT_* variables (a hook's GIT_DIR, say) would point git at another repository.
        env = {
            **{k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_CONFIG_COUNT": "2",
            "GIT_CONFIG_KEY_0": "safe.directory",
            "GIT_CONFIG_VALUE_0": "*",
            "GIT_CONFIG_KEY_1": "protocol.file.allow",
            "GIT_CONFIG_VALUE_1": "always",
        }
        if token:
            basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
            env.update(
                GIT_CONFIG_COUNT="3",
                GIT_CONFIG_KEY_2="http.extraHeader",
                GIT_CONFIG_VALUE_2=f"Authorization: Basic {basic}",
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
            raise DeskError(f"git {args[0]} timed out") from error
        if process.returncode != 0:
            detail = err.decode("utf-8", errors="replace").strip().splitlines()[-1:] or [""]
            raise DeskError(f"git {args[0]} failed: {detail[0][:200]}")
        return out.decode("utf-8", errors="replace")
