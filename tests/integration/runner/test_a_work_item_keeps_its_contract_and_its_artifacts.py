"""A work item's contract pin, its stop and its artifacts, against a real Postgres.

Runs as the runtime role; see tests/integration/conftest.py.
"""

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from src.database.postgres.repository.runner.work_item_repository import WorkItemRepository
from src.infra_services.postgres_service import PostgresService
from src.models.work_item_models import (
    NewWorkItemArtifact,
    WorkItemStart,
    WorkItemStateType,
    WorkItemStop,
)

_COMMIT = "a" * 40


async def _start(postgres: PostgresService, repository: WorkItemRepository) -> uuid.UUID:
    work_item_id = uuid.uuid4()
    async with postgres.transaction() as session:
        await repository.start(
            session,
            WorkItemStart(
                work_item_id=work_item_id, contract_tag="v1.2.0", contract_commit=_COMMIT
            ),
        )
    return work_item_id


def _artifact(work_item_id: uuid.UUID, name: str, valid: bool = True) -> NewWorkItemArtifact:
    return NewWorkItemArtifact(
        work_item_id=work_item_id,
        artifact_name=name,
        path=f"docs/{name}.md",
        author="role-agent-1",
        contract_version="v1.2.0",
        schema_valid=valid,
    )


@pytest.mark.req("REQ-22")
async def test_a_started_item_keeps_the_tag_and_commit_it_started_on(
    postgres: PostgresService,
) -> None:
    repository = WorkItemRepository()
    work_item_id = await _start(postgres, repository)
    async with postgres.get_session() as session:
        item = await repository.get(session, work_item_id)
    assert item is not None
    assert (item.contract_tag, item.contract_commit) == ("v1.2.0", _COMMIT)
    assert item.state == WorkItemStateType.RUNNING

    for column, value in (("contract_tag", "v9"), ("contract_commit", "b" * 40)):
        async with postgres.transaction() as session:
            with pytest.raises(DBAPIError) as refusal:
                await session.execute(
                    text(f"UPDATE runner.work_items SET {column} = :v WHERE work_item_id = :i"),
                    {"v": value, "i": work_item_id},
                )
        assert "keeps the contract it started on" in str(refusal.value)


@pytest.mark.req("REQ-22")
async def test_an_item_cannot_start_twice_or_without_a_commit(postgres: PostgresService) -> None:
    repository = WorkItemRepository()
    work_item_id = await _start(postgres, repository)
    with pytest.raises(IntegrityError):
        async with postgres.transaction() as session:
            await repository.start(
                session,
                WorkItemStart(
                    work_item_id=work_item_id, contract_tag="v2", contract_commit=_COMMIT
                ),
            )
    with pytest.raises(ValueError):
        WorkItemStart(work_item_id=uuid.uuid4(), contract_tag="v1", contract_commit="main")


@pytest.mark.req("REQ-26")
async def test_a_stopped_item_records_the_reason_and_who_stopped_it_once(
    postgres: PostgresService,
) -> None:
    repository = WorkItemRepository()
    work_item_id = await _start(postgres, repository)
    stop = WorkItemStop(work_item_id=work_item_id, reason="wrong scope", stopped_by="lead-1")
    async with postgres.transaction() as session:
        assert await repository.stop(session, stop) is True
    async with postgres.transaction() as session:
        again = stop.model_copy(update={"reason": "other", "stopped_by": "someone"})
        assert await repository.stop(session, again) is False
        assert (
            await repository.stop(session, stop.model_copy(update={"work_item_id": uuid.uuid4()}))
            is False
        )
    async with postgres.get_session() as session:
        item = await repository.get(session, work_item_id)
    assert item is not None
    assert item.state == WorkItemStateType.STOPPED
    assert (item.stop_reason, item.stopped_by) == ("wrong scope", "lead-1")


@pytest.mark.req("REQ-25")
async def test_artifacts_are_attached_with_author_version_and_schema_result(
    postgres: PostgresService,
) -> None:
    repository = WorkItemRepository()
    work_item_id = await _start(postgres, repository)
    other_id = await _start(postgres, repository)
    async with postgres.transaction() as session:
        await repository.record_artifact(session, _artifact(work_item_id, "outline"))
        await repository.record_artifact(session, _artifact(work_item_id, "plan", valid=False))
        await repository.record_artifact(session, _artifact(other_id, "outline"))
    async with postgres.get_session() as session:
        stored = await repository.artifacts(session, work_item_id)
    assert [(a.artifact_name, a.schema_valid) for a in stored] == [
        ("outline", True),
        ("plan", False),
    ]
    assert all(a.author == "role-agent-1" and a.contract_version == "v1.2.0" for a in stored)
    assert stored[0].recorded_at <= stored[1].recorded_at


@pytest.mark.req("REQ-25")
async def test_an_artifact_needs_a_known_item_and_is_never_edited(
    postgres: PostgresService,
) -> None:
    repository = WorkItemRepository()
    with pytest.raises(IntegrityError):
        async with postgres.transaction() as session:
            await repository.record_artifact(session, _artifact(uuid.uuid4(), "outline"))
    work_item_id = await _start(postgres, repository)
    async with postgres.transaction() as session:
        await repository.record_artifact(session, _artifact(work_item_id, "outline"))
    for statement in (
        "UPDATE runner.work_item_artifacts SET schema_valid = true",
        "DELETE FROM runner.work_item_artifacts",
    ):
        async with postgres.transaction() as session:
            with pytest.raises(DBAPIError) as refusal:
                await session.execute(text(statement))
        assert "permission denied" in str(refusal.value)


@pytest.mark.req("REQ-22")
async def test_the_runtime_role_cannot_delete_an_item_to_start_it_again_on_another_pin(
    postgres: PostgresService,
) -> None:
    repository = WorkItemRepository()
    work_item_id = await _start(postgres, repository)
    async with postgres.transaction() as session:
        with pytest.raises(DBAPIError) as refusal:
            await session.execute(
                text("DELETE FROM runner.work_items WHERE work_item_id = :i"), {"i": work_item_id}
            )
    assert "permission denied" in str(refusal.value)
    async with postgres.get_session() as session:
        item = await repository.get(session, work_item_id)
    assert item is not None and item.contract_tag == "v1.2.0"


@pytest.mark.req("REQ-26")
async def test_the_runtime_role_cannot_undo_or_rewrite_a_stop(postgres: PostgresService) -> None:
    repository = WorkItemRepository()
    work_item_id = await _start(postgres, repository)
    async with postgres.transaction() as session:
        await repository.stop(
            session, WorkItemStop(work_item_id=work_item_id, reason="why", stopped_by="lead-1")
        )
    for change in (
        "state = 'running', stop_reason = NULL, stopped_by = NULL",
        "stop_reason = 'other'",
        "stopped_by = 'someone'",
    ):
        async with postgres.transaction() as session:
            with pytest.raises(DBAPIError) as refusal:
                await session.execute(
                    text(f"UPDATE runner.work_items SET {change} WHERE work_item_id = :i"),
                    {"i": work_item_id},
                )
        assert "keeps its stop" in str(refusal.value)
    async with postgres.get_session() as session:
        item = await repository.get(session, work_item_id)
    assert item is not None and (item.stop_reason, item.stopped_by) == ("why", "lead-1")
