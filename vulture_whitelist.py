"""What vulture reports and is not dead, or is dead and owned by a later task (make deadcode).

Each line names one finding and why it stays. Remove a line when its reason goes; a new finding
is fixed, or added here with a reason a reviewer can check. src/models, src/configs and the
Postgres schemas are not scanned (pyproject [tool.vulture]): their fields mirror external formats
(the pin's YAML, Paperclip and GitHub payloads, settings, tables) and are read by Pydantic or
SQLAlchemy, which vulture cannot see.
"""

from vulture.whitelist_utils import Whitelist

_ = Whitelist()

# Called by a framework or protocol, not by name in this repo.
_.construct_mapping  # yaml.BaseLoader override (plain_yaml)
_.middleware_stack  # Starlette attribute rebuilt after OTEL instrumentation
_.handlers  # stdlib logging root logger, cleared before loguru takes over
_.get_application  # uvicorn factory entry point (src.main:get_application)
_.exc_type  # __exit__ protocol arguments (logging_context)
_.exc_val  # __exit__ protocol arguments
_.exc_tb  # __exit__ protocol arguments
_.signum  # signal handler protocol argument (journeys conftest)
_.CreateModelType  # TypeVar of the generic repository base
_.UpdateModelType  # TypeVar of the generic repository base
_.worker_settings  # pytest fixture requested by parameter name
_.get_session_factory  # PostgresService API; the unit conftest mocks it
_.too_large  # DeskChanges field read by callers through the dataclass
_.ON_EXHAUSTED  # StrEnum value written to the ledger as a refusal reason
_.UnauthorizedError  # HTTP error class of the API's exception map
_.ServiceUnavailableError  # HTTP error class of the API's exception map
_.handle_api_errors  # route decorator kept for the API layer
_.BasePostgresRepository  # generic repository base of the repository pattern
_.list_all  # generic repository base method
_._identity  # journey support keeps the identity it was built with

# Dead today; the W2-R task that rewrites its code removes it (docs/design/w2-rc7-agent-org.md 8, 9).
_._github_owner  # prd_gate_service: purged with PrdGateService (R6)
_.answer_question  # readiness_rules: purged with the readiness rules (R6)
_.void_failure_reason  # voiding_rules: rewired to the pin (R6)
_.append_correction_in  # ledger_append_service: kept ledger API (correction inside a session)
_.latest_choices  # ledger_append_service: kept ledger API
_.read_role_logins  # programme_from_meta_service: role logins move to persona hiring (R2)
_.finished  # step_service: no caller (its name was only matched by code R0b removed); step runner rewritten in R4
_.set_status  # journey board helper for the rc.7 walk journeys (R8)
_.TEST_4  # journey App slot kept with its siblings
_.GATE_LABEL  # sign_a_gate journey support, rewired in R6
