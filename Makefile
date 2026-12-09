# Object Counter - task runner. Run `make` or `make help` to list the targets.
#
# Each target is one or two commands over Docker Compose, pytest and Python; the README lists them,
# so they can also be run without Make (e.g. on Windows). Settings are passed through, e.g.
#   make up COUNT_REPO=postgres      make services TFS_PORT=8502      make run-prod DEBUG=true

# First Python >= 3.10 on PATH; override with `make install PYTHON=/path/to/python`.
PYTHON ?= $(shell for p in python3.13 python3.12 python3.11 python3.10 python3; do \
    command -v $$p >/dev/null 2>&1 && $$p -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null \
    && { command -v $$p; break; }; done)
VENV_BIN := .venv/bin

# Development services (compose.dev.yaml). Their ports are also read by compose.dev.yaml itself.
DEV_COMPOSE       := docker compose -f compose.dev.yaml
MONGO_PORT        ?= 27017
POSTGRES_PORT     ?= 5433
POSTGRES_PASSWORD ?= counter
POSTGRES_DSN      ?= postgresql://counter:$(POSTGRES_PASSWORD)@localhost:$(POSTGRES_PORT)/counter

# `make call`: send an image to a running API (the Docker stack listens on 8080).
URL       ?= http://localhost:5000
ENDPOINT  ?= object-count
IMAGE     ?= resources/images/cat.jpg
THRESHOLD ?= 0.9

.DEFAULT_GOAL := help
.PHONY: help up down install test run services run-prod services-down services-reset test-e2e \
    test-integration coverage call clean

help: ## List the targets
	@grep -E '^[a-z0-9-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "}; {printf "  %-17s %s\n", $$1, $$2}'

# ---- Everything in Docker (compose.yaml) ----

up: ## Build and start the whole stack; API on http://localhost:8080 (COUNT_REPO, API_PORT, DEBUG)
	docker compose up -d --build --wait

down: ## Stop the whole stack (keeps the model and the stored totals)
	docker compose down

# ---- Local development ----

$(VENV_BIN)/activate: requirements.txt
	@test -n "$(PYTHON)" || { echo "Python 3.10 or newer not found; pass PYTHON=/path/to/python"; exit 1; }
	$(PYTHON) -m venv .venv
	$(VENV_BIN)/pip install -r requirements.txt
	@touch $@

install: $(VENV_BIN)/activate ## Create .venv and install the dependencies (again when requirements.txt changes)

test: install ## Run the unit tests (no services needed)
	$(VENV_BIN)/pytest

run: install ## Run the API on http://localhost:5000 with a fake detector and in-memory totals
	$(VENV_BIN)/python -m counter.entrypoints.webapp

services: ## Start TF Serving, MongoDB and PostgreSQL in Docker and wait until they are ready
	$(DEV_COMPOSE) up -d --wait

run-prod: install ## Run the API with the real model; totals in MongoDB, or COUNT_REPO=postgres (needs `make services`)
	ENV=prod POSTGRES_DSN=$(POSTGRES_DSN) $(VENV_BIN)/python -m counter.entrypoints.webapp

services-down: ## Stop the development services (keeps their stored totals)
	$(DEV_COMPOSE) down

services-reset: ## Stop the development services and delete their stored totals
	$(DEV_COMPOSE) down -v

test-integration: install ## Start MongoDB and PostgreSQL, then run the integration tests against them
	$(DEV_COMPOSE) up -d --wait mongo postgres
	POSTGRES_TEST_DSN=$(POSTGRES_DSN) MONGO_TEST_PORT=$(MONGO_PORT) $(VENV_BIN)/pytest -m integration

coverage: install ## Unit and integration tests with line coverage of counter/; HTML report in htmlcov/
	$(DEV_COMPOSE) up -d --wait mongo postgres
	POSTGRES_TEST_DSN=$(POSTGRES_DSN) MONGO_TEST_PORT=$(MONGO_PORT) $(VENV_BIN)/coverage run -m pytest -m "not e2e"
	$(VENV_BIN)/coverage report
	$(VENV_BIN)/coverage html

test-e2e: install ## Start the whole stack, then send real images through the API (COUNT_REPO=mongo|postgres)
	docker compose up -d --build --wait
	E2E_BASE_URL=http://localhost:$${API_PORT:-8080} $(VENV_BIN)/pytest -m e2e

# ---- Helpers ----

call: ## Send an image to a running API (URL, ENDPOINT=object-count|predictions, IMAGE, THRESHOLD)
	curl -sS -F "threshold=$(THRESHOLD)" -F "file=@$(IMAGE)" $(URL)/$(ENDPOINT)
	@echo

clean: ## Remove caches and debug images
	rm -rf .pytest_cache tmp/debug .coverage htmlcov
	find counter tests -name __pycache__ -type d -prune -exec rm -rf {} +
