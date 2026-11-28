# GUPPI

**Your local AI work organizer.** Type or say a sentence; GUPPI turns it into tasks, appointments, notes and shopping
items, with dates, categories and tags. It runs on your own computer, and your data stays there.

![The chat turns one sentence into an appointment, a task and three shopping items](docs/images/capture.jpg)

## Why

- **Things to do arrive as sentences**, in a meeting, on the phone, between two other things. Task apps want a form
  instead, so it never gets written down.
- **Your notes are private.** Cloud assistants read everything you type. GUPPI's models run locally, and its data is one
  SQLite file on your disk.
- **Finding things again is the hard part.** Ask in plain language, and GUPPI answers from your entries and their notes.

## What you can do

|                                  |                                                                                                                                                                                                                                                                                    |
|----------------------------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| ✍️ **Capture**                   | One sentence becomes several entries: *"Kick-off on Friday at 3 pm, before that calculate the offer"* gives an appointment and a task due before it. Dates in words, lists, changes ("move the dentist to Thursday") and done reports ("presentation is finished") are understood. |
| 🎙️ **Dictate & record meetings** | Speech recognition runs offline. A meeting recording becomes a condensed wiki page, with screen text and speaker labels.                                                                                                                                                           |
| 💬 **Ask**                       | *"What is due next week?"*, *"Where is the spare key?"*, *"How do I record a meeting?"* — answered from your entries and from the app's own help.                                                                                                                                  |
| 📅 **Plan**                      | Overview of the day, calendar, a planner with timelines, and reminders by time or by cue (*"when I see Kaya, ask about the key"*).                                                                                                                                                 |
| 🔄 **Connect**                   | Subscribe to Outlook/Google/Nextcloud calendars, pull Jira and Confluence tasks, sync encrypted with the Android app, use your entries from other AI tools (MCP).                                                                                                                  |
| 📊 **See**                       | Statistics on what you captured and finished, which topics move or fell asleep, and what the AI costs and how fast it runs.                                                                                                                                                        |

<table>
  <tr>
    <td><img src="docs/images/topics.jpg" alt="Topics: flow of the areas, topic landscape and momentum"></td>
    <td><img src="docs/images/ai-usage.jpg" alt="AI usage: requests, tokens, speed and cost per model"></td>
  </tr>
</table>

Everything else — how each feature works, settings, privacy — is in the **FAQ inside the app**
(Settings → FAQ), and the chat answers the same questions in *Ask* mode — next to questions about your entries:

<img src="docs/images/help.jpg" alt="Ask mode: a question about the app answered from the FAQ, and a question about an entry answered from the data" width="560">

## Install

### Quick start (Linux)

```bash
git clone https://github.com/TrainToNowhere/GUPPIDesktop.git && cd GUPPIDesktop
make            # sets everything up and starts the app
```

Then open **http://127.0.0.1:8765/**. `make setup` prepares without starting, `make doctor` shows what is installed and
what the app uses, `make help` lists every target.

### What gets installed, and why

**Python 3.12+ and the app** — required.

- `make install` creates `.venv` and installs GUPPI with its extras.
- By hand / Windows: `python -m venv .venv`, activate it, `pip install -e ".[extras]"`.

**colibri** — required for anything the AI does (manual entries work without it).

- Runs the language model locally: large mixture-of-experts models (e.g. Qwen3.6 35B) from RAM, ~16 tokens/s on a laptop
  CPU. It also loads other published GGUF files of the architectures it has an engine for (Qwen3, DeepSeek, GLM,
  Kimi, …; not Gemma, Llama or Phi) — see its README.
- `make colibri` (part of `make setup`) clones it into `./colibri`, builds it for this machine and downloads the model
  into `./colibri-models` — both stay in the repo folder (git-ignored), a colibri set up elsewhere is left alone. The
  model is `qwen36-35b` (23 GB); `COLIBRI_MODEL=qwen3-coder-30b` is smaller and faster but weaker at commands. A model
  already in `./colibri-models/<id>` (copied from `~/colibri-models`, say) is used as it is;
  `COLIBRI_MODEL_DIR=…` points at one elsewhere. The download resumes when run again.
- `make run` starts it in the background unless one already answers; `make colibri-stop` stops it. By hand it is
  `coli web --model …` as its [README](https://github.com/JustVugg/colibri) says. GUPPI asks it at
  `http://127.0.0.1:8000/v1` (Settings → Local models); `make doctor` shows whether it answers and which model it holds.
- A colibri server holds one model and every job uses it; there is no model to choose in the settings. While it is not
  running, captures wait and are processed as soon as it answers.
- Its context window (set per model when it starts; e.g. Qwen3-Coder 30B 16 384 tokens) bounds a meeting: a transcript
  that does not fit is written in parts and merged. An answer cut off at the window fails and can be retried instead of
  being kept as a whole.
- ⚡ **Performance:** built with Vulkan (`VK=1`) it also uses the graphics card — about **4× faster** than CPU only (~12
  s instead of ~50 s per capture here). If its log says *"device was lost"*, start it with `COLI_PREFIX_STORE=0`.
  - Leave the dense part on the card (no `COLI_VK_CHAIN=0` / `COLI_VK_DENSE=0`): GUPPI's prompts are long (~2 800 tokens
    a capture, up to ~7 600), and those two read them on the CPU. Measured on a 4 GB card: ~70 tokens/s and
    ~38 s per capture with them, ~300 tokens/s and ~10 s without; writing 13–27 tokens/s either way. A short chat
    (`coli tui`) hardly notices the difference.
  - Started here as `COLI_PREFIX_STORE=0 COLI_VULKAN=1 ./c/coli serve --model … --gpu auto`.
  - A prompt past what the card holds is split: the newest part stays on the card, the CPU attends over the rest
    (colibri's log says so) — slower, not an error. `COLI_VK_TIER_RESERVE_GB` (default 1) leaves more room for it, at
    the price of fewer experts on the card.

**Whisper** — for voice input and meeting transcripts.

- `make whisper` downloads the model (`large-v3-turbo` by default; `WHISPER_MODEL=small` for a smaller one). Runs
  offline on the CPU.
- ⚡ **Intel NPU (Core Ultra):** `make npu` fetches and compiles the OpenVINO model once (~5 min). Same accuracy, 3–5×
  faster while the CPU is busy, CPU stays free. Needs Intel's
  [NPU driver](https://github.com/intel/linux-npu-driver/releases) (`.deb` packages + `libze1`, user in group
  `render`) and, for name correction, the German word list: `sudo apt install wngerman`.

**Piper voice** — optional, for spoken reminders that do not sound robotic.

- `make voice` (or `VOICE=de_DE-kerstin-low make voice`). Without it the system voice speaks.

**Text recognition (OCR)** — for screen pictures in meetings; installed with the extras, the Latin model is fetched on
first use (~8 MB). Uses the NPU too when there is one.

### Run

```bash
make run        # builds the web UI and starts the app
```

- The app prints its address and opens no browser tab. Closing the tab does not stop it; `Ctrl+C` does.
- Data lives in `~/.local/share/GUPPI/` (Windows: `%LOCALAPPDATA%\GUPPI\`), override with `GUPPI_DATA_DIR`.
- On a Linux desktop the app starts with your login, so reminders arrive on time (switch in the settings).

## Your data

- Everything is local: one SQLite file, models on your machine, the web UI answers only on `127.0.0.1`.
- **Off until you set it up:** mail sync, calendar subscription, Jira/Confluence, the cloud model (OpenRouter).
- **On by default:** automatic research — when a capture asks for facts the app cannot know, a short search query (never
  your sentence) goes to DuckDuckGo. Switch it off under Settings → AI models & inference → Research.

## More

- **MCP server** for other AI tools: [`mcp/`](mcp/README.md)
- **Development:** `make test` (Python + frontend tests), `make migrate`, `make build-webui`. The web UI is Vue 3 in
  `webui/`, the API is FastAPI in `guppi/`.
