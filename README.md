# GUPPI

**Your General Unit Primary Peripheral Interface (Android + Desktop)** 
Type or say a sentence and GUPPI turns it into tasks, appointments, notes and shopping
items, with dates, categories and tags (appointments have a category list of their own: vacation, leisure, work,
doctor — extendable; a subscribed calendar can file all of its appointments under one). It runs on your own computer,
and your data stays there.

![The chat turns one sentence into an appointment, a task and three shopping items](docs/images/capture.jpg)

## Why

I want to make saving and retrieving memories as easy as possible. We all have to remember a lot of things in our daily lives and at work, but the way we do it is cumbersome and prone to errors. 
With GUPPI, you no longer have to worry about where and how you save your memories, and you won’t have to search for them later either. 
You simply write down your reminders, they’re automatically organized, sorted, and saved—as tasks, appointments, notes, shopping lists, ideas, and goals and GUPPI makes sure your reminders reach you automatically, time and time again. 
If you want to access a reminder quickly, you don’t have to search for it, GUPPI takes care of that for you. You ask a question in natural language, and GUPPI responds with a structured answer based on your saved memories.

- **Things to do arrive as sentences**, in a meeting, on the phone, between two other things. Task apps want a form
  instead, so it never gets written down.
- **Your notes are private.** Cloud assistants read everything you type. GUPPI's models run locally, and its data is one
  SQLite file on your disk.
- **Finding things again is the hard part.** Ask in plain language, and GUPPI answers from your entries and their notes.

## What you can do

|                                  |                                                                                                                                                                                                                                                                                                                                                                                                       |
|----------------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| ✍️ **Capture**                   | One sentence becomes several entries: *"Kick-off on Friday at 3 pm, before that calculate the offer"* gives an appointment and a task due before it. Dates in words, ranges of days ("vacation 4–8 Oct" becomes one all-day appointment) and of hours ("support 6–4 pm" keeps its end), lists, changes ("move the dentist to Thursday") and done reports ("presentation is finished") are understood. |
| 🎙️ **Dictate & record meetings** | Speech recognition runs offline. A meeting recording becomes a condensed wiki page, with screen text and speaker labels.                                                                                                                                                                                                                                                                              |
| 💬 **Ask**                       | *"What is due next week?"*, *"Where is the spare key?"*, *"How do I record a meeting?"* — answered from your entries and from the app's own help. The entries an answer is read from show at once and stay under it (after a search only the best matches are named; the answer still reads them all); a long note shows its summary there.                                                           |
| 📅 **Plan**                      | Overview of the day, calendar with public and school holidays of your state and a colour per appointment category, a planner where every plan shows its whole period (by hours, days, narrow days or weeks) with its public holidays and the appointment categories you pick, steps with exact begin and end times, and an AI draft on creating a plan that hears what you want (*"plane mein Wochenende: Samstag Radtour"* in the chat makes the plan and drafts it; a cloud model only if you switch it on for that draft), and reminders by time or by cue (*"when I see Kaya, ask about the key"*).                                                                                                                                                                                |
| 🔄 **Connect**                   | Subscribe to Outlook/Google/Nextcloud calendars, pull Jira and Confluence tasks, sync encrypted with the Android app, use your entries from other AI tools (MCP).                                                                                                                                                                                                                                     |
| 📊 **See**                       | Statistics on what you captured and finished, which topics move or fell asleep, and what the AI costs and how fast it runs.                                                                                                                                                                                                                                                                           |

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
  model is `qwen4-35b-iq3` (38 GB) with 8 experts a token (`num_experts_per_tok` in the model folder's
  `config.json`), served with a 16 384-token window (`COLIBRI_SERVE_FLAGS`).
  It is better than `qwen3-coder-30b` (19 GB) at commands and keeps names and figures in summaries and meeting pages,
  at about the same speed; to use the smaller one, set `COLIBRI_MODEL=qwen3-coder-30b` together with the flags the
  Makefile names for it. A model already in `./colibri-models/<id>` (copied or linked from `~/colibri-models`, say)
  is used as it is; `COLIBRI_MODEL_DIR=…` points at one elsewhere. The download resumes when run again.
- `make start` starts it in the background unless one already answers; `make stop` stops it with the app.
  After 15 minutes without a request the app puts it to sleep (18 GB of RAM free again) and wakes it for the next
  job — about 15 s until it answers, the capture waits meanwhile; clicking into the chat input already wakes it, so it
  is usually up by the time the sentence is typed. Summaries of older notes never wake it. By hand it is
  `coli web --model …` as its [README](https://github.com/JustVugg/colibri) says. GUPPI asks it at
  `http://127.0.0.1:8000/v1` (Settings → Local models); `make doctor` shows whether it answers and which model it holds.
- A colibri server holds one model and every job uses it; there is no model to choose in the settings. While it is not
  running, captures wait and are processed as soon as it answers.
- Its context window (set per model when it starts; 16 384 tokens with the Makefile's `--ctx 16384`) bounds a meeting: a transcript
  that does not fit is written in parts and merged. An answer cut off at the window fails and can be retried instead of
  being kept as a whole.
- ⚡ **Performance:** built with Vulkan (`VK=1`) it also uses the graphics card — about **4× faster** than CPU only (~12
  s instead of ~50 s per capture here). If its log says *"device was lost"*, start it with `COLI_PREFIX_STORE=0`.
  - Leave the dense part on the card (no `COLI_VK_CHAIN=0` / `COLI_VK_DENSE=0`): GUPPI's prompts are long (~2 800 tokens
    a capture, up to ~7 600), and those two read them on the CPU. Measured on a 4 GB card: ~70 tokens/s and
    ~38 s per capture with them, ~300 tokens/s and ~10 s without; writing 13–27 tokens/s either way. A short chat
    (`coli tui`) hardly notices the difference.
  - Started here as `COLI_PREFIX_STORE=0 COLI_VULKAN=1 COLI_VK_TIER_RESERVE_GB=0.5 ./c/coli serve --model … --no-think
    --auto-tier --ctx 16384` (`make colibri-start`).
  - A prompt past what the card holds is split: the newest part stays on the card, the CPU attends over the rest
    (colibri's log says so) — slower, not an error. `COLI_VK_TIER_RESERVE_GB` (colibri's default 1; the Makefile passes
    `COLIBRI_TIER_RESERVE_GB`, 0.5) leaves more room for it, at the price of fewer experts on the card.
  - RAM: colibri keeps every expert in a host pool sized from the RAM free at start, plus an expert cache that grows
    over hours (up to ~14 GiB) and got it killed by the OOM killer. With qwen3-coder-30b, `--cap 16`
    (`COLIBRI_CAP=16`) bounded that cache to ~1.9 GiB; the IQ3 was measured with colibri's own plan, so the
    Makefile passes no `--cap` by default. Capping the host pool
    (`COLI_VK_TIER_HOST_GB`) instead raises the RAM use, since the cache takes over.
  - A long prompt can make the card drop out (log: *"the device was lost"*); colibri then answers on the CPU, about four
    times slower. `make colibri-start` runs it under `guppi.llm.colibri_supervisor`, which restarts it once no request
    is being served (at the latest after 2 minutes) — at most three times an hour, then it leaves a note in
    `colibri_web.log` and stops trying. `make colibri-stop` ends both.

**Summaries** — long notes (over 600 characters) get a summary of at most two sentences, written in the background by
the standard model: at most four an hour, never while a capture waits, a changed note again. Shown in Ask's found
entries, at the head of the entry and in the search; a stale one is hidden.

**Embeddings** — for Ask's search by meaning.

- `make embedding` downloads Qwen3-Embedding-0.6B (int8 ONNX, ~600 MB) into the data folder; it runs inside the app
  through onnxruntime, no server. Without it Ask searches by the keywords the language model picks, as before.
- A question about a subject (not a period or a filter) is searched by its own words (BM25) and its meaning (vectors)
  together; the best 20 entries go to the answer, each with its best paragraph. On real data this found the entry in 84
  of 120 questions, the keywords alone in 58.
- The index (`vector_index.npz/.json` in the data folder) builds itself in the background after the first start —
  minutes on the CPU, half the cores — and then follows every change within a minute. Delete it to rebuild.

**Whisper** — for voice input and meeting transcripts.

- `make whisper` downloads the model (`large-v3-turbo` by default; `WHISPER_MODEL=small` for a smaller one). Runs
  offline on the CPU.
- ⚡ **Intel NPU (Core Ultra):** `make npu` fetches and compiles the OpenVINO model once (~5 min). Same accuracy, 3–5×
  faster while the CPU is busy, CPU stays free. Needs Intel's
  [NPU driver](https://github.com/intel/linux-npu-driver/releases) (`.deb` packages + `libze1`, user in group
  `render`) and, for name correction, the German word list: `sudo apt install wngerman`.

**Text recognition (OCR)** — for screen pictures in meetings; installed with the extras, the Latin model is fetched on
first use (~8 MB). Uses the NPU too when there is one.

### Run

```bash
make start      # builds the web UI, starts colibri and the app in the background
make stop       # stops the app and colibri
```

- The app runs at `http://127.0.0.1:8765` (log: `guppi_web.log`) and opens no browser tab. Closing the tab does not
  stop it; `make stop` does — also an app the login or a terminal started.
- Data lives in `~/.local/share/GUPPI/` (Windows: `%LOCALAPPDATA%\GUPPI\`), override with `GUPPI_DATA_DIR`.
- On a Linux desktop the app starts with your login, so reminders arrive on time (switch in the settings); run from its checkout, the login starts colibri too (`make colibri-start`, skipped when one already answers).

### Android

The same app on the phone: `android/` packs this repository's Python backend and web UI into one Android app (Chaquopy,
Python 3.14). It works on its own, without the desktop.

```bash
cd webui && npm run build                       # the web UI the app serves
cd ../android && ./gradlew assembleDebug        # JAVA_HOME = a JDK 21, e.g. Android Studio's jbr
adb install -r app/build/outputs/apk/debug/app-debug.apk
```

- **Models:** every input goes to the cloud (OpenRouter) — set the API key and the model under Settings → Cloud. Without
  them a capture waits and says why. There is no colibri on the phone.
- **Dictation, pictures and search by meaning** go through OpenRouter too: speech to text
  (`openai/whisper-large-v3-turbo`), the text on a picture read by the chat model you set, embeddings
  (`qwen/qwen3-embedding-4b`). Only entries made after the first index step are embedded; older ones are found by their
  words.
- **Note summaries:** the device a note was written on summarises it, the other gets the summary with the sync.
- **Reminders** are phone notifications; a background service keeps the app running for them and for the syncs.
- **Capture from anywhere:** share text to GUPPI, the home-screen widget or the quick-settings tile.
- **Sync** with the desktop through the encrypted mail sync (Settings → Mail).
- **Export / import** under Settings → Backup: the export goes into Downloads, the import reads a desktop export.
  Entries keep their sync id, so moving them over once and syncing by mail afterwards doubles nothing.
- **From MindUnload:** its JSON export imports the same way, research answers into the notes of their entry; entries
  already here (same type, title, notes and due date) are skipped.
- **Not on the phone:** autostart, speaker and microphone choice, screen capture, the export folder.
- The native Python packages (`pydantic-core`, `cryptography`, `numpy`, …) come from Flet's package index
  (`pypi.flet.dev`): neither PyPI nor Chaquopy has them for Python 3.14 on Android. Their C++ runtime
  (`libc++_shared.so`) is loaded at start by `android_boot.py`.
- Other apps on the phone can reach `127.0.0.1` too, so the app starts the backend with a random access token
  (`GUPPI_ACCESS_TOKEN`); only its own WebView and widgets carry it.

## Your data

- Everything is local: one SQLite file, models on your machine, the web UI answers only on `127.0.0.1`.
- **Off until you set it up:** mail sync, calendar subscription, Jira/Confluence, the cloud model (OpenRouter).
- **Search by meaning:** the embedding model runs on your machine; no question and no entry leaves it.
- **Holidays:** public holidays are computed on your machine. Once you choose a state (Settings → Data → Calendar), the
  school holidays are fetched from [openholidaysapi.org](https://openholidaysapi.org) — only the state and the year
  leave the machine — and kept in `school_holidays.json` in the data folder.
- **On by default:** automatic research — when a capture asks for facts the app cannot know, a short search query (never
  your sentence) goes to DuckDuckGo. Switch it off under Settings → AI models & inference → Research.

## More

- **MCP server** for other AI tools: [`mcp/`](mcp/README.md)
- **Development:** `make test` (Python + frontend tests), `make migrate`, `make build-webui`. The web UI is Vue 3 in
  `webui/`, the API is FastAPI in `guppi/`.

## License

GUPPI is released under the **Functional Source License, Version 1.1, ALv2 Future License** (`FSL-1.1-ALv2`).
The full text is in [`LICENSE`](LICENSE). In short:

- **Free to use** — for yourself, inside your team or company, for non-commercial education and research, and in
  professional services around it. You may copy, modify and redistribute it for those purposes.
- **Not allowed** is offering GUPPI — or something that substitutes for it or basically does the same — to others as
  a commercial product or service. That is a *Competing Use* and needs a separate agreement.
- **Two years after release**, each version becomes available under the **Apache License 2.0**.

### Commercial use and partnership

I want GUPPI to be used widely, so personal and internal use is free. If you want to build a **commercial product or
service** on top of it, that is fine too — please just get in touch first so we can agree and I can be part of it,
rather than see the work copied and sold:

- open an issue, or
- reach the maintainer at [@TrainToNowhere](https://github.com/TrainToNowhere).

Contributions are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md).
