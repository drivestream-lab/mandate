"""Reads a gate's signoff from a pull request snapshot. Pure: no IO, no clock.

A signoff is three things on the current head: the gate's label, an Approve whose body carries
the full attestation for this head, gate, repository and pull request, and the pull request marked ready. All three are
required, and the Approve must come from someone who holds the gate at its rung. Nothing is
assumed: a missing or unreadable part is a reason, never a pass. No timeout or default exists
here, so a gate held by a person has no signoff until that person's Approve is on the head.
"""

import hashlib
import re
from collections.abc import Mapping

from pydantic import JsonValue, TypeAdapter, ValidationError

from src.engine.gates.plain_yaml import list_of, mapping_of, read_plain_yaml

from src.models.ledger_models import RungType
from src.models.signoff_models import (
    Attestation,
    GateRule,
    PullRequestSnapshot,
    PullReview,
    ReviewerKindType,
    ReviewStateType,
    SignoffAssessment,
    SignoffReading,
)

_FENCED = re.compile(r"\A\s*```yaml[ \t]*\n(?P<inner>.*)\n```\s*\Z", re.DOTALL)
_JSON_DOCUMENT = TypeAdapter(dict[str, JsonValue])
_NOT_ONE_BLOCK = "the Approve body is neither one YAML document nor exactly one yaml fenced block"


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


def attestation_from_document(document: Mapping[str, object]) -> Attestation | str:
    """The attestation of a parsed document (the value under `attestation`), or the reason it is
    refused, naming each field."""
    fields = _fields(document)
    if isinstance(fields, str):
        return f"the attestation is refused: {fields}"
    try:
        return Attestation.model_validate(fields)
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


def read_attestation(body: str) -> Attestation | str:
    """The attestation in an Approve body, or the reason it is not one (names the field).

    The body is one YAML document with the single key `attestation`, or exactly one fenced yaml
    block and nothing else. Duplicate keys, anchors, aliases, tags and several documents are
    refused, and every scalar is read as text before it is typed.
    """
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
    return attestation_from_document(inner)


def attestation_from_json(text: str) -> Attestation | str:
    """The attestation of the ledger's copy (the same hyphenated document, as JSON)."""
    try:
        document = _JSON_DOCUMENT.validate_json(text)
    except ValidationError:
        return "the attestation is not readable"
    return attestation_from_document(document)


def _standing_reviews(snapshot: PullRequestSnapshot) -> list[PullReview]:
    """Each reviewer's latest review that counts: a comment does not change their standing."""
    latest: dict[str, PullReview] = {}
    for review in sorted(snapshot.reviews, key=lambda item: item.submitted_at):
        if review.state in (ReviewStateType.COMMENTED, ReviewStateType.PENDING):
            continue
        latest[review.reviewer] = review
    return list(latest.values())


def attestation_problem(
    snapshot: PullRequestSnapshot, rule: GateRule, attestation: Attestation
) -> str | None:
    """Why an attestation is not for this gate, pull request and head, or None.

    Repositories compare as owner/name, case-folded, the owner being the programme's.
    """
    here = snapshot.ref.qualified(snapshot.owner)
    if attestation.head != snapshot.head_sha:
        return "the attestation names another head"
    if attestation.gate != rule.gate.value:
        return f"the attestation is for gate {attestation.gate}, not {rule.gate.value}"
    if attestation.repo.casefold() != here or attestation.pull_request != snapshot.ref.number:
        return "the attestation names another repository or pull request"
    if attestation.stamp.repo.casefold() != here:
        return "the attestation stamp names another repository"
    if set(attestation.artifact_paths) != set(rule.artifact_paths):
        return (
            f"the attestation covers {sorted(attestation.artifact_paths)}, but the "
            f"{rule.gate.value} gate covers {sorted(rule.artifact_paths)}"
        )
    if rule.upstream is not None and not attestation.upstream_heads:
        return (
            f"the {rule.gate.value} gate has an upstream gate, so upstream-heads must not be empty"
        )
    return None


def assess_signoff(
    snapshot: PullRequestSnapshot, rule: GateRule, excluded: frozenset[int] = frozenset()
) -> SignoffAssessment:
    """The signoff on the current head for this gate, or the reason there is none.

    Whoever applied the label or marked the pull request ready does not matter; the decision is
    the holder's attested Approve on this head, for this gate, repository and pull request.
    """
    if snapshot.base_ref != rule.branch:
        return _refused(
            f"the pull request merges into {snapshot.base_ref}, not {rule.branch}, "
            f"which gate {rule.gate.value} decides"
        )
    if rule.approved_label not in snapshot.labels:
        return _refused(f"the gate label {rule.approved_label} is not on the pull request")
    if snapshot.is_draft:
        return _refused("the pull request is not marked ready")
    approves = [
        review
        for review in _standing_reviews(snapshot)
        if review.review_id not in excluded
        and review.state is ReviewStateType.APPROVED
        and review.commit_id == snapshot.head_sha
    ]
    if not approves:
        return _refused(f"no Approve stands on the current head {snapshot.head_sha}")
    problems: list[str] = []
    matching: list[tuple[PullReview, Attestation]] = []
    for review in approves:
        attestation = read_attestation(review.body)
        if isinstance(attestation, str):
            problems.append(attestation)
        else:
            problem = attestation_problem(snapshot, rule, attestation)
            if problem is None:
                matching.append((review, attestation))
            else:
                problems.append(problem)
    if not matching:
        return _refused(problems[0])
    refusals: list[str] = []
    for review, attestation in matching:
        if review.reviewer not in rule.holders:
            refusals.append(
                f"{review.reviewer} does not hold the gate {rule.gate.value} at {rule.rung.value}"
            )
        elif rule.rung is RungType.L0 and review.reviewer_kind is not ReviewerKindType.USER:
            refusals.append(
                f"{review.reviewer} is a {review.reviewer_kind.value} account; "
                f"an L0 gate is decided by a person"
            )
        else:
            return SignoffAssessment(
                signoff=SignoffReading(
                    signer=review.reviewer,
                    label=rule.approved_label,
                    head_sha=snapshot.head_sha,
                    review_id=review.review_id,
                    body_digest=hashlib.sha256(review.body.encode()).hexdigest(),
                    signed_at=review.submitted_at,
                    attestation=attestation,
                ),
                reason=None,
            )
    return _refused("; ".join(refusals))


def _refused(reason: str) -> SignoffAssessment:
    return SignoffAssessment(signoff=None, reason=reason)
