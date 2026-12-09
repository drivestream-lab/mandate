"""Readiness (HIR-06, ADR-009, D7): a test-open per persona, each App installed on the
programme's repos with its role's permissions, and the readiness recorded with every cause.

The test-open is a real run: a model-check issue assigned to the agent under a hiring issue of
the programme; it passes when a run of the agent succeeds, which opens a session on its model. A
passed check for the same agent and model is not run again: the ledger holds its evidence.
"""

import asyncio
import time

from injector import inject
from pydantic import JsonValue

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.hiring.hire_stamp import hire_stamp
from src.business_services.ledger.ledger_service import LedgerService
from src.configs.app_settings import AppSettings
from src.configs.github_settings import GitHubSettings
from src.configs.hiring_settings import HiringSettings
from src.configs.programme_settings import ProgrammeSettings
from src.engine.github.app_check_rules import app_problems
from src.engine.ledger.idempotency_key import idempotency_key
from src.infra_services.github_app_service import GitHubError, GitHubAppService
from src.infra_services.paperclip_service import PaperclipService
from src.models.github_models import GitHubAppRoleType
from src.models.hiring_models import CheckResult, LoadedManifest, ReadinessReport
from src.models.ledger_models import (
    LedgerEntryDraft,
    LedgerEntryType,
    StoredLedgerEntry,
    VersionStamp,
)
from src.models.paperclip_models import IssueDraft, IssueStatusType, TreeControlModeType
from src.models.workflow_models import ReadinessRecord

_SUCCEEDED = "succeeded"
_RUNNING = frozenset({"queued", "running", "scheduled_retry"})
_POLL_SECONDS = 5.0
_MODEL_CHECK = (
    "This is Mandate's model check of your hire. Do nothing else: post one comment saying "
    "`model check ok`, then finish this issue with that comment as its decision deliverable."
)


class ReadinessService(BaseBusinessService):
    @inject
    def __init__(
        self, paperclip: PaperclipService, github: GitHubAppService, ledger: LedgerService
    ) -> None:
        super().__init__()
        self._paperclip = paperclip
        self._github = github
        self._ledger = ledger
        self._settings = HiringSettings.get_instance()
        self._programme = ProgrammeSettings.get_instance().name
        self._repos = sorted(GitHubSettings.get_instance().allowed_repos())
        self._release = AppSettings.get_instance().release

    async def check(self, loaded: LoadedManifest, agent_ids: dict[str, str]) -> ReadinessReport:
        return ReadinessReport(
            models=tuple(await self._models(loaded, agent_ids)), apps=tuple(await self._apps())
        )

    async def _models(self, loaded: LoadedManifest, agent_ids: dict[str, str]) -> list[CheckResult]:
        checked = await self._passed_model_checks()
        due = {
            persona: agent_id
            for persona, agent_id in agent_ids.items()
            if (agent_id, loaded.manifest.personas[persona].model) not in checked
        }
        results = [
            CheckResult(
                subject=f"model {persona}",
                passed=True,
                detail=f"{loaded.manifest.personas[persona].model}: passed before (ledger)",
            )
            for persona in sorted(set(agent_ids) - set(due))
        ]
        if not due:
            return results
        root = await self._paperclip.create_issue(
            IssueDraft(
                title=f"Mandate hiring: model checks for {self._programme}",
                description="Mandate's test-open per persona (D7); closed when the checks end.",
                status=IssueStatusType.BACKLOG,
            )
        )
        issues = {
            persona: await self._paperclip.create_child_issue(
                root.id,
                IssueDraft(
                    title=f"Model check: {persona}",
                    description=_MODEL_CHECK,
                    assignee_agent_id=agent_id,
                ),
            )
            for persona, agent_id in sorted(due.items())
        }
        try:
            outcomes = await self._await_runs({p: i.id for p, i in issues.items()})
        finally:
            await self._paperclip.hold_tree(
                root.id, TreeControlModeType.CANCEL, "model checks ended"
            )
        for persona, (passed, detail) in sorted(outcomes.items()):
            model = loaded.manifest.personas[persona].model
            result = CheckResult(
                subject=f"model {persona}", passed=passed, detail=f"{model}: {detail}"
            )
            results.append(result)
            if passed:
                await self._record_model_check(
                    loaded, persona, due[persona], model, issues[persona].identifier
                )
        return sorted(results, key=lambda r: r.subject)

    async def _await_runs(self, issues: dict[str, str]) -> dict[str, tuple[bool, str]]:
        deadline = time.monotonic() + self._settings.model_check_timeout_seconds
        outcomes: dict[str, tuple[bool, str]] = {}
        while len(outcomes) < len(issues):
            for persona, issue_id in issues.items():
                if persona in outcomes:
                    continue
                runs = await self._paperclip.issue_runs(issue_id)
                if any(r.status == _SUCCEEDED for r in runs):
                    outcomes[persona] = (True, f"a run succeeded on {issue_id}")
                elif runs and all(r.status not in _RUNNING for r in runs):
                    last = runs[-1]
                    outcomes[persona] = (
                        False,
                        f"run {last.status}: {last.error_code or ''} {last.error or ''}".strip(),
                    )
            if len(outcomes) == len(issues):
                break
            if time.monotonic() > deadline:
                for persona in set(issues) - set(outcomes):
                    outcomes[persona] = (False, "no run finished before the model-check timeout")
                break
            await asyncio.sleep(_POLL_SECONDS)
        return outcomes

    async def _passed_model_checks(self) -> set[tuple[str, str]]:
        return {
            (str(e.payload.get("agent_id")), str(e.payload.get("model")))
            for e in await self._ledger.programme_entries(self._programme)
            if e.entry_type is LedgerEntryType.MODEL_CHECKED
        }

    async def _record_model_check(
        self, loaded: LoadedManifest, persona: str, agent_id: str, model: str, issue: str
    ) -> None:
        await self._ledger.record(
            LedgerEntryDraft(
                idempotency_key=idempotency_key(
                    self._programme, None, persona, 1, f"model-checked-{agent_id}-{model}"
                ),
                entry_type=LedgerEntryType.MODEL_CHECKED,
                programme=self._programme,
                actor=agent_id,
                version_stamp=hire_stamp(loaded.manifest_hash).model_copy(update={"model": model}),
                payload={"persona": persona, "agent_id": agent_id, "model": model, "issue": issue},
            )
        )

    async def _apps(self) -> list[CheckResult]:
        results: list[CheckResult] = []
        for role in GitHubAppRoleType:
            client = self._github.client(role)
            try:
                installed = [r.name for r in await client.installation_repositories()]
                problems = app_problems(role, installed, self._repos, await client.permissions())
            except GitHubError as error:
                problems = [f"the App cannot be read: {error}"]
            results.append(
                CheckResult(
                    subject=f"app {role.value}",
                    passed=not problems,
                    detail="; ".join(problems) or f"installed on {', '.join(self._repos)}",
                )
            )
        return results

    async def record(self, record: ReadinessRecord) -> StoredLedgerEntry:
        programme = record.programme
        stamp = (
            hire_stamp(record.manifest_hash)
            if record.manifest_hash
            else VersionStamp(
                pin=programme.pin,
                paperclip_build=programme.paperclip_build,
                mandate_release=self._release,
            )
        )
        return await self._ledger.record(
            LedgerEntryDraft(
                idempotency_key=idempotency_key(
                    programme.programme, None, None, record.hire, f"readiness-{record.run_id}"
                ),
                entry_type=LedgerEntryType.READINESS_RECORDED,
                programme=programme.programme,
                actor="mandate",
                version_stamp=stamp,
                payload={"ready": record.ready, "causes": list[JsonValue](record.causes)},
            )
        )
