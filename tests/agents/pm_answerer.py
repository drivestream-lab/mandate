"""A scripted agent that answers one Paperclip question with the option the brief names.

It calls no model. The brief is JSON in the issue description: {"issue_id", "interaction_id",
"question_id", "option_id"}. It answers the question as the agent it runs as, which is how a
Paperclip answer from an agent (not a person) is produced.
"""

import json
import sys

from pydantic import BaseModel, ConfigDict, Field

from src.models.role_output_models import DecidingRoleCall
from tests.agents.agent_runtime import call_paperclip, run_scripted_step


class AnswerBrief(BaseModel):
    model_config = ConfigDict(extra="forbid")

    issue_id: str = Field(min_length=1)
    interaction_id: str = Field(min_length=1)
    question_id: str = Field(min_length=1)
    option_id: str = Field(min_length=1)


def answer(brief: AnswerBrief) -> dict[str, object]:
    body: dict[str, object] = {
        "answers": [{"questionId": brief.question_id, "optionIds": [brief.option_id]}]
    }
    call_paperclip(
        "POST", f"/api/issues/{brief.issue_id}/interactions/{brief.interaction_id}/respond", body
    )
    return {
        "option": brief.option_id,
        "reasons": ["answered the question as the agent"],
        "evidence_cited": [json.dumps({"question": brief.question_id})],
    }


if __name__ == "__main__":
    sys.exit(run_scripted_step(AnswerBrief, DecidingRoleCall, answer))
