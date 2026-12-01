"""Builders and the sandbox REVIEWERS file, shared by the REVIEWERS unit tests."""

from datetime import UTC, datetime

from src.models.signoff_models import PullReview, ReviewerKindType, ReviewStateType

ORG = "drivestream-lab"
HEAD = "a" * 40
OLD_HEAD = "b" * 40

SANDBOX = b"""# REVIEWERS - CODEOWNERS format with blocking|advisory.
docs/prd/ @drivestream-lab/platform-engineer blocking
docs/outline/ @drivestream-lab/platform-engineer blocking
docs/spec/ @drivestream-lab/platform-engineer blocking
docs/incident/ @drivestream-lab/platform-engineer advisory
.github/workflows/ @drivestream-lab/platform-engineer blocking
* @drivestream-lab/platform-engineer advisory
"""


def review(
    review_id: int,
    account: int,
    state: ReviewStateType = ReviewStateType.APPROVED,
    commit: str = HEAD,
    kind: ReviewerKindType = ReviewerKindType.USER,
) -> PullReview:
    return PullReview(
        review_id=review_id,
        reviewer=f"user{account}",
        reviewer_id=account,
        reviewer_kind=kind,
        state=state,
        commit_id=commit,
        body="",
        submitted_at=datetime(2026, 12, 1, tzinfo=UTC),
        edited=False,
    )
