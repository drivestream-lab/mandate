"""Tiny Paperclip REST helper for the G0 scratch scripts (deleted in G2). Board key read from file."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import httpx

API = "http://127.0.0.1:3190/api"
COMPANY = "b89d96e4-3003-41cc-b62a-82169d2bb9e5"
PM_AGENT = "ea6d118b-e4f2-53a0-90ec-2551c6eadf8a"
SPM_AGENT = "7ac7fb20-d8d0-50b7-a68c-e495eab45b27"
BOARD_KEY_FILE = Path(os.path.expanduser("~/.mandate/lab/w2/provisioner.key"))


def client() -> httpx.Client:
    key = BOARD_KEY_FILE.read_text(encoding="utf-8").strip()
    if not key:
        sys.exit("empty board key file")
    return httpx.Client(base_url=API, headers={"Authorization": f"Bearer {key}"}, timeout=60)


def call(c: httpx.Client, method: str, path: str, body: object | None = None) -> object:
    r = c.request(method, path, json=body)
    if r.status_code >= 400:
        sys.exit(f"{method} {path} -> {r.status_code}: {r.text[:1500]}")
    return r.json() if r.content else None


def show(obj: object) -> None:
    print(json.dumps(obj, indent=2, default=str)[:6000])
