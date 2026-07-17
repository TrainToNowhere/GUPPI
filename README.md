# Work Planner

Local-first AI work organizer — desktop port of the AI Planner Android app. All AI features run fully locally
via [Ollama](https://ollama.com); no data leaves the machine. See `DESKTOP_PLAN.md` for the full plan.

## Setup

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e .
```

For phase-2+ features (voice capture, notifications):

```bash
pip install -e ".[extras]"
```

Without the extras the app runs fine: reminders fall back to a log line and voice input stays switched off.

### Ollama

Install Ollama and pull the default models:

```bash
ollama pull qwen3:8b
ollama pull qwen3:14b
```

The app checks at startup whether Ollama is running and the configured models are available, and shows instructions in a
banner otherwise. Manual item management works without Ollama.

## Run

```bash
workplanner
# or
python -m workplanner.main
```

The SQLite database lives in the platform data dir (Linux: `~/.local/share/WorkPlanner/`, Windows:
`%LOCALAPPDATA%\WorkPlanner\`).

## Features

- **Chat** captures free-form input. The mode dropdown switches between *Erfassen* (default), *Fragen* (answers from
  your own data) and *Rückblick*
  (Markdown report for status reports/standups); it resets to *Erfassen* after every send. Every capture can be undone.
- **Heute** shows today's appointments and due tasks, generates a day plan on demand, and resurfaces entries that have
  been sitting undated for 3+ weeks.
- **Morning briefing** fires once a day from the configured time as a desktop notification and lands in the chat.
- **Voice input** (optional): enable it in the settings, hold the hotkey (default `<ctrl>+<alt>+space`), speak, release.
  Transcription is local (faster-whisper); the text goes into the same capture queue as typing.
- **Aufräumen** asks the quality model for conservative cleanup suggestions — nothing is archived without a
  per-suggestion confirmation.
- **Inferenz** logs latency, throughput and validation retries per model, which is what model decisions are based on.
- **Export/import** (settings): full JSON including the archive. Import appends and also reads the AI Planner Android
  export (shopping items are skipped).

## Development

Migrations use Alembic; the app upgrades to head automatically at startup. To create a new migration during development:

```bash
alembic revision --autogenerate -m "describe change"
```

## Status

- [x] M1 — skeleton: DB + migrations, settings, navigation, manual item CRUD, Ollama startup check
- [x] M2 — AI capture (outbox + worker, two-stage parse pipeline, chat with undo/retry)
- [x] M3 — views (today dashboard, week tiles, details + links, reminders)
- [x] M4 — chat modes, briefing, day plan, voice input
- [x] M5 — maintenance (cleanup, resurfacing, export/import, inference dashboard)

Verified against a live Ollama with `qwen3:8b` (see `BENCHMARK.md`): router 14/14, no schema failures, ~15 s per parse
call at 6.1 tok/s. Four defects the unit tests could not see were found and fixed that way — see the report.

**Open:**

- The M2 benchmark ran against ONE model. Pull `qwen3:14b` / `gemma3:12b` and re-run `python scripts/benchmark_parse.py`
  to make the model choice a comparison rather than a default.
- `monthly_weekday` resolves to the wrong ordinal ("first Monday of the month"
  becomes the third): the model gets the weekday right but cannot do the arithmetic, and the rule carries no ordinal for
  the app to compute from. Recurring entries with that rule are not trustworthy yet; `weekly:N` is.

Optional and deliberately not built (plan §2 Phase 3): the local research pipeline (search + page extraction +
summarization).

## Tests

```bash
pip install -e ".[dev]"
pytest
```
