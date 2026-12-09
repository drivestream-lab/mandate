"""Names vulture would report that must stay (make deadcode reads this file).

Pydantic fields and enum members that describe a format Mandate reads or writes (the pin, the
Paperclip and GitHub APIs) are part of that format even where no code reads them: a model with
extra="forbid" must name every key to refuse unknown ones (ER-09). Regenerate the list with
`.venv/bin/vulture --make-whitelist` and keep only such names.
"""

# Named by string or read by a tool vulture does not scan.
# ORM columns and the ledger record's format.
_.APPROVED
_.BLOCK
_.BLOCKED
_.BUILDER
_.COORDINATOR
_.DECIDER
_.DONE
_.ESCALATE
_.GATE
_.IN_PROGRESS
_.IN_REVIEW
_.JUDGE
_.MANUAL
_.OPTIONAL
_.ORCHESTRATED
_.OWNER
_.PENDING
_.REJECTED
_.REQUIRE_APPROVAL
_.RESTORE
_.RESUME
_.REVISION_REQUESTED
_.RewritePermitSchema
_.SKILL
_.accepted_risks
_.acpx_agent
_.acpx_permission_mode
_.adapter_type
_.answers
_.api_version
_.ask
_.asks
_.assignee_agent_id
_.author_agent_id
_.author_type
_.author_user_id
_.bindings
_.blocking
_.budget_monthly_cents
_.catalog_entry_id
_.core
_.create_app  # uvicorn's factory target "src.app:create_app"
_.created_at
_.decided_at
_.decided_by_user_id
_.decider
_.deciders
_.decision
_.decision_kinds
_.default_action
_.defaults
_.description
_.dispatch
_.drop
_.drop_at
_.effect
_.enabled
_.entries_checked
_.evidence
_.first_of_programme
_.gate_class
_.gateway_policy
_.gateway_session_id
_.github_reads
_.hiring_manifest_hash
_.identifier
_.is_entry_file
_.issue_prefix
_.judge
_.lifecycle
_.load
_.mandate_release
_.marked_at
_.max_attempts
_.max_rounds
_.merge
_.metadata  # SQLAlchemy's declarative metadata
_.migration_url  # postgres_migrations/env.py
_.model_check_timeout_seconds
_.n_max
_.number
_.of
_.on_exhausted
_.optional
_.original_path
_.owner
_.paperclip_build
_.paperclip_role
_.personas
_.policy_version
_.priority
_.profile
_.provider
_.reason
_.reports_to
_.role
_.roles
_.root_issue_id
_.runtime
_.schema_version
_.selector_type
_.skills_repo
_.stance
_.sync_board
_.target_id
_.target_type
_.tool
_.tool_name
_.transaction_id
_.transport
_.trigger_count
_.validate_operator_trigger
_.validate_tool_call
_.validator
