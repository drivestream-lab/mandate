"""The ledger's hash chain detects any edit and any deletion (LED-01), and keys are one per act."""

from datetime import UTC, datetime

import pytest
from hypothesis import given
from hypothesis import strategies as st

from src.engine.ledger.hash_chain import FloatInPayloadError, seal_entry, verify_chain
from src.engine.ledger.idempotency_key import IdempotencyKeyError, idempotency_key
from src.models.ledger_models import (
    GENESIS_HASH,
    ChainProblemType,
    LedgerEntryDraft,
    LedgerEntryType,
    StoredLedgerEntry,
    VersionStamp,
)

_STAMP = VersionStamp(pin="v3.0.0-rc.7@7a1dd09", paperclip_build="a665ed6", mandate_release="dev")
_TIME = datetime(2026, 12, 9, tzinfo=UTC)
_actors = st.sampled_from(["agent-pm", "mandate-test-2", "person-kd"])
_payloads = st.dictionaries(
    st.text(min_size=1, max_size=5), st.one_of(st.integers(), st.text(max_size=8)), max_size=3
)


def _chain(actors: list[str], payloads: list[dict[str, int | str]]) -> list[StoredLedgerEntry]:
    entries: list[StoredLedgerEntry] = []
    previous = GENESIS_HASH
    for index, (actor, payload) in enumerate(zip(actors, payloads), start=1):
        draft = LedgerEntryDraft(
            idempotency_key=f"sandbox/INIT-X-001/write-prd/{index}/check",
            entry_type=LedgerEntryType.OPERATOR_TRIGGER,
            programme="sandbox",
            initiative="INIT-X-001",
            lane="pm-lane",
            actor=actor,
            version_stamp=_STAMP,
            payload=dict(payload),
        )
        sealed = seal_entry(draft, previous)
        entries.append(
            StoredLedgerEntry(**sealed.model_dump(), sequence=index * 10, recorded_at=_TIME)
        )
        previous = sealed.entry_hash
    return entries


_chains = st.integers(min_value=1, max_value=8).flatmap(
    lambda size: st.tuples(
        st.lists(_actors, min_size=size, max_size=size),
        st.lists(_payloads, min_size=size, max_size=size),
    )
)


@pytest.mark.req("LED-01")
@given(_chains)
def test_an_untouched_chain_is_intact_in_any_order(
    chain: tuple[list[str], list[dict[str, int | str]]],
) -> None:
    entries = _chain(*chain)
    assert verify_chain(entries, anchor_head=entries[-1].entry_hash).intact
    assert verify_chain(list(reversed(entries))).intact


@pytest.mark.req("LED-01")
@given(_chains, st.data())
def test_any_edit_of_any_entry_is_detected(
    chain: tuple[list[str], list[dict[str, int | str]]], data: st.DataObject
) -> None:
    entries = _chain(*chain)
    index = data.draw(st.integers(min_value=0, max_value=len(entries) - 1))
    field = data.draw(st.sampled_from(["actor", "payload", "step", "authoriser", "lane"]))
    original = entries[index]
    changed_value: object = {"edited": 1} if field == "payload" else "edited"
    if getattr(original, field) == changed_value:
        changed_value = "edited-again" if field != "payload" else {"edited": 2}
    entries[index] = original.model_copy(update={field: changed_value})
    verification = verify_chain(entries)
    assert not verification.intact
    assert ChainProblemType.HASH_MISMATCH in {p.problem for p in verification.problems}


@pytest.mark.req("LED-01")
@given(_chains, st.data())
def test_any_deletion_is_detected(
    chain: tuple[list[str], list[dict[str, int | str]]], data: st.DataObject
) -> None:
    entries = _chain(*chain)
    head = entries[-1].entry_hash
    index = data.draw(st.integers(min_value=0, max_value=len(entries) - 1))
    del entries[index]
    assert not verify_chain(entries, anchor_head=head).intact
    if index < len(entries):
        assert not verify_chain(entries).intact


@pytest.mark.req("LED-01")
def test_a_rewritten_suffix_with_recomputed_hashes_misses_the_anchor() -> None:
    entries = _chain(["agent-pm"] * 3, [{"n": 1}, {"n": 2}, {"n": 3}])
    head = entries[-1].entry_hash
    forged = _chain(["agent-pm"] * 3, [{"n": 1}, {"n": 2}, {"n": 99}])
    assert verify_chain(forged).intact
    assert not verify_chain(forged, anchor_head=head).intact


@pytest.mark.req("LED-01")
def test_two_entries_after_one_are_a_fork() -> None:
    entries = _chain(["agent-pm"] * 2, [{"n": 1}, {"n": 2}])
    other = _chain(["agent-pm"] * 2, [{"n": 1}, {"n": 3}])[1].model_copy(update={"sequence": 30})
    problems = {p.problem for p in verify_chain([*entries, other]).problems}
    assert ChainProblemType.FORK in problems


def test_a_float_in_a_payload_is_refused() -> None:
    draft = LedgerEntryDraft(
        idempotency_key="k",
        entry_type=LedgerEntryType.OPERATOR_TRIGGER,
        programme="sandbox",
        actor="person-kd",
        version_stamp=_STAMP,
        payload={"ratio": 0.5},
    )
    with pytest.raises(FloatInPayloadError):
        seal_entry(draft, GENESIS_HASH)


@pytest.mark.req("LED-03")
def test_one_act_has_one_key_and_different_acts_differ() -> None:
    first = idempotency_key("sandbox", "INIT-X-001", "write-prd", 1, "check")
    assert first == idempotency_key("sandbox", "INIT-X-001", "write-prd", 1, "check")
    assert first != idempotency_key("sandbox", "INIT-X-001", "write-prd", 2, "check")
    assert first != idempotency_key("sandbox", "INIT-X-001", None, 1, "check")
    assert idempotency_key("sandbox", None, None, 1, "start") == "sandbox/-/-/1/start"


@pytest.mark.req("LED-03")
@pytest.mark.parametrize("part", ["", "a/b", "-", " x"])
def test_a_key_part_that_could_collide_is_refused(part: str) -> None:
    with pytest.raises(IdempotencyKeyError):
        idempotency_key("sandbox", part, "write-prd", 1, "check")


def test_attempts_start_at_one() -> None:
    with pytest.raises(IdempotencyKeyError):
        idempotency_key("sandbox", "INIT-X-001", "write-prd", 0, "check")
