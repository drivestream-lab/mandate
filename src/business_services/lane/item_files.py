"""Reads the files of one work item from its branch, to be attached to a step or decision issue.

The agents cannot see the item's branch, so Mandate hands them what they need as issue documents:
read-only copies at one commit, under `input_key` names, untrusted. The same set goes to a step
and to a decision, so the decider judges the files it is asked about.
"""

from src.engine.lane.lane_rules import MAX_FILE_BYTES
from src.infra_services.github_forge_service import GitHubForgeService

MAX_INPUT_FILES = 20
"""The most files of the item attached to one issue as inputs."""


def item_file_paths(tree: tuple[str, ...], initiative: str) -> list[str]:
    """The files of this initiative under docs/ (outline, PRD candidates, promoted PRD, readiness
    papers), in a stable order and cut at the cap."""
    found = sorted(p for p in tree if p.startswith("docs/") and initiative in p)
    return found[:MAX_INPUT_FILES]


async def read_item_files(
    github: GitHubForgeService, repo: str, ref: str, initiative: str
) -> dict[str, str]:
    """The text of each such file at `ref`; one over the size limit is left out."""
    found: dict[str, str] = {}
    for path in item_file_paths(await github.read_tree_files(repo, ref), initiative):
        text = await github.read_file_text(repo, path, ref)
        if len(text.encode("utf-8")) <= MAX_FILE_BYTES:
            found[path] = text
    return found
