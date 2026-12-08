"""Reads and writes the attestation in a gate's Approve body. Pure: no IO, no clock.

The body is one YAML document with the single key `attestation`, or exactly one fenced yaml
block and nothing else. Duplicate keys, anchors, aliases, tags and several documents are refused,
and every scalar is read as text before it is typed. The record is the pin's `AttestRecord`
(attest.py prints it); the one field Mandate sets is `stamp.model`, the decider's.
"""

import re
from collections.abc import Mapping

import yaml
from pydantic import ValidationError

from src.engine.gates.plain_yaml import list_of, mapping_of, read_plain_yaml
from src.models.pin_script_models import AttestRecord

_FENCED = re.compile(r"\A\s*```yaml[ \t]*\n(?P<inner>.*)\n```\s*\Z", re.DOTALL)
_NOT_ONE_BLOCK = "the Approve body is neither one YAML document nor exactly one yaml fenced block"
_WHOLE_NUMBER = re.compile(r"[1-9][0-9]*")


def _yaml_text(body: str) -> str | None:
    """The YAML of a body: the whole body, or the one fenced yaml block that is the whole body."""
    text = body.replace("\r\n", "\n")
    if not text.lstrip().startswith("```"):
        return text
    found = _FENCED.match(text)
    if found is None or "\n```" in "\n" + found.group("inner"):
        return None
    return found.group("inner")


def _fields(data: Mapping[str, object]) -> dict[str, object] | str:
    """The contract's hyphenated keys as field names; any key with an underscore is unknown."""
    out: dict[str, object] = {}
    for key, value in data.items():
        if "_" in key:
            return f"unknown field {key}"
        name = key.replace("-", "_")
        nested = mapping_of(value)
        listed = list_of(value)
        if name == "stamp" and nested is not None:
            inner = _fields(nested)
            if isinstance(inner, str):
                return inner
            value = inner
        elif name == "upstream_heads" and listed is not None:
            items: list[object] = []
            for item in listed:
                fields = mapping_of(item)
                converted = _fields(fields) if fields is not None else item
                if isinstance(converted, str):
                    return converted
                items.append(converted)
            value = items
        out[name] = value
    return out


def record_from_document(document: Mapping[str, object]) -> AttestRecord | str:
    """The record of a parsed document (the value under `attestation`), or the reason it is
    refused, naming each field."""
    fields = _fields(document)
    if isinstance(fields, str):
        return f"the attestation is refused: {fields}"
    number = fields.get("pull_request")
    if isinstance(number, str) and _WHOLE_NUMBER.fullmatch(number) is None:
        return (
            "the attestation is refused: attestation.pull-request must be a positive whole number"
        )
    try:
        return AttestRecord.model_validate(fields)
    except ValidationError as error:
        named: list[str] = []
        for item in error.errors():
            where = "attestation." + ".".join(str(part).replace("_", "-") for part in item["loc"])
            where = where.removesuffix(".")
            if item["type"] == "missing":
                named.append(f"{where} is missing")
            elif item["type"] == "extra_forbidden":
                named.append(f"{where} is not a field of the attestation")
            else:
                named.append(f"{where}: {item['msg']}")
        return "the attestation is refused: " + "; ".join(sorted(set(named)))


def read_approve_record(body: str) -> AttestRecord | str:
    """The attestation in an Approve body, or the reason it is not one (names the field)."""
    text = _yaml_text(body)
    if text is None:
        return _NOT_ONE_BLOCK
    read = read_plain_yaml(text)
    if read.problem is not None:
        return read.problem
    top = mapping_of(read.document)
    if top is None or "attestation" not in top:
        return "the Approve carries no attestation"
    if set(top) != {"attestation"}:
        return "the Approve body has a key besides attestation"
    inner = mapping_of(top["attestation"])
    if inner is None:
        return "the attestation is not a mapping"
    return record_from_document(inner)


def approve_body(record: AttestRecord, decider_model: str) -> str:
    """The Approve's body: the record with `stamp.model` set to the decider's model, nothing else
    changed, in the form `read_approve_record` reads back."""
    document = record.model_dump(mode="json", by_alias=True)
    stamp = document["stamp"]
    if not isinstance(stamp, dict):
        raise ValueError("the record's stamp is not a mapping")
    stamp["model"] = decider_model
    return yaml.safe_dump({"attestation": document}, sort_keys=False, default_flow_style=False)
