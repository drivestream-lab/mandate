"""REVIEWERS, decided from plain values. Pure: no IO, no clock.

The file is Launchpad's format (CODEOWNERS lines plus blocking or advisory and an optional
threshold), read from develop. A change under a blocking line needs that line's owner to have
approved the head, at its threshold. Anything this module cannot read with certainty is
refused, never defaulted: a blocking line that was misread is a path that is not protected.
"""

import hashlib
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence

from src.models.ledger_models import DecisionRecord, RungType
from src.models.reviewers_models import (
    EnforcementProfileType,
    AuthorSet,
    Authorship,
    ChangedFiles,
    ReviewerEntry,
    ReviewerModeType,
    TeamMembers,
)
from src.models.role_models import RoleAssignment, RoleCard
from src.models.gate_models import GateClassType
from src.models.signoff_models import GateIdType, PullReview, ReviewerKindType, ReviewStateType

MAX_BYTES = 64 * 1024
MAX_THRESHOLD = 100
APPROVE = "approve"
NO = "no"
HOLD_LABEL = "hold"

_ENTRY = re.compile(
    r"^(?P<path>\S+)\s+(?P<owner>@\S+)\s+(?P<mode>blocking|advisory)"
    r"(?:\s+threshold=(?P<threshold>\d+))?\s*$"
)
_PATH_CHARS = re.compile(r"^[A-Za-z0-9._/*?-]+$")
_TEAM_OWNER = re.compile(r"^@(?P<org>[A-Za-z0-9-]+)/(?P<slug>[A-Za-z0-9._-]+)$")
_LOGIN_OWNER = re.compile(r"^@[A-Za-z0-9-]+(\[bot\])?$")
"""A person's login, or an App's (`@name[bot]`): Mandate's merge App can own a line."""
_PROBES = (
    "a",
    ".a",
    "a.b",
    "x.y.z",
    *("/".join(["d"] * depth + ["f.txt"]) for depth in range(1, 7)),
)
"""A root file, a dotfile, names with dots, and files at depths 1 to 6: a blocking pattern that
matches all of them protects everything and is refused."""
_HIDDEN = frozenset({"\u2028", "\u2029", "\ufeff"})
_PROTECTED = frozenset({"reviewers", "codeowners", ".github/codeowners", "docs/codeowners"})
_CO_AUTHOR = re.compile(r"^co-authored-by:\s*.*<([^>]*)>\s*$", re.IGNORECASE | re.MULTILINE)
_NOREPLY = re.compile(r"^(\d+)\+[^@\s]+@users\.noreply\.github\.com$", re.IGNORECASE)


_GATE_CLASS = {
    GateIdType.PRD: GateClassType.INTENT,
    GateIdType.SPEC: GateClassType.DESIGN,
    GateIdType.WAVE: GateClassType.VERIFICATION,
    GateIdType.RELEASE: GateClassType.VERIFICATION,
    GateIdType.ROLLOUT: GateClassType.VERIFICATION,
    GateIdType.CLOSURE: GateClassType.HOUSEKEEPING,
}
"""The class of each merge gate in the delivery contract (prayog-skills v3.0.0-rc.5)."""


def unwired_failure(profile: EnforcementProfileType) -> str | None:
    """What a check built without the REVIEWERS service answers: under the mandate profile a
    failure, never a skip; only the github profile, where GitHub enforces reviewers, passes."""
    if profile is EnforcementProfileType.GITHUB:
        return None
    return "REVIEWERS cannot be enforced: no REVIEWERS service is wired under profile mandate"


def gate_class_of(gate: GateIdType) -> GateClassType:
    return _GATE_CLASS[gate]


class ReviewersRefusal(ValueError):
    """REVIEWERS cannot be read with certainty; the check fails with this reason."""


def parse_reviewers(content: bytes, org: str) -> tuple[ReviewerEntry, ...]:
    """The file's lines, or the refusal naming the first thing wrong with it."""
    if len(content) == 0 or len(content) > MAX_BYTES:
        raise ReviewersRefusal("REVIEWERS is empty or larger than 64 KiB")
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ReviewersRefusal("REVIEWERS is not valid UTF-8") from error
    text = text.replace("\r\n", "\n")
    if any(ord(c) < 0x20 and c != "\n" or 0x7F <= ord(c) <= 0x9F or c in _HIDDEN for c in text):
        raise ReviewersRefusal(
            "REVIEWERS has a BOM, a control character, a bare CR, a tab or a line separator"
        )
    entries: list[ReviewerEntry] = []
    seen: set[tuple[str, str]] = set()
    for number, raw in enumerate(text.split("\n"), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue  # a comment may hold any other text; only a line that decides is ASCII
        if not line.isascii():
            raise ReviewersRefusal(f"REVIEWERS line {number} has a character outside ASCII")
        match = _ENTRY.fullmatch(line)
        if match is None:
            raise ReviewersRefusal(
                f"REVIEWERS line {number} is not 'PATH @OWNER blocking|advisory'"
            )
        entry = _entry(number, match, org)
        if (entry.path, entry.owner.lower()) in seen:
            raise ReviewersRefusal(f"REVIEWERS line {number} repeats a path and owner")
        seen.add((entry.path, entry.owner.lower()))
        entries.append(entry)
    return tuple(entries)


def _entry(number: int, match: re.Match[str], org: str) -> ReviewerEntry:
    path, owner = match.group("path"), match.group("owner")
    mode = ReviewerModeType(match.group("mode"))
    raw = match.group("threshold")
    if raw is not None and int(raw) == 0:
        raise ReviewersRefusal(f"REVIEWERS line {number} has threshold=0")
    threshold = int(raw) if raw is not None and mode is ReviewerModeType.BLOCKING else None
    if threshold is not None and threshold > MAX_THRESHOLD:
        raise ReviewersRefusal(f"REVIEWERS line {number} has a threshold above {MAX_THRESHOLD}")
    team = _TEAM_OWNER.fullmatch(owner)
    if team is None and _LOGIN_OWNER.fullmatch(owner) is None:
        raise ReviewersRefusal(f"REVIEWERS line {number} owner {owner} is not @org/team or @login")
    if team is not None and team.group("org").lower() != org.lower():
        raise ReviewersRefusal(f"REVIEWERS line {number} owner is in another organisation")
    problem = pattern_problem(path)
    if problem is not None:
        raise ReviewersRefusal(f"REVIEWERS line {number} path {path}: {problem}")
    if mode is ReviewerModeType.BLOCKING and all(path_matches(path, probe) for probe in _PROBES):
        raise ReviewersRefusal(f"REVIEWERS line {number} is a catch-all blocking line")
    return ReviewerEntry(line=number, path=path, owner=owner, mode=mode, threshold=threshold)


def pattern_problem(pattern: str) -> str | None:
    """Why a pattern is outside the supported subset, or None."""
    if _PATH_CHARS.fullmatch(pattern) is None:
        return "uses a character outside letters, digits, . _ - / * ?"
    for segment in pattern.strip("/").split("/"):
        if "**" in segment and segment != "**":
            return "uses ** inside a segment"
    return None


def _regex(pattern: str) -> re.Pattern[str]:
    anchored = pattern.startswith("/") or "/" in pattern.rstrip("/")
    body = pattern.strip("/")
    out: list[str] = []
    segments = body.split("/")
    for index, segment in enumerate(segments):
        last = index == len(segments) - 1
        if segment == "**":
            out.append(".*" if last else "(?:.*/)?")
            continue
        out.append(
            "".join("[^/]*" if c == "*" else "[^/]" if c == "?" else re.escape(c) for c in segment)
        )
        if not last:
            out.append("/")
    prefix = "" if anchored else "(?:.*/)?"
    return re.compile(f"{prefix}{''.join(out)}", re.DOTALL)


def _fold(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold()


def path_matches(pattern: str, path: str) -> bool:
    """CODEOWNERS matching of the supported subset, case-insensitive and NFC (the failing-closed
    direction). A pattern covers a path it names and everything below a directory it names; a
    trailing slash names directories only."""
    folded = _fold(path)
    expression = _regex(_fold(pattern))
    directory_only = pattern.endswith("/")
    parts = folded.split("/")
    for size in range(1, len(parts) + 1):
        if directory_only and size == len(parts):
            break
        if expression.fullmatch("/".join(parts[:size])):
            return True
    return False


def blocking(entries: Iterable[ReviewerEntry]) -> tuple[ReviewerEntry, ...]:
    return tuple(item for item in entries if item.mode is ReviewerModeType.BLOCKING)


def edits_reviewers(paths: Iterable[str]) -> bool:
    """True when a path is REVIEWERS or a CODEOWNERS file, whatever its case."""
    return any(_fold(path) in _PROTECTED for path in paths)


def _hidden(path: str) -> bool:
    """True when a path holds a control character or a Unicode line or paragraph separator."""
    return any(unicodedata.category(c) in {"Cc", "Zl", "Zp"} for c in path)


def team_unreadable(status: int | None) -> bool:
    """Only GitHub's 404 for the team means its membership is unreadable (a missing team, or an
    App without Members read). A 403, a 429, a 5xx or no status at all is a fault: it fails the
    check closed with its cause."""
    return status == 404


def required_lines(
    entries: Sequence[ReviewerEntry], changed: ChangedFiles
) -> tuple[ReviewerEntry, ...]:
    """The blocking lines that must be satisfied. Per changed path it is the last matching
    blocking line only (advisory lines never override one). When the listing is incomplete, or
    the change edits REVIEWERS or a CODEOWNERS file, it is every blocking line."""
    lines = blocking(entries)
    if lines and any(_hidden(path) for path in changed.paths):
        raise ReviewersRefusal(
            "a changed path has a control character or line separator, which no pattern can name"
        )
    if not changed.complete or edits_reviewers(changed.paths):
        return lines
    chosen: dict[int, ReviewerEntry] = {}
    for path in changed.paths:
        for entry in reversed(lines):
            if path_matches(entry.path, path):
                chosen[entry.line] = entry
                break
    return tuple(chosen[number] for number in sorted(chosen))


def advisory_matches(
    entries: Sequence[ReviewerEntry], changed: ChangedFiles
) -> tuple[ReviewerEntry, ...]:
    """The advisory lines whose pattern some changed path matches; only recorded."""
    return tuple(
        item
        for item in entries
        if item.mode is ReviewerModeType.ADVISORY
        and any(path_matches(item.path, path) for path in changed.paths)
    )


def author_set(authorship: Authorship, producers: frozenset[str]) -> AuthorSet:
    """Everyone who made the change, by account id: the opener, each commit's author and
    committer and each Co-authored-by trailer, plus the role agents that produced its work.
    App carriers are left out. An identity GitHub could not resolve is named in `unresolved`."""
    ids: set[int] = set()
    unresolved: str | None = None
    if not authorship.complete:
        unresolved = "the commit list is shorter than GitHub's count"
    if authorship.opener is not None:
        ids.add(authorship.opener.account_id)
    elif not authorship.opener_is_app:
        unresolved = "the pull request opener has no account"
    for commit in authorship.commits:
        for account, is_app in (
            (commit.author, commit.author_is_app),
            (commit.committer, commit.committer_is_app),
        ):
            if account is not None:
                ids.add(account.account_id)
            elif not is_app:
                unresolved = "a commit author or committer has no GitHub account"
        for email in _CO_AUTHOR.findall(commit.message):
            noreply = _NOREPLY.fullmatch(email.strip())
            if noreply is None:
                unresolved = f"a Co-authored-by trailer names {email.strip()}, not an account"
            else:
                ids.add(int(noreply.group(1)))
    return AuthorSet(account_ids=frozenset(ids), agent_ids=producers, unresolved=unresolved)


_COUNTED = frozenset(
    {ReviewStateType.APPROVED, ReviewStateType.CHANGES_REQUESTED, ReviewStateType.DISMISSED}
)


def standing_reviews(reviews: Sequence[PullReview]) -> dict[int, PullReview]:
    """Each person's latest counted review, by account id. Order is the review id; COMMENTED and
    PENDING never count; only User accounts with a known id are read."""
    latest: dict[int, PullReview] = {}
    for review in sorted(reviews, key=lambda item: item.review_id):
        if (
            review.reviewer_kind is ReviewerKindType.USER
            and review.reviewer_id is not None
            and review.state in _COUNTED
        ):
            latest[review.reviewer_id] = review
    return latest


def approving_people(reviews: Sequence[PullReview], head: str) -> frozenset[int]:
    """Accounts whose latest counted review is an approval of exactly this head."""
    return frozenset(
        account
        for account, review in standing_reviews(reviews).items()
        if review.state is ReviewStateType.APPROVED and review.commit_id == head
    )


def agent_decision_key(
    programme: str, repo: str, number: int, head: str, gate: str, pattern: str
) -> str:
    """The ledger target an agent's REVIEWERS decision is recorded on: one key that fixes the
    programme, repository, pull request, head, gate and pattern, so a decision for any other
    does not match."""
    digest = hashlib.sha256(pattern.encode()).hexdigest()[:16]
    return f"reviewers:{programme}:{repo}#{number}@{head}:{gate}:{digest}"


def counts_as_reviewer(
    record: DecisionRecord | None,
    assignment: RoleAssignment,
    key: str,
    cards: Sequence[RoleCard],
    gate_class: GateClassType,
    programme: str,
    rung: RungType,
) -> bool:
    """True when an agent's recorded decision may stand for a team's reviewer: the gate is at L2,
    the entry is the agent's own approve on exactly this key in the role it is hired into, on
    this programme, and the card its hire was decided on (the exact digest) holds the gate."""
    if record is None or rung is not RungType.L2:
        return False
    return (
        record.actor == assignment.agent_id
        and record.role == assignment.role
        and record.choice == APPROVE
        and record.target_version == key
        and holds_gate(assignment, cards, gate_class, programme)
    )


def agent_hold_key(programme: str, repo: str, number: int, gate: str, pattern: str) -> str:
    """The ledger target of an agent's standing word on a pattern across the pull request's
    heads: a recorded no here holds until the same agent approves or withdraws."""
    digest = hashlib.sha256(pattern.encode()).hexdigest()[:16]
    return f"reviewers-hold:{programme}:{repo}#{number}:{gate}:{digest}"


def holds_gate(
    assignment: RoleAssignment,
    cards: Sequence[RoleCard],
    gate_class: GateClassType,
    programme: str,
) -> bool:
    """True when the agent is hired on this programme with the card its hire was decided on
    (exact digest) and that card holds the gate class."""
    return assignment.programme == programme and any(
        card.role == assignment.role
        and card.digest() == assignment.card_digest
        and gate_class in card.gates_held
        for card in cards
    )


def met_by_signing_app(entry: ReviewerEntry, holders: frozenset[str], signer: str) -> bool:
    """True when a blocking line is owned by an App that holds this gate (`@name[bot]` among the
    rule's holders) and that App is the signer, or the signer is not known yet (the check before
    signing). Such an App signs only after the deciding role's recorded approve of exactly this
    head, so its sign stands for that approval."""
    if entry.team_slug is not None or not entry.owner.endswith("[bot]"):
        return False
    owner = entry.owner[1:].lower()
    if owner not in {holder.lower() for holder in holders}:
        return False
    return signer == "" or signer.lower() == owner


def missing_approvals(
    entry: ReviewerEntry,
    team: TeamMembers | None,
    login_account: int | None,
    approvers: frozenset[int],
    agents: frozenset[str],
    authors: AuthorSet,
    team_cause: str | None = None,
) -> str | None:
    """None when the blocking line is satisfied, else why not. People must be members of the
    owner and not authors; agents count only for a team owner and not when they produced the
    work. A person and an agent never count as one decider. A team whose membership could not be
    read counts no person (the cause is named) but its agents still count: they are bound by the
    programme's configuration, not by membership."""
    unread = ""
    if entry.team_slug is not None:
        if team is None:
            members = frozenset[int]()
            unread = f"; no person counts because {team_cause or 'the team could not be read'}"
        else:
            members = approvers & team.member_ids
        bound = agents
    else:
        members = approvers & ({login_account} if login_account is not None else set())
        bound = frozenset[str]()
    people = members - authors.account_ids
    deciders = len(people) + len(bound - authors.agent_ids)
    if deciders >= entry.needed:
        return None
    return (
        f"line {entry.line} ({entry.path} {entry.owner}) needs {entry.needed} approval(s) of the "
        f"current head from its owner, not an author; it has {deciders}{unread}"
    )


def pattern_role(mode: ReviewerModeType, entry: ReviewerEntry) -> str:
    """The ledger role of a reviewer's recorded decision on a line: bounded, no free text."""
    digest = hashlib.sha256(f"{entry.path} {entry.owner.lower()}".encode()).hexdigest()[:16]
    return f"reviewers:{mode.value}:{digest}"


def decisions_to_record(
    reviews: Sequence[PullReview], recorded_review_ids: Mapping[int, int]
) -> tuple[tuple[PullReview, str], ...]:
    """The reviews Mandate has not yet recorded, oldest first, as (review, choice): a
    CHANGES_REQUESTED is a no and an APPROVED an approve; nothing else is recorded. Only reviews
    after the last one recorded for that person count, so a recorded withdrawal is not undone."""
    out: list[tuple[PullReview, str]] = []
    for review in sorted(reviews, key=lambda item: item.review_id):
        if review.reviewer_kind is not ReviewerKindType.USER or review.reviewer_id is None:
            continue
        if review.review_id <= recorded_review_ids.get(review.reviewer_id, 0):
            continue
        if review.state is ReviewStateType.CHANGES_REQUESTED:
            out.append((review, NO))
        elif review.state is ReviewStateType.APPROVED:
            out.append((review, APPROVE))
    return tuple(out)


def hold_reason(reviewer: str, entry: ReviewerEntry) -> str:
    return (
        f"a recorded no from {reviewer} stands on {entry.path} ({entry.owner}); only that "
        "reviewer's later approve or recorded withdrawal clears it"
    )
