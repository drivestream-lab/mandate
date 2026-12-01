"""The pure intake rules: the standard is read from the pinned skill or nothing is checked, an
outline is judged by its sections only, the initiative id follows the contract's convention and
is the same for the same content, and a programme's first initiative must be released first.
"""

from pathlib import Path

import pytest

from src.engine.intake.outline_rules import (
    OutlineRulesError,
    initiative_id,
    outline_digest,
    outline_gaps,
    parse_outline_standard,
    walking_skeleton_refusal,
)
from src.engine.intake.programme_change_rules import programme_changes
from src.models.contract_models import Naming, WorkflowDefinition
from src.models.programme_models import ProgrammeConfig, RoleSetup

_SKILL = (
    Path(__file__).parents[3] / "fixtures" / "outline_intake" / "sign_gate_skill.md"
).read_text()
_NAMING = Naming(pattern="^[a-z][a-z0-9-]{0,19}$", max_length=20)
_STANDARD = (
    "problem",
    "users",
    "outcome",
    "out-of-scope",
    "success-measure",
    "job",
    "actors",
    "non-goals",
)


def _outline(skip: tuple[str, ...] = (), empty: tuple[str, ...] = ()) -> str:
    parts: list[str] = []
    for name in _STANDARD:
        if name in skip:
            continue
        body = "" if name in empty else "Something is said here."
        parts.append(f"## {name.replace('-', ' ').title()}\n\n{body}\n")
    return "\n".join(parts)


def _workflow(first: str | None) -> WorkflowDefinition:
    return WorkflowDefinition.model_validate(
        {
            "id": "w",
            "contract": "c/v1",
            "entrypoints": {"meta-pm": "write-outline"},
            "nodes": {},
            "kinds": {
                "initiative": {
                    "first_of_programme": first,
                    "graph": [{"block": "step", "skill": "write-outline"}],
                }
            },
        }
    )


@pytest.mark.req("REQ-11")
def test_the_standard_comes_from_the_pinned_skill_and_an_unreadable_one_stops_the_work() -> None:
    assert parse_outline_standard(_SKILL) == _STANDARD
    for broken in (
        "# A skill\n\nNo standard here.\n",
        "### Document standard at the gate\n\n- prd: intent, requirements\n",
        "### Document standard at the gate\n\n- outline:\n",
        "### Document standard at the gate\n\n- outline: problem, problem\n",
    ):
        with pytest.raises(OutlineRulesError):
            parse_outline_standard(broken)


@pytest.mark.req("REQ-11")
def test_an_outline_names_each_missing_or_empty_section() -> None:
    assert outline_gaps(_outline(), _STANDARD) == ()
    assert outline_gaps(_outline(skip=("success-measure", "users")), _STANDARD) == (
        "users",
        "success-measure",
    )
    assert outline_gaps(_outline(empty=("job",)), _STANDARD) == ("job",)
    assert outline_gaps("no headings at all", _STANDARD) == _STANDARD


@pytest.mark.req("REQ-13")
def test_the_same_content_has_one_digest_and_one_id_per_programme() -> None:
    text = _outline()
    assert outline_digest(text) == outline_digest(text.replace("\n", "\r\n") + "  \n")
    assert outline_digest(text) != outline_digest(text + "More.")
    one = initiative_id("alpha", outline_digest(text), _NAMING)
    assert one == initiative_id("alpha", outline_digest(text), _NAMING)
    assert one != initiative_id("beta", outline_digest(text), _NAMING)


@pytest.mark.req("REQ-12")
def test_an_id_that_breaks_the_contract_convention_is_refused() -> None:
    with pytest.raises(OutlineRulesError):
        initiative_id("alpha", "a" * 64, None)
    with pytest.raises(OutlineRulesError):
        initiative_id("alpha", "a" * 64, Naming(pattern="^[A-Z]+$", max_length=20))
    with pytest.raises(OutlineRulesError):
        initiative_id("alpha", "a" * 64, Naming(pattern="^[a-z0-9-]+$", max_length=5))


@pytest.mark.req("REQ-03")
def test_nothing_starts_after_the_first_initiative_until_it_is_released() -> None:
    flow = _workflow("walking-skeleton")
    assert walking_skeleton_refusal(flow, (), released=False) is None
    assert walking_skeleton_refusal(flow, ("init-1",), released=False) is not None
    assert walking_skeleton_refusal(flow, ("init-1",), released=True) is None
    with pytest.raises(OutlineRulesError):
        walking_skeleton_refusal(_workflow(None), (), released=True)


@pytest.mark.req("REQ-11")
def test_headings_in_code_fences_and_placeholder_sections_do_not_count() -> None:
    fenced_standard = "```\n### Document standard at the gate\n- outline: fake\n```\n" + _SKILL
    assert parse_outline_standard(fenced_standard) == _STANDARD
    with pytest.raises(OutlineRulesError):
        parse_outline_standard("```\n### Document standard at the gate\n- outline: a\n```\n")
    fenced = _outline(skip=("problem",)) + "\n```\n## Problem\nSaid in a fence.\n```\n"
    assert outline_gaps(fenced, _STANDARD) == ("problem",)
    for placeholder in ("TBD", "todo", "N/A", "-", "- TBD", "..."):
        text = _outline(empty=("job",)).replace("## Job\n\n", f"## Job\n\n{placeholder}\n")
        assert outline_gaps(text, _STANDARD) == ("job",)


@pytest.mark.req("REQ-13")
def test_whitespace_and_heading_case_and_punctuation_do_not_make_a_new_outline() -> None:
    text = _outline()
    squashed = text.replace("\n\n", "\n").replace("Something is", "  Something   is")
    reheaded = text.replace("## Problem", "## PROBLEM:").replace("## Job", "##   job.  ")
    assert outline_digest(text) == outline_digest(squashed) == outline_digest(reheaded)
    assert outline_digest(text) != outline_digest(text.replace("Something", "Someone"))


def _base() -> ProgrammeConfig:
    return ProgrammeConfig.model_validate(
        {
            "programme": "P",
            "programme_slug": "p",
            "org": "o",
            "meta_repo": "o/meta",
            "repos": ["o/meta"],
            "roles": [{"name": "coder", "agent": "a"}],
            "decision_owners": {"intent": "i", "design": "d", "release": "r", "housekeeping": "h"},
            "workflow": {"contract": "c/v3", "skills_repo": "o/skills", "version": "v1"},
            "starting_rung": "L0",
        }
    )


@pytest.mark.req("REQ-04")
def test_nothing_changed_is_no_change() -> None:
    assert programme_changes(_base(), _base()) == ()


@pytest.mark.req("REQ-04")
@pytest.mark.parametrize(
    ("field", "expected"),
    [
        ("repos", "repos"),
        ("roles", "roles"),
        ("decision_owners", "owners"),
        ("workflow", "workflow version"),
    ],
)
def test_each_changed_repo_role_owner_or_workflow_version_is_named(
    field: str, expected: str
) -> None:
    base = _base()
    changed = {
        "repos": ("o/meta", "o/svc"),
        "roles": (RoleSetup(name="coder", agent="b"),),
        "decision_owners": base.decision_owners.model_copy(update={"intent": "x"}),
        "workflow": base.workflow.model_copy(update={"version": "v2"}),
    }[field]
    named = programme_changes(base, base.model_copy(update={field: changed}))
    assert [c.split(":")[0] for c in named] == [expected]
