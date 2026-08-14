# MindUnload Desktop

Everything you have to do arrives as a sentence — in a meeting, on the way to the car, in the middle of something
else. Task managers make you stop and fill in a form instead, so it never gets written down.

MindUnload Desktop takes the sentence. You type or dictate "Kickoff Stadtwerke am Donnerstag um 15 Uhr, vorher noch das
Angebot kalkulieren" and a local AI turns it into an appointment and a task, with date, category and tags. Nothing is
sent anywhere: the models run on your own machine via [Ollama](https://ollama.com), the data lives in one SQLite file
next to them.

## What it does

- **Capture** — one input for everything. The AI decides what an entry is (task, appointment, idea, goal, note), when
  it is due and where it belongs. Every capture can be undone.
- **Ask** — questions answered from your own entries. Read-only: asking can never create or change anything.
- **One transcript per mode** — capturing, asking, reviewing and meetings are four conversations sharing one input
  line. The chat shows the mode you are in and nothing else, and clearing clears only that one. Whatever arrived in
  the modes you were not looking at is counted on the mode selector.
- **Review** — a Markdown report of what happened, for a status meeting or a standup.
- **Heute** — the day as one timeline of appointments and due tasks, a day plan on request, and a morning briefing
  that arrives as a desktop notification.
- **Notifications that reach you** — reminders can be read aloud in the system voice or announced with a two-second
  bell. One of the two, switched on in the settings. When they fire is yours to set, and it can be more than once:
  "60, 15, 0" warns an hour before, a quarter of an hour before, and at the time itself. Thresholds you missed while
  the app was closed collapse into a single notification.
- **Voice input** — press the mic, speak, press again. Transcribed locally with faster-whisper.
- **Meeting recording** — record a meeting from the chat. The recording stays as a playable voice note with its
  verbatim transcript folded away, and the AI condenses it into a wiki page: nothing of substance dropped, only
  smalltalk, sorted into sections instead of reproduced sentence by sentence. The page arrives as a draft you edit in
  the chat and file into the wiki with one button — nothing is written before you accept it. Pick a monitor/loopback
  input under Settings → Interface and the recording is the microphone *plus* what the machine plays, so a video call
  is in the transcript with headphones on; without one it stays microphone-only.
- **Lists, appointments, wiki** — the entries themselves. Tasks, ideas, goals and notes are the same list down to the
  four filter chips, each carrying its count, and what is ticked off stays under "Erledigt", newest first, until you
  archive it; appointments get a week grid where entries sharing an hour split the column between them. Recurring
  entries roll on their own.
- **Export/import** — full JSON including the archive; the AI Planner Android export can be read back in.
- **Two frontends** — a desktop app and a terminal app on the same database.

## Install

On Linux, `make` does the whole thing — virtualenv, dependencies, Ollama, the models and the voice — and starts the
app:

```bash
make            # set up and run
make setup      # set up only
make help       # every target with one line about it
```

By hand, or on Windows:

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[extras,tui]"   # plain "-e ." also works, see below
```

Install [Ollama](https://ollama.com) and pull the models the app is configured for:

```bash
ollama pull qwen3.5:4b           # standard: capture, questions
ollama pull qwen3:14b            # quality: review and briefing
```

The app checks both at startup and says so in a banner if something is missing; manual entry works without Ollama.
Both models can be changed in the settings — the router (stage one, a three-way classification) can run on something
much smaller.

Without the extras the app also runs, it just gets quieter: reminders fall back to a log line, voice input and spoken
notifications stay off. `tui` is only needed for the terminal frontend.

### A voice that does not sound like a machine

Spoken notifications use a [Piper](https://github.com/OHF-Voice/piper1-gpl) voice if one is installed:

```bash
make voice                       # or: VOICE=de_DE-kerstin-low make voice
```

```bash
# the same by hand
python -m piper.download_voices de_DE-thorsten-medium \
    --download-dir ~/.local/share/MindUnloadDesktop/piper
```

The voice is picked by the app's language (`de_…` for German), runs offline from then on, and takes about a tenth of a
second per notification. More voices: [rhasspy/piper-voices](https://huggingface.co/rhasspy/piper-voices). Without a
model the app speaks in the system voice (speech-dispatcher, espeak, macOS `say`, Windows SAPI) — always available,
unmistakably robotic.

## Run

```bash
make run           # or: mindunload
make tui           # or: mindunload-tui
```

The database, the log and the voice models live in the platform data dir (Linux `~/.local/share/MindUnloadDesktop/`,
Windows `%LOCALAPPDATA%\MindUnloadDesktop\`). `make log` follows the log, `make doctor` prints what is installed and what
the app would actually use.

Running the desktop app and the terminal app at the same time is fine: both poll the same capture queue, and a file
lock decides which process works it — the other one says so in a banner and takes over within five seconds of the
holder exiting.

## Development

```bash
make test                              # pytest, installs the dev extra if needed
make migrate                           # alembic upgrade head (the app does this at startup too)
make revision m="describe change"      # new migration from the models
```

`make swap` is not part of the setup: it rebuilds the machine's swapfile (`sudo`, `SWAP_MB` MiB) to give local
inference room to spill. Run it when you mean it.

The design system, the keyboard map of the terminal frontend and the rules the views are built to live in the module
docstrings — `mindunload/ui/theme.py` and `mindunload/tui/` are the places to start.
