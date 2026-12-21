# Makefile for GUPPI
#
# Quick start:
#   make            # set everything up (venv, dependencies, colibri, speech recognition, NPU) and start the app
#                   # the language model runs in colibri, installed on its own (README)
#   make setup      # only set up, without starting
#   make start      # start the whole app: web UI build, colibri, backend (assumes a completed setup)
#   make stop       # stop the whole app: backend and colibri
#   make help       # every target with one line about it

# --- Configuration -----------------------------------------------------------
PYTHON        ?= python3
VENV          ?= .venv
BIN           := $(VENV)/bin
PY            := $(BIN)/python
PIP           := $(BIN)/pip
GUPPI_PID_FILE := .guppi_web.pid
GUPPI_LOG_FILE := guppi_web.log
# colibri's gateway (llm/colibri.py, settings colibri_base_url): the local
# engine. `make doctor` asks it which model it holds.
COLIBRI_URL   ?= http://127.0.0.1:8000/v1
# colibri itself (make colibri): the checkout and its setup state live in
# ./colibri, the models in ./colibri-models (both git-ignored), so a colibri set
# up elsewhere stays untouched. A model already in ./colibri-models (copied
# there by hand, e.g. from ~/colibri-models) is used as it is, not downloaded.
# COLIBRI_MODEL is an id from colibri's catalog (`coli setup --list`):
# qwen4-35b-iq3 (38 GB) with 8 experts a token beats qwen3-coder-30b at captures
# (E213: 165/176 vs 155, 1.3 s slower) and at summaries and meeting pages
# (E216: 16/16 summaries keep their key fact vs 6/16; 1 of 20 meeting pages
# wrong vs 5), at the same overall speed. qwen3-coder-30b (19 GB) needs
# COLIBRI_SERVE_FLAGS='--policy experimental-fast --no-think --gpu auto',
# COLIBRI_TIER_RESERVE_GB=1.5 and COLIBRI_CAP=16.
# COLIBRI_MODEL_DIR reuses a model already on disk instead of downloading one.
COLIBRI_REPO  ?= https://github.com/JustVugg/colibri
COLIBRI_DIR   ?= $(CURDIR)/colibri
COLIBRI_MODEL ?= qwen4-35b-iq3
COLIBRI_MODELS ?= $(CURDIR)/colibri-models
# How the server runs the model. For the IQ3: a 16 384-token window keeps the
# context off the 4 GB card (90 s -> 21 s for a 3 400-token prompt, E213), and
# colibri tiers the experts itself. Thinking stays off (it used up the answers, E215).
COLIBRI_SERVE_FLAGS ?= --no-think --auto-tier --ctx 16384
# VRAM colibri leaves free on the card (GB).
COLIBRI_TIER_RESERVE_GB ?= 0.5
# Expert cache slots per layer in RAM. colibri sizes it from the RAM free at start (~120, up to ~14 GiB) and
# fills it over hours; 16 bounded it to ~1.9 GiB for qwen3-coder-30b (E144). Empty = colibri's own plan,
# which is how the IQ3 was measured (E213-E216).
COLIBRI_CAP ?=
COLIBRI_MODEL_DIR ?= $(if $(wildcard $(COLIBRI_MODELS)/$(COLIBRI_MODEL)/config.json),$(COLIBRI_MODELS)/$(COLIBRI_MODEL))
COLI          := $(COLIBRI_DIR)/c/coli
COLIBRI_PID_FILE := .colibri_web.pid
COLIBRI_LOG_FILE := colibri_web.log
# COLI_PREFIX_STORE=0: a reused prompt prefix lost the Vulkan device (E76, E104);
# the dense part stays on the card (no COLI_VK_CHAIN=0 / COLI_VK_DENSE=0, E103).
COLI_ENV      := COLI_SETUP_HOME="$(COLIBRI_DIR)/setup" COLI_PREFIX_STORE=0
# Speech recognition for voice input and meeting transcripts — must match
# settings.DEFAULT_WHISPER_MODEL / voice.DEFAULT_WHISPER_MODEL, so a fresh
# install has the model ready instead of downloading it at the first dictation.
# Any faster-whisper id works: tiny, base, small, medium, large-v3, large-v3-turbo.
WHISPER_MODEL ?= large-v3-turbo
# Database, log and models (platformdirs; keep in sync with paths.py)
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
all: setup start   ## Set everything up and start the app

.PHONY: setup
setup: $(STAMP) colibri whisper npu  ## Fully prepare the app (venv, dependencies, colibri + model, speech recognition, NPU)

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

# The embedding model for Ask's search by meaning (services/embeddings.py, journal
# E133): Qwen3-Embedding-0.6B as int8 ONNX, about 600 MB, into the data folder.
# Without it Ask searches by colibri's keywords as before.
.PHONY: embedding
embedding: $(STAMP)   ## Download the embedding model for Ask's search by meaning
	$(PY) -c "from huggingface_hub import snapshot_download; from guppi.services import embeddings as e; snapshot_download(e.REPO, local_dir=e.model_dir(), allow_patterns=[e.WEIGHTS, 'tokenizer.json', 'tokenizer_config.json', 'config.json', 'special_tokens_map.json'])" && \
		echo ">> embedding model ready: $(DATA_DIR)/embedding"

# colibri: the language model's server (README "colibri"). Cloned, built for
# this machine (Vulkan/CUDA when a GPU pays, else the CPU) and the model
# downloaded by colibri's own setup - resumable: run it again after a break.
.PHONY: colibri
colibri:   ## Get colibri into ./colibri and its model into ./colibri-models (COLIBRI_MODEL=..., or a model already there)
	@if [ ! -x "$(COLI)" ]; then \
		echo ">> cloning colibri into $(COLIBRI_DIR) ..."; \
		git clone --depth 1 "$(COLIBRI_REPO)" "$(COLIBRI_DIR)" || exit 1; \
	fi
	@mkdir -p "$(COLIBRI_MODELS)" "$(COLIBRI_DIR)/setup"
	$(COLI_ENV) "$(COLI)" setup --yes --no-start --no-browser \
		$(if $(COLIBRI_MODEL_DIR),--model-dir "$(COLIBRI_MODEL_DIR)",--model $(COLIBRI_MODEL) --dir "$(COLIBRI_MODELS)")

# Starts the server in the background unless one already answers at
# COLIBRI_URL (a colibri started by hand, or by an earlier `make start`).
# It runs under guppi.llm.colibri_supervisor, which restarts it when its graphics
# card was lost (colibri then answers on the CPU, about four times slower; E146).
.PHONY: colibri-start
colibri-start: $(STAMP)   ## Start colibri in the background (skipped when one already answers)
	@if curl -s --max-time 2 "$(COLIBRI_URL)/models" >/dev/null; then \
		echo ">> colibri already answers at $(COLIBRI_URL)"; \
	elif [ -x "$(COLI)" ]; then \
		echo ">> starting colibri in the background ..."; \
		COLIBRI_SERVE_COMMAND='env COLI_PREFIX_STORE=0 COLI_VULKAN=1 COLI_VK_TIER_RESERVE_GB=$(COLIBRI_TIER_RESERVE_GB) $(COLI_ENV) "$(COLI)" serve --model $(COLIBRI_MODELS)/$(COLIBRI_MODEL) $(COLIBRI_SERVE_FLAGS) $(if $(COLIBRI_CAP),--cap $(COLIBRI_CAP))' \
			$(PY) -m guppi.llm.colibri_supervisor --log "$(COLIBRI_LOG_FILE)" --url "$(COLIBRI_URL)" \
			--stop 'env $(COLI_ENV) "$(COLI)" stop' > /dev/null 2>&1 < /dev/null & \
		echo $$! > "$(COLIBRI_PID_FILE)"; \
		echo "COLIBRI im Hintergrund gestartet (PID $$(cat "$(COLIBRI_PID_FILE)"))."; \
	else \
		echo ">> no colibri at $(COLIBRI_URL) and none in $(COLIBRI_DIR) - run make colibri (captures wait until one answers)"; \
	fi

.PHONY: colibri-stop
colibri-stop:   ## Stop the colibri this repo started
	@if [ -x "$(COLI)" ]; then $(COLI_ENV) "$(COLI)" stop; else echo ">> no colibri in $(COLIBRI_DIR)"; fi

# --- Operation ---------------------------------------------------------------
.PHONY: start
start: $(STAMP) build-webui colibri-start start-backend   ## Start the whole app: build the web UI, start colibri (when none answers) and the backend

.PHONY: start-backend
start-backend: $(STAMP)   ## Start the app's backend in the background (no frontend build, no colibri)
	@if ! $(PY) -m guppi.web.control running; then \
		nohup $(PY) -u -m guppi.web.main > "$(GUPPI_LOG_FILE)" 2>&1 < /dev/null & \
		echo $$! > "$(GUPPI_PID_FILE)"; \
		echo "GUPPI backend im Hintergrund gestartet (PID $$(cat "$(GUPPI_PID_FILE)"))."; \
	fi

.PHONY: stop
stop:   ## Stop the whole app: the backend (however it was started) and colibri
	@# The backend is the process holding <data dir>/web.lock (guppi/web/control.py) - a search of command lines
	@# also found the recipe's own shell.
	@$(PY) -m guppi.web.control stop
	@rm -f "$(GUPPI_PID_FILE)"
	@$(MAKE) --no-print-directory colibri-stop
	@rm -f "$(COLIBRI_PID_FILE)"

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
# read without opening the app (which would migrate the real database); empty
# means the model colibri holds, which the scripts ask for. Override with MODEL=...
MODEL ?= $(shell sqlite3 -readonly "$(DATA_DIR)/guppi.db" "select value from settings where key = 'model_standard'" 2>/dev/null)

.PHONY: benchmark-parse
benchmark-parse: $(STAMP)   ## Quick parse benchmark against the standard model (MODEL=... to override)
	$(PY) scripts/benchmark_parse.py --quick "$(MODEL)"

.PHONY: benchmark-plan
benchmark-plan: $(STAMP)   ## Plan draft benchmark against the standard model (MODEL=... to override)
	$(PY) scripts/benchmark_plan_draft.py "$(MODEL)"

.PHONY: doctor
doctor: $(STAMP)   ## Report what is installed and what the app would use
	@echo "-- python      : $$($(PY) -V)"
	@echo "-- colibri dir : $$(if [ -x '$(COLI)' ]; then $(COLI_ENV) '$(COLI)' status 2>/dev/null | sed -n 's/^model *//p' | head -1; else echo 'none - make colibri installs it into $(COLIBRI_DIR)'; fi)"
	@echo "-- colibri     : $$(curl -s --max-time 2 '$(COLIBRI_URL)/models' | $(PY) -c "import json,sys; print(', '.join(m['id'] for m in json.load(sys.stdin).get('data') or []) or 'answers, holds no model')" 2>/dev/null || echo 'not reachable at $(COLIBRI_URL) — start it with coli web --model …')"
	@echo "-- data dir    : $(DATA_DIR)"
	@echo "-- gpu         : $$(nvidia-smi --query-gpu=name,memory.used,memory.total --format=csv,noheader 2>/dev/null || echo 'no NVIDIA GPU found')"
	@echo "-- whisper     : $$($(PY) -c "from pathlib import Path; from faster_whisper.utils import _MODELS; print('$(WHISPER_MODEL)' if Path.home().joinpath('.cache/huggingface/hub/models--' + _MODELS['$(WHISPER_MODEL)'].replace('/', '--')).is_dir() else 'not downloaded — run make whisper')" 2>/dev/null || echo 'faster-whisper not installed')"
	@echo "-- npu whisper : $$($(PY) -c "from guppi.services import whisper_npu as w; s=w.status('$(WHISPER_MODEL)'); print({'idle': 'ready (compiled on first use)', 'no_model': 'NPU found, model missing — run make npu', 'no_npu': 'no NPU (or driver/OpenVINO missing) — whisper on the CPU'}.get(s, s))" 2>/dev/null || echo 'unknown')"
	@echo "-- word list   : $$([ -f /usr/share/dict/ngerman ] && echo 'ngerman — the NPU corrects misheard names towards your words' || echo 'none — install wngerman for the NPU vocabulary correction')"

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
