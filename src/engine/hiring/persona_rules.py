"""The persona override layer (HIR-02, D5): an agent's entry file is its persona, the team
practice, the shared overrides and its own overrides, in that order. Pure."""

import hashlib

from src.models.hiring_models import LoadedManifest

ENTRY_FILE = "AGENTS.md"
"""The instruction bundle's entry file Mandate writes."""

_SEPARATOR = "\n\n---\n\n"


def content_hash(text: str) -> str:
    """The hash Paperclip gives a bundle file: sha256 of its UTF-8 content."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def instructions_for(loaded: LoadedManifest, persona: str) -> str:
    """The entry file a persona's agent holds, overrides last so they win."""
    manifest = loaded.manifest
    spec = manifest.personas[persona]
    parts = [
        spec.persona_file,
        manifest.team_practice,
        *manifest.shared_overrides,
        *spec.overrides,
    ]
    return _SEPARATOR.join(loaded.texts[path].strip() for path in parts) + "\n"
