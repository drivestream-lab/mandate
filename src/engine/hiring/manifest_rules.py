"""The hiring manifest's rules (HIR-01, ADR-009): parse and validate it from content handed in,
check it against the pin, and hash it with every file it names. Pure: the caller reads the files.
"""

import hashlib
from collections.abc import Iterator, Mapping

import yaml
from pydantic import ValidationError

from src.models.hiring_models import HiringManifest, LoadedManifest
from src.models.pin_models import Pin

MANIFEST_FILE = "hiring.yaml"


class ManifestRefusedError(ValueError):
    """The manifest does not load, names a missing file, or does not fit its pin."""


def parse_manifest(text: str) -> HiringManifest:
    try:
        return HiringManifest.model_validate(yaml.safe_load(text))
    except (yaml.YAMLError, ValidationError) as error:
        raise ManifestRefusedError(f"{MANIFEST_FILE} does not load: {error}") from error


def manifest_hash(manifest_text: str, texts: Mapping[str, str]) -> str:
    """One hash over the manifest and every file it names: any change to any of them changes it."""
    digest = hashlib.sha256()
    for path, content in sorted({MANIFEST_FILE: manifest_text, **texts}.items()):
        digest.update(path.encode("utf-8") + b"\0")
        digest.update(hashlib.sha256(content.encode("utf-8")).hexdigest().encode("ascii") + b"\n")
    return digest.hexdigest()


def load_manifest(manifest_text: str, texts: Mapping[str, str]) -> LoadedManifest:
    """The manifest with the content of every file it names; a missing or empty file is refused."""
    manifest = parse_manifest(manifest_text)
    missing = [path for path in manifest.files() if not texts.get(path, "").strip()]
    if missing:
        raise ManifestRefusedError(f"missing or empty: {', '.join(missing)}")
    named = {path: texts[path] for path in manifest.files()}
    return LoadedManifest(
        manifest=manifest, texts=named, manifest_hash=manifest_hash(manifest_text, named)
    )


def manifest_refusals(manifest: HiringManifest, pin: Pin) -> Iterator[str]:
    """Every reason this manifest does not fit the pin it is for."""
    if manifest.pin != pin.version.tag or manifest.pin_commit != pin.version.commit:
        yield (
            f"the manifest is for {manifest.pin} at {manifest.pin_commit}, "
            f"not {pin.version.tag} at {pin.version.commit}"
        )
    roles = pin.contract.roles
    known_roles = {*roles.core, *roles.deciders, *roles.optional}
    pin_skills = {skill for lane in pin.contract.lanes.values() for skill in lane.skills}
    for name, persona in sorted(manifest.personas.items()):
        if persona.contract_role is not None and persona.contract_role not in known_roles:
            yield f"{name}: role {persona.contract_role} is not a role of the pin's contract"
        for skill in persona.skills:
            if skill not in pin_skills:
                yield f"{name}: skill {skill} is not a lane skill of the pin"


def check_manifest(manifest: HiringManifest, pin: Pin) -> None:
    causes = tuple(manifest_refusals(manifest, pin))
    if causes:
        raise ManifestRefusedError("; ".join(causes))
