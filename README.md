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
ollama pull qwen3.5:4b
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

### Look and feel

The desktop UI follows the **Nocturne** design system: a compact dark interface on a near-neutral blue-grey ground,
Inter at medium weight, 8px radii, and a single blurple accent used as a line rather than a fill. Every color, spacing
step and radius comes from `workplanner/ui/theme.py`, which also carries the building blocks the views compose
(`card`, `section_title`, `chip`, `primary_button`, `text_field`, …). Change the look there rather than in a view, and
take a token over a literal — a hard-coded hex in a view is a bug.

Inter ships with the app in `workplanner/ui/assets/fonts/` (OFL, license alongside), so the typeface loads without a
network round trip; `main.py` hands that directory to Flet as its assets dir.

The system's look is not only its tokens. Two page-level treatments come from its templates rather than `styles.css`,
and both live in `theme.py`: the **lit ground** (`theme.ground` — an accent bloom from the top right and a black
fall-off at the lower left over the ground token, so panels sink into the page instead of sitting on a flat fill), and
the **section mark** (`theme.section_title` — a solid short accent dash leading an uppercase accent label, the system's
"the accent is a line and a mark").

Three rules of the system are easy to break by accident:

- **The accent is never a fill.** Primary actions are an accent outline on transparent; every button variant in the
  theme lands on that treatment, so a `FilledButton` reached for by habit still cannot flood it.
- **Headings stop at weight 500.** Hierarchy is size and space, never bold.
- **There are no dividers.** Sections are separated by whitespace from the spacing scale — that is why `theme.py` has
  no rule/divider helper and `section_title` carries its own leading space.

The shell itself (`workplanner/ui/shell.py`) is built to the mockups in `mockup/`: a custom title bar (the OS bar is
hidden, so brand, breadcrumb, active model and window buttons share one strip), a sidebar grouped into Planen / Denken /
System with live counts, and a page header carrying each view's title, subline, search and single primary action. A view
opts into the header by exposing `subtitle`, `primary_action` and `on_search` — the shell reaches no further into it.

One deliberate deviation: the system prescribes Phosphor icons, while Flet ships Material only.

### Appointments have a duration

`items.end_at` (migration `0003`) holds an appointment's end. It is optional: an entry without one is drawn at a
default hour in the week grid, and the grid widens its hour window so an early or late entry is never hidden. A
recurring appointment keeps its length when it rolls.

### Terminal frontend

A second frontend built on [Textual](https://textual.textualize.io) runs the same app in the terminal — same database,
same services, only the rendering differs:

```bash
pip install -e ".[tui]"
workplanner-tui
# or
python -m workplanner.tui.main
```

All eleven views are ported — today dashboard, chat, the four item lists, appointments, categories, cleanup, inference
and settings — including item create/edit, export/import and voice input.

Navigation: `↑/↓` in the sidebar switches the view, `Enter` jumps into it, `Esc` goes back to the sidebar.

| Where                             | Keys                                                                                                                                 |
|-----------------------------------|--------------------------------------------------------------------------------------------------------------------------------------|
| Global                            | `Ctrl+N` new entry (type follows the view) · `Ctrl+P` command palette · `Ctrl+B` hide sidebar · `F5` re-check Ollama · `Ctrl+Q` quit |
| Heute                             | `p` day plan · `r` refresh                                                                                                           |
| Chat                              | `Enter` send · `Ctrl+M` cycle mode · `F2` or `Ctrl+R` or the mic button: voice recording                                             |
| Lists (tasks, ideas, goals, wiki) | `Enter` edit · `Space` done · `a` archive · `n` new · `r` refresh                                                                    |
| Termine                           | `Enter` edit, or create on the highlighted free day · `n` new                                                                        |
| Kategorien                        | `Enter` open · `Backspace` back                                                                                                      |
| Aufräumen                         | `s` ask for suggestions, then confirm each one                                                                                       |
| Item dialog                       | `Ctrl+S` save · `Esc` cancel                                                                                                         |

The dialog has no date picker — the due date is typed: `31.12.2026 14:30`, `31.12.`, `2026-12-31`, `heute`, `morgen`
or `+3` (in three days). The time is optional everywhere.

Voice input has three triggers on purpose: IDE terminals bind function keys themselves (JetBrains uses F2), so if the
key does nothing, use `Ctrl+R` or click the mic button.

### Log

Both frontends log to `workplanner.log` in the data dir (rotating, 4 × 1 MB). Toasts and banners can only carry a
one-line message; the traceback behind a failed dictation or a failed capture is in there.

```bash
tail -f ~/.local/share/WorkPlanner/workplanner.log
workplanner-tui --debug        # DEBUG level, including the app's own modules
```

Running the TUI and the desktop app at the same time is fine. Both poll the same capture outbox, so an OS file lock
(`workplanner/worker_lock.py`, `worker.lock` in the data dir) decides which process works the queue; the other one says
so in a banner and takes over within five seconds of the holder exiting. The lock lives on the open file descriptor, so
a crash releases it — there is no stale lock to clean up. `workplanner-tui --no-worker` opts out of processing
altogether.

## Features

- **Chat** captures free-form input. The mode dropdown switches between *Erfassen* (default), *Fragen* (answers from
  your own data) and *Rückblick* (Markdown report for status reports/standups). The chosen mode **stays** until it is
  changed: it used to fall back to *Erfassen* after every send, which quietly turned a follow-up question into a
  capture — and the router then extracted an entry out of the question. *Fragen* only reads; it can never write.
  Every capture can be undone.
  Answers are streamed: the text appears while the model writes it, instead of after a minute of "wird verarbeitet".
- **Heute** shows today's appointments and due tasks, generates a day plan on demand, and resurfaces entries that have
  been sitting undated for 3+ weeks.
- **Morning briefing** fires once a day from the configured time as a desktop notification and lands in the chat.
- **Voice input** (optional): mic button in the chat (TUI also `F2` / `Ctrl+R`) — press, speak, press again.
  Transcription is local (faster-whisper, `small` by default); the text goes into the same capture queue as typing. The
  model is loaded from the local cache, so after the first download nothing goes online for a dictation.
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

## Tests

```bash
pip install -e ".[dev]"
pytest
```
