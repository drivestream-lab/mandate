"""Deleting the work branches a lane journey left on the meta repo."""

import httpx
from pydantic import BaseModel, ConfigDict, TypeAdapter

from tests.journeys.assignment_watch.support import META_REPO


class _Numbered(BaseModel):
    model_config = ConfigDict(extra="ignore")

    number: int


_PULL_NUMBERS = TypeAdapter(list[_Numbered])


def delete_branches(branches: list[str], token: str) -> None:
    """Close any pull request still open from, and delete, the work branches of this run's own
    items only (the ones the walk recorded). A branch that is already gone is fine."""
    with httpx.Client(
        base_url=f"https://api.github.com/repos/drivestream-lab/{META_REPO}",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
        timeout=30,
    ) as client:
        for branch in dict.fromkeys(branches):
            open_pulls = client.get(
                "/pulls", params={"state": "open", "head": f"drivestream-lab:{branch}"}
            )
            if open_pulls.status_code == 200:
                for number in _PULL_NUMBERS.validate_json(open_pulls.content):
                    client.patch(f"/pulls/{number.number}", json={"state": "closed"})
            response = client.delete(f"/git/refs/heads/{branch}")
            assert response.status_code in (204, 404, 422), (branch, response.status_code)
