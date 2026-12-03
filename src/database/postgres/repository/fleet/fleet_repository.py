"""Reads and writes fleet.programmes and fleet.onboardings. Every method runs in the caller's
transaction."""

from typing import Any
from uuid import UUID

from sqlalchemy import Row, select, text, update
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.database.postgres.schema.fleet.fleet_schema import OnboardingSchema, ProgrammeSchema
from src.models.fleet_models import OnboardingRecord, OnboardingStateType, ProgrammeRecord

_PROGRAMMES = ProgrammeSchema.__table__
_ONBOARDINGS = OnboardingSchema.__table__


def _record(row: Row[Any]) -> OnboardingRecord:
    return OnboardingRecord(
        onboarding_id=row.onboarding_id,
        programme=row.programme,
        company_id=row.company_id,
        meta_repo=row.meta_repo,
        input_digest=row.input_digest,
        meta_commit=row.meta_commit,
        registered_by=row.registered_by,
        state=OnboardingStateType(row.state),
        reason=row.reason,
        detail=row.detail,
        agent_ids=dict(row.agent_ids),
        updated_at=row.state_changed_at,
    )


class FleetRepository:
    """Data access for the fleet schema."""

    async def lock_programme(self, session: AsyncSession, programme: str) -> None:
        """Hold, until the transaction ends, the right to enrol this programme: one at a time."""
        await session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:subject, 17))"),
            {"subject": f"fleet:{programme}"},
        )

    async def programme(self, session: AsyncSession, programme: str) -> ProgrammeRecord | None:
        row = (
            await session.execute(select(_PROGRAMMES).where(_PROGRAMMES.c.programme == programme))
        ).first()
        if row is None:
            return None
        return ProgrammeRecord(
            programme=row.programme,
            company_id=row.company_id,
            meta_repo=row.meta_repo,
            coordinator_agent_id=row.coordinator_agent_id,
            coordinator_key_file=row.coordinator_key_file,
        )

    async def coordinated_programmes(self, session: AsyncSession) -> list[ProgrammeRecord]:
        """Every programme whose Delivery Coordinator onboarding has stored, oldest first."""
        rows = await session.execute(
            select(_PROGRAMMES)
            .where(
                _PROGRAMMES.c.coordinator_agent_id.is_not(None),
                _PROGRAMMES.c.coordinator_key_file.is_not(None),
            )
            .order_by(_PROGRAMMES.c.id)
        )
        return [
            ProgrammeRecord(
                programme=row.programme,
                company_id=row.company_id,
                meta_repo=row.meta_repo,
                coordinator_agent_id=row.coordinator_agent_id,
                coordinator_key_file=row.coordinator_key_file,
            )
            for row in rows
        ]

    async def save_programme(self, session: AsyncSession, record: ProgrammeRecord) -> None:
        """Insert the programme, or refuse a second company or meta repo for the same name."""
        await session.execute(
            postgres_insert(_PROGRAMMES)
            .values(
                programme=record.programme,
                company_id=record.company_id,
                meta_repo=record.meta_repo,
            )
            .on_conflict_do_nothing(index_elements=["programme"])
        )

    async def set_coordinator(
        self, session: AsyncSession, programme: str, agent_id: str, key_file: str
    ) -> None:
        await session.execute(
            update(_PROGRAMMES)
            .where(_PROGRAMMES.c.programme == programme)
            .values(coordinator_agent_id=agent_id, coordinator_key_file=key_file)
        )

    async def ready_enrolments(self, session: AsyncSession) -> dict[str, tuple[str, str]]:
        """Each enrolment that reached ready: its onboarding id to (programme, who registered it).
        A hire the enrolment recorded counts only for one of these."""
        rows = await session.execute(
            select(
                _ONBOARDINGS.c.onboarding_id, _ONBOARDINGS.c.programme, _ONBOARDINGS.c.registered_by
            ).where(_ONBOARDINGS.c.state == OnboardingStateType.READY.value)
        )
        return {str(row.onboarding_id): (row.programme, row.registered_by) for row in rows}

    async def find_onboarding(
        self, session: AsyncSession, company_id: str, meta_repo: str, input_digest: str
    ) -> OnboardingRecord | None:
        row = (
            await session.execute(
                select(_ONBOARDINGS).where(
                    _ONBOARDINGS.c.company_id == company_id,
                    _ONBOARDINGS.c.meta_repo == meta_repo,
                    _ONBOARDINGS.c.input_digest == input_digest,
                )
            )
        ).first()
        return None if row is None else _record(row)

    async def get_onboarding(
        self, session: AsyncSession, onboarding_id: UUID
    ) -> OnboardingRecord | None:
        row = (
            await session.execute(
                select(_ONBOARDINGS).where(_ONBOARDINGS.c.onboarding_id == onboarding_id)
            )
        ).first()
        return None if row is None else _record(row)

    async def latest_onboarding(
        self, session: AsyncSession, programme: str
    ) -> OnboardingRecord | None:
        row = (
            await session.execute(
                select(_ONBOARDINGS)
                .where(_ONBOARDINGS.c.programme == programme)
                .order_by(_ONBOARDINGS.c.state_changed_at.desc())
                .limit(1)
            )
        ).first()
        return None if row is None else _record(row)

    async def add_onboarding(self, session: AsyncSession, record: OnboardingRecord) -> None:
        session.add(
            OnboardingSchema(
                onboarding_id=record.onboarding_id,
                programme=record.programme,
                company_id=record.company_id,
                meta_repo=record.meta_repo,
                input_digest=record.input_digest,
                meta_commit=record.meta_commit,
                registered_by=record.registered_by,
                state=record.state.value,
                reason=record.reason,
                detail=record.detail,
                agent_ids=record.agent_ids,
            )
        )
        await session.flush()

    async def claim(
        self, session: AsyncSession, onboarding_id: UUID, token: UUID, agent_ids: dict[str, str]
    ) -> None:
        """Make the enrolment this run's: provisioning, with the run's token. Any earlier run
        holds another token and stops at its next step."""
        await session.execute(
            update(_ONBOARDINGS)
            .where(_ONBOARDINGS.c.onboarding_id == onboarding_id)
            .values(
                state=OnboardingStateType.PROVISIONING.value,
                reason=None,
                detail=None,
                agent_ids=agent_ids,
                claim_token=token,
                state_changed_at=text("clock_timestamp()"),
            )
        )

    async def touch(self, session: AsyncSession, onboarding_id: UUID, token: UUID) -> bool:
        """Show the run is alive. False when another run has taken the enrolment over."""
        result = await session.execute(
            update(_ONBOARDINGS)
            .where(
                _ONBOARDINGS.c.onboarding_id == onboarding_id,
                _ONBOARDINGS.c.claim_token == token,
            )
            .values(state_changed_at=text("clock_timestamp()"))
            .returning(_ONBOARDINGS.c.id)
        )
        return result.first() is not None

    async def set_state(
        self,
        session: AsyncSession,
        onboarding_id: UUID,
        state: OnboardingStateType,
        reason: str | None,
        detail: str | None,
        agent_ids: dict[str, str],
        token: UUID | None = None,
    ) -> bool:
        """Set the state. With a token, only while that run still holds the enrolment; False
        when it does not."""
        condition = [_ONBOARDINGS.c.onboarding_id == onboarding_id]
        if token is not None:
            condition.append(_ONBOARDINGS.c.claim_token == token)
        result = await session.execute(
            update(_ONBOARDINGS)
            .where(*condition)
            .values(
                state=state.value,
                reason=reason,
                detail=detail,
                agent_ids=agent_ids,
                state_changed_at=text("clock_timestamp()"),
            )
            .returning(_ONBOARDINGS.c.id)
        )
        return result.first() is not None
