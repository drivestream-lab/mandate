"""The ledger's hash chain: how an entry is hashed, linked and checked. Pure: no IO, no clock.

An entry's hash covers a canonical JSON encoding (sorted keys, fixed separators) of everything
the writer supplies and the previous hash. The sequence and recorded_at are the database's and
are assigned after the hash is fixed, so they are not covered; entries are linked by hash, never
by sequence. A payload may not hold a float, so the bytes hashed never depend on how a number is
printed.

Verification walks the chain from the genesis hash. It reports an entry whose content no longer
matches its hash, a fork, a missing start, an entry no link reaches, and a sequence that does
not rise along the links. Any edit, and any deletion before the last entry, breaks one of
these. Cutting entries off the end is seen only against an anchor: the head hash kept outside
the table (the signed checkpoint is a later wave, EOQ-10).
"""

import hashlib
import json
from collections.abc import Sequence

from pydantic import JsonValue

from src.models.ledger_models import (
    GENESIS_HASH,
    ChainProblem,
    ChainProblemType,
    ChainVerification,
    LedgerEntryDraft,
    SealedLedgerEntry,
    StoredLedgerEntry,
)

_ENTRY_SCHEME = "mandate.ledger.entry.v1"


class FloatInPayloadError(ValueError):
    """A ledger payload held a float, whose text can differ between parsers."""


def canonical_entry_json(draft: LedgerEntryDraft, previous_hash: str) -> str:
    """The text an entry's hash covers; equal content always encodes to equal text."""
    _refuse_floats(draft.payload)
    content = draft.model_dump(mode="json")
    content["scheme"] = _ENTRY_SCHEME
    content["previous_hash"] = previous_hash
    return json.dumps(content, sort_keys=True, separators=(",", ":"), allow_nan=False)


def entry_hash(draft: LedgerEntryDraft, previous_hash: str) -> str:
    return hashlib.sha256(canonical_entry_json(draft, previous_hash).encode("utf-8")).hexdigest()


def seal_entry(draft: LedgerEntryDraft, previous_hash: str) -> SealedLedgerEntry:
    """Link a draft to the entry before it and give it its own hash."""
    return SealedLedgerEntry(
        **draft.model_dump(),
        previous_hash=previous_hash,
        entry_hash=entry_hash(draft, previous_hash),
    )


def _draft_of(entry: SealedLedgerEntry) -> LedgerEntryDraft:
    return LedgerEntryDraft.model_validate(
        entry.model_dump(include=set(LedgerEntryDraft.model_fields))
    )


def verify_chain(
    entries: Sequence[StoredLedgerEntry], anchor_head: str | None = None
) -> ChainVerification:
    """Everything wrong with the chain. The order of entries carries no meaning. With the anchor
    (the head hash kept outside the table), entries cut off the end are found too."""
    problems: list[ChainProblem] = []
    for entry in entries:
        if entry_hash(_draft_of(entry), entry.previous_hash) != entry.entry_hash:
            problems.append(_problem(ChainProblemType.HASH_MISMATCH, entry, "content changed"))
    by_previous: dict[str, list[StoredLedgerEntry]] = {}
    for entry in entries:
        by_previous.setdefault(entry.previous_hash, []).append(entry)
    for previous, followers in by_previous.items():
        for extra in sorted(followers, key=lambda item: item.sequence)[1:]:
            problems.append(_problem(ChainProblemType.FORK, extra, f"also follows {previous}"))
    walked = _walk(by_previous)
    if entries and not walked:
        problems.append(
            ChainProblem(
                problem=ChainProblemType.BAD_START,
                sequence=None,
                detail="no entry links to the genesis hash",
            )
        )
    reached = {entry.sequence for entry in walked}
    for entry in entries:
        if entry.sequence not in reached:
            problems.append(_problem(ChainProblemType.UNREACHABLE_ENTRY, entry, "no link to it"))
    for before, after in zip(walked, walked[1:]):
        if after.sequence <= before.sequence:
            problems.append(_problem(ChainProblemType.SEQUENCE_ORDER, after, "sequence falls"))
    if anchor_head is not None:
        head = walked[-1].entry_hash if walked else GENESIS_HASH
        if head != anchor_head:
            problems.append(
                ChainProblem(
                    problem=ChainProblemType.HEAD_MISMATCH,
                    sequence=None,
                    detail="the chain does not end at the anchored head",
                )
            )
    return ChainVerification(entries_checked=len(entries), problems=tuple(problems))


def _walk(by_previous: dict[str, list[StoredLedgerEntry]]) -> list[StoredLedgerEntry]:
    """Follow the links from genesis, taking the lowest sequence at a fork, never looping."""
    walked: list[StoredLedgerEntry] = []
    visited: set[str] = set()
    link = GENESIS_HASH
    while True:
        followers = by_previous.get(link)
        if not followers:
            return walked
        step = min(followers, key=lambda item: item.sequence)
        walked.append(step)
        if step.entry_hash in visited:
            return walked
        visited.add(step.entry_hash)
        link = step.entry_hash


def _problem(kind: ChainProblemType, entry: StoredLedgerEntry, detail: str) -> ChainProblem:
    return ChainProblem(problem=kind, sequence=entry.sequence, detail=detail)


def _refuse_floats(value: JsonValue) -> None:
    if isinstance(value, float):
        raise FloatInPayloadError("a ledger payload may not hold a float")
    if isinstance(value, dict):
        for item in value.values():
            _refuse_floats(item)
    elif isinstance(value, list):
        for item in value:
            _refuse_floats(item)
