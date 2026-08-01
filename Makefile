# Makefile for the MindUnload Desktop
#
# Quick start:
#   make            # set everything up (venv, dependencies, Ollama models) and start the app
#   make setup      # only set up, without starting
#   make run        # start the app (assumes a completed setup)
#   make help       # every target with one line about it

# --- Configuration -----------------------------------------------------------
PYTHON        ?= python3
VENV          ?= .venv
BIN           := $(VENV)/bin
PY            := $(BIN)/python
PIP           := $(BIN)/pip
# Standard and quality model — must match settings.DEFAULT_MODEL /
# DEFAULT_QUALITY_MODEL, otherwise a fresh install pulls models the app then
# does not ask for and greets you with a banner.
OLLAMA_MODELS ?= qwen3.5:4b qwen3:14b
# Neural voice for spoken notifications. Others: de_DE-kerstin-low,
# de_DE-eva_k-x_low, en_US-lessac-medium — https://huggingface.co/rhasspy/piper-voices
VOICE         ?= de_DE-thorsten-medium
# Database, log and voice models (platformdirs; keep in sync with paths.py)
DATA_DIR      ?= $(HOME)/.local/share/MindUnloadDesktop
# Size of the swapfile `make swap` builds, in MiB. Local inference on a 14B
# model wants room to spill.
SWAP_MB       ?= 24576

# Stamp file: marks a successful installation so `make setup`
# does not reinstall on every invocation.
STAMP := $(VENV)/.install-stamp

.DEFAULT_GOAL := all

# --- Main targets ------------------------------------------------------------
.PHONY: all
all: setup run   ## Set everything up and start the app

.PHONY: setup
setup: $(STAMP) ollama models voice  ## Fully prepare the app (venv, dependencies, Ollama, models, voice)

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

.PHONY: voice
voice: $(STAMP)   ## Download the Piper voice for spoken notifications
	@if [ -f "$(DATA_DIR)/piper/$(VOICE).onnx" ]; then \
		echo ">> voice already installed: $(VOICE)"; \
	else \
		echo ">> downloading piper voice $(VOICE) ..."; \
		mkdir -p "$(DATA_DIR)/piper"; \
		$(PY) -m piper.download_voices $(VOICE) --download-dir "$(DATA_DIR)/piper"; \
	fi

# --- Operation ---------------------------------------------------------------
.PHONY: run
run: $(STAMP)   ## Start the app
	$(PY) -m mindunload.main

.PHONY: tui
tui: $(STAMP)   ## Start the terminal frontend
	$(PY) -m mindunload.tui.main

.PHONY: migrate
migrate: $(STAMP)   ## Apply database migrations to 'head'
	$(BIN)/alembic upgrade head

.PHONY: revision
revision: $(STAMP)   ## New migration from the models (m="what changed")
	@test -n "$(m)" || { echo "usage: make revision m=\"describe change\""; exit 1; }
	$(BIN)/alembic revision --autogenerate -m "$(m)"

.PHONY: log
log:   ## Follow the app log (both frontends write to it)
	tail -f "$(DATA_DIR)/mindunload.log"

.PHONY: test
test: $(STAMP)   ## Run the tests (installs the dev dependencies if needed)
	$(PIP) install -e ".[dev]"
	$(BIN)/pytest

.PHONY: doctor
doctor: $(STAMP)   ## Report what is installed and what the app would use
	@echo "-- python      : $$($(PY) -V)"
	@echo "-- ollama      : $$(command -v ollama >/dev/null 2>&1 && ollama --version 2>/dev/null || echo 'not installed')"
	@echo "-- models      :"; ollama list 2>/dev/null | tail -n +2 | awk '{print "   " $$1}' || echo "   (ollama not reachable)"
	@echo "-- data dir    : $(DATA_DIR)"
	@echo "-- voice       : $$([ -f '$(DATA_DIR)/piper/$(VOICE).onnx' ] && echo '$(VOICE)' || echo 'none — system voice will be used')"
	@for c in spd-say espeak-ng espeak say; do \
		command -v $$c >/dev/null 2>&1 && { echo "-- system voice: $$c"; exit 0; }; \
	done; echo "-- system voice: none (speech falls back to pyttsx3)"

# --- Cleanup -----------------------------------------------------------------
.PHONY: clean
clean:   ## Remove the virtual environment and caches (never the database)
	rm -rf $(VENV) .pytest_cache mindunload.egg-info
	find . -type d -name __pycache__ -prune -exec rm -rf {} +

.PHONY: help
help:   ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'

# --- Machine tuning (opt-in, needs sudo) --------------------------------------
# Deliberately NOT part of `setup`: it takes the machine's swap offline and
# writes a new swapfile. That is a one-time decision about this machine, not a
# step of installing the app — run it yourself when you mean it.
.PHONY: swap
swap:   ## Rebuild /swapfile (sudo; headroom for local inference, size via SWAP_MB)
	@echo ">> rebuilding /swapfile with $(SWAP_MB) MiB — this needs sudo"
	@# Moves everything in swap back into RAM first; may take several minutes.
	sudo swapoff -a
	sudo dd if=/dev/zero of=/swapfile bs=1M count=$(SWAP_MB) status=progress
	sudo chmod 0600 /swapfile
	sudo mkswap /swapfile
	sudo swapon /swapfile
	@echo ">> add '/swapfile none swap sw 0 0' to /etc/fstab to keep it after a reboot"
