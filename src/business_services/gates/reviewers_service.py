"""Enforces REVIEWERS inside the gate check: reads it from develop, matches the change, counts
who approved, records what reviewers said and applies the hold label.

Reading and writing only; what counts is decided by the pure rules in src/engine/gates. Any
fault is a failure that names its cause: nothing here defaults to "no reviewers".
"""

import hashlib
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Protocol

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.gates.reviewers_scope_service import ReviewersScopeService
from src.business_services.gates.signoff_voiding_service import LabelClient
from src.business_services.ledger.ledger_append_service import LedgerAppendService
from src.business_services.roles.role_service import RoleService
from src.engine.gates.reviewers_rules import (
    met_by_signing_app,
    HOLD_LABEL,
    NO,
    agent_hold_key,
    holds_gate,
    ReviewersRefusal,
    advisory_matches,
    agent_decision_key,
    approving_people,
    author_set,
    blocking,
    counts_as_reviewer,
    decisions_to_record,
    gate_class_of,
    edits_reviewers,
    hold_reason,
    missing_approvals,
    parse_reviewers,
    pattern_role,
    required_lines,
    standing_reviews,
)
from src.infra_services.github_app_service import GitHubError, TeamNotReadableError
from src.models.gate_models import PullRequestRef
from src.models.kernel_models import VersionStamp
from src.models.ledger_models import DecisionOption, DecisionRecord, EvidenceReference, RungType
from src.models.role_models import RoleAssignment
from src.models.reviewers_models import (
    Authorship,
    ChangedFiles,
    RepositoryFile,
    ReviewerEntry,
    ReviewerModeType,
    ReviewersProgramme,
    ReviewersScope,
    ReviewersSource,
    TeamMembers,
)
from src.models.signoff_models import (
    MANDATE_ACTOR,
    GateRule,
    PullRequestSnapshot,
    PullReview,
    ReviewerKindType,
)

REVIEWERS_PATH = "REVIEWERS"
DEVELOP = "develop"
_WORKFLOW = "reviewers/1"
_SOURCE = "github-review"
REVIEW_EVIDENCE = "github-review"
TEAM_EVIDENCE = "github-team"
_HOLD_ROLE = "reviewers:hold"
_APPLIED = "applied"
_CLEARED = "cleared"


class ReviewersClient(LabelClient, Protocol):
    """What the REVIEWERS condition needs from GitHub."""

    async def read_branch_tip(self, repo: str, branch: str) -> str: ...

    async def read_repository_file(self, repo: str, path: str, ref: str) -> RepositoryFile: ...

    async def list_changed_files(self, ref: PullRequestRef) -> ChangedFiles: ...

    async def read_authorship(self, ref: PullRequestRef) -> Authorship: ...

    async def read_team(self, org: str, slug: str) -> TeamMembers: ...


def reviewer_actor(account_id: int) -> str:
    """The ledger holder of a reviewer who is not a programme holder: their account id."""
    return f"github:{account_id}"


def pull_key(ref: PullRequestRef) -> str:
    """The ledger target a pull request's reviewer decisions are recorded on, across its heads."""
    return f"reviewers:{ref.repo}#{ref.number}"


class ReviewersService(BaseBusinessService):
    """Decides the REVIEWERS condition of mandate/gate-decision."""

    @inject
    def __init__(
        self, ledger: LedgerAppendService, roles: RoleService, scopes: ReviewersScopeService
    ) -> None:
        super().__init__()
        self._ledger = ledger
        self._roles = roles
        self._scopes = scopes

    async def failure(
        self,
        github: ReviewersClient,
        snapshot: PullRequestSnapshot,
        rule: GateRule,
        signer: str,
        programme: ReviewersProgramme | None,
        stamp: VersionStamp,
        may_record: bool,
    ) -> str | None:
        """The reason the REVIEWERS condition fails on this head, or None when it holds."""
        try:
            return await self._failure(github, snapshot, rule, signer, programme, stamp, may_record)
        except ReviewersRefusal as refusal:
            return f"REVIEWERS: {refusal}"
        except GitHubError as error:
            return f"REVIEWERS could not be checked: {error}"

    async def _failure(
        self,
        github: ReviewersClient,
        snapshot: PullRequestSnapshot,
        rule: GateRule,
        signer: str,
        programme: ReviewersProgramme | None,
        stamp: VersionStamp,
        may_record: bool,
    ) -> str | None:
        ref, head, org = snapshot.ref, snapshot.head_sha, snapshot.owner
        scope = (
            await self._scopes.build(programme, gate_class_of(rule.gate))
            if programme is not None
            else None
        )
        source = await self._read_source(github, ref.repo)
        entries = parse_reviewers(source.content, org)
        changed = await github.list_changed_files(ref)
        if edits_reviewers(changed.paths):
            await self._validate_edit(github, ref.repo, head, org)
        required = required_lines(entries, changed)
        recorded = advisory_matches(entries, changed)
        teams, unread = await self._teams(github, org, (*blocking(entries), *recorded))
        roster = await self._roster(scope, rule)
        # Recorded no's apply their hold before satisfaction is decided, so a pull request that
        # lacks other approvals still carries the hold.
        held = await self._holds(
            github,
            snapshot,
            rule,
            (*blocking(entries), *recorded),
            teams,
            (scope, roster),
            stamp,
            may_record,
        )
        if held is not None:
            return held
        authors = author_set(
            await github.read_authorship(ref), scope.producers if scope else frozenset()
        )
        if authors.unresolved is not None and required:
            return f"REVIEWERS: {authors.unresolved}; a blocking path cannot be cleared"
        authored = self.signer_authorship_failure(
            snapshot, rule, signer, authors.account_ids, authors.agent_ids
        )
        if authored is not None:
            return authored
        agents = await self._approving_agents(snapshot, rule, scope, roster, required)
        approvers = approving_people(snapshot.reviews, head)
        for line in required:
            if met_by_signing_app(line, rule.holders, signer):
                continue
            reason = missing_approvals(
                line,
                teams.get(line.team_slug or ""),
                _login_account(snapshot.reviews, line),
                approvers,
                agents.get(line.line, frozenset()),
                authors,
                unread.get(line.team_slug or ""),
            )
            if reason is not None:
                return (
                    f"REVIEWERS (develop {source.develop_sha[:12]}, file {source.blob_sha[:12]}, "
                    f"{len(roster)} hired agent(s) of a bound role hold this gate, "
                    f"{0 if scope is None else len(scope.cards)} role card(s) read, "
                    f"{await self._hires(scope)} hire(s) on the programme): {reason}"
                )
        return None

    async def _read_source(self, github: ReviewersClient, repo: str) -> ReviewersSource:
        tip = await github.read_branch_tip(repo, DEVELOP)
        file = await github.read_repository_file(repo, REVIEWERS_PATH, tip)
        if file.kind != "file":
            raise ReviewersRefusal(f"{REVIEWERS_PATH} on develop is a {file.kind}, not a file")
        if await github.read_branch_tip(repo, DEVELOP) != tip:
            raise ReviewersRefusal("develop moved while REVIEWERS was being read")
        return ReviewersSource(develop_sha=tip, blob_sha=file.blob_sha, content=file.content)

    async def _validate_edit(self, github: ReviewersClient, repo: str, head: str, org: str) -> None:
        """A pull request that changes REVIEWERS must leave a file that parses; its content never
        decides who reviews."""
        edited = await github.read_repository_file(repo, REVIEWERS_PATH, head)
        if edited.kind != "file":
            raise ReviewersRefusal(f"{REVIEWERS_PATH} in the pull request is a {edited.kind}")
        try:
            parse_reviewers(edited.content, org)
        except ReviewersRefusal as refusal:
            raise ReviewersRefusal(
                f"the REVIEWERS this pull request leaves is refused: {refusal}"
            ) from refusal

    @staticmethod
    def signer_authorship_failure(
        snapshot: PullRequestSnapshot,
        rule: GateRule,
        signer: str,
        account_ids: frozenset[int],
        agent_ids: frozenset[str],
    ) -> str | None:
        """author-is-decider: the deciding holder, a person by account or an agent by id."""
        decider = rule.deciding_role
        if decider is not None and decider in agent_ids:
            return f"author-is-decider: {decider} produced this change and decides its gate"
        for review in snapshot.reviews:
            if review.reviewer != signer:
                continue
            if review.reviewer_id is None:
                return f"REVIEWERS: the signer {signer} has no account id, so authorship cannot be compared"
            if review.reviewer_id in account_ids:
                return f"author-is-decider: {signer} is an author of this change"
        return None

    async def _teams(
        self, github: ReviewersClient, org: str, lines: Sequence[ReviewerEntry]
    ) -> tuple[dict[str, TeamMembers], dict[str, str]]:
        """The teams the lines name, and for each team whose membership could not be read
        GitHub's answer (people never count for it; its agents still can)."""
        found: dict[str, TeamMembers] = {}
        unread: dict[str, str] = {}
        for line in lines:
            slug = line.team_slug
            if slug is None or slug in found or slug in unread:
                continue
            try:
                found[slug] = await github.read_team(org, slug)
            except TeamNotReadableError as error:
                unread[slug] = str(error)
        return found, unread

    async def _hires(self, scope: ReviewersScope | None) -> str:
        """The programme's current hires as role names, to name what the roster was built from."""
        if scope is None:
            return "no"
        found = await self._roles.assignments(scope.holders)
        return ",".join(f"{item.programme}/{item.role}" for item in found) or "no"

    async def _roster(
        self, scope: ReviewersScope | None, rule: GateRule
    ) -> tuple[tuple[RoleAssignment, str], ...]:
        """The agents who may stand for a team at this gate: the gate is at L2, the agent is
        hired now on this programme in a role the harness binds to a team, and the card its hire
        was decided on holds the gate class. Each is paired with its team's slug."""
        if scope is None or rule.rung is not RungType.L2:
            return ()
        slug_of = {role: team.lower() for role, team in scope.role_teams.items()}
        return tuple(
            (item, slug_of[item.role])
            for item in await self._roles.assignments(scope.holders)
            if item.role in slug_of
            and holds_gate(item, scope.cards, scope.gate_class, scope.programme)
        )

    async def _approving_agents(
        self,
        snapshot: PullRequestSnapshot,
        rule: GateRule,
        scope: ReviewersScope | None,
        roster: Sequence[tuple[RoleAssignment, str]],
        required: Sequence[ReviewerEntry],
    ) -> dict[int, frozenset[str]]:
        """The agents whose recorded approve counts for each required line: their own entry on
        the key fixing programme, repository, pull request, head, gate and pattern."""
        found: dict[int, set[str]] = {}
        if scope is None:
            return {}
        for assignment, slug in roster:
            for line in required:
                if line.team_slug != slug:
                    continue
                key = agent_decision_key(
                    scope.programme,
                    snapshot.ref.repo,
                    snapshot.ref.number,
                    snapshot.head_sha,
                    rule.gate.value,
                    line.path,
                )
                record = await self._ledger.latest_decision_record(
                    assignment.agent_id, assignment.role, key
                )
                if counts_as_reviewer(
                    record,
                    assignment,
                    key,
                    scope.cards,
                    scope.gate_class,
                    scope.programme,
                    rule.rung,
                ):
                    found.setdefault(line.line, set()).add(assignment.agent_id)
        return {number: frozenset(ids) for number, ids in found.items()}

    async def _holds(
        self,
        github: ReviewersClient,
        snapshot: PullRequestSnapshot,
        rule: GateRule,
        lines: Sequence[ReviewerEntry],
        teams: Mapping[str, TeamMembers],
        agents: tuple[ReviewersScope | None, Sequence[tuple[RoleAssignment, str]]],
        stamp: VersionStamp,
        may_record: bool,
    ) -> str | None:
        """Record what the owners' reviewers said, then fail while a recorded blocking no stands:
        a team member's CHANGES_REQUESTED, or a hired agent's own recorded no."""
        key = pull_key(snapshot.ref)
        standing = standing_reviews(snapshot.reviews)
        by_person: dict[int, list[PullReview]] = {}
        for review in snapshot.reviews:
            if review.reviewer_id is not None and review.reviewer_kind is ReviewerKindType.USER:
                by_person.setdefault(review.reviewer_id, []).append(review)
        standing_no: str | None = None
        for line in lines:
            team = teams.get(line.team_slug or "")
            for person in sorted(standing):
                if team is not None and person not in team.member_ids:
                    continue
                if team is None and not _is_login(by_person[person], line):
                    continue
                role = pattern_role(line.mode, line)
                actor = reviewer_actor(person)
                if may_record:
                    await self._record_reviews(
                        by_person[person], actor, role, key, rule, stamp, team
                    )
                if (
                    line.mode is ReviewerModeType.BLOCKING
                    and await self._ledger.latest_choice(actor, role, key) == NO
                ):
                    standing_no = standing_no or hold_reason(f"account {person}", line)
        scope, roster = agents
        if scope is not None:
            standing_no = standing_no or await self._agent_no(snapshot, rule, scope, roster, lines)
        return await self._hold_label(snapshot, github, key, standing_no, stamp, rule, may_record)

    async def _agent_no(
        self,
        snapshot: PullRequestSnapshot,
        rule: GateRule,
        scope: ReviewersScope,
        roster: Sequence[tuple[RoleAssignment, str]],
        lines: Sequence[ReviewerEntry],
    ) -> str | None:
        """The reason a hired agent's own recorded no stands on a blocking line of its team."""
        for assignment, slug in roster:
            for line in lines:
                if line.mode is not ReviewerModeType.BLOCKING or line.team_slug != slug:
                    continue
                held = agent_hold_key(
                    scope.programme,
                    snapshot.ref.repo,
                    snapshot.ref.number,
                    rule.gate.value,
                    line.path,
                )
                if (
                    await self._ledger.latest_choice(assignment.agent_id, assignment.role, held)
                    == NO
                ):
                    return hold_reason(f"agent {assignment.agent_id}", line)
        return None

    async def _record_reviews(
        self,
        reviews: Sequence[PullReview],
        actor: str,
        role: str,
        key: str,
        rule: GateRule,
        stamp: VersionStamp,
        team: TeamMembers | None,
    ) -> None:
        """Write each review Mandate has not yet recorded for this reviewer and line, citing the
        review and, for a team owner, the team's id and the digest of its member ids."""
        earlier = await self._ledger.decision_records(actor, role, key)
        seen = max(
            (
                int(item.reference.split()[-1])
                for record in earlier
                for item in record.evidence
                if item.kind == REVIEW_EVIDENCE
            ),
            default=0,
        )
        person = reviews[0].reviewer_id or 0
        for review, choice in decisions_to_record(reviews, {person: seen}):
            evidence = [
                EvidenceReference(
                    kind=REVIEW_EVIDENCE,
                    reference=f"review {review.review_id}",
                    digest=hashlib.sha256(str(review.review_id).encode()).hexdigest(),
                )
            ]
            if team is not None:
                members = ",".join(str(item) for item in sorted(team.member_ids))
                evidence.append(
                    EvidenceReference(
                        kind=TEAM_EVIDENCE,
                        reference=f"team {team.team_id} {team.slug}",
                        digest=hashlib.sha256(members.encode()).hexdigest(),
                    )
                )
            record = DecisionRecord(
                actor=actor,
                role=role,
                rung=rule.rung,
                options_offered=(DecisionOption(option_id=choice, description=choice),),
                choice=choice,
                reasons=(f"review {review.review_id} on {review.commit_id}",),
                evidence=tuple(evidence),
                target_version=key,
                workflow_version=_WORKFLOW,
                model_version=_SOURCE,
                decided_at=review.submitted_at,
            )
            await self._ledger.record_decision_once(
                record, stamp, "the reviewer changed their review"
            )

    async def _hold_label(
        self,
        snapshot: PullRequestSnapshot,
        github: ReviewersClient,
        key: str,
        standing_no: str | None,
        stamp: VersionStamp,
        rule: GateRule,
        may_record: bool,
    ) -> str | None:
        """The hold label shows a recorded no; the ledger, never the label, decides."""
        present = HOLD_LABEL in snapshot.labels
        if standing_no is not None:
            if may_record and not present:
                await github.add_label(snapshot.ref, HOLD_LABEL)
            if may_record:
                await self._mark(rule, key, _APPLIED, stamp)
            return standing_no
        if not present:
            return None
        if await self._ledger.latest_choice(MANDATE_ACTOR, _HOLD_ROLE, key) != _APPLIED:
            return "hold is on the pull request with no recorded no behind it; remove the label"
        if may_record:
            await github.remove_label(snapshot.ref, HOLD_LABEL)
            await self._mark(rule, key, _CLEARED, stamp)
        return None

    async def _mark(self, rule: GateRule, key: str, choice: str, stamp: VersionStamp) -> None:
        record = DecisionRecord(
            actor=MANDATE_ACTOR,
            role=_HOLD_ROLE,
            rung=rule.rung,
            options_offered=(DecisionOption(option_id=choice, description=choice),),
            choice=choice,
            reasons=(f"hold {choice}",),
            evidence=(),
            target_version=key,
            workflow_version=_WORKFLOW,
            model_version=_SOURCE,
            decided_at=datetime.now(UTC),
        )
        await self._ledger.record_decision_once(record, stamp, "the hold changed")


def _login_account(reviews: Sequence[PullReview], line: ReviewerEntry) -> int | None:
    """The account id of an @login owner, as seen on the pull request's reviews."""
    if line.team_slug is not None:
        return None
    for review in reviews:
        if _is_login([review], line):
            return review.reviewer_id
    return None


def _is_login(reviews: Sequence[PullReview], line: ReviewerEntry) -> bool:
    return line.team_slug is None and any(
        item.reviewer.lower() == line.owner[1:].lower() for item in reviews
    )
