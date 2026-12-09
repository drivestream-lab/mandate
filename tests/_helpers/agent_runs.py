"""Checks that make Paperclip wake a real agent (a watchdog review run) cost a run on the
company's agents. They run only when MANDATE_ALLOW_AGENT_RUNS=yes, a person's choice per run
(9 Dec 2026: a watchdog set on a resting issue starts a review run at once)."""

import os

import pytest

agent_run = pytest.mark.skipif(
    os.environ.get("MANDATE_ALLOW_AGENT_RUNS", "") != "yes",
    reason="starts a real agent run; set MANDATE_ALLOW_AGENT_RUNS=yes to run it",
)
