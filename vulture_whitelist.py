"""What vulture reports that stays (make deadcode), each with its true reason and its owner.

"in use" means something outside vulture's sight calls or reads it; the owner is then the code
that reads it. A name with no caller stays only when a named later W2-R task owns its file
(docs/design/w2-rc7-agent-org.md sections 8 and 9). Model fields read only by Pydantic or
SQLAlchemy are in vulture_fields.py. A new finding is fixed, or added here with both.
"""

from vulture.whitelist_utils import Whitelist

_ = Whitelist()

# In use, called or read by a framework or protocol.
_.construct_mapping  # in use: yaml.BaseLoader calls it while loading (plain_yaml)
_.middleware_stack  # in use: Starlette reads it on each request (telemetry_service)
_.handlers  # in use: the stdlib logging root logger (logging_setup)
_.get_application  # in use: uvicorn factory "src.main:get_application" (src/main.py)
_.exc_type  # in use: __exit__ protocol parameters (logging_context)
_.exc_val  # in use: __exit__ protocol parameters
_.exc_tb  # in use: __exit__ protocol parameters
_.signum  # in use: signal handler protocol parameter (journeys conftest)
_.worker_settings  # in use: pytest fixture requested by parameter name
_.RewritePermitSchema  # in use: table on the ORM metadata Alembic loads (postgres_migrations/env.py)
_.AiAccountWire  # in use: named in a string annotation of AiAccountList (provisioning_models)
_.TEST_4  # in use: chosen by value from MANDATE_JOURNEY_TEST_APP (journey_support)

# No caller today; owned by a later task that owns the file.
_.read_baton  # forge_rules: tests only; owner W2-R4 (the step runner reads the baton at H)
_.push_desk  # forge_service: tests only; owner W2-R4 (a person's "push the branch")
_.missing_app_permissions  # forge_service: tests only; owner W2-R6 (the permission check at startup)
_.too_large  # desk_service DeskChanges: no reader; owner W2-R3 (desks and forge rewrite)
_.brief_body  # gate_models OpenedGate: no reader since the non-merge questions went; owner W2-R5 (gate opening and brief purge)
_.classify_turn  # step_route_rules: tests only; owner W2-R4b (the step runner reads each ended turn)
_.check_expectation  # step_route_rules: tests only; owner W2-R4b
_.findings_for_member  # step_route_rules: tests only; owner W2-R4b
_.route_step  # step_route_rules: tests only; owner W2-R4b
_.StepRouteType  # step_route_models: tests only; owner W2-R4b
_.TurnClassType  # step_route_models: tests only; owner W2-R4b
_.round_after_route  # step_route_rules: tests only; owner W2-R4b (the round count the next run is in)
_.StepPosition  # step_route_models: tests only; owner W2-R4b
_.MALFORMED_QUESTION  # step_route_models TurnClassType: tests only; owner W2-R4b
