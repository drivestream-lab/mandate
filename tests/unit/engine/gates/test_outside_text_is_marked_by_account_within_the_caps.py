"""Which authored texts become marked items, and how the caps cut them."""

import pytest
import yaml
from pydantic import ValidationError

from src.engine.gates.untrusted_rules import (
    MAX_OUTSIDE_CHARS,
    MAX_OUTSIDE_ITEMS,
    MAX_RAW_CHARS,
    NOT_READ,
    mark_all_outside,
    mark_content,
)
from src.models.gate_models import (
    AuthoredText,
    CodeFile,
    GitHubContent,
    UnreadContent,
    UntrustedSourceType,
)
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
    assert items[-1].author == NOT_READ and items[-1].raw.startswith("[not shown: 2 more texts")
    assert sum(len(item.raw) for item in items[:3]) >= MAX_OUTSIDE_CHARS - 200


@pytest.mark.req("REQ-104")
def test_many_small_texts_are_counted_in_one_stated_item() -> None:
    items = mark_all_outside([_text("someone", "hi")] * 200, ())

    assert len(items) == MAX_OUTSIDE_ITEMS
    assert items[-1].raw.startswith("[not shown: 141 more texts")


@pytest.mark.req("REQ-104")
@pytest.mark.parametrize(
    "author",
    [
        "mandate-builder",
        "mandate-builder[bot]x",
        " mandate-builder[bot]",
        "mandate-builder[bot] ",
        "mandate-builder-bot",
        "xmandate-builder[bot]",
        "ghost",
    ],
)
def test_a_near_miss_of_a_role_login_is_outside(author: str) -> None:
    assert len(mark_all_outside([_text(author)], _ROLES)) == 1
    assert len(mark_all_outside([_text("ghost")], ("GHOST-not",))) == 1


@pytest.mark.req("REQ-104")
def test_only_an_exactly_listed_login_is_inside() -> None:
    assert mark_all_outside([_text("Mandate-Builder[BOT]")], _ROLES) == ()


def _content(accounts: tuple[str, ...], files: tuple[CodeFile, ...]) -> GitHubContent:
    return GitHubContent(files=files, code_accounts=accounts, code_reference="https://x/pull/1")


@pytest.mark.req("REQ-104")
def test_code_is_outside_when_any_commit_account_is_outside_even_if_the_pull_is_a_roles() -> None:
    files = (CodeFile(filename="a.py", patch="@@ +x"),)

    pushed = mark_content(_content(("mandate-builder[bot]", "someone"), files), _ROLES)
    own = mark_content(_content(("mandate-builder[bot]",), files), _ROLES)
    gone = mark_content(_content(("mandate-builder[bot]", "ghost"), files), _ROLES)

    assert [(i.source, i.author) for i in pushed] == [(UntrustedSourceType.CODE, "someone")]
    assert own == ()
    assert [i.author for i in gone] == ["ghost"]


@pytest.mark.req("REQ-104")
def test_files_without_a_patch_and_unread_content_are_stated_in_the_marked_section() -> None:
    content = GitHubContent(
        files=(CodeFile(filename="a.bin"), CodeFile(filename="b.py", patch="@@ +y")),
        code_accounts=("someone",),
        code_reference="https://x/pull/1",
        unread=(
            UnreadContent(
                source=UntrustedSourceType.COMMENT,
                account=NOT_READ,
                reference="https://x/pull/1",
                what="entries past the page limit",
            ),
        ),
    )

    raws = [item.raw for item in mark_content(content, _ROLES)]

    assert any(raw.startswith("[1 files not shown: no patch") and "a.bin" in raw for raw in raws)
    assert "[not shown: entries past the page limit]" in raws


@pytest.mark.req("REQ-104")
def test_a_role_accounts_own_binary_file_leaves_no_note() -> None:
    content = _content(("mandate-builder[bot]",), (CodeFile(filename="a.bin"),))

    assert mark_content(content, _ROLES) == ()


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
