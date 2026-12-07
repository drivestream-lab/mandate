"""Enrols the PM-lane fleet in a programme's Paperclip company, and fails closed.

Registering reads the programme's meta repo (`develop`, its `prayog-skills` submodule, the pin) and
keeps one enrolment per company, meta repo and input digest. The job then runs the checks in order
and stops at the first that fails: every agent stays paused, and the reason is on the enrolment and
in the ledger. A fleet is switched on only when every check passed and every hire is recorded, and
the last thing written is `fleet_enrolled`.

Mandate sets and reads no AI connection: a person connects Claude on each agent in Paperclip.
"""

import asyncio
import hashlib
from dataclasses import dataclass, field
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import httpx
import yaml
from pydantic import BaseModel, ConfigDict, ValidationError

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.fleet.key_file import key_file_usable, store_key
from src.business_services.ledger.ledger_append_service import LedgerAppendService
from src.business_services.programmes.programme_from_meta_service import (
    PROGRAMME_CONFIG_PATH,
    RepositoryAccess,
    RepositoryAccessError,
)
from src.business_services.roles.role_service import RoleService
from src.configs.desk_settings import DeskSettings
from src.configs.fleet_settings import FleetSettings
from src.database.postgres.repository.fleet.fleet_repository import FleetRepository
from src.engine.fleet.hire_rules import enrolment_decision, hire_digest, skills_digest
from src.engine.fleet.desk_rules import (
    programme_org,
    desk_drift,
    desk_specs,
    harness_config_path,
    harness_repos,
)
from src.engine.fleet.lane_rules import (
    HarnessPin,
    check_pin,
    derive_lane,
    read_harness_pin,
    read_profile,
)
from src.engine.fleet.reconcile_rules import (
    CLAUDE_RUNTIME,
    AiAccount,
    LiveAgent,
    SharedAccount,
    SharedAccountProblem,
    SharedAccountProblemType,
    WantedAgent,
    agent_drift,
    changed_fields,
    choose_shared_account,
    repaired_runtime_config,
)
from src.engine.fleet.plan_rules import (
    catalogue_digest,
    claimable,
    input_digest,
    persona_held,
    pinned_skill_keys,
    plan_fleet,
    retry_wanted,
)
from src.engine.fleet.rights_rules import (
    PAUSED_HOLD,
    adapter_report_ready,
    agent_rights,
    grants_to_remove,
    paused_problem,
    provisioner_grant_refusal,
    rights_problems,
    skill_policy_closed_problem,
    skill_policy_needs_closing,
)
from src.engine.personas.persona_rules import PERSONA_ENTRY_FILE
from src.engine.workflows.contract_rules import (
    CONTRACT_PATH,
    WORKFLOW_PATH,
    ContractRefusedError,
    contract_refusals,
    parse_contract,
    parse_workflow,
)
from src.exceptions.app_exceptions import BaseAppException
from src.infra_services.paperclip_provisioning_service import (
    PaperclipProvisioningService,
    ProvisioningError,
)
from src.infra_services.paperclip_service import PaperclipError
from src.infra_services.postgres_service import PostgresService
from src.logging import get_logger
from src.models.fleet_models import (
    AgentRights,
    Catalogue,
    EnrolledAgentRecord,
    FleetEnrolledRecord,
    FleetPlan,
    FleetRepairedRecord,
    FleetRefusalType,
    FleetRefusedError,
    FleetStateRecord,
    Lane,
    OnboardingRecord,
    OnboardingStateType,
    PlannedAgent,
    ProgrammeRecord,
    RegisterProgrammeRequest,
)
from src.models.kernel_models import VersionStamp
from src.models.persona_models import COORDINATOR_ROLE as COORDINATOR_AGENT_ROLE
from src.models.persona_models import PersonaStanceType
from src.models.provisioning_models import (
    BudgetPolicyRequest,
    CreateDeskProjectRequest,
    DeskWorkspaceRequest,
    UpdateAgentRequest,
    AgentDetail,
    AgentFlagsRequest,
    CreateAgentRequest,
    GrantChangeRequest,
    InstructionsBundle,
    InstructionsWrite,
    InteractionFlagsRequest,
    SkillPolicyRequest,
)
from src.models.role_models import ContractRoles

logger = get_logger()

_LOCAL_ENCRYPTED = "local_encrypted"
_SETTLE_ATTEMPTS = 30
_SETTLE_SECONDS = 1.0
_SWITCH_ON_ATTEMPTS = 240
_BEAT_EVERY = 10
_SKILLS_DIR = "skills"
_MANDATE_METADATA = "mandate"


class FleetRegistrationError(BaseAppException):
    """A registration cannot be accepted. The code is the refusal's name when there is one."""

    def __init__(self, code: str, detail: str, status_code: int = 422) -> None:
        super().__init__(code=code, message=detail, status_code=status_code)


PINNED_SKILL_PREFIX = "github/"
"""The skills Mandate manages on an agent are the ones imported from the pinned GitHub release;
Paperclip's own built-in skills (a runtime adds them to its agents) are not Mandate's to compare
or remove."""


class _WaitingForHuman(Exception):
    """A check that a person must fix; the agents stay paused. `reason` is the name the state
    carries (what the person has to do)."""

    def __init__(self, detail: str, reason: str = "adapter-test-not-passed") -> None:
        super().__init__(detail)
        self.reason = reason


class _ClaimLost(Exception):
    """Another run has taken the enrolment over; this one stops and touches nothing more."""


@dataclass
class _Job:
    """One run of the job: its enrolment, the claim token it holds, and what it made."""

    record: OnboardingRecord
    token: UUID
    agent_ids: dict[str, str]
    planned: set[str] = field(default_factory=set[str])


class _ProgrammeFile(BaseModel):
    model_config = ConfigDict(extra="ignore")

    programme_slug: str


DESK_BASE_BRANCH = "develop"
"""The branch a desk is cloned at; the forge moves it to the item's branch before each step."""


@dataclass(frozen=True)
class _Inputs:
    """What the job reads from the meta repo and the pinned skills release, at one commit."""

    pin: HarnessPin
    skills_commit: str
    lane: Lane
    roles: ContractRoles
    plan: FleetPlan
    catalogue: Catalogue


class FleetOnboardingService(BaseBusinessService):
    """Registers a programme and enrols its fleet."""

    def __init__(
        self,
        provisioning: PaperclipProvisioningService,
        repositories: RepositoryAccess,
        ledger: LedgerAppendService,
        roles: RoleService,
        repository: FleetRepository,
        postgres: PostgresService,
        stamp: VersionStamp,
        settings: FleetSettings | None = None,
        desks: DeskSettings | None = None,
    ) -> None:
        super().__init__()
        self._paperclip = provisioning
        self._repositories = repositories
        self._ledger = ledger
        self._roles = roles
        self._repository = repository
        self._postgres = postgres
        self._stamp = stamp
        self._settings = settings if settings is not None else FleetSettings.get_instance()
        self._desks = desks if desks is not None else DeskSettings.get_instance()

    # Registering ---------------------------------------------------------------------------

    async def register(
        self, request: RegisterProgrammeRequest, registered_by: str
    ) -> tuple[OnboardingRecord, bool]:
        """Accept a registration. Returns the enrolment and whether the job should run now: a new
        one, or one a person can retry (waiting_for_human or failed). The same inputs again change
        nothing for an enrolment that is ready or running."""
        meta = request.meta_repo
        try:
            commit = await self._repositories.resolve_commit(meta, "develop")
            pin_text = await self._repositories.read_file(meta, ".harness-pin.yaml", commit)
            config = _ProgrammeFile.model_validate(
                yaml.safe_load(
                    await self._repositories.read_file(meta, PROGRAMME_CONFIG_PATH, commit)
                )
            )
            submodule = await self._repositories.read_submodule_commit(
                meta, "prayog-skills", commit
            )
            catalogue_text, personas = self._local_texts()
        except (RepositoryAccessError, yaml.YAMLError, ValidationError, OSError) as error:
            raise FleetRegistrationError(
                FleetRefusalType.INPUTS_UNREADABLE.value, f"{type(error).__name__}: {error}"
            ) from error
        digest = input_digest(
            {
                "company": request.paperclip_company_id,
                "meta_repo": meta,
                "pin": hashlib.sha256(pin_text.encode("utf-8")).hexdigest(),
                "skills_commit": submodule,
                "catalogue": catalogue_digest(catalogue_text),
                **{
                    f"persona:{name}": hashlib.sha256(t.encode()).hexdigest()
                    for name, t in personas.items()
                },
            }
        )
        programme = config.programme_slug
        async with self._postgres.transaction() as session:
            await self._repository.lock_programme(session, programme)
            known = await self._repository.programme(session, programme)
            if known is not None and (
                known.company_id != request.paperclip_company_id or known.meta_repo != meta
            ):
                raise FleetRegistrationError(
                    "programme-in-another-company",
                    f"{programme} is enrolled in company {known.company_id} from {known.meta_repo}",
                    409,
                )
            await self._repository.save_programme(
                session,
                ProgrammeRecord(
                    programme=programme, company_id=request.paperclip_company_id, meta_repo=meta
                ),
            )
            existing = await self._repository.find_onboarding(
                session, request.paperclip_company_id, meta, digest
            )
            if existing is not None:
                return existing, retry_wanted(
                    existing.state, self._age(existing), self._settings.stale_after_seconds
                )
            record = OnboardingRecord(
                onboarding_id=uuid4(),
                programme=programme,
                company_id=request.paperclip_company_id,
                meta_repo=meta,
                input_digest=digest,
                meta_commit=commit,
                registered_by=registered_by,
                state=OnboardingStateType.REGISTERING,
                updated_at=datetime.now(UTC),
            )
            await self._repository.add_onboarding(session, record)
        await self._record_state(record, OnboardingStateType.REGISTERING, None, None, {})
        return record, True

    async def state(self, programme: str) -> OnboardingRecord | None:
        async with self._postgres.get_session() as session:
            return await self._repository.latest_onboarding(session, programme)

    async def programme(self, programme: str) -> ProgrammeRecord | None:
        async with self._postgres.get_session() as session:
            return await self._repository.programme(session, programme)

    # The job -------------------------------------------------------------------------------

    async def run(self, onboarding_id: UUID) -> OnboardingRecord:
        """Run the enrolment to its end: ready, waiting_for_human or failed. The enrolment is
        claimed under the programme's lock, which is let go before any call to Paperclip: a second
        call while one runs finds it provisioning and returns what is there. An enrolment whose
        run died is taken over once it is stale; the run beats a heart while it works and holds a
        claim token, so a run that was taken over stops at its next step."""
        job = await self._claim(onboarding_id)
        if job is None:
            async with self._postgres.get_session() as session:
                found = await self._repository.get_onboarding(session, onboarding_id)
            assert found is not None
            return found
        record = job.record
        try:
            await self._provision(job)
        except _WaitingForHuman as waiting:
            return await self._finish(
                job,
                OnboardingStateType.WAITING_FOR_HUMAN,
                waiting.reason,
                str(waiting),
            )
        except _ClaimLost:
            # Another run owns the enrolment now: touch nothing, it is theirs.
            async with self._postgres.get_session() as session:
                return await self._repository.get_onboarding(session, onboarding_id) or record
        except FleetRefusedError as refusal:
            outcome = await self._fail_closed(job)
            return await self._record_failure(job, refusal.refusal.value, refusal.detail, outcome)
        except (PaperclipError, RepositoryAccessError, httpx.HTTPError) as error:
            outcome = await self._fail_closed(job)
            return await self._record_failure(
                job, "paperclip-or-github-error", str(error)[:200], outcome
            )
        except Exception as error:
            # Anything else: fail closed, record the failure, and let the error go on.
            outcome = await self._fail_closed(job)
            await self._record_failure(job, "unexpected-error", type(error).__name__, outcome)
            raise
        return await self._finish(job, OnboardingStateType.READY, None, None)

    async def _finish(
        self, job: "_Job", state: OnboardingStateType, reason: str | None, detail: str | None
    ) -> OnboardingRecord:
        """Record how the run ended, unless another run has taken the enrolment over."""
        try:
            return await self._record_state(
                job.record,
                state,
                reason,
                None if detail is None else detail[:500],
                job.agent_ids,
                job.token,
            )
        except _ClaimLost:
            async with self._postgres.get_session() as session:
                return (
                    await self._repository.get_onboarding(session, job.record.onboarding_id)
                    or job.record
                )

    async def _record_failure(
        self, job: "_Job", reason: str, detail: str, outcome: str
    ) -> OnboardingRecord:
        return await self._finish(job, OnboardingStateType.FAILED, reason, f"{detail} [{outcome}]")

    async def _fail_closed(self, job: "_Job") -> str:
        """Pause every agent this enrolment made or planned, whether or not it was recorded: one
        that failed between create and pause exists without the manual hold. A run that was taken
        over pauses nothing (it is the other run's)."""
        if not await self._beat_ok(job):
            return "taken over; nothing paused"
        return await self._pause_all({*job.agent_ids.values(), *job.planned})

    async def _claim(self, onboarding_id: UUID) -> "_Job | None":
        """Take the enrolment for this run (state provisioning, a new claim token), or None when it
        is done or another run holds it. The lock lasts only for the claim."""
        token = uuid4()
        async with self._postgres.transaction() as session:
            record = await self._repository.get_onboarding(session, onboarding_id)
            if record is None:
                raise FleetRegistrationError("onboarding-unknown", str(onboarding_id), 404)
            await self._repository.lock_programme(session, record.programme)
            record = await self._repository.get_onboarding(session, onboarding_id) or record
            if not claimable(record.state, self._age(record), self._settings.stale_after_seconds):
                return None
            await self._repository.claim(session, onboarding_id, token, record.agent_ids)
        await self._ledger.append_fleet_state(
            FleetStateRecord(
                programme=record.programme,
                onboarding_id=record.onboarding_id,
                state=OnboardingStateType.PROVISIONING,
            ),
            self._stamp,
        )
        return _Job(record=record, token=token, agent_ids=dict(record.agent_ids))

    def _age(self, record: OnboardingRecord) -> float:
        return (datetime.now(UTC) - record.updated_at).total_seconds()

    async def _beat_ok(self, job: "_Job") -> bool:
        async with self._postgres.transaction() as session:
            return await self._repository.touch(session, job.record.onboarding_id, job.token)

    async def _beat(self, job: "_Job") -> None:
        """Show the run is alive; stop it when another run has taken the enrolment over."""
        if not await self._beat_ok(job):
            raise _ClaimLost()

    async def _pause_all(self, agent_ids: Iterable[str]) -> str:
        """Pause every agent, best effort, and say what happened. An agent Paperclip does not
        know (404) is not a failure; one that cannot be paused does not stop the others."""
        paused: list[str] = []
        problems: list[str] = []
        for agent_id in sorted(set(agent_ids)):
            try:
                await self._paperclip.pause(agent_id)
                paused.append(agent_id)
            except ProvisioningError as error:
                if error.status_code != 404:
                    problems.append(f"{agent_id}: {error.status_code}")
            except (PaperclipError, httpx.HTTPError) as error:
                problems.append(f"{agent_id}: {type(error).__name__}")
                logger.error("Could not pause an agent after a failure", agent_id=agent_id)
        return f"paused {len(paused)}" + (
            f"; not paused: {', '.join(problems)}" if problems else ""
        )

    async def _provision(self, job: "_Job") -> None:
        record, agent_ids = job.record, job.agent_ids
        company = record.company_id
        inputs = await self._inputs(record)
        plan = inputs.plan
        job.planned = {str(a.setup_id) for a in plan.agents} | {str(plan.coordinator_setup_id)}
        await self._beat(job)
        # 2. Instance ready.
        await self._instance_ready(company)
        await self._beat(job)
        # 6a. The pinned skills are in the company before any agent asks for them.
        skill_files, skill_keys = await self._pinned_skills(company, inputs)
        await self._beat(job)
        # 3. The Delivery Coordinator, paused; then each agent of the fleet, paused.
        coordinator_id, coordinator_existed = await self._coordinator(job, plan, inputs.catalogue)
        agent_ids["delivery-coordinator"] = coordinator_id
        await self._beat(job)
        agents: dict[str, AgentDetail] = {}
        existed: dict[str, bool] = {}
        for planned in plan.agents:
            key = f"{planned.role}.{planned.stance.value}"
            found, existed[key] = await self._ensure_paused_agent(job, planned, skill_keys)
            agent_ids[key] = found.id
            agents[key] = found
            await self._beat(job)
        # The company's one shared Claude account, which every Claude agent is bound to.
        shared = await self._shared_account(company)
        # 4 to 7, and the repair of whatever drifted: each agent is put back to the catalogue, in
        # place and read back, and what drifted is recorded.
        await self._repair(
            job,
            coordinator_id,
            "delivery-coordinator",
            _coordinator_wanted(plan, inputs.catalogue),
            coordinator_existed,
            skill_files,
            skill_keys,
        )
        digests: dict[str, str] = {}
        for planned in plan.agents:
            key = f"{planned.role}.{planned.stance.value}"
            await self._repair(
                job, agents[key].id, key, _agent_wanted(planned, skill_keys, shared, self._settings),
                existed[key], skill_files, skill_keys, planned,
            )  # fmt: skip
            digests[key] = skills_digest({slug: skill_files[slug] for slug in planned.skills})
            await self._beat(job)
        # 7b. Reporting lines: every agent reports to the delivery coordinator (Paperclip's
        # `reportsTo`), which reports to the board. The relay stays outside the tree.
        lead = agent_ids.get(f"{COORDINATOR_AGENT_ROLE}.{PersonaStanceType.COORDINATOR.value}")
        if lead is not None:
            for found in agents.values():
                if found.id != lead and found.reports_to != lead:
                    await self._paperclip.update_agent(
                        found.id, UpdateAgentRequest(reports_to=lead)
                    )
            await self._beat(job)
        # 8. Runtime ready: a report only. A failure waits for a person; nothing is resumed.
        await self._runtime_ready(company, inputs.catalogue)
        await self._beat(job)
        # 8b. The desks: one project per programme repo whose workspace is its shared checkout.
        await self._ensure_desks(record)
        await self._beat(job)
        # 9. Hire records.
        hires: dict[str, str] = {}
        for planned in plan.agents:
            key = f"{planned.role}.{planned.stance.value}"
            decision = enrolment_decision(
                record.programme,
                planned,
                agents[key].id,
                plan.cards[planned.role],
                self._settings.catalogue_commit,
                digests[key],
                record.registered_by,
                str(record.onboarding_id),
                datetime.now(UTC),
            )
            await self._roles.record_enrolment(decision, self._stamp)
            hires[key] = hire_digest(decision)
        # 10. Switch on, then write fleet_enrolled.
        await self._beat(job)
        await self._switch_on(job, plan, digests, hires, inputs, coordinator_id)

    # Step 1 --------------------------------------------------------------------------------

    async def _inputs(self, record: OnboardingRecord) -> _Inputs:
        meta, commit = record.meta_repo, record.meta_commit
        pin = read_harness_pin(
            await self._repositories.read_file(meta, ".harness-pin.yaml", commit)
        )
        submodule = await self._repositories.read_submodule_commit(meta, "prayog-skills", commit)
        tip: str | None = None
        try:
            tip = await self._repositories.resolve_commit(
                pin.agent_skills.repo, pin.agent_skills.ref
            )
        except RepositoryAccessError:
            tip = None
        check_pin(pin.agent_skills.ref, submodule, tip)
        repo = pin.agent_skills.repo
        try:
            contract = parse_contract(
                await self._repositories.read_file(repo, CONTRACT_PATH, submodule)
            )
            workflow = parse_workflow(
                await self._repositories.read_file(repo, WORKFLOW_PATH, submodule)
            )
        except ContractRefusedError as error:
            raise FleetRefusedError(FleetRefusalType.INPUTS_UNREADABLE, str(error)) from error
        causes = contract_refusals(contract, workflow, pin.delivery_contract)
        if causes:
            raise FleetRefusedError(FleetRefusalType.INPUTS_UNREADABLE, "; ".join(causes))
        profile = read_profile(
            await self._repositories.read_file(
                repo, f"profiles/{pin.agent_skills.profile}.yaml", submodule
            )
        )
        lane = derive_lane(contract, workflow, profile.profile)
        catalogue_text, personas = self._local_texts()
        try:
            catalogue = Catalogue.model_validate(yaml.safe_load(catalogue_text))
        except (yaml.YAMLError, ValidationError) as error:
            raise FleetRefusedError(
                FleetRefusalType.INPUTS_UNREADABLE, "the fleet catalogue does not load"
            ) from error
        roles = ContractRoles(
            core=contract.roles.core,
            deciders=contract.roles.deciders,
            optional=contract.roles.optional,
        )
        plan = plan_fleet(
            record.programme,
            record.company_id,
            catalogue,
            catalogue_digest(catalogue_text),
            lane,
            roles,
            frozenset(pin.agent_skills.skills),
            profile,
            personas,
        )
        return _Inputs(
            pin=pin, skills_commit=submodule, lane=lane, roles=roles, plan=plan, catalogue=catalogue
        )

    def _local_texts(self) -> tuple[str, dict[str, str]]:
        # Read as bytes: the persona's hash is the hash of the file's bytes, with no newline
        # translation in between.
        catalogue = Path(self._settings.catalogue_file).read_bytes().decode("utf-8")
        root = Path(self._settings.personas_dir)
        personas = {
            f"personas/{path.relative_to(root)}": path.read_bytes().decode("utf-8")
            for path in sorted([*root.glob("*.md"), *root.glob("shared/*.md")])
        }
        return catalogue, personas

    # Step 8b -------------------------------------------------------------------------------

    async def _ensure_desks(self, record: OnboardingRecord) -> None:
        """Create each desk project that is missing, and put back the workspace of one that
        drifted, in place. Desks are off when no desk root is set."""
        root = self._desks.root
        if root is None:
            return
        meta, commit = record.meta_repo, record.meta_commit
        org = programme_org(await self._repositories.read_file(meta, PROGRAMME_CONFIG_PATH, commit))
        try:
            harness = await self._repositories.read_file(meta, harness_config_path(org), commit)
        except RepositoryAccessError:
            harness = None
        specs = desk_specs(
            record.programme, meta, harness_repos(harness), str(root), org, DESK_BASE_BRANCH
        )
        projects = {p.name: p for p in await self._paperclip.desk_projects(record.company_id)}
        for spec in specs:
            project = projects.get(spec.repo)
            drift = desk_drift(spec, project)
            workspace = DeskWorkspaceRequest(
                name=spec.repo, cwd=spec.cwd, repo_url=spec.repo_url, repo_ref=spec.ref
            )
            if project is None:
                await self._paperclip.create_desk_project(
                    record.company_id,
                    CreateDeskProjectRequest(
                        name=spec.repo,
                        description=f"The shared desk of {spec.repo} for {record.programme}",
                        workspace=workspace,
                    ),
                )
            elif drift and project.primary is not None:
                await self._paperclip.update_desk_workspace(
                    project.id, project.primary.id, workspace
                )
            elif drift:
                raise FleetRefusedError(
                    FleetRefusalType.INPUTS_UNREADABLE, f"desk {spec.repo} has no primary workspace"
                )

    # Step 2 --------------------------------------------------------------------------------

    async def _instance_ready(self, company: str) -> None:
        report = await self._paperclip.secret_providers(company)
        local = [p for p in report.providers if p.provider == _LOCAL_ENCRYPTED]
        if not local or local[0].status != "ok":
            raise FleetRefusedError(
                FleetRefusalType.SECRETS_KEY_NOT_READY,
                "Paperclip's secrets master key is not ready",
            )
        me = await self._paperclip.whoami()
        members = [
            m
            for m in (await self._paperclip.members(company)).members
            if m.principal_id == me.user_id
        ]
        if not members:
            raise FleetRefusedError(
                FleetRefusalType.UNEXPECTED_PROVISIONER_GRANT, "the provisioner is not a member"
            )
        provisioner_grant_refusal(
            [g.permission_key for g in members[0].grants], self._settings.provisioner_extra_grants
        )
        policy, rules = await self._paperclip.skill_policy(company)
        if skill_policy_needs_closing(policy):
            await self._paperclip.put_skill_policy(
                company,
                SkillPolicyRequest(
                    expected_revision=policy.revision, default_effect="deny", rules=rules
                ),
            )
        skill_policy_closed_problem((await self._paperclip.skill_policy(company))[0])

    # Steps 3 and 4 -------------------------------------------------------------------------

    async def _coordinator(
        self, job: "_Job", plan: FleetPlan, catalogue: Catalogue
    ) -> tuple[str, bool]:
        record = job.record
        coordinator = catalogue.delivery_coordinator
        body = CreateAgentRequest(
            setup_id=str(plan.coordinator_setup_id),
            name=plan.coordinator_name,
            role=coordinator.paperclip_role,
            title="Delivery Coordinator",
            adapter_type=coordinator.runtime,
            adapter_config=coordinator.adapter_config,
            budget_monthly_cents=coordinator.budget_monthly_cents,
            metadata={
                _MANDATE_METADATA: {"programme": record.programme, "role": "delivery-coordinator"}
            },
        )
        agent, existed = await self._ensure_agent(job, str(plan.coordinator_setup_id), body)
        # Set on every run, so a policy changed by hand is put back like any other drift.
        await self._beat(job)
        await self._paperclip.set_budget_policy(
            record.company_id,
            BudgetPolicyRequest(
                scope_id=agent.id,
                amount=coordinator.budget_monthly_cents,
                unpriced_usage_policy=coordinator.unpriced_usage,
            ),
        )
        key_file = (
            Path(self._settings.coordinator_keys_dir).expanduser()
            / record.company_id
            / "delivery-coordinator.key"
        )
        if not key_file_usable(key_file):
            await self._beat(job)
            token = await self._paperclip.mint_key(agent.id, f"mandate-{record.programme}")
            await self._beat(job)
            store_key(key_file, token)
        async with self._postgres.transaction() as session:
            await self._repository.set_coordinator(
                session, record.programme, agent.id, str(key_file)
            )
        return agent.id, existed

    async def _ensure_agent(
        self, job: "_Job", setup_id: str, body: CreateAgentRequest
    ) -> tuple[AgentDetail, bool]:
        """The agent with this id (and whether it was there already), created paused if it is new, and paused with the manual hold
        either way: a new agent leaves its paused state by itself once Paperclip verified it. A
        failure at any point pauses it (best effort) before the error goes on."""
        company = job.record.company_id
        try:
            found = await self._paperclip.agent(setup_id)
            existed = found is not None
            if found is None:
                created = await self._paperclip.create_agent(company, body)
                if created.lifecycle_holds:
                    await self._paperclip.finish_setup(
                        company,
                        body.model_copy(update={"setup_id": None, "setup_agent_id": created.id}),
                    )
            await self._paperclip.pause(setup_id)
            for attempt in range(_SETTLE_ATTEMPTS):
                current = await self._paperclip.agent(setup_id)
                if (
                    current is not None
                    and paused_problem(current.status, current.lifecycle_holds) is None
                ):
                    return current, existed
                if attempt % _BEAT_EVERY == _BEAT_EVERY - 1:
                    await self._beat(job)
                await asyncio.sleep(_SETTLE_SECONDS)
            raise FleetRefusedError(
                FleetRefusalType.AGENT_NOT_PAUSED,
                f"agent {setup_id} did not reach paused with the {PAUSED_HOLD} hold",
            )
        except _ClaimLost:
            raise
        except BaseException:
            await self._pause_all([setup_id])
            raise

    async def _ensure_paused_agent(
        self,
        job: "_Job",
        planned: PlannedAgent,
        skill_keys: dict[str, str],
    ) -> tuple[AgentDetail, bool]:
        record = job.record
        body = CreateAgentRequest(
            setup_id=str(planned.setup_id),
            name=planned.name,
            role=planned.paperclip_role,
            title=f"{planned.role} ({planned.stance.value})",
            adapter_type=planned.runtime,
            adapter_config={"model": planned.model, **planned.adapter_config},
            budget_monthly_cents=planned.budget_monthly_cents,
            metadata={
                _MANDATE_METADATA: {
                    "programme": record.programme,
                    "role": planned.role,
                    "stance": planned.stance.value,
                    "persona_version": planned.persona_version,
                    "persona_sha256": planned.persona_hash,
                }
            },
            desired_skills=tuple(skill_keys[slug] for slug in planned.skills),
            instructions_bundle=InstructionsBundle(
                files={PERSONA_ENTRY_FILE: planned.persona_text}, entry_file=PERSONA_ENTRY_FILE
            ),
        )
        return await self._ensure_agent(job, str(planned.setup_id), body)

    # Step 5 --------------------------------------------------------------------------------

    # Step 6 --------------------------------------------------------------------------------

    async def _pinned_skills(
        self, company: str, inputs: _Inputs
    ) -> tuple[dict[str, dict[str, str]], dict[str, str]]:
        """Every lane skill at the pinned commit, byte for byte, as the repository holds it."""
        repo, commit = inputs.pin.agent_skills.repo, inputs.skills_commit
        wanted = sorted({skill for agent in inputs.plan.agents for skill in agent.skills})
        listing = await self._paperclip.company_skills(company)
        try:
            keys = pinned_skill_keys(listing, repo, commit, wanted)
        except FleetRefusedError:
            await self._paperclip.import_skills(company, f"https://github.com/{repo}/tree/{commit}")
            listing = await self._paperclip.company_skills(company)
            keys = pinned_skill_keys(listing, repo, commit, wanted)
        by_key = {s.key: s for s in listing}
        files: dict[str, dict[str, str]] = {}
        for slug in wanted:
            skill = by_key[keys[slug]]
            files[slug] = {}
            for entry in skill.file_inventory:
                expected = await self._repositories.read_file(
                    repo, f"{_SKILLS_DIR}/{slug}/{entry.path}", commit
                )
                held = (await self._paperclip.skill_file(company, skill.id, entry.path)).content
                if held != expected:
                    raise FleetRefusedError(
                        FleetRefusalType.SKILL_NOT_BYTE_EQUAL,
                        f"{slug}/{entry.path} differs from the pin",
                    )
                files[slug][entry.path] = expected
        return files, keys

    # Repair ---------------------------------------------------------------------------------

    async def _shared_account(self, company: str) -> SharedAccount | None:
        """The company's one active shared Claude account, or None when none is required. None
        existing waits for a person (the agents are paused); two are refused by name."""
        if not self._settings.require_shared_claude_account:
            return None
        listing = await self._paperclip.ai_accounts(company)
        choice = choose_shared_account(
            [
                AiAccount(
                    id=a.id,
                    grant_id=a.grant_id,
                    provider=a.provider,
                    method=a.method,
                    ownership=a.ownership,
                    status=a.status,
                )
                for a in listing.connections
            ]
        )
        if isinstance(choice, SharedAccountProblem):
            if choice.kind is SharedAccountProblemType.NONE:
                raise _WaitingForHuman(choice.detail, reason=choice.kind.value)
            raise FleetRefusedError(FleetRefusalType.AMBIGUOUS_SHARED_ACCOUNT, choice.detail)
        return choice

    async def _live(self, agent_id: str, planned: PlannedAgent | None) -> LiveAgent:
        detail = await self._paperclip.agent(agent_id)
        if detail is None:
            raise FleetRefusedError(FleetRefusalType.UNEXPECTED_AGENT, f"agent {agent_id} vanished")
        report = await self._paperclip.agent_skills(agent_id)
        persona = (
            None
            if planned is None
            else await self._paperclip.instructions(agent_id, PERSONA_ENTRY_FILE)
        )
        return LiveAgent(
            name=detail.name,
            adapter_type=detail.adapter_type,
            adapter_config=detail.adapter_config,
            runtime_config=detail.runtime_config,
            desired_skills=frozenset(
                e.key for e in report.entries if e.desired and e.key.startswith(PINNED_SKILL_PREFIX)
            ),
            persona_hash=None if persona is None else persona.content_hash,
            rights=agent_rights(
                detail.model_copy(
                    update={
                        "permissions": detail.permissions.model_copy(
                            update={"can_assign_tasks": bool(detail.permissions.can_assign_tasks)}
                        )
                    }
                ),
                await self._paperclip.interactions(agent_id),
            ),
            rights_reported=detail.permissions.can_assign_tasks is not None,
        )

    async def _repair(
        self,
        job: "_Job",
        agent_id: str,
        key: str,
        wanted: WantedAgent,
        existed: bool,
        skill_files: dict[str, dict[str, str]],
        skill_keys: dict[str, str],
        planned: PlannedAgent | None = None,
    ) -> None:
        """Put one agent back to the catalogue, in place (never deleted), and read it back.

        What had drifted is recorded for an agent that was there before; a new agent has nothing
        to report. A repair Paperclip does not hold is refused by name."""
        live = await self._live(agent_id, planned)
        drift = agent_drift(live, wanted)
        if not drift:
            return
        fields = changed_fields(drift)
        runtime_changed = bool(fields & {"runtime", "model", "adapter-config"})
        update = UpdateAgentRequest(
            name=wanted.name if "name" in fields else None,
            adapter_type=wanted.runtime if "runtime" in fields else None,
            adapter_config=(
                {**({"model": wanted.model} if wanted.model else {}), **wanted.adapter_config}
                if runtime_changed
                else None
            ),
            runtime_config=(
                repaired_runtime_config(live.runtime_config, wanted)
                if fields & {"ai-connection", "runtime"} and wanted.manage_binding
                else None
            ),
        )
        if update.model_dump(exclude_none=True):
            await self._paperclip.update_agent(agent_id, update)
        if "skills" in fields:
            await self._paperclip.sync_skills(agent_id, tuple(sorted(wanted.skills)), "replace")
            held = (await self._live(agent_id, planned)).desired_skills
            if held - wanted.skills:
                # A replace keeps a stale key Paperclip cannot resolve; it is removed by name.
                await self._paperclip.sync_skills(
                    agent_id, tuple(sorted(held - wanted.skills)), "remove"
                )
        if "persona" in fields and planned is not None:
            held = await self._paperclip.instructions(agent_id, PERSONA_ENTRY_FILE)
            await self._paperclip.write_instructions(
                agent_id,
                InstructionsWrite(
                    path=PERSONA_ENTRY_FILE,
                    content=planned.persona_text,
                    base_revision_id=None if held is None else held.revision_id,
                ),
            )
        if "rights" in fields:
            await self._least_rights(agent_id, coordinator=wanted.coordinator)
        again = agent_drift(await self._live(agent_id, planned), wanted)
        if again:
            raise FleetRefusedError(
                FleetRefusalType.REPAIR_NOT_HELD,
                f"{key}: still drifted after the repair: "
                + "; ".join(
                    f"{i.field} holds {i.found[:500]}, wanted {i.wanted[:500]}" for i in again
                ),
            )
        if planned is not None:
            back = await self._paperclip.instructions(agent_id, PERSONA_ENTRY_FILE)
            if back is None or not persona_held(
                planned.persona_hash, planned.persona_text, back.content_hash, back.content
            ):
                raise FleetRefusedError(
                    FleetRefusalType.PERSONA_DIGEST_MISMATCH,
                    f"{planned.role}.{planned.stance.value}: Paperclip holds different text than "
                    f"{planned.persona_file}",
                )
        if existed:
            await self._ledger.append_fleet_repaired(
                FleetRepairedRecord(
                    programme=job.record.programme,
                    onboarding_id=job.record.onboarding_id,
                    agent_key=key,
                    agent_id=agent_id,
                    drifted=drift,
                ),
                self._stamp,
            )

    # Step 7 --------------------------------------------------------------------------------

    async def _least_rights(self, agent_id: str, coordinator: bool) -> None:
        await self._paperclip.set_flags(
            agent_id,
            AgentFlagsRequest(
                can_create_agents=False, can_create_skills=False, can_assign_tasks=coordinator
            ),
        )
        await self._paperclip.set_interactions(
            agent_id,
            InteractionFlagsRequest(
                can_assign_tasks_to_agents=coordinator, can_configure_other_agents=False
            ),
        )
        rights = await self._rights(agent_id)
        for grant in grants_to_remove(rights, coordinator):
            await self._paperclip.change_grant(
                agent_id, GrantChangeRequest(permission_key=grant, enabled=False)
            )
        problems = rights_problems(await self._rights(agent_id), coordinator)
        if problems:
            raise FleetRefusedError(FleetRefusalType.LEAST_RIGHTS_NOT_HELD, "; ".join(problems))

    async def _rights(self, agent_id: str) -> AgentRights:
        detail = await self._paperclip.agent(agent_id)
        if detail is None:
            raise FleetRefusedError(FleetRefusalType.UNEXPECTED_AGENT, f"agent {agent_id} vanished")
        return agent_rights(detail, await self._paperclip.interactions(agent_id))

    # Step 8 --------------------------------------------------------------------------------

    async def _runtime_ready(self, company: str, catalogue: Catalogue) -> None:
        seen: set[tuple[str, str, str]] = set()
        for role in catalogue.roles.values():
            key = (role.runtime, role.model, repr(sorted(role.adapter_config.items())))
            if key in seen:
                continue
            seen.add(key)
            report = await self._paperclip.adapter_test(
                company, role.runtime, {"model": role.model, **role.adapter_config}
            )
            if not adapter_report_ready(report.status):
                codes = ", ".join(check.code for check in report.checks)
                raise _WaitingForHuman(f"the {role.runtime} test is {report.status}: {codes}")

    # Step 10 -------------------------------------------------------------------------------

    async def _switch_on(
        self,
        job: "_Job",
        plan: FleetPlan,
        digests: dict[str, str],
        hires: dict[str, str],
        inputs: _Inputs,
        coordinator_id: str,
    ) -> None:
        record, agent_ids = job.record, job.agent_ids
        everyone = [
            coordinator_id,
            *[agent_ids[f"{a.role}.{a.stance.value}"] for a in plan.agents],
        ]
        try:
            await self._beat(job)
            for agent_id in everyone:
                await self._beat(job)
                await self._paperclip.resume(agent_id)
            for agent_id in everyone:
                await self._switched_on(job, agent_id)
            await self._beat(job)
            enrolled = FleetEnrolledRecord(
                programme=record.programme,
                company_id=record.company_id,
                onboarding_id=record.onboarding_id,
                meta_commit=record.meta_commit,
                skills_commit=inputs.skills_commit,
                catalogue_version=plan.catalogue_version,
                catalogue_digest=plan.catalogue_digest,
                coordinator_agent_id=coordinator_id,
                agents=tuple(
                    EnrolledAgentRecord(
                        role=a.role,
                        stance=a.stance.value,
                        agent_id=agent_ids[f"{a.role}.{a.stance.value}"],
                        model=a.model,
                        persona_hash=a.persona_hash,
                        skills_digest=digests[f"{a.role}.{a.stance.value}"],
                        card_digest=a.card_digest,
                        hire_digest=hires[f"{a.role}.{a.stance.value}"],
                    )
                    for a in plan.agents
                ),
                checks=(
                    "pin",
                    "lane",
                    "secrets-key",
                    "provisioner-grants",
                    "skill-policy-closed",
                    "persona-read-back",
                    "skills-byte-equal",
                    "least-rights",
                    "adapter-test",
                    "hires",
                ),
            )
            if not await self._ledger.fleet_enrolled_unchanged(enrolled):
                await self._ledger.append_fleet_enrolled(enrolled, self._stamp)
        except _ClaimLost:
            raise
        except BaseException:
            # Nothing is left on when any part of switching on fails, the ledger write included.
            await self._pause_all(everyone)
            raise

    async def _switched_on(self, job: "_Job", agent_id: str) -> None:
        """Wait until Paperclip has taken the agent out of its paused state (it verifies the agent
        first); an agent that stays paused stops the enrolment and the others are paused again."""
        current: AgentDetail | None = None
        for attempt in range(_SWITCH_ON_ATTEMPTS):
            current = await self._paperclip.agent(agent_id)
            if current is not None and current.status != "paused":
                return
            if attempt % _BEAT_EVERY == _BEAT_EVERY - 1:
                await self._beat(job)
            await asyncio.sleep(_SETTLE_SECONDS)
        seen = (
            "gone"
            if current is None
            else f"status {current.status}, state {current.lifecycle_state}, holds {list(current.lifecycle_holds)}"
        )
        raise FleetRefusedError(
            FleetRefusalType.AGENT_NOT_SWITCHED_ON,
            f"agent {agent_id} stayed paused after resume: {seen}"
            + (f" (budget {current.budget_monthly_cents})" if current is not None else ""),
        )

    # State ---------------------------------------------------------------------------------

    async def _record_state(
        self,
        record: OnboardingRecord,
        state: OnboardingStateType,
        reason: str | None,
        detail: str | None,
        agent_ids: dict[str, str],
        token: UUID | None = None,
    ) -> OnboardingRecord:
        async with self._postgres.transaction() as session:
            held = await self._repository.set_state(
                session, record.onboarding_id, state, reason, detail, agent_ids, token
            )
        if not held:
            raise _ClaimLost()
        await self._ledger.append_fleet_state(
            FleetStateRecord(
                programme=record.programme,
                onboarding_id=record.onboarding_id,
                state=state,
                reason=reason,
                detail=detail,
            ),
            self._stamp,
        )
        async with self._postgres.get_session() as session:
            return await self._repository.get_onboarding(session, record.onboarding_id) or record


def _agent_wanted(
    planned: PlannedAgent,
    skill_keys: dict[str, str],
    shared: SharedAccount | None,
    settings: FleetSettings,
) -> WantedAgent:
    claude = planned.runtime == CLAUDE_RUNTIME
    return WantedAgent(
        name=planned.name,
        runtime=planned.runtime,
        model=planned.model,
        adapter_config=planned.adapter_config,
        skills=frozenset(skill_keys[slug] for slug in planned.skills),
        persona_hash=planned.persona_hash,
        coordinator=False,
        binding=None if shared is None else shared.binding(),
        manage_binding=claude and settings.require_shared_claude_account,
    )


def _coordinator_wanted(plan: FleetPlan, catalogue: Catalogue) -> WantedAgent:
    coordinator = catalogue.delivery_coordinator
    return WantedAgent(
        name=plan.coordinator_name,
        runtime=coordinator.runtime,
        model=None,
        adapter_config=coordinator.adapter_config,
        skills=frozenset(),
        persona_hash=None,
        coordinator=True,
        binding=None,
        manage_binding=True,
    )
