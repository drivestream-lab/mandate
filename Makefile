.PHONY: setup check check-ci deadcode format format-check lint lint-check types layers test journeys run deploy deploy-down verify integration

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

# make journeys: no journeys exist yet (greenfield, G-1). It runs nothing and says so; it does not
# pass anything off as a result. The journeys come back with the wave G2 stack.
journeys:
	@echo "journeys: none yet (greenfield re-plan; first journeys arrive in G2). Nothing was run."

run:
	@echo "run: no service yet (greenfield re-plan). Nothing was started."

# Greenfield (G-1): there is no service, image or stack yet, so deploy, deploy-down, verify and
# integration run nothing and say so. They are kept so the runner's command list
# (make setup, check, test, deploy, verify) still resolves. A later wave restores them (ports from
# the pre-greenfield tag); until then a green build-verified means check and test only.
deploy deploy-down verify integration:
	@echo "$@: no service yet (greenfield re-plan). Nothing was run."
