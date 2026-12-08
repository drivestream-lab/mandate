"""The round the judge is in, and the extra rounds an `extend` granted (once, in an earlier round or
in this round's escalation), are read from the judge's manifest; the walk's last node and the
phrase that asks the forge to push the branch come from Mandate's policy file."""

from pathlib import Path

import pytest

from src.engine.lane.forge_rules import read_round_ledger
from src.engine.lane.policy_rules import parse_delivery_authority
from src.models.step_route_models import RoundLedger

pytestmark = pytest.mark.req("REQ-23")

_CHOICES = ("accept", "extend", "upstream", "stop")
_POLICY = Path(__file__).resolve().parents[4] / "policy" / "delivery-authority.yaml"


def _manifest(body: str) -> str:
    return f"# report\n\n## manifest\n```json\n{body}\n```\n"


def test_the_round_and_the_extension_of_an_earlier_round_are_read() -> None:
    text = _manifest(
        '{"round": 6, "history": [{"round": 1}, {"round": 2, "choice": "extend", '
        '"extra_rounds": 2}]}'
    )
    assert read_round_ledger(text, _CHOICES) == RoundLedger(round_number=6, extension_rounds=2)


def test_an_extend_granted_in_this_rounds_escalation_counts() -> None:
    text = _manifest(
        '{"round": 5, "history": [], "escalation": {"choice": "extend", "extra_rounds": 3}}'
    )
    assert read_round_ledger(text, _CHOICES) == RoundLedger(round_number=5, extension_rounds=3)
    plain = _manifest('{"round": 5, "escalation": {"choice": "stop"}}')
    assert read_round_ledger(plain, _CHOICES) == RoundLedger(round_number=5, extension_rounds=0)
    other = _manifest('{"round": 5, "escalation": {"choice": "grow", "extra_rounds": 3}}')
    assert isinstance(read_round_ledger(other, _CHOICES), str)


@pytest.mark.parametrize(
    "text",
    [
        "no manifest here",
        _manifest('{"history": []}'),
        _manifest('{"round": 0}'),
        _manifest('{"round": "2"}'),
        _manifest('{"round": 2, "history": [{"choice": "extend", "extra_rounds": "2"}]}'),
        _manifest("[1]"),
    ],
)
def test_a_manifest_without_a_usable_ledger_is_named_not_guessed(text: str) -> None:
    assert isinstance(read_round_ledger(text, _CHOICES), str)


def test_the_policy_names_the_last_node_and_the_push_phrase() -> None:
    policy = parse_delivery_authority(_POLICY.read_text("utf-8"))
    assert policy.last_node and policy.push_phrase
