"""GitHub App client for the G0 scratch service (deleted in G2).

Each role is one of Mandate's existing Apps (D21); keys live under ~/.mandate/secrets/<env>/ and
never leave this process. Roles: forge = mandate-test-2 (commits, PRs), gate = mandate-test (drops,
signs, posts mandate/gate-decision, merges), review = mandate-test-3 (read-only GitHub MCP for
agents), spare = mandate-test-4.

Installation tokens live one hour. `installation_token` caches one per role and mints a new one
when less than ten minutes are left, so a caller never holds an expired token.
"""

from __future__ import annotations

import calendar
import os
import threading
import time
from enum import StrEnum
from pathlib import Path

import httpx
import jwt

API = "https://api.github.com"
REFRESH_MARGIN_S = 600


class AppRoleType(StrEnum):
    FORGE = "test-2"
    GATE = "test"
    REVIEW = "test-3"
    SPARE = "test-4"


_cache: dict[AppRoleType, tuple[str, float]] = {}
_lock = threading.Lock()


def _secret_dir(role: AppRoleType) -> Path:
    return Path(os.path.expanduser(f"~/.mandate/secrets/{role.value}"))


def _app_jwt(role: AppRoleType) -> str:
    d = _secret_dir(role)
    app_id = (d / "github-app-id").read_text().strip()
    key = next(d.glob("*.private-key.pem")).read_text()
    now = int(time.time())
    return jwt.encode({"iat": now - 60, "exp": now + 540, "iss": app_id}, key, "RS256")


def installation_token(role: AppRoleType) -> str:
    with _lock:
        cached = _cache.get(role)
        if cached and cached[1] - time.time() > REFRESH_MARGIN_S:
            return cached[0]
        inst = (_secret_dir(role) / "github-app-installation-id").read_text().strip()
        r = httpx.post(f"{API}/app/installations/{inst}/access_tokens",
                       headers={"Authorization": f"Bearer {_app_jwt(role)}",
                                "Accept": "application/vnd.github+json"}, timeout=30)
        r.raise_for_status()
        body = r.json()
        expires = calendar.timegm(time.strptime(body["expires_at"], "%Y-%m-%dT%H:%M:%SZ"))
        _cache[role] = (str(body["token"]), expires)
        return str(body["token"])


def client(role: AppRoleType) -> httpx.Client:
    return httpx.Client(base_url=API, timeout=60, headers={
        "Authorization": f"Bearer {installation_token(role)}",
        "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"})


def app_slug(role: AppRoleType) -> str:
    r = httpx.get(f"{API}/app", headers={"Authorization": f"Bearer {_app_jwt(role)}"}, timeout=30)
    r.raise_for_status()
    return str(r.json()["slug"])
