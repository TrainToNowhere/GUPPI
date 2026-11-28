VENV      := .venv
PY        := $(VENV)/bin/python
BIN       := $(abspath $(VENV)/bin/guppi-mcp)
SKILL_DIR ?= $(HOME)/.claude/skills/guppi
GUPPI_URL ?= http://127.0.0.1:8765

.PHONY: help setup venv install install-skill uninstall test

help:
	@echo "make setup          venv + dependencies"
	@echo "make install        register the MCP server 'guppi' in Claude Code + link the skill"
	@echo "make install-skill  link the skill only (git pull updates it)"
	@echo "make uninstall      remove MCP server and skill"
	@echo "make test           run tests"

setup: venv
	@echo "Done. Next: make install"

venv:
	@test -x $(PY) || python3 -m venv $(VENV)
	$(PY) -m pip install -q -e '.[dev]'

install: install-skill
	@test -x $(BIN) || { echo "Please run 'make setup' first." >&2; exit 1; }
	claude mcp add --scope user guppi -e GUPPI_URL=$(GUPPI_URL) -- $(BIN)
	@echo "Done. Restart Claude Code or check with 'claude mcp list'."

# Symlink instead of copy: a 'git pull' updates the skill without reinstalling.
install-skill:
	mkdir -p $(dir $(SKILL_DIR))
	rm -rf $(SKILL_DIR)
	ln -s $(abspath skill/guppi) $(SKILL_DIR)

uninstall:
	-claude mcp remove --scope user guppi
	rm -rf $(SKILL_DIR)

test:
	$(VENV)/bin/pytest -q
