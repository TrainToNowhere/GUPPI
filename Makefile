# Makefile for the Work Planner
#
# Quick start:
#   make            # set everything up (venv, dependencies, Ollama models) and start the app
#   make setup      # only set up, without starting
#   make run        # start the app (assumes a completed setup)

# --- Configuration -----------------------------------------------------------
PYTHON        ?= python3
VENV          ?= .venv
BIN           := $(VENV)/bin
PY            := $(BIN)/python
PIP           := $(BIN)/pip
# Standard and quality model (see workplanner/services/settings.py)
OLLAMA_MODELS ?= qwen3.5:4b qwen3:14b

# Stamp file: marks a successful installation so `make setup`
# does not reinstall on every invocation.
STAMP := $(VENV)/.install-stamp

.DEFAULT_GOAL := all

# --- Main targets ------------------------------------------------------------
.PHONY: all
all: setup run   ## Set everything up and start the app

.PHONY: setup
setup: $(STAMP) ollama models swap  ## Fully prepare the app (venv, dependencies, Ollama, models)

.PHONY: venv
venv: $(VENV)/pyvenv.cfg   ## Create the virtual environment

$(VENV)/pyvenv.cfg:
	$(PYTHON) -m venv $(VENV)
	$(PIP) install --upgrade pip

.PHONY: install
install: $(STAMP)   ## Install dependencies (including extras)

$(STAMP): pyproject.toml | venv
	$(PIP) install -e ".[extras,tui]"
	@touch $(STAMP)

.PHONY: ollama
ollama:   ## Install Ollama if not present
	@if command -v ollama >/dev/null 2>&1; then \
		echo ">> Ollama already installed: $$(ollama --version 2>/dev/null)"; \
	else \
		echo ">> Ollama not found – installing via official script ..."; \
		curl -fsSL https://ollama.com/install.sh | sh; \
	fi

.PHONY: models
models: ollama   ## Download the required Ollama models
	@for m in $(OLLAMA_MODELS); do \
		echo ">> ollama pull $$m"; \
		ollama pull $$m; \
	done

# --- Operation ---------------------------------------------------------------
.PHONY: run
run: $(STAMP)   ## Start the app
	$(PY) -m workplanner.main

.PHONY: tui
tui: $(STAMP)   ## Start the terminal frontend
	$(PY) -m workplanner.tui.main

.PHONY: migrate
migrate: $(STAMP)   ## Apply database migrations to 'head'
	$(BIN)/alembic upgrade head

.PHONY: test
test: $(STAMP)   ## Run the tests (installs the dev dependencies if needed)
	$(PIP) install -e ".[dev]"
	$(BIN)/pytest

# --- Cleanup -----------------------------------------------------------------
.PHONY: clean
clean:   ## Remove the virtual environment and caches
	rm -rf $(VENV) .pytest_cache workplanner.egg-info
	find . -type d -name __pycache__ -prune -exec rm -rf {} +

.PHONY: help
help:   ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'

.PHONY: swap
swap:
	# Turn swap off
    # This moves stuff in swap to the main memory and might take several minutes
	sudo swapoff -a

    # Create an empty swapfile
    # Note that "1M" is basically just the unit and count is an integer.
    # Together, they define the size. In this case 25GiB.
	sudo dd if=/dev/zero of=/swapfile bs=1M count=24576

    # Set the correct permissions
	sudo chmod 0600 /swapfile

	sudo mkswap /swapfile  # Set up a Linux swap area
	sudo swapon /swapfile  # Turn the swap on