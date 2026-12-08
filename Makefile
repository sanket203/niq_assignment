# Object Counter - task runner
# Run `make help` to list the available targets.

SHELL := /bin/bash

# ---- Configuration (override on the command line, e.g. `make run PORT=8000`) ----

# First Python >= 3.10 found on PATH; override with `make install PYTHON=/path/to/python`.
PYTHON ?= $(shell for p in python3.13 python3.12 python3.11 python3.10 python3; do \
	command -v $$p >/dev/null 2>&1 && $$p -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null \
	&& { command -v $$p; break; }; done)

VENV        := .venv
VENV_BIN    := $(VENV)/bin
export PYTHONPATH := .

# Host ports of the development services started by `make services` (compose.dev.yaml reads them).
TFS_PORT      ?= 8501
MONGO_PORT    ?= 27017
# 5433, not 5432, so it does not clash with a locally installed PostgreSQL.
POSTGRES_PORT ?= 5433
# Throwaway local credentials (user and database are both `counter`, see compose.yaml); real
# deployments pass their own POSTGRES_DSN.
POSTGRES_PASSWORD ?= counter
POSTGRES_DSN      ?= postgresql://counter:$(POSTGRES_PASSWORD)@localhost:$(POSTGRES_PORT)/counter
export TFS_PORT MONGO_PORT POSTGRES_PORT POSTGRES_PASSWORD

# The services of compose.yaml with their ports published (compose.dev.yaml), as a separate project
# so they never touch the stack started by `make up`.
COMPOSE_DEV := docker compose -p object-counter-dev -f compose.yaml -f compose.dev.yaml

# Count repository used by `make run-prod`: mongo or postgres.
COUNT_REPO ?= mongo

IMAGE     ?= resources/images/boy.jpg
THRESHOLD ?= 0.9
ENDPOINT  ?= object-count
HOST      ?= localhost
PORT      ?= 5000

.DEFAULT_GOAL := help
.PHONY: help install test test-integration run run-prod services services-up services-down \
	services-reset tfserving-up tfserving-down mongo-up mongo-down postgres-up postgres-down call clean clean-all up down

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

# ---- Python environment ----

$(VENV_BIN)/activate: requirements.txt
	@test -n "$(PYTHON)" || { echo "Error: Python >= 3.10 not found. Install it or pass PYTHON=/path/to/python"; exit 1; }
	@echo "Creating virtualenv with $(PYTHON)"
	$(PYTHON) -m venv $(VENV)
	$(VENV_BIN)/pip install --quiet --upgrade pip
	$(VENV_BIN)/pip install --quiet -r requirements.txt
	@touch $(VENV_BIN)/activate

install: $(VENV_BIN)/activate ## Create the virtualenv and install dependencies

test: install ## Run the unit tests (no external services needed)
	$(VENV_BIN)/pytest -m "not integration"

test-integration: install postgres-up mongo-up ## Run the integration tests against PostgreSQL and MongoDB in Docker
	POSTGRES_TEST_DSN=$(POSTGRES_DSN) MONGO_TEST_HOST=localhost MONGO_TEST_PORT=$(MONGO_PORT) \
		$(VENV_BIN)/pytest -m integration

# ---- Running the application ----

run: install ## Run the API with fake detector and in-memory repo (ENV=dev)
	ENV=dev $(VENV_BIN)/python -m counter.entrypoints.webapp

run-prod: install ## Run the API against TF Serving and COUNT_REPO=mongo|postgres (start them with `make services`)
	ENV=prod COUNT_REPO=$(COUNT_REPO) TFS_PORT=$(TFS_PORT) MONGO_PORT=$(MONGO_PORT) POSTGRES_DSN=$(POSTGRES_DSN) \
		$(VENV_BIN)/python -m counter.entrypoints.webapp

call: ## Send an image to the running API (IMAGE=..., THRESHOLD=..., ENDPOINT=object-count|predictions)
	@curl -sS -F "threshold=$(THRESHOLD)" -F "file=@$(IMAGE)" http://$(HOST):$(PORT)/$(ENDPOINT)

# ---- Everything in Docker (compose.yaml) ----

up: ## Build and start the whole stack in Docker; API on http://localhost:8080 (API_PORT, COUNT_REPO, DEBUG)
	docker compose up -d --build --wait

down: ## Stop the Docker stack (keeps the model and stored totals; `docker compose down -v` deletes them)
	docker compose down

# ---- Development services (compose.yaml + compose.dev.yaml) ----
# The first start downloads the model (HTTPS, SHA-256 checked) into the `object-counter-model` volume,
# shared with `make up`. Stored totals are kept in volumes until `make services-reset`.

services: services-up ## Alias for services-up

services-up: ## Start TF Serving, MongoDB and PostgreSQL on 127.0.0.1 (TFS_PORT, MONGO_PORT, POSTGRES_PORT) and wait until ready
	$(COMPOSE_DEV) up -d --wait tfserving mongo postgres

services-down: ## Stop the development services (keeps their stored totals)
	$(COMPOSE_DEV) down

services-reset: ## Stop the development services and delete their stored totals
	$(COMPOSE_DEV) down
	docker volume rm -f object-counter-dev_mongo-data object-counter-dev_postgres-data

tfserving-up: ## Start only TensorFlow Serving (downloads the model on first start)
	$(COMPOSE_DEV) up -d --wait tfserving

tfserving-down: ## Stop TensorFlow Serving
	$(COMPOSE_DEV) stop tfserving

mongo-up: ## Start only MongoDB and wait until it is ready
	$(COMPOSE_DEV) up -d --wait mongo

mongo-down: ## Stop MongoDB
	$(COMPOSE_DEV) stop mongo

# The SQL files in db/postgres are run by the image on first start (empty volume), creating the table.
postgres-up: ## Start only PostgreSQL and wait until it is ready
	$(COMPOSE_DEV) up -d --wait postgres

postgres-down: ## Stop PostgreSQL
	$(COMPOSE_DEV) stop postgres

# ---- Housekeeping ----

clean: ## Remove caches and debug images
	rm -rf .pytest_cache tmp/debug
	find . -path ./$(VENV) -prune -o -name '__pycache__' -type d -exec rm -rf {} +

clean-all: clean ## Also remove the virtualenv and tmp/model (where earlier versions downloaded the model)
	rm -rf $(VENV) tmp/model
