.PHONY: setup check check-ci deadcode format format-check lint lint-check types layers test run deploy deploy-down verify integration verify-scenarios env-file

setup:
	@bash scripts/setup_dev.sh

check: format lint types layers deadcode

check-ci: format-check lint-check types layers deadcode

format:
	.venv/bin/black --line-length 100 src/ tests/ scripts/

format-check:
	.venv/bin/black --check --line-length 100 src/ tests/ scripts/

lint:
	.venv/bin/ruff check --fix src/ tests/ scripts/

lint-check:
	.venv/bin/ruff check src/ tests/ scripts/

types:
	.venv/bin/pyright

layers:
	.venv/bin/lint-imports

# Dead code (vulture): settings in pyproject [tool.vulture], a kept finding needs a whitelist file (none in the greenfield tree).
deadcode:
	.venv/bin/vulture

test:
	.venv/bin/pytest tests/unit/ -v --require-req-coverage

# make run starts the API on the host with the verify env's settings (the database must be at head).
run: env-file
	@$(HOST_SETTINGS) .venv/bin/python -m src.main

# make deploy builds and starts Mandate's own containers only (the API, the worker and the
# github-mcp-server sidecar). Postgres, Temporal and Paperclip are existing, long-lived services
# named in .env.<ENV> (copy .env.verify.example or .env.walk.example); ENV=verify (the default)
# or ENV=walk; make deploy never creates, starts or changes them, and never
# applies a migration (ADR-011): it stops when the database is behind head. The one-time steps a
# person runs are in tests/README.md.
ENV ?= verify
ENV_FILE = .env.$(ENV)
DEPLOY_SECRETS = operator-token postgres-app-password connector-token
COMPOSE = docker compose --env-file $(ENV_FILE) -f docker/compose.yml
# The settings seen from the host: the env file plus the host paths of the secret files.
HOST_SETTINGS = set -a && . ./$(ENV_FILE) && set +a && \
	export POSTGRES_PASSWORD_FILE="$$MANDATE_SECRETS_DIR/postgres-app-password" \
	OPERATOR_TOKEN_FILE="$$MANDATE_SECRETS_DIR/operator-token" \
	MCP_CONNECTOR_TOKEN_FILE="$$MANDATE_SECRETS_DIR/connector-token" \
	MANDATE_INGRESS_URL="http://127.0.0.1:$$MANDATE_API_PORT" \
	MANDATE_OPERATOR_TOKEN_FILE="$$MANDATE_SECRETS_DIR/operator-token" &&

env-file:
	@case "$(ENV)" in verify|walk) ;; *) echo "[ERROR] ENV=$(ENV): use ENV=verify or ENV=walk"; exit 1;; esac
	@test -f $(ENV_FILE) || { echo "[ERROR] $(ENV_FILE) is missing: copy $(ENV_FILE).example to $(ENV_FILE)"; exit 1; }

deploy: env-file
	@$(HOST_SETTINGS) missing=""; for name in $(DEPLOY_SECRETS); do \
		test -s "$$MANDATE_SECRETS_DIR/$$name" || missing="$$missing $$name"; done; \
	if [ -n "$$missing" ]; then \
		echo "[ERROR] deploy: missing or empty secret files in $$MANDATE_SECRETS_DIR:$$missing"; \
		echo "        a person runs scripts/provision_mandate_secrets.sh $(ENV_FILE) once (tests/README.md)"; exit 1; fi
	@$(HOST_SETTINGS) .venv/bin/python -m scripts.check_database_revision
	@$(COMPOSE) up -d --build --wait --wait-timeout 180 || { \
		echo "[ERROR] deploy: Mandate did not become healthy; the API's last log lines:"; \
		$(COMPOSE) logs --tail 30 mandate-api; exit 1; }
	@$(HOST_SETTINGS) echo "[OK] Mandate deployed; ingress $$MANDATE_INGRESS_URL"

deploy-down: env-file
	$(COMPOSE) down --remove-orphans

# make verify runs tests/integration/ (each seam live) and then tests/verify/ (black-box scenarios
# through the operator ingress only) against the deployed Mandate and the existing infrastructure.
verify integration verify-scenarios: override ENV = verify
verify: integration verify-scenarios

integration: env-file
	@$(HOST_SETTINGS) .venv/bin/pytest tests/integration -v -p no:cacheprovider

verify-scenarios: env-file
	@$(HOST_SETTINGS) .venv/bin/pytest tests/verify -v -p no:cacheprovider
