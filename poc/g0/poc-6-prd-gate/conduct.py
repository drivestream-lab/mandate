"""The Delivery Coordinator's hand on Mandate's conductor for PoC 6 (G0 scratch, deleted in G2).

Usage: .venv/bin/python conduct.py start-branch <id>
       .venv/bin/python conduct.py open-pr <id> <title> <bodyPath> <authorisedBy>
       .venv/bin/python conduct.py staged-push <id> <path> <line> <reason>
       .venv/bin/python conduct.py forge-catchup <id> <step+step>
       .venv/bin/python conduct.py query <id> handoffs|forge|gates|actions
"""

from __future__ import annotations

import asyncio
import json
import sys

from temporalio.client import Client, WithStartWorkflowOperation
from temporalio.common import WorkflowIDConflictPolicy

from mandate_service import NAMESPACE, TASK_QUEUE, TEMPORAL_ADDRESS
from workflows import InitiativeWorkflow, StagedPushRequest


async def main(cmd: str, initiative: str, args: list[str]) -> None:
    client = await Client.connect(TEMPORAL_ADDRESS, namespace=NAMESPACE)
    wid = f"initiative-{initiative}"
    if cmd == "start-branch":
        op = WithStartWorkflowOperation(
            InitiativeWorkflow.run, initiative, id=wid, task_queue=TASK_QUEUE,
            id_conflict_policy=WorkflowIDConflictPolicy.USE_EXISTING)
        out: object = await client.execute_update_with_start_workflow(
            "start_branch", start_workflow_operation=op, result_type=dict)
    else:
        handle = client.get_workflow_handle(wid)
        if cmd == "open-pr":
            out = await handle.execute_update("open_pr", args=args[:3], result_type=dict)
        elif cmd == "staged-push":
            out = await handle.execute_update(
                "staged_push", StagedPushRequest(initiative, *args[:3]), result_type=dict)
        elif cmd == "forge-catchup":
            out = await handle.execute_update("forge_catchup", args[0], result_type=dict)
        else:
            out = await handle.query(args[0])
    print(json.dumps(out, indent=2, default=str))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], sys.argv[2], sys.argv[3:]))
