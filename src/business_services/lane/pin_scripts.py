"""The port to the pinned release's scripts (ADR-014; the registry of implementations is
`PinScriptsBackendType`). Callers get the run as it ended; the engine's pin-script rules decide whether to
trust it."""

from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

from src.models.pin_script_models import PinTree, ScriptRun


class PinScriptsError(RuntimeError):
    """A pin script could not be run at all (the pin folder is not the pin, a time limit, a bad
    argument). Not a verdict: the step stops and escalates."""


class PinScripts(Protocol):
    """Runs the pin's check.py, attest.py and board_plan.py with `python3 -I`, from the pin's own
    tree, against a desk."""

    async def check(
        self, pin: PinTree, node: str, item_id: str, desk: Path, ref: str | None
    ) -> ScriptRun:
        """check.py <node> <id> --repo <desk> [--ref <ref>] --json."""
        ...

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
        """attest.py; `token` (the gate App's) reaches only its gh calls, and only when given."""
        ...

    async def board_plan(
        self,
        pin: PinTree,
        item_id: str,
        prd: Path,
        manifests: Sequence[tuple[Path, str]],
        reached: Sequence[str],
        stopped: bool,
    ) -> ScriptRun:
        """board_plan.py --id <id> --prd <prd> [--manifest <path> --repo <owner/name>]... --reached
        <steps> [--stopped]."""
        ...
