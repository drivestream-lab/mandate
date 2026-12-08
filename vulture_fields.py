"""Fields that Pydantic, pydantic-settings or SQLAlchemy read and no Mandate code names (make deadcode).

Each name below is a declared field of a boundary model, a settings class or a table, or a StrEnum
member read by value. They mirror an external format (the pinned contract and workflow, Paperclip
and GitHub payloads, settings, table columns): validating or loading the format reads them, so
they are not dead. vulture scans src/models, src/configs and the table schemas like any other
code, so an unused class, method or constant there is still reported. A new field nobody names
is added here under its file; regenerate the list with
`.venv/bin/vulture | grep "unused variable"` after checking each new line is such a field.
"""

from vulture.whitelist_utils import Whitelist

_ = Whitelist()

# src/configs/app_settings.py
_.PRODUCTION
_.STAGE
_.TESTING
_.api_prefix

# src/configs/fleet_settings.py
_.skills_repo_owner_url

# src/configs/jwt_settings.py
_.expiry_seconds

# src/configs/postgres_settings.py
_.max_overflow
_.pool_pre_ping
_.pool_size

# src/configs/telemetry_settings.py
_.exporter_otlp_protocol

# src/database/postgres/schema/ledger/rewrite_permit_schema.py
_.marked_at
_.marked_by
_.transaction_id

# src/database/postgres/schema/runner/work_item_schema.py
_.lane_node
_.lane_updated_at

# src/models/contract_models.py (LockProfile mirrors the pin's lock; only adr_dir is read today)
_.constitution
_.rules_glob
_.spec_root
_.product_spec_dir
_.as_built
_.reports_dir
_.tests_readme
_.source_roots
_.unit_tests_dir
_.live_verify_dir
_.fixtures_dir
_.debug_tests_dir
_.ALWAYS
_.AUTOMATED
_.EVIDENCE_OFF_TREE
_.KEEP_ON_INTEGRATION
_.ON_FAIL
_.OPTIONAL
_.ORCHESTRATED
_.accepts
_.adjacent_effect
_.adr_concern
_.adr_disposition
_.adr_status
_.api_version
_.area_default
_.area_field
_.assumption_evidence
_.assumption_status
_.attr_prefix
_.block_deletion
_.block_force_push
_.bypass
_.canary
_.cap_verdict
_.case_path
_.challenge_verdict
_.common
_.confirm_stage
_.contract_role
_.counted_by
_.data_basis
_.data_to
_.decision_class
_.deployment
_.derive
_.dismiss_stale_reviews
_.enforcement
_.extra_keys
_.file_action
_.first_of_programme
_.fold_from
_.fold_into
_.folders
_.forge_actions
_.ground_outcome
_.ground_verdict
_.in_flight
_.incident
_.input_handling
_.judge_mode
_.learning
_.lives_in
_.major
_.manifest_key
_.merge_methods
_.minor
_.minted_by
_.naming
_.negative_paths
_.new_items
_.nfr_area_value
_.nfr_areas
_.of
_.online_signal
_.outline_status
_.paths_relative_to
_.pin_change
_.prd_via
_.profiles
_.proof_kind
_.purge_command
_.readiness_outcome
_.recommend_action
_.recorded_decisions
_.red_team_verdict
_.repo_layout
_.repo_role
_.repo_roles
_.req_evidence
_.require_code_owner_reviews
_.require_up_to_date
_.required_approvals
_.required_pull_request
_.required_status_checks
_.review_action
_.review_outcome
_.review_roles
_.role_checks
_.row_verdict
_.rulesets
_.separator
_.severity
_.shape_verdict
_.source_stages
_.states
_.task_context
_.text_encoding
_.threshold_for
_.trailing_newline
_.versioning

# src/models/fleet_models.py
_.BLOCK
_.WARN
_.agent_key

# src/models/lane_models.py
_.HUMAN
_.blockers
_.committed_at
_.last_outcome
_.signals

# src/models/ledger_models.py
_.workflow_version
_.READINESS_FACTS  # rows already in a ledger are read by value; no code writes them (R6c may drop the member)
_.L1
_.L3

# src/models/paperclip_models.py
_.ACCEPTED
_.BOARD_OR_AGENTS
_.CONNECTION_INTENT
_.EXPIRED
_.PROPOSE_AUTOMATION
_.PROPOSE_DASHBOARD_CHANGES
_.PROPOSE_RESPONSIBILITY_BAR
_.REJECTED
_.REQUEST_CHECKBOX_CONFIRMATION
_.REQUEST_CONFIRMATION
_.REQUEST_ITEM_VERDICTS
_.SUGGEST_ROUTINE
_.SUGGEST_TASKS
_.allow_duplicate
_.author_user_id
_.change_summary
_.client_request_id
_.continuation_policy
_.free_text
_.priority
_.responsible_user_id
_.selection_mode
_.trigger_detail

# src/models/persona_models.py
_.CHALLENGER
_.DECIDER

# src/models/pin_script_models.py
_.accepted_risks
_.repo_role
_.schema_version

# src/models/policy_models.py
_.DECISION_KIND
_.FOR_PERSON
_.MERGE_INTO_MAIN
_.OWNER_JUDGEMENT
_.REVIEWERS
_.SIGN_GATE
_.recommends_only
_.separation

# src/models/programme_models.py
_.L3
_.design
_.housekeeping
_.intent

# src/models/provisioning_models.py
_.amount
_.base_revision_id
_.entry_file
_.expected_revision
_.hard_stop_enabled
_.imported
_.instructions_bundle
_.metadata
_.schema_version
_.scope_id
_.scope_type
_.setup_agent_id
_.unpriced_usage_policy

# src/models/readiness_models.py
_.applies_to
_.pros
_.raiser
_.scenario

# src/models/review_decision_models.py
_.REJECTED

# src/models/role_models.py (the role card path, owner W2-R6b: it deletes RoleCard with the
# reviewers switch-over)
_.budget
_.monthly_limit_cents

# src/models/signoff_models.py
_.MANNEQUIN
_.ORGANIZATION

# src/models/persona_models.py (members read by value from a persona's frontmatter)
_.JUDGE
_.ENGINEERING
_.QUALITY
_.PLATFORM
_.OPERATIONS
_.SECURITY
_.DELIVERY
_.SENIOR
_.LEAD
_.PRINCIPAL

# src/models/paperclip_models.py (a field of Paperclip's question payload)
_.resolved_by_user_id

# src/models/contract_models.py and readiness_models.py (the pin's `example` of a digest line, kept
# so the contract loads whole; no code reads it)
_.example
# src/models/readiness_models.py, src/models/signoff_models.py (kept boundary fields)
_.reviewer_id
_.reviewer_kind
