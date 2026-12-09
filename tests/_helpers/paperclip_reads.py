"""Read-only Paperclip calls for verify scenarios, which judge Mandate by what Paperclip shows.
The board key is read from the file make verify names; never printed. No src/ import (ADR-012)."""

import os
from pathlib import Path

import httpx
from pydantic import JsonValue


def _setting(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"{name} is not set; run through make verify")
    return value


def company_id() -> str:
    return _setting("PAPERCLIP_COMPANY_ID")


def paperclip_client() -> httpx.Client:
    key = Path(os.path.expandvars(_setting("PAPERCLIP_BOARD_KEY_FILE"))).read_text("utf-8").strip()
    if not key:
        raise RuntimeError("the board key file is empty; stopping")
    base = f"http://{_setting('PAPERCLIP_HOST')}:{_setting('PAPERCLIP_PORT')}/api"
    return httpx.Client(base_url=base, headers={"Authorization": f"Bearer {key}"}, timeout=30)


def read(client: httpx.Client, path: str) -> JsonValue:
    response = client.get(path)
    response.raise_for_status()
    body: JsonValue = response.json()
    return body
