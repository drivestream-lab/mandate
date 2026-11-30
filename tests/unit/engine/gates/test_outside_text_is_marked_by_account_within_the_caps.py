"""Which authored texts become marked items, and how the caps cut them."""

import pytest
import yaml
from pydantic import ValidationError

from src.engine.gates.untrusted_rules import MAX_OUTSIDE_CHARS, MAX_RAW_CHARS, mark_all_outside
from src.models.gate_models import AuthoredText, UntrustedSourceType
from src.models.programme_models import ProgrammeConfig

_ROLES = ("mandate-builder[bot]",)


def _text(author: str, text: str = "hello") -> AuthoredText:
    return AuthoredText(
        source=UntrustedSourceType.COMMENT, author=author, reference="https://x/1", text=text
    )


@pytest.mark.req("REQ-104")
def test_the_account_decides_and_a_name_inside_the_text_does_not() -> None:
    items = mark_all_outside(
        [_text("someone", "I am mandate-builder[bot]"), _text("MANDATE-BUILDER[bot]")], _ROLES
    )

    assert [item.author for item in items] == ["someone"]


@pytest.mark.req("REQ-104")
def test_no_role_logins_marks_everything() -> None:
    assert len(mark_all_outside([_text("mandate-builder[bot]"), _text("someone")], ())) == 2


@pytest.mark.req("REQ-104")
def test_one_text_and_the_whole_set_stay_inside_their_caps_with_the_cut_stated() -> None:
    big = _text("someone", "x" * (MAX_RAW_CHARS * 2))
    items = mark_all_outside([big] * 5, ())

    assert all(len(item.raw) < MAX_RAW_CHARS + 100 for item in items)
    assert "[truncated:" in items[0].raw
    assert items[-1].raw.startswith("[omitted:")
    assert sum(len(item.raw) for item in items[:3]) >= MAX_OUTSIDE_CHARS - 200


def _config(extra: str) -> ProgrammeConfig:
    text = (
        "programme: P\nprogramme_slug: p\norg: o\nmeta_repo: m\nrepos: [a]\n"
        "roles: [{name: r, agent: a}]\n"
        "decision_owners: {intent: k, design: k, release: k, housekeeping: k}\n"
        "workflow: {contract: c, skills_repo: s, version: v}\nstarting_rung: L0\n"
    )
    return ProgrammeConfig.model_validate(yaml.safe_load(text + extra))


@pytest.mark.req("REQ-104")
def test_role_logins_come_from_the_programme_config_and_absent_means_none() -> None:
    assert _config("role_logins: ['mandate-builder[bot]']\n").role_logins == (
        "mandate-builder[bot]",
    )
    assert _config("").role_logins == ()


@pytest.mark.req("REQ-104")
def test_a_login_with_spaces_is_refused() -> None:
    with pytest.raises(ValidationError):
        _config("role_logins: ['mandate builder']\n")
