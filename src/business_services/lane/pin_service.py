"""Loads the contract and workflow a work item is pinned to, from the pinned release itself.

At intake the meta repo's `develop` names the pin (`.harness-pin.yaml`); the item then keeps the tag
and the commit it resolved to, and every later read is at that commit, so an item finishes on the
version it started on (canary: in-flight keep-stamp). Nothing falls back to a default: a contract
that does not load, or that Mandate refuses, stops the item.
"""

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.programmes.programme_from_meta_service import (
    RepositoryAccess,
    RepositoryAccessError,
)
from src.engine.fleet.lane_rules import HarnessPin, read_harness_pin
from src.engine.lane.lane_rules import ENVELOPE_PATH, LaneRefusedError
from src.engine.workflows.contract_rules import (
    CONTRACT_PATH,
    WORKFLOW_PATH,
    ContractRefusedError,
    contract_refusals,
    parse_contract,
    parse_workflow,
)
from src.models.contract_models import PinnedContract

HARNESS_PIN_PATH = ".harness-pin.yaml"


class LanePinService(BaseBusinessService):
    """Reads pins and pinned contracts for the lane."""

    @inject
    def __init__(self, repositories: RepositoryAccess) -> None:
        super().__init__()
        self._repositories = repositories
        self._cache: dict[tuple[str, str], PinnedContract] = {}

    async def harness_pin(self, meta_repo: str, ref: str) -> HarnessPin:
        try:
            return read_harness_pin(
                await self._repositories.read_file(meta_repo, HARNESS_PIN_PATH, ref)
            )
        except RepositoryAccessError as error:
            raise LaneRefusedError(f"the harness pin cannot be read: {error}") from error

    async def at_intake(
        self, meta_repo: str, base_branch: str
    ) -> tuple[HarnessPin, PinnedContract]:
        """The pin on the base branch now, and the contract at the commit it resolves to."""
        pin = await self.harness_pin(meta_repo, base_branch)
        try:
            commit = await self._repositories.resolve_commit(
                pin.agent_skills.repo, pin.agent_skills.ref
            )
        except RepositoryAccessError as error:
            raise LaneRefusedError(f"the pinned skills ref cannot be resolved: {error}") from error
        return pin, await self.contract_at(pin.agent_skills.repo, pin.agent_skills.ref, commit, pin)

    async def envelope_doc(self, pin: PinnedContract) -> str:
        """The handoff envelope document at the pinned commit; it is what the agents are shown."""
        try:
            return await self._repositories.read_file(pin.repo, ENVELOPE_PATH, pin.commit)
        except RepositoryAccessError as error:
            raise LaneRefusedError(
                f"the pinned handoff envelope cannot be read: {error}"
            ) from error

    async def contract_at(
        self, skills_repo: str, tag: str, commit: str, pin: HarnessPin | None = None
    ) -> PinnedContract:
        key = (skills_repo, commit)
        if key in self._cache:
            return self._cache[key]
        try:
            contract = parse_contract(
                await self._repositories.read_file(skills_repo, CONTRACT_PATH, commit)
            )
            workflow = parse_workflow(
                await self._repositories.read_file(skills_repo, WORKFLOW_PATH, commit)
            )
        except (RepositoryAccessError, ContractRefusedError) as error:
            raise LaneRefusedError(f"the pinned contract does not load: {error}") from error
        expected = pin.delivery_contract if pin is not None else contract.reference
        causes = contract_refusals(contract, workflow, expected)
        if causes:
            raise LaneRefusedError("; ".join(causes))
        loaded = PinnedContract(
            repo=skills_repo, ref=tag, commit=commit, contract=contract, workflow=workflow
        )
        self._cache[key] = loaded
        return loaded
