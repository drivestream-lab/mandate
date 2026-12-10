"""DeskService: a git worktree per initiative and programme repo (ADR-006), ported and reshaped
from the earlier build's shared-checkout desk.

Each programme repo has one clone at <root>/<programme>/.repos/<repo>; each initiative's desk is a
worktree of it at <root>/<programme>/<initiative>/<repo> on initiative/<initiative>. Preparing an
existing desk never resets it (ADR-006: a desk is not reset while a step is open); the workflow is
its only writer. Git runs with no inherited configuration, no credential helper and no prompt, so
it can never fall back to a person's login (ER-13); a GitHub App token, when given, reaches git as
an http header in the environment, never on a command line or in a log.
"""

import base64
import os
import tempfile
from pathlib import Path

from injector import inject

from src.configs.desk_settings import DeskSettings
from src.engine.desk.desk_rules import parse_porcelain_z
from src.infra_services.base_infra_service import BaseInfraService
from src.infra_services.process_runner import ProcessTimeoutError, run_process
from src.models.desk_models import Desk, DeskChanges

_PASSED_ON = ("PATH", "LANG", "LC_ALL", "TMPDIR")


class DeskError(RuntimeError):
    """A git command on a desk failed; the message names the command, never a token."""


def initiative_branch(initiative: str) -> str:
    return f"initiative/{initiative}"


def _plain(*names: str) -> None:
    for name in names:
        if not name or "/" in name or name in (".", "..") or name.startswith(("-", ".")):
            raise DeskError(f"{name!r} is not a plain name")


class DeskService(BaseInfraService):
    @inject
    def __init__(self) -> None:
        self._settings = DeskSettings.get_instance()
        self._home = tempfile.mkdtemp(prefix="mandate-git-home-")

    async def initialize(self) -> None:
        self._settings.root.mkdir(parents=True, exist_ok=True)

    async def close(self) -> None:
        return None

    async def health_check(self) -> bool:
        return self._settings.root.is_dir() and os.access(self._settings.root, os.W_OK)

    def desk_path(self, programme: str, initiative: str, repo: str) -> Path:
        _plain(programme, initiative, repo)
        return self._settings.root / programme / initiative / repo

    def _clone_path(self, programme: str, repo: str) -> Path:
        _plain(programme, repo)
        return self._settings.root / programme / ".repos" / repo

    async def prepare(
        self, programme: str, owner: str, repo: str, initiative: str, base: str, token: str
    ) -> Desk:
        """The initiative's desk on this repo: created from the initiative branch on origin, or a
        new branch from `base`; an existing desk is returned as it is, never reset."""
        _plain(owner, base)
        desk = self.desk_path(programme, initiative, repo)
        clone = self._clone_path(programme, repo)
        branch = initiative_branch(initiative)
        if not (clone / ".git").exists():
            clone.parent.mkdir(parents=True, exist_ok=True)
            remote = f"{self._settings.remote_base.rstrip('/')}/{owner}/{repo}.git"
            await self._git(clone.parent, token, "clone", "--quiet", "--no-checkout", remote, repo)
        await self._git(clone, token, "fetch", "--quiet", "--prune", "origin")
        if not desk.exists():
            listed = await self._git(
                clone, token, "branch", "--remotes", "--list", f"origin/{branch}"
            )
            start = f"origin/{branch}" if listed.strip() else f"origin/{base}"
            desk.parent.mkdir(parents=True, exist_ok=True)
            await self._git(
                clone, token, "worktree", "add", "--quiet", "-B", branch, str(desk), start
            )
            await self._git(desk, token, "submodule", "--quiet", "update", "--init", "--recursive")
        head = (await self._git(desk, None, "rev-parse", "HEAD")).strip()
        current = (await self._git(desk, None, "rev-parse", "--abbrev-ref", "HEAD")).strip()
        if current != branch:
            raise DeskError(f"the desk {desk} is on {current}, not {branch}")
        return Desk(path=desk, branch=branch, head=head)

    async def changes(self, desk: Desk) -> DeskChanges:
        """What the agents changed on the desk since its last commit, tracked and untracked."""
        raw = await self._git(
            desk.path, None, "status", "--porcelain=v1", "-z", "--untracked-files=all"
        )
        entries = parse_porcelain_z(raw)
        return DeskChanges(
            written=tuple(sorted(e.path for e in entries if not e.deleted)),
            deleted=tuple(sorted(e.path for e in entries if e.deleted)),
        )

    async def follow(self, desk: Desk, token: str) -> Desk:
        """Move the desk's branch to origin's after Mandate's forge committed to it: fetch, then a
        mixed reset, so the files the agents wrote stay as they are and match the commit."""
        clone_git = desk.path
        await self._git(clone_git, token, "fetch", "--quiet", "origin", desk.branch)
        await self._git(clone_git, None, "reset", "--quiet", "--mixed", f"origin/{desk.branch}")
        head = (await self._git(clone_git, None, "rev-parse", "HEAD")).strip()
        return Desk(path=desk.path, branch=desk.branch, head=head)

    def read_file(self, desk: Desk, path: str) -> bytes:
        """A file on the desk by its repo path; a path that leaves the desk is refused."""
        target = (desk.path / path).resolve()
        if not target.is_relative_to(desk.path.resolve()) or ".." in path.split("/"):
            raise DeskError(f"{path!r} is not a path on the desk")
        return target.read_bytes()

    async def remove(self, programme: str, initiative: str, repo: str) -> None:
        """Remove the initiative's desk worktree (its branch stays in the clone)."""
        desk = self.desk_path(programme, initiative, repo)
        clone = self._clone_path(programme, repo)
        if desk.exists():
            await self._git(clone, None, "worktree", "remove", "--force", str(desk))

    def git_environment(self, token: str | None) -> dict[str, str]:
        """Only what git needs: no inherited GIT_* or global config, no credential helper."""
        env = {name: os.environ[name] for name in _PASSED_ON if name in os.environ}
        settings = [
            ("safe.directory", "*"),
            ("credential.helper", ""),
            ("core.askPass", ""),
        ]
        if token:
            basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
            settings.append(("http.extraHeader", f"Authorization: Basic {basic}"))
        env.update(
            HOME=self._home,
            GIT_CONFIG_NOSYSTEM="1",
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_TERMINAL_PROMPT="0",
            GIT_CONFIG_COUNT=str(len(settings)),
        )
        for index, (key, value) in enumerate(settings):
            env[f"GIT_CONFIG_KEY_{index}"] = key
            env[f"GIT_CONFIG_VALUE_{index}"] = value
        return env

    async def _git(self, cwd: Path, token: str | None, *args: str) -> str:
        try:
            result = await run_process(
                ["git", *args],
                cwd,
                self.git_environment(token),
                self._settings.git_timeout_seconds,
                self._settings.max_output_bytes,
            )
        except ProcessTimeoutError as error:
            raise DeskError(f"git {args[0]} timed out") from error
        if result.exit_code != 0:
            detail = (result.stderr.strip().splitlines() or [""])[-1][:200]
            raise DeskError(f"git {args[0]} failed: {detail}")
        return result.stdout
