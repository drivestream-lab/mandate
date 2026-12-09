"""Read the handoff from an artifact's manifest: the json block under `## manifest`.

Pure: the caller hands in the artifact's text. A missing section, block or handoff is refused,
as is a forge baton with a key the pin owns or a placeholder left unfilled.
"""

import re

from pydantic import BaseModel, ConfigDict, ValidationError

from src.models.pin_models import ManifestHandoff

_MANIFEST_HEADING = re.compile(r"^##[ \t]+manifest[ \t]*$", re.MULTILINE | re.IGNORECASE)
_NEXT_HEADING = re.compile(r"^##[ \t]+\S", re.MULTILINE)
_JSON_BLOCK = re.compile(r"```json[ \t]*\n(.*?)\n```", re.DOTALL)
_PLACEHOLDER = re.compile(r"[{}]")


class ManifestRefusedError(ValueError):
    """The manifest's handoff cannot be read; the message is the cause."""


class _ManifestWithHandoff(BaseModel):
    model_config = ConfigDict(extra="ignore")

    handoff: ManifestHandoff


def manifest_block(artifact_text: str) -> str:
    """The json text under the artifact's `## manifest` heading."""
    found = _MANIFEST_HEADING.search(artifact_text)
    if found is None:
        raise ManifestRefusedError("the artifact has no `## manifest` section")
    section = artifact_text[found.end() :]
    following = _NEXT_HEADING.search(section)
    block = _JSON_BLOCK.search(section[: following.start()] if following else section)
    if block is None:
        raise ManifestRefusedError("no ```json block under `## manifest`")
    return block.group(1)


def read_handoff(artifact_text: str) -> ManifestHandoff:
    """The manifest's handoff, refused when it is missing, malformed or has a loose placeholder."""
    block = manifest_block(artifact_text)
    try:
        handoff = _ManifestWithHandoff.model_validate_json(block).handoff
    except (ValueError, ValidationError) as error:
        raise ManifestRefusedError(f"the manifest has no readable handoff: {error}") from error
    baton = handoff.forge
    if baton is not None:
        values = [baton.title, baton.body_from, baton.comment_from, baton.head_ref, baton.base_ref]
        loose = [v for v in (*values, *baton.includable) if v and _PLACEHOLDER.search(v)]
        if loose:
            raise ManifestRefusedError(f"handoff.forge has an unfilled placeholder in {loose[0]!r}")
    return handoff
