"""The deployed Mandate's operator ingress, as make verify names it (its URL; the operator token joins in G2-13)."""

import os


def ingress_url() -> str:
    url = os.environ.get("MANDATE_INGRESS_URL", "").strip()
    if not url:
        raise RuntimeError("MANDATE_INGRESS_URL is not set; run through make verify")
    return url
