"""Names vulture would report that must stay (make deadcode reads this file).

Pydantic fields and enum members that describe a format Mandate reads or writes (the pin, the
Paperclip and GitHub APIs) are part of that format even where no code reads them: a model with
extra="forbid" must name every key to refuse unknown ones (ER-09). Regenerate the list with
`.venv/bin/vulture --make-whitelist` and keep only such names.
"""

_.answers
_.api_version
_.ask
_.blocking
_.core
_.decider
_.deciders
_.decision
_.decision_kinds
_.defaults
_.dispatch
_.drop_at
_.ESCALATE
_.evidence
_.first_of_programme
_.GATE
_.gate_class
_.judge
_.lifecycle
_.MANUAL
_.max_attempts
_.max_rounds
_.merge
_.n_max
_.of
_.on_exhausted
_.optional
_.OPTIONAL
_.ORCHESTRATED
_.owner
_.personas
_.profile
_.provider
_.reason
_.role
_.roles
_.SKILL
_.sync_board
_.validator
