# Makefile for GUPPI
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
# Speech recognition for voice input and meeting transcripts — must match
# settings.DEFAULT_WHISPER_MODEL / voice.DEFAULT_WHISPER_MODEL, so a fresh
# install has the model ready instead of downloading it at the first dictation.
# Any faster-whisper id works: tiny, base, small, medium, large-v3, large-v3-turbo.
WHISPER_MODEL ?= large-v3-turbo
# Neural voice for spoken notifications. Others: de_DE-kerstin-low,
# de_DE-eva_k-x_low, en_US-lessac-medium — https://huggingface.co/rhasspy/piper-voices
VOICE         ?= de_DE-thorsten-medium
# Database, log and voice models (platformdirs; keep in sync with paths.py)
DATA_DIR      ?= $(HOME)/.local/share/GUPPI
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
setup: $(STAMP) ollama models voice whisper npu  ## Fully prepare the app (venv, dependencies, Ollama, models, voice, NPU)

.PHONY: venv
venv: $(VENV)/pyvenv.cfg   ## Create the virtual environment

$(VENV)/pyvenv.cfg:
	$(PYTHON) -m venv $(VENV)
	$(PIP) install --upgrade pip

.PHONY: install
install: $(STAMP)   ## Install dependencies (including extras)

$(STAMP): pyproject.toml | venv
	$(PIP) install -e ".[extras]"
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

.PHONY: whisper
whisper: $(STAMP)   ## Download the speech-recognition model (voice input)
	$(PY) -c "from faster_whisper import WhisperModel; WhisperModel('$(WHISPER_MODEL)', device='cpu', compute_type='int8')" \
		&& echo ">> speech recognition ready: $(WHISPER_MODEL)"

# Whisper on the Intel NPU (services/whisper_npu.py, journal E73): the same
# model exported for OpenVINO, compiled once (about five minutes, cached in
# <data dir>/openvino/cache). Without an NPU this only says so; the app then
# keeps whisper on the CPU. The NPU needs Intel's user-space driver:
# https://github.com/intel/linux-npu-driver/releases — on Ubuntu the .deb
# packages of the release plus libze1, then the user in the group "render".
.PHONY: npu
npu: $(STAMP)   ## Speech recognition on the NPU: fetch the OpenVINO model and compile it once
	@if ! $(PY) -c "import openvino as ov, sys; sys.exit(0 if 'NPU' in ov.Core().available_devices else 1)" 2>/dev/null; then \
		echo ">> no NPU visible to OpenVINO — skipped, whisper stays on the CPU"; \
		echo "   driver: https://github.com/intel/linux-npu-driver/releases (.deb packages + libze1, group 'render')"; \
	else \
		echo ">> fetching OpenVINO/whisper-$(WHISPER_MODEL)-int8-ov ..." && \
		$(PY) -c "from huggingface_hub import snapshot_download; from guppi.services import whisper_npu as w; snapshot_download('OpenVINO/whisper-$(WHISPER_MODEL)-int8-ov', local_dir=w.model_dir('$(WHISPER_MODEL)'))" && \
		echo ">> compiling whisper for the NPU (the first time takes about five minutes) ..." && \
		$(PY) -c "from guppi.services import whisper_npu as w; w.NpuWhisper('$(WHISPER_MODEL)')" && \
		echo ">> speech recognition ready on the NPU: $(WHISPER_MODEL)"; \
	fi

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
run: $(STAMP) build-webui   ## Build the Vue frontend and start the app
	$(PY) -m guppi.web.main

.PHONY: build-webui
build-webui:   ## Build the Vue frontend only, without starting the app
	cd webui && npm install --silent && npm run build

.PHONY: migrate
migrate: $(STAMP)   ## Apply database migrations to 'head'
	$(BIN)/alembic upgrade head

.PHONY: revision
revision: $(STAMP)   ## New migration from the models (m="what changed")
	@test -n "$(m)" || { echo "usage: make revision m=\"describe change\""; exit 1; }
	$(BIN)/alembic revision --autogenerate -m "$(m)"

.PHONY: log
log:   ## Follow the app log
	tail -f "$(DATA_DIR)/guppi.log"

.PHONY: test
test: $(STAMP)   ## Run the tests (Python and the frontend's pure modules; installs the dev dependencies if needed)
	$(PIP) install -e ".[dev]"
	$(BIN)/pytest
	cd webui && npm test --silent

# The model the app actually uses: the standard model from the settings table,
# read without opening the app (which would migrate the real database), and
# OLLAMA_MODELS' first entry on a fresh install. Override with MODEL=...
MODEL ?= $(shell sqlite3 -readonly "$(DATA_DIR)/guppi.db" "select value from settings where key = 'model_standard'" 2>/dev/null | grep . || echo $(firstword $(OLLAMA_MODELS)))

.PHONY: benchmark-parse
benchmark-parse: $(STAMP)   ## Quick parse benchmark against the standard model (MODEL=... to override)
	$(PY) scripts/benchmark_parse.py --quick "$(MODEL)"

.PHONY: benchmark-plan
benchmark-plan: $(STAMP)   ## Plan draft benchmark against the standard model (MODEL=... to override)
	$(PY) scripts/benchmark_plan_draft.py "$(MODEL)"

.PHONY: doctor
doctor: $(STAMP)   ## Report what is installed and what the app would use
	@echo "-- python      : $$($(PY) -V)"
	@echo "-- ollama      : $$(command -v ollama >/dev/null 2>&1 && ollama --version 2>/dev/null || echo 'not installed')"
	@echo "-- models      :"; ollama list 2>/dev/null | tail -n +2 | awk '{print "   " $$1}' || echo "   (ollama not reachable)"
	@echo "-- data dir    : $(DATA_DIR)"
	@echo "-- gpu         : $$($(PY) -c "from guppi.services import ollama_check as o; c=o.gpu(); print(f'{c[0]} ({c[1]/1024**3:.0f} GB VRAM)' if c else 'no NVIDIA GPU found')" 2>/dev/null || echo 'unknown')"
	@echo "-- on the gpu  : $$($(PY) -c "from guppi.services import ollama_check as o; m=o.loaded('http://localhost:11434'); print(', '.join(f'{x.name} {x.gpu_share*100:.0f}% GPU' for x in m) or 'no model loaded')" 2>/dev/null || echo 'unknown')"
	@echo "-- whisper     : $$($(PY) -c "from pathlib import Path; from faster_whisper.utils import _MODELS; print('$(WHISPER_MODEL)' if Path.home().joinpath('.cache/huggingface/hub/models--' + _MODELS['$(WHISPER_MODEL)'].replace('/', '--')).is_dir() else 'not downloaded — run make whisper')" 2>/dev/null || echo 'faster-whisper not installed')"
	@echo "-- npu whisper : $$($(PY) -c "from guppi.services import whisper_npu as w; s=w.status('$(WHISPER_MODEL)'); print({'idle': 'ready (compiled on first use)', 'no_model': 'NPU found, model missing — run make npu', 'no_npu': 'no NPU (or driver/OpenVINO missing) — whisper on the CPU'}.get(s, s))" 2>/dev/null || echo 'unknown')"
	@echo "-- word list   : $$([ -f /usr/share/dict/ngerman ] && echo 'ngerman — the NPU corrects misheard names towards your words' || echo 'none — install wngerman for the NPU vocabulary correction')"
	@echo "-- voice       : $$([ -f '$(DATA_DIR)/piper/$(VOICE).onnx' ] && echo '$(VOICE)' || echo 'none — system voice will be used')"
	@for c in spd-say espeak-ng espeak say; do \
		command -v $$c >/dev/null 2>&1 && { echo "-- system voice: $$c"; exit 0; }; \
	done; echo "-- system voice: none (speech falls back to pyttsx3)"

# --- Cleanup -----------------------------------------------------------------
.PHONY: clean
clean:   ## Remove the virtual environment and caches (never the database)
	rm -rf $(VENV) .pytest_cache guppi.egg-info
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
