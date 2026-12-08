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

MODEL_NAME    ?= ssd_mobilenet_v2
MODEL_DIR     := tmp/model
MODEL_FILE    := $(MODEL_DIR)/$(MODEL_NAME)/1/saved_model.pb

TFS_CONTAINER   ?= tfserving
TFS_PORT        ?= 8501
MONGO_CONTAINER ?= test-mongo
MONGO_PORT      ?= 27017

# Local PostgreSQL container. These credentials are for the throwaway local container only;
# real deployments pass their own POSTGRES_DSN.
POSTGRES_IMAGE     ?= postgres:17
POSTGRES_CONTAINER ?= counter-postgres
# 5433, not 5432, so it does not clash with a locally installed PostgreSQL.
POSTGRES_PORT      ?= 5433
POSTGRES_USER      ?= counter
POSTGRES_PASSWORD  ?= counter
POSTGRES_DB        ?= counter
POSTGRES_DSN       ?= postgresql://$(POSTGRES_USER):$(POSTGRES_PASSWORD)@localhost:$(POSTGRES_PORT)/$(POSTGRES_DB)

# Count repository used by `make run-prod`: mongo or postgres.
COUNT_REPO ?= mongo

# Threads for TensorFlow Serving. Defaults to the number of CPUs (works on Linux and macOS).
NUM_CORES ?= $(shell getconf _NPROCESSORS_ONLN 2>/dev/null || echo 1)

IMAGE     ?= resources/images/boy.jpg
THRESHOLD ?= 0.9
ENDPOINT  ?= object-count
HOST      ?= localhost
PORT      ?= 5000

.DEFAULT_GOAL := help
.PHONY: help install test test-integration run run-prod model services services-up services-down \
	tfserving-up tfserving-down mongo-up mongo-down postgres-up postgres-down call clean clean-all up down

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

# ---- Model ----

model: $(MODEL_FILE) ## Download the SSD MobileNet v2 (COCO) model into tmp/model

# Downloads over HTTPS and checks the SHA-256 (same script as the `model` service in compose.yaml).
$(MODEL_FILE):
	sh scripts/download-model.sh $(MODEL_DIR) $(MODEL_NAME)

# ---- Everything in Docker (compose.yaml) ----

up: ## Build and start the whole stack in Docker; API on http://localhost:8080 (API_PORT, COUNT_REPO, DEBUG)
	docker compose up -d --build --wait

down: ## Stop the Docker stack (keeps the model and stored totals; `docker compose down -v` deletes them)
	docker compose down

# ---- Docker services ----

services: services-up ## Alias for services-up

services-up: tfserving-up mongo-up postgres-up ## Start TF Serving, MongoDB and PostgreSQL containers

services-down: tfserving-down mongo-down postgres-down ## Stop TF Serving, MongoDB and PostgreSQL containers

tfserving-up: model ## Start TensorFlow Serving with the model
	@docker ps --format '{{.Names}}' | grep -qx $(TFS_CONTAINER) && echo "$(TFS_CONTAINER) already running" || \
	docker run --rm -d \
		--name=$(TFS_CONTAINER) \
		-p $(TFS_PORT):8501 \
		--mount type=bind,source=$(CURDIR)/$(MODEL_DIR),target=/models \
		-e OMP_NUM_THREADS=$(NUM_CORES) \
		-e TENSORFLOW_INTRA_OP_PARALLELISM=$(NUM_CORES) \
		-e MODEL_NAME=$(MODEL_NAME) \
		tensorflow/serving

tfserving-down: ## Stop TensorFlow Serving
	-docker stop $(TFS_CONTAINER)

mongo-up: ## Start MongoDB and wait until it is ready
	@docker ps --format '{{.Names}}' | grep -qx $(MONGO_CONTAINER) && echo "$(MONGO_CONTAINER) already running" || \
	docker run --rm -d --name $(MONGO_CONTAINER) -p $(MONGO_PORT):27017 mongo:latest
	@for i in $$(seq 1 30); do \
		docker exec $(MONGO_CONTAINER) mongosh --quiet --eval 'db.runCommand({ping: 1})' >/dev/null 2>&1 && exit 0; \
		sleep 1; \
	done; echo "MongoDB did not become ready in 30 seconds"; exit 1

mongo-down: ## Stop MongoDB
	-docker stop $(MONGO_CONTAINER)

# The SQL files in db/postgres are run by the image on first start, creating the tables.
# Readiness is checked over TCP: during initialisation PostgreSQL only listens on its local socket.
postgres-up: ## Start PostgreSQL with the schema from db/postgres and wait until it is ready
	@docker ps --format '{{.Names}}' | grep -qx $(POSTGRES_CONTAINER) && echo "$(POSTGRES_CONTAINER) already running" || \
	docker run --rm -d --name $(POSTGRES_CONTAINER) -p $(POSTGRES_PORT):5432 \
		-e POSTGRES_USER=$(POSTGRES_USER) -e POSTGRES_PASSWORD=$(POSTGRES_PASSWORD) -e POSTGRES_DB=$(POSTGRES_DB) \
		--mount type=bind,source=$(CURDIR)/db/postgres,target=/docker-entrypoint-initdb.d,readonly \
		$(POSTGRES_IMAGE)
	@for i in $$(seq 1 30); do \
		docker exec $(POSTGRES_CONTAINER) pg_isready -q -h 127.0.0.1 -U $(POSTGRES_USER) -d $(POSTGRES_DB) && exit 0; \
		sleep 1; \
	done; echo "PostgreSQL did not become ready in 30 seconds"; exit 1

postgres-down: ## Stop PostgreSQL
	-docker stop $(POSTGRES_CONTAINER)

# ---- Housekeeping ----

clean: ## Remove caches and debug images
	rm -rf .pytest_cache tmp/debug
	find . -path ./$(VENV) -prune -o -name '__pycache__' -type d -exec rm -rf {} +

clean-all: clean ## Also remove the virtualenv and downloaded model
	rm -rf $(VENV) $(MODEL_DIR)
