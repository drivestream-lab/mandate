.PHONY: setup check check-ci deadcode format format-check lint lint-check types layers test run deploy deploy-down verify integration

setup:
	@bash scripts/setup_dev.sh

check: format lint types layers deadcode

check-ci: format-check lint-check types layers deadcode

format:
	.venv/bin/black --line-length 100 src/ tests/

format-check:
	.venv/bin/black --check --line-length 100 src/ tests/

lint:
	.venv/bin/ruff check --fix src/ tests/

lint-check:
	.venv/bin/ruff check src/ tests/

types:
	.venv/bin/pyright

layers:
	.venv/bin/lint-imports

# Dead code (vulture): settings in pyproject [tool.vulture], a kept finding needs a whitelist file (none in the greenfield tree).
deadcode:
	.venv/bin/vulture

test:
	.venv/bin/pytest tests/unit/ -v --require-req-coverage

run:
	@echo "run: no service yet (greenfield re-plan). Nothing was started."

# make test runs tests/unit/ only. From G2 (ADR-012), make verify runs tests/integration/ (each seam
# live) and then tests/verify/ (black-box scenarios that trigger Mandate only through the operator API
# ingress, reading its URL and the operator token from settings under ~/.mandate/secrets/<env>/),
# against the stack make deploy brought up. Until G2 builds them, deploy, deploy-down, verify and
# integration run nothing and say so; they are kept so the verifier's command list still resolves.
deploy deploy-down verify integration:
	@echo "$@: no service yet (greenfield re-plan). Nothing was run."
