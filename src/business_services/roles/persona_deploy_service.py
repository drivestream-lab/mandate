"""Deploys personas into Paperclip agents and answers which persona an agent runs on.

A persona file in personas/ (read from the repo at the deployed commit) is set as the
instructions (AGENTS.md) of the Paperclip agent the configured mapping names. Mandate never
creates an agent, and the text is passed on exactly as written. Each deployment is recorded in
the ledger with role, stance, version and content hash, and the same version with the same
content changes nothing and records nothing. The hash and version are what a later step record
carries in its stamp (see stamp_for).

Order for one persona, under a lock on that persona: read the ledger's latest entry and the
agent's live instructions, decide (a pure rule), write to Paperclip, then record. A crash
between the write and the record is repaired by the next run, which finds the text already in
place and only records it.
"""

from datetime import UTC, datetime
from pathlib import Path

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.ledger.ledger_append_service import LedgerAppendService
from src.database.postgres.repository.ledger.ledger_repository import LedgerRepository
from src.engine.personas.persona_rules import (
    PERSONA_ENTRY_FILE,
    PersonaRefusedError,
    agent_for,
    check_mapping,
    load_personas,
    plan_deployment,
)
from src.exceptions.app_exceptions import BaseAppException
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.models.kernel_models import VersionStamp
from src.models.persona_models import (
    Persona,
    PersonaAgentMap,
    PersonaDeployActionType,
    PersonaDeploymentRecord,
    PersonaDeployResult,
    PersonaStamp,
    PersonaStanceType,
)
from src.models.role_models import ContractRoles

_PERSONA_SUFFIX = ".md"


class PersonaInvalidError(BaseAppException):
    """A persona, the persona directory or the mapping was refused. Nothing was deployed."""

    def __init__(self, detail: str) -> None:
        super().__init__(code="PERSONA_INVALID", message=detail, status_code=422)


def read_persona_files(directory: Path) -> dict[str, str]:
    """The text of every *.md file in the directory, by file name. A directory with none, or a
    file that is not UTF-8 text, is refused."""
    files: dict[str, str] = {}
    for path in sorted(directory.glob(f"*{_PERSONA_SUFFIX}")):
        try:
            files[path.name] = path.read_bytes().decode("utf-8")
        except UnicodeDecodeError as error:
            raise PersonaInvalidError(f"{path.name}: the file is not UTF-8 text") from error
    if not files:
        raise PersonaInvalidError(f"no persona files in {directory.name}/")
    return files


class PersonaDeployService(BaseBusinessService):
    """Sets personas into the instructions of mapped Paperclip agents, and records each change."""

    @inject
    def __init__(
        self,
        postgres_service: PostgresService,
        ledger: LedgerAppendService,
        ledger_repository: LedgerRepository,
        paperclip: PaperclipService,
    ) -> None:
        super().__init__()
        self._postgres = postgres_service
        self._ledger = ledger
        self._repository = ledger_repository
        self._paperclip = paperclip

    def load(self, directory: Path, roles: ContractRoles) -> tuple[Persona, ...]:
        """The personas of the directory, checked. Any malformed or duplicate one refuses all."""
        try:
            return load_personas(read_persona_files(directory), roles)
        except PersonaRefusedError as error:
            raise PersonaInvalidError(str(error)) from error

    async def deploy(
        self,
        directory: Path,
        mapping: PersonaAgentMap,
        roles: ContractRoles,
        stamp: VersionStamp,
    ) -> tuple[PersonaDeployResult, ...]:
        """Deploy every persona to its mapped agent. Everything is checked before the first
        write; a refusal names the cause and nothing is changed."""
        personas = self.load(directory, roles)
        try:
            check_mapping(personas, mapping)
            targets = [(persona, agent_for(persona, mapping)) for persona in personas]
        except PersonaRefusedError as error:
            raise PersonaInvalidError(str(error)) from error
        return tuple(
            [await self._deploy_one(persona, entry.agent_id, stamp) for persona, entry in targets]
        )

    async def stamp_for(self, role: str, stance: PersonaStanceType) -> PersonaStamp | None:
        """The persona version and hash last deployed for this role and stance, or None.

        A step record takes `agent_setup` from it, so the persona it ran on is on the record."""
        async with self._postgres.get_session() as session:
            entry = await self._repository.find_latest_persona_deployment(
                session, role, stance.value
            )
        if entry is None:
            return None
        return _stamp_of(PersonaDeploymentRecord.model_validate(entry.payload))

    async def _deploy_one(
        self, persona: Persona, agent_id: str, stamp: VersionStamp
    ) -> PersonaDeployResult:
        async with self._postgres.transaction() as session:
            await self._repository.lock_subject(session, f"persona:{persona.key}")
            entry = await self._repository.find_latest_persona_deployment(
                session, persona.role, persona.stance.value
            )
            recorded = (
                None if entry is None else PersonaDeploymentRecord.model_validate(entry.payload)
            )
            live = await self._paperclip.read_instructions_file(agent_id, PERSONA_ENTRY_FILE)
            try:
                action = plan_deployment(
                    persona,
                    agent_id,
                    None if recorded is None else _stamp_of(recorded),
                    None if recorded is None else recorded.agent_id,
                    None if live is None else live.content_hash,
                )
            except PersonaRefusedError as error:
                raise PersonaInvalidError(str(error)) from error
            if action is PersonaDeployActionType.DEPLOYED:
                work_item = (
                    f"persona-{persona.key}-{persona.version}-{persona.content_hash[:12]}"
                    f"-{0 if entry is None else entry.sequence}"
                )
                run = await self._paperclip.open_run(work_item, "deploy-persona")
                written = await self._paperclip.write_instructions_file(
                    run,
                    work_item,
                    "deploy-persona",
                    agent_id,
                    PERSONA_ENTRY_FILE,
                    persona.content,
                    None if live is None else live.revision.id,
                )
                if written.content_hash != persona.content_hash:
                    raise PersonaInvalidError(
                        f"{persona.key}: Paperclip kept different text than was sent"
                    )
            if action is not PersonaDeployActionType.UNCHANGED:
                await self._ledger.append_persona_deployment_in(
                    session,
                    PersonaDeploymentRecord(
                        role=persona.role,
                        stance=persona.stance,
                        version=persona.version,
                        content_hash=persona.content_hash,
                        agent_id=agent_id,
                        deployed_at=datetime.now(UTC),
                    ),
                    stamp,
                )
        return PersonaDeployResult(
            role=persona.role,
            stance=persona.stance,
            version=persona.version,
            content_hash=persona.content_hash,
            agent_id=agent_id,
            action=action,
        )


def _stamp_of(record: PersonaDeploymentRecord) -> PersonaStamp:
    return PersonaStamp(
        role=record.role,
        stance=record.stance,
        version=record.version,
        content_hash=record.content_hash,
    )
