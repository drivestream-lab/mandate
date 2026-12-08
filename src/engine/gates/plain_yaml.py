# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
"""Reads one plain YAML document as text. Pure: no IO.

PyYAML's event and loader classes are not typed, so the untyped surface is kept in this one file
and what leaves it is typed. Every scalar is text (the caller types it afterwards), a repeated
key is refused, and so are anchors, aliases, tags and anything but exactly one document.
"""

from collections.abc import Hashable
from typing import NamedTuple

import yaml


class _TextLoader(yaml.BaseLoader):
    """A loader that reads every scalar as text and refuses a repeated key."""

    def construct_mapping(
        self, node: yaml.MappingNode, deep: bool = False
    ) -> dict[Hashable, object]:
        found: dict[Hashable, object] = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            if not isinstance(key, str):
                raise yaml.constructor.ConstructorError(
                    None, None, "a key must be text", key_node.start_mark
                )
            if key in found:
                raise yaml.constructor.ConstructorError(
                    None, None, f"the key {key} appears twice", key_node.start_mark
                )
            found[key] = self.construct_object(value_node, deep=deep)
        return found


def _plain_problem(text: str, subject: str) -> str | None:
    """Why the text is not one plain YAML document: anchors, aliases, tags, none or several."""
    documents = 0
    for event in yaml.parse(text, Loader=yaml.BaseLoader):
        if isinstance(event, yaml.DocumentStartEvent):
            documents += 1
        elif isinstance(event, yaml.AliasEvent) or getattr(event, "anchor", None) is not None:
            return f"{subject} uses a YAML anchor or alias"
        elif getattr(event, "tag", None) is not None:
            return f"{subject} uses a YAML tag"
    return None if documents == 1 else f"{subject} is not exactly one YAML document"


class PlainDocument(NamedTuple):
    """What reading a body gives: the document as nested text, lists and mappings, or the
    reason it is refused."""

    document: object
    problem: str | None


def read_plain_yaml(
    text: str, subject: str = "the Approve body", reading: str = "an attestation"
) -> PlainDocument:
    """The one plain YAML document in the text, or the reason it is refused. `subject` names the
    text and `reading` what it was read as, in a reason."""
    try:
        problem = _plain_problem(text, subject)
        if problem is not None:
            return PlainDocument(None, problem)
        document: object = yaml.load(text, Loader=_TextLoader)
    except Exception:  # any parse failure refuses this one body and never raises past it
        return PlainDocument(None, f"{subject} is not readable as {reading}")
    return PlainDocument(document, None)


def read_named_yaml(text: str, subject: str) -> PlainDocument:
    """The one plain YAML document in the text, or the reason it is refused, with the cause named
    (a repeated key is named, with its line). Every scalar comes back as text: the caller types it,
    so a value is never coerced by YAML (a version, a number or a yes) before it is checked."""
    try:
        problem = _plain_problem(text, subject)
        if problem is not None:
            return PlainDocument(None, problem)
        document: object = yaml.load(text, Loader=_TextLoader)
    except yaml.YAMLError as error:
        cause = getattr(error, "problem", None) or "it is not valid YAML"
        mark = getattr(error, "problem_mark", None)
        where = f" (line {mark.line + 1})" if mark is not None else ""
        return PlainDocument(None, f"{subject}: {cause}{where}")
    return PlainDocument(document, None)


def mapping_of(value: object) -> dict[str, object] | None:
    """The value as a mapping with text keys, or None."""
    if not isinstance(value, dict):
        return None
    if not all(isinstance(key, str) for key in value):
        return None
    return {str(key): item for key, item in value.items()}


def list_of(value: object) -> list[object] | None:
    """The value as a list, or None."""
    if not isinstance(value, list):
        return None
    return [item for item in value]
