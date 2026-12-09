"""The deployed Mandate's operator ingress, as make verify names it: its URL and the operator
token's file. Verify scenarios use only this and HTTP; they never import src/ (ADR-012)."""

import os
from pathlib import Path


def ingress_url() -> str:
    url = os.environ.get("MANDATE_INGRESS_URL", "").strip()
    if not url:
        raise RuntimeError("MANDATE_INGRESS_URL is not set; run through make verify")
    return url


def operator_headers() -> dict[str, str]:
    path = os.environ.get("MANDATE_OPERATOR_TOKEN_FILE", "").strip()
    token = Path(path).read_text(encoding="utf-8").strip() if path else ""
    if not token:
        raise RuntimeError("MANDATE_OPERATOR_TOKEN_FILE is unset or empty; run through make verify")
    return {"Authorization": f"Bearer {token}"}
