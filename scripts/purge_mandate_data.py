"""Person-run purge of one Mandate deployment's data, scoped by the names in its env file.

Never touches the infrastructure itself: the Postgres server, the Temporal namespace, the Paperclip
company and the repos all stay. It removes only what this deployment made:

1. reads this database's initiatives and their root issues from the ledger (entries carrying
   payload.root_issue_id, the convention the initiative workflow records);
2. terminates the running workflows on this deployment's task queue in TEMPORAL_NAMESPACE;
3. cancels each initiative's issue tree in PAPERCLIP_COMPANY_ID with a cancel tree hold (an issue
   in another company is refused; the company is never deleted);
4. closes the forge App's open PRs from initiative/<id> and deletes those branches on the sandbox
   repos.

The bash wrapper then drops and recreates the database and re-applies the migrations. Prints no
secret. Run through scripts/purge_mandate_data.sh, never directly.
"""

import asyncio
import os
import sys
import time
from pathlib import Path
from urllib.parse import quote

import httpx
import jwt
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine
from temporalio.client import Client

from src.configs.postgres_settings import PostgresSettings

GITHUB_API = "https://api.github.com"


def setting(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise SystemExit(f"[ERROR] {name} is not set in the env file")
    return value


def secret(path: Path) -> str:
    value = path.read_text(encoding="utf-8").strip() if path.is_file() else ""
    if not value:
        raise SystemExit(f"[ERROR] the secret file {path} is missing or empty")
    return value


async def initiatives_and_root_issues() -> tuple[list[str], list[str]]:
    engine = create_async_engine(PostgresSettings.get_instance().runtime_url())
    try:
        async with engine.connect() as connection:
            initiatives = list(
                (
                    await connection.scalars(
                        text(
                            "SELECT DISTINCT initiative FROM ledger.entries WHERE initiative IS NOT NULL"
                        )
                    )
                ).all()
            )
            roots = list(
                (
                    await connection.scalars(
                        text(
                            "SELECT DISTINCT payload->>'root_issue_id' FROM ledger.entries "
                            "WHERE payload ? 'root_issue_id'"
                        )
                    )
                ).all()
            )
    except DBAPIError as error:
        if "does not exist" not in str(error.orig):
            raise
        print("[OK] the database does not exist; nothing recorded to purge")
        return [], []
    finally:
        await engine.dispose()
    print(f"[OK] {len(initiatives)} initiatives, {len(roots)} root issues in the ledger")
    return [str(item) for item in initiatives], [str(item) for item in roots]


async def terminate_workflows() -> None:
    namespace = setting("TEMPORAL_NAMESPACE")
    queue = setting("TEMPORAL_TASK_QUEUE")
    client = await Client.connect(
        f"{setting('TEMPORAL_HOST')}:{setting('TEMPORAL_PORT')}", namespace=namespace
    )
    query = f'TaskQueue="{queue}" AND ExecutionStatus="Running"'
    count = 0
    async for execution in client.list_workflows(query):
        await client.get_workflow_handle(execution.id, run_id=execution.run_id).terminate(
            reason="purge_mandate_data"
        )
        count += 1
    print(f"[OK] terminated {count} running workflows on {queue} in {namespace}")


def cancel_issue_trees(roots: list[str]) -> None:
    company = setting("PAPERCLIP_COMPANY_ID")
    key = secret(Path(setting("PAPERCLIP_BOARD_KEY_FILE")))
    base = f"http://{setting('PAPERCLIP_HOST')}:{setting('PAPERCLIP_PORT')}/api"
    with httpx.Client(base_url=base, headers={"Authorization": f"Bearer {key}"}) as paperclip:
        for root in roots:
            issue = paperclip.get(f"/issues/{quote(root)}")
            issue.raise_for_status()
            if issue.json().get("companyId") != company:
                raise SystemExit(f"[ERROR] issue {root} is not in the configured company; refused")
            paperclip.post(
                f"/issues/{quote(root)}/tree-holds",
                json={"mode": "cancel", "reason": "purge_mandate_data"},
            ).raise_for_status()
    print(f"[OK] cancelled {len(roots)} issue trees in the configured company")


def forge_token() -> str:
    app_dir = Path(setting("GITHUB_FORGE_APP_DIR"))
    keys = sorted(app_dir.glob("*.pem"))
    if len(keys) != 1:
        raise SystemExit(f"[ERROR] expected one App key (*.pem) in {app_dir}")
    now = int(time.time())
    assertion = jwt.encode(
        {"iat": now - 60, "exp": now + 540, "iss": secret(app_dir / "github-app-id")},
        secret(keys[0]),
        algorithm="RS256",
    )
    installation = secret(app_dir / "github-app-installation-id")
    response = httpx.post(
        f"{GITHUB_API}/app/installations/{installation}/access_tokens",
        headers={"Authorization": f"Bearer {assertion}", "Accept": "application/vnd.github+json"},
    )
    response.raise_for_status()
    token = str(response.json().get("token", ""))
    if not token:
        raise SystemExit("[ERROR] the forge App returned an empty token; stopping")
    return token


def clean_branches(initiatives: list[str]) -> None:
    if not initiatives:
        print("[OK] no initiatives; no branches to clean")
        return
    owner = setting("GITHUB_OWNER")
    repos = [repo.strip() for repo in setting("GITHUB_SANDBOX_REPOS").split(",") if repo.strip()]
    if any(not repo.startswith("mandate-sandbox") for repo in repos):
        raise SystemExit("[ERROR] GITHUB_SANDBOX_REPOS may name mandate-sandbox repos only")
    headers = {"Authorization": f"Bearer {forge_token()}", "Accept": "application/vnd.github+json"}
    with httpx.Client(base_url=GITHUB_API, headers=headers) as github:
        for repo in repos:
            for initiative in initiatives:
                branch = f"initiative/{initiative}"
                pulls = github.get(
                    f"/repos/{owner}/{repo}/pulls",
                    params={"state": "open", "head": f"{owner}:{branch}"},
                )
                pulls.raise_for_status()
                for pull in pulls.json():
                    github.patch(
                        f"/repos/{owner}/{repo}/pulls/{pull['number']}", json={"state": "closed"}
                    ).raise_for_status()
                    print(f"[OK] closed {repo}#{pull['number']}")
                deleted = github.delete(f"/repos/{owner}/{repo}/git/refs/heads/{branch}")
                if deleted.status_code not in (204, 404, 422):
                    deleted.raise_for_status()
                if deleted.status_code == 204:
                    print(f"[OK] deleted {repo}:{branch}")


async def purge() -> None:
    initiatives, roots = await initiatives_and_root_issues()
    await terminate_workflows()
    cancel_issue_trees(roots)
    clean_branches(initiatives)


if __name__ == "__main__":
    asyncio.run(purge())
    sys.exit(0)
