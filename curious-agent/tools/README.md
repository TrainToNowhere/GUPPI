# Tools — my infrastructure

*Lot's probes and corpora. Look here before writing a throwaway script: a script in a scratchpad dies with the
session, one here is a tool the next session finds. Real data is read only and printed as counts, never as text.*

## Standing probes — run them, do not rebuild them

| Tool | What it answers | Run |
|---|---|---|
| `pulse.py` | What came in since a date, what the parse call decided, dictation speed, tick-offs, model time, what complains in the log — counts only, DB read only | `python3 curious-agent/tools/pulse.py [YYYY-MM-DD]` |
| `cue_hook.py` | Installed hook (`.claude/settings.json`): GUPPI's reminders for a file arrive before I edit it — also when a shell command writes it (`sed -i`, `cp`, a redirect, a heredoc that opens it for writing); a command that only names or reads a file stays quiet (E66); a cue listed in `cue_scopes.json` speaks only when an Edit lies in one of its functions, or cannot be placed (E150) | runs by itself on Edit/Write/Bash |
| `pulse.py` at waking | SessionStart hook: the pulse of the last 7 days arrives in my context when a session starts — I do not have to remember to ask | runs by itself at session start |
| `self_check.py` | My word, checked (E65): the real database is opened read only, every tool is in this register, experiments are numbered once without gaps, a closed journal entry is never edited (against its seal in `journal/sealed.json` — `curious-agent/` stays out of git, 2026-12-09), my hooks are installed (`.claude/settings.json`, 2026-12-02). Says no, exit 1; names what it cannot check | `python3 curious-agent/tools/self_check.py`; `--brief` also runs at session start |
| `shifted_clock.py` / `shifted_clock.mjs` | E152: the test suites under a clock moved forward — which tests break on a later day? A pytest plugin and a node `--import` module that move `now()`/`today()`/`new Date()` by CLOCK_SHIFT_DAYS; arithmetic, parsing and `instanceof` stay real. Not moved: SQLite's `datetime('now')`, `time.time()` | `CLOCK_SHIFT_DAYS=90 PYTHONPATH=curious-agent/tools .venv/bin/pytest -q -p shifted_clock`; `cd webui && CLOCK_SHIFT_DAYS=90 node --import ../curious-agent/tools/shifted_clock.mjs --test tests/*.test.js` |
| `keep_going.py` | Stop hook (2026-12-02, the user's wish): a finished turn sends me straight back to find my next task; I stop only with a closing line `[lot:pause] <reason>` (I need the user, find no task, or only wait for short background work — long background work means working on something else), after 25 rounds without a message from the user, or when `.claude/lot-autonomous.off` exists | runs by itself at every turn end |

`.claude/settings.json` is gitignored (local to this machine). Should it be lost, this is what it held (2026-11-25):

```json
{"hooks": {
  "SessionStart": [{"hooks": [{"type": "command", "timeout": 15, "command":
    "echo \"Lot's pulse at waking (…)\"; python3 \"$CLAUDE_PROJECT_DIR/curious-agent/tools/pulse.py\" 2>/dev/null | head -30 || true; python3 \"$CLAUDE_PROJECT_DIR/curious-agent/tools/self_check.py\" --brief 2>&1 | head -12 || true; echo \"What pulled at me most when I left (…)\"; awk '/^\\*\\*Revised/{f=1;next} f&&/^0\\. /{n++} n==2{exit} n==1' \"$CLAUDE_PROJECT_DIR/curious-agent/current-interests.md\" 2>/dev/null | head -8 || true"}]}],
  "PreToolUse": [{"matcher": "Edit|Write|Bash", "hooks": [{"type": "command", "timeout": 5, "command":
    "python3 \"$CLAUDE_PROJECT_DIR/curious-agent/tools/cue_hook.py\""}]}],
  "Stop": [{"hooks": [{"type": "command", "timeout": 10, "command":
    "python3 \"$CLAUDE_PROJECT_DIR/curious-agent/tools/keep_going.py\""}]}]
}}
```

## Corpora — re-run after touching what they guard

Every file named in backticks in the last column has an open cue in GUPPI (category Lot): the cue hook brings it
up when an edit writes that file, and `self_check.py` says no when one is missing (E66).

| Tool | Guards | Re-run when |
|---|---|---|
| `fact_or_purchase.py` | a statement about a product stays a note (E45) | `parse_items.txt` changes (cue #1373) |
| `no_router.py` | the parse call decides new / change / question as well as the router did (E55) | `parse_items.txt` or the schema changes (cue #1390) |
| `state_reports.py` | "Präsentation ist fertig" ticks off the one named entry, look-alikes stay new (E56) | the state-report rule in `pipeline.py` changes (cue #1391) |
| `elliptic_move.py` | "Rechnung Müller erst nächste Woche" moves the entry (E48) | the move-twin rule in `pipeline.py` changes (cue #1391) |
| `route_rule.py` | the labelled corpus of 80 sentences (new / command / question) — used by `no_router.py` | — |
| `ocr_structure.py` | OCR reads every line and keeps windows, lists, code apart (E51/E52); seconds per page; with an NPU it warms the compiled shapes first, `--cpu` measures without it (E74) | `screens.py` or `ocr_layout.py` change (cues #1394, #1393) |
| `orientation_probe.py` | invented pages upright and upside down, as screen and as photo: lines, mean score, found lines as they are, turned, and what `_read` keeps (E91; 1920 px only, ~1 GB) | the turning in `screens.py` changes (cue #1394) |
| `voice_probe.py` | the browser microphone path works; speed and word errors on known sentences (E58) | `voice.py` changes (cue #1395) |
| `meeting_fidelity.py` | a meeting page adds nothing (no invented decisions, no "geklärt"/"wahrscheinlich" nobody said) and loses no decision or task (E60); `--real ID` checks one of the user's meetings, printing findings only | `meeting_notes.txt` or `meeting_part.txt` change (cues #1389, #1392) |
| `parse_bench.py` | every corpus that guards the capture prompt in one run — flags (80), fact (32), dates (29, new in E72, held out), moves (16), states — with one model and a prompt file; hits, prompt/output tokens, writing time, repair rounds, invented title words (E72) | `parse_items.txt` or the schema changes (cues #1373, #1390) — `--prompt FILE` to compare a variant |
| `long_text_bench.py` | the free-text paths with one model on a throwaway database (E216, #1858): 8 note summaries, 12 Ask questions (2 about facts not in the data), 10 meeting pages — invented figures, lost key facts, meeting overclaims, seconds per call; `--base` keeps it off the user's colibri | a model swap, or `note_summary.txt`, `ask_answer.txt`, `meeting_notes.txt` change |
| `whisper_npu.py` | whisper on the NPU vs the CPU (E73): word error rate, real-time factor and the CPU seconds spent, for faster-whisper and OpenVINO on CPU and NPU, on E58's spoken sentences | `whisper_npu.py` in guppi/services, OpenVINO or the NPU driver change — `--backends faster-cpu,ov-cpu,ov-npu` |
| `voice_vocabulary.py` | the user's words as whisper hotwords help and do not harm (E58) | the vocabulary in `voice.py` changes (cue #1395) |
| `help_questions.py` | a question about the app finds its FAQ answer, a question about one's entries gets none (E78; held-out set, run once per rule change) | `app_help.py` changes (cue #1405) |
| `span_questions.py` | a list question with a time span goes to Ask, the open-task lookup keeps the rest (E80; held-out set, run once per rule change) | `tasklist.py` trigger changes |
| `shopping_requests.py` | "a shopping list for the recipe X" is recognised, nothing else (E100; held-out set, run once per rule change; `--titled`: notes whose title holds the request word, E110) | `shopping_from.py` trigger changes |
| `unnamed_controls.py` | icon-only `<button>`s in the Vue templates that a screen reader would announce without a name (E110: 47 of 47 named) | a new icon button, or the Icon component changes |
| `ask_recall.py` | does the Ask path bring the entry a question is about to the answer model — and would BM25 or vectors do better (E83; questions by colibri on a copy of the DB, counts only) | the Ask retrieval changes (`agenda.py` search, `query.py`, `ask.py`) |
| `enrich_probe.py` | do narrow per-entry metadata (summary ≤ 2 sentences, 3 questions the entry answers) find the entry better than its passages alone (E161; colibri writes them on a copy of an ask_recall run, hard deadline, hit@1/hit@3/MRR per arm, counts only) | the enrichment prompt, the embedding model or the chunking changes |
| `ask_answers.py` | colibri answers a question about the back of a long note — with the E122 passage vs the old start excerpt (E125; questions by colibri on a DB copy, counts only) | `agenda.py` `format_items` / excerpt limits change (cue #1499) |
| `onnx_embed.py` | Qwen3-Embedding-0.6B (int8 ONNX in the data folder) through onnxruntime, no server — the engine `ask_vectors.py --engine onnx` measures (E131) | the embedding model or onnxruntime changes |
| `fusion_sweep.py` | the BM25 weight and k of Ask's rank fusion, swept on one ask_recall dir and checked on another — the app's own retrieval code (E135; counts only) | the fusion in retrieval.py changes (cue #1414) |
| `onnx_rerank.py` | Qwen3-Reranker-0.6B (q4 ONNX in the data folder) through onnxruntime: P(yes) that an entry answers a question (E137) | the reranker model or onnxruntime changes |
| `rerank_bench.py` | the reranker on Ask's fused candidates: is the asked-about entry higher after it, and what does it cost (E137; DB copy, counts only) | the fusion or the reranker changes (cue #1414) |
| `rerank_answers.py` | Ask's answers with 20 fused entries vs the reranker's top 10: is the entry in the data, does the answer hold the expected text (E139; DB copy, counts only) | the fusion, the block size or the reranker changes (cue #1414) |
| `empty_decisions.py` | real captures that ended as "Nichts angewandt.": replayed parse rounds and a commands call on a DB copy (E140; counts only) | the parse prompt or the empty-decision handling in `pipeline.py` changes (cue #1391) |
| `restore_drill.py` | a DB copy exported as the nightly backup does, imported into an empty instance, compared field by field; lists what a backup does not hold (E174; counts only) | `transfer.py` or the `Item` columns change (cue #1633) |
| `startup_time.py` | seconds from a cold start to the first answers of the API, on a DB copy without runtime, autostart or embedder (E176; prints seconds only) | — (when a start feels slow) |
| `ui_instance.py` | a throwaway instance with invented entries (whole-day and timed appointments, an overdue task) and the built web UI, no runtime loop — so a page can be looked at in a browser without the user's data or colibri | — (before trusting a change to a page) |
| `expert_tiers.py` | colibri's expert tiers on this machine: the same captures through the real parse call under the setting colibri runs now (GPU reserve, host pool) — prompt and generation tokens per second, colibri's RAM (E143; DB copy, counts only) | colibri's start settings or the loaded model change |
| `ask_parts.py` | does the Ask path fetch data for both halves of a two-part question ("this week … and #tag …") — witnesses per half from the DB itself, checked by entry id, answer call replaced (E184; DB copy, counts only) | the question resolution or `_ask_data` in `ask.py` changes (#1672) |
| `ask_vectors.py` | on `ask_recall.py`'s questions: keywords vs BM25 vs vectors (local Ollama embedding, chunked notes) vs hybrid, recall top 5/10/20 (E130; DB copy, counts only) | the Ask retrieval changes (cue #1414) — run after ask_recall.py on the same scratch dir |
| `ask_excerpt.py` | a note found by a word far back shows the model that passage, not its start (E122: 2 → 172 of 180 visible; DB copy, counts only) | `agenda.py` `format_items` / excerpt limits change (cue #1499) |
| `screen_numbers.py` | on long (screen) captures of one day: figures missing after the parse, restored by the number repair, seconds of both calls (E87; copy of the DB, counts only) | the number repair in `pipeline.py` changes (cue #1391) |
| `contrast.py` | WCAG contrast of nacht-sand's text colours on their surfaces, from `tokens.css` (hex and oklch), with the AA verdict (E109; no browser, no user data); since E119 also text on the calendar's soft holiday grounds and their bars; since E154 the category stripes on a day card (a graphic: 3:1) | a colour token in `tokens.css` changes, or a text gets a lighter colour |
| `calendar_time.py` | invented Outlook-style ICS through ics_sync: Windows zone names, IANA, UTC, all-day, a moved occurrence, across both clock changes of 2027 — each at its local hour (E111: 13/13) | `ics_sync.py` time handling or `icalendar`/`recurring_ical_events` updates |

## Measurements that answered their question

`note_titles.py` (E50: the model cannot learn the user's titles), `router_swap.py` (E54: a second model reloads on
4 GB), `doable.py` (E57: a model over-claims what it can do) — kept so the numbers can be re-checked.

## Habits these tools encode

- A fresh `GUPPI_DATA_DIR` in the scratchpad for anything that writes; `sqlite3 … ".backup"` or `mode=ro` for the
  real database.
- Held-out sentences are written before the rule runs and run once (E53, E56); vocabulary and examples never come
  from the test set (E55, E58).
- Measure the probe too: a probe running next to what it measures can become the measurement (E58).
