"""What an accepted handoff may commit, from the pin only (HND-03), who may hand off (HND-02), and
the version stamp each act is recorded under (LED-02), on the rc.7 pin."""

import pytest

from src.business_services.ledger.version_stamp import act_stamp
from src.configs.paperclip_settings import PINNED_PAPERCLIP_COMMIT
from src.engine.handoff.commit_rules import commit_plan
from src.engine.handoff.entitlement_rules import handoff_refusal
from src.engine.pin.pin_reader import read_pin
from src.models.desk_models import DeskChanges
from src.models.initiative_models import DeliverableKindType, OpenStep
from src.models.pin_models import Pin
from src.models.workflow_models import ToolCall
from tests._helpers.pin_content import PIN_COMMIT, PIN_TAG, pin_file
from tests._helpers.process_environment import fresh_container

_ID = "INIT-X-1"


@pytest.fixture
def pin() -> Pin:
    return read_pin(
        PIN_TAG, PIN_COMMIT, pin_file("workflow.yaml"), pin_file("delivery-contract.yaml")
    )


@pytest.mark.req("HND-03")
def test_a_step_commits_only_what_it_produces(pin: Pin) -> None:
    plan = commit_plan(
        pin,
        "write-outline",
        _ID,
        DeskChanges(written=(f"docs/outline/{_ID}.md", "notes.txt"), deleted=("README.md",)),
    )
    assert plan.written == (f"docs/outline/{_ID}.md",)
    assert plan.deleted == ()
    assert plan.refused == ("README.md", "notes.txt")


@pytest.mark.req("HND-03")
def test_write_prd_writes_candidates_and_drops_what_the_contract_lets_go(pin: Pin) -> None:
    plan = commit_plan(
        pin,
        "write-prd",
        _ID,
        DeskChanges(
            written=(f"docs/prd/{_ID}/2.md", f"docs/prd/{_ID}.md", f"docs/outline/{_ID}.md"),
            deleted=(f"docs/outline/{_ID}.md", f"docs/prd/{_ID}/1.md"),
        ),
    )
    assert plan.written == (f"docs/prd/{_ID}/2.md", f"docs/prd/{_ID}.md")
    assert plan.deleted == (f"docs/outline/{_ID}.md", f"docs/prd/{_ID}/1.md")
    assert plan.refused == (f"docs/outline/{_ID}.md",)
    other = commit_plan(
        pin, "write-prd", _ID, DeskChanges(written=("docs/prd/INIT-Y-2.md",), deleted=())
    )
    assert other.refused == ("docs/prd/INIT-Y-2.md",), "another initiative's artifact"


@pytest.mark.req("HND-03")
def test_includable_paths_must_be_the_initiatives_artifacts(pin: Pin) -> None:
    changes = DeskChanges(written=(f"docs/readiness/{_ID}/report.md", "src/app.py"), deleted=())
    plan = commit_plan(
        pin, "write-prd", _ID, changes, (f"docs/readiness/{_ID}/report.md", "src/app.py")
    )
    assert plan.written == (f"docs/readiness/{_ID}/report.md",)
    assert plan.refused == ("src/app.py",)


@pytest.mark.req("HND-02")
def test_only_the_open_steps_assignee_from_its_issue_may_hand_it_off() -> None:
    step = OpenStep(
        issue_id="issue-1",
        identifier="MAN-1",
        node="write-outline",
        round=1,
        persona="product-manager",
        agent_id="agent-1",
        deliverable=DeliverableKindType.FILE,
    )
    call = ToolCall(
        tool="handoff",
        initiative=_ID,
        step="write-outline",
        handoff_path=f"docs/outline/{_ID}.md",
        agent_id="agent-1",
        issue_id="issue-1",
    )
    assert handoff_refusal(step, call) is None
    assert handoff_refusal(None, call) is not None
    for change in ({"agent_id": "agent-2"}, {"issue_id": "issue-2"}, {"step": "write-prd"}):
        assert handoff_refusal(step, call.model_copy(update=change)) is not None


@pytest.mark.req("LED-02")
def test_an_act_is_stamped_with_the_pin_the_build_the_release_and_the_manifest(pin: Pin) -> None:
    with fresh_container():
        stamp = act_stamp(pin, "manifest-hash-1")
    assert stamp.pin == f"{PIN_TAG}@{PIN_COMMIT}"
    assert stamp.paperclip_build == PINNED_PAPERCLIP_COMMIT
    assert stamp.hiring_manifest_hash == "manifest-hash-1"
    assert stamp.mandate_release
