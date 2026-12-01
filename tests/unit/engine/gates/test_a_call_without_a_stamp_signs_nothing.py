"""At L2 and L3 the stamp is the deciding role's own; a call without one signs nothing, and
adding the optional stamp leaves every earlier sealed call's digest as it was."""

from uuid import UUID

import pytest

from src.engine.gates.brief import call_digest
from src.engine.gates.merge_rules import NO_CALL_STAMP, attestation_stamp
from src.models.role_output_models import CallStamp, DecidingRoleCall
from src.models.signoff_models import AttestationStamp

_GATE = UUID("00000000-0000-0000-0000-000000000001")
_BEFORE_THE_STAMP_EXISTED = "a757936c1ac2a90bad0b39ae8598bb6eb83b1faa5866a6a019ea391240b16d9c"


def _call(stamp: CallStamp | None = None) -> DecidingRoleCall:
    return DecidingRoleCall(option="approve", reasons=("r",), evidence_cited=("e",), stamp=stamp)


@pytest.mark.req("REQ-63")
def test_an_unstamped_call_gives_no_stamp_and_a_stamped_one_is_copied_not_invented() -> None:
    assert attestation_stamp(None, "o/r") == NO_CALL_STAMP
    given = CallStamp(
        role="deciding-role",
        skill="s",
        skill_version="2",
        profile="mandate",
        kind="initiative",
        model="m",
    )
    made = attestation_stamp(given, "o/r")
    assert isinstance(made, AttestationStamp)
    assert (made.role, made.skill, made.skill_version, made.profile, made.kind, made.model) == (
        "deciding-role",
        "s",
        "2",
        "mandate",
        "initiative",
        "m",
    )
    assert (made.contract_version, made.repo) == ("3", "o/r")


@pytest.mark.req("REQ-63")
def test_the_digest_of_a_call_without_a_stamp_is_what_it_was_before_the_stamp_existed() -> None:
    assert call_digest(_GATE, _call(), "n" * 16) == _BEFORE_THE_STAMP_EXISTED


@pytest.mark.req("REQ-63")
def test_a_stamp_is_part_of_the_sealed_call() -> None:
    stamp = CallStamp(role="r", skill="s", skill_version="1", profile="p", kind="k", model="m")
    assert call_digest(_GATE, _call(stamp), "n" * 16) != _BEFORE_THE_STAMP_EXISTED
