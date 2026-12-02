PY ?= python3
VENV ?= .venv
BIN := $(VENV)/bin
NPM := npm --prefix dashboard

.PHONY: install test lint format check demo data dashboard-install dashboard-test dashboard-dev \
	dashboard-build all clean

install: $(BIN)/gputco

$(BIN)/gputco: pyproject.toml
	$(PY) -m venv $(VENV)
	$(BIN)/pip install -q -e '.[dev]'
	@touch $@

test: install
	$(BIN)/pytest -q

lint: install
	$(BIN)/ruff check .
	$(BIN)/ruff format --check .

format: install
	$(BIN)/ruff check --fix .
	$(BIN)/ruff format .

# Every check, with warnings that nobody has signed off treated as failures.
check: install
	$(BIN)/gputco check --strict

# The real inputs must pass; copies with one seeded mistake each must fail on the right check.
demo: install
	PATH="$(abspath $(BIN)):$$PATH" scripts/demo.sh

# Regenerate what the dashboard reads: the release document and the parity test vectors.
data: install
	$(BIN)/gputco build --out dashboard/data/release.json
	$(BIN)/gputco vectors --out dashboard/data/parity-vectors.json

dashboard/node_modules: dashboard/package-lock.json
	$(NPM) ci
	@touch $@

dashboard-install: dashboard/node_modules

dashboard-test: dashboard/node_modules
	$(NPM) run typecheck
	$(NPM) run lint
	$(NPM) test

dashboard-dev: dashboard/node_modules
	$(NPM) run dev

dashboard-build: dashboard/node_modules
	$(NPM) run build

all: lint test check demo dashboard-test dashboard-build

clean:
	rm -rf build .pytest_cache .ruff_cache .coverage dashboard/.next dashboard/out
