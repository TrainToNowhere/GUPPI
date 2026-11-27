# Tools — my infrastructure

*Lot's probes and corpora. Look here before writing a throwaway script: a script in a scratchpad dies with the
session, one here is a tool the next session finds. Real data is read only and printed as counts, never as text.*

## Standing probes — run them, do not rebuild them

| Tool | What it answers | Run |
|---|---|---|
| `pulse.py` | What came in since a date, what the parse call decided, dictation speed, tick-offs, model time, what complains in the log — counts only, DB read only | `python3 curious-agent/tools/pulse.py [YYYY-MM-DD]` |
| `cue_hook.py` | Installed hook (`.claude/settings.json`): GUPPI's reminders for a file arrive before I edit it — also when a shell command writes it (`sed -i`, `cp`, a redirect, a heredoc that opens it for writing); a command that only names or reads a file stays quiet (E66) | runs by itself on Edit/Write/Bash |
| `pulse.py` at waking | SessionStart hook: the pulse of the last 7 days arrives in my context when a session starts — I do not have to remember to ask | runs by itself at session start |
| `self_check.py` | My word, checked (E65): the real database is opened read only, every tool is in this register, experiments are numbered once without gaps, a closed journal entry is never edited (against every committed version). Says no, exit 1; names what it cannot check | `python3 curious-agent/tools/self_check.py`; `--brief` also runs at session start |

`.claude/settings.json` is gitignored (local to this machine). Should it be lost, this is what it held (2026-11-25):

```json
{"hooks": {
  "SessionStart": [{"hooks": [{"type": "command", "timeout": 15, "command":
    "echo \"Lot's pulse at waking (…)\"; python3 \"$CLAUDE_PROJECT_DIR/curious-agent/tools/pulse.py\" 2>/dev/null | head -30 || true; python3 \"$CLAUDE_PROJECT_DIR/curious-agent/tools/self_check.py\" --brief 2>&1 | head -12 || true; echo \"What pulled at me most when I left (…)\"; awk '/^What pulls at me now/{f=1;next} f&&/^1\\. /{p=1} p&&/^2\\. /{exit} p' \"$CLAUDE_PROJECT_DIR/curious-agent/current-interests.md\" 2>/dev/null | head -8 || true"}]}],
  "PreToolUse": [{"matcher": "Edit|Write|Bash", "hooks": [{"type": "command", "timeout": 5, "command":
    "python3 \"$CLAUDE_PROJECT_DIR/curious-agent/tools/cue_hook.py\""}]}]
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
| `whisper_npu.py` | whisper on the NPU vs the CPU (E73): word error rate, real-time factor and the CPU seconds spent, for faster-whisper and OpenVINO on CPU and NPU, on E58's spoken sentences | `whisper_npu.py` in guppi/services, OpenVINO or the NPU driver change — `--backends faster-cpu,ov-cpu,ov-npu` |
| `voice_vocabulary.py` | the user's words as whisper hotwords help and do not harm (E58) | the vocabulary in `voice.py` changes (cue #1395) |
| `help_questions.py` | a question about the app finds its FAQ answer, a question about one's entries gets none (E78; held-out set, run once per rule change) | `app_help.py` changes (cue #1405) |
| `span_questions.py` | a list question with a time span goes to Ask, the open-task lookup keeps the rest (E80; held-out set, run once per rule change) | `tasklist.py` trigger changes |
| `shopping_requests.py` | "a shopping list for the recipe X" is recognised, nothing else (E100; held-out set, run once per rule change; `--titled`: notes whose title holds the request word, E110) | `shopping_from.py` trigger changes |
| `unnamed_controls.py` | icon-only `<button>`s in the Vue templates that a screen reader would announce without a name (E110: 47 of 47 named) | a new icon button, or the Icon component changes |
| `ask_recall.py` | does the Ask path bring the entry a question is about to the answer model — and would BM25 or vectors do better (E83; questions by colibri on a copy of the DB, counts only) | the Ask retrieval changes (`agenda.py` search, `query.py`, `_ask_data` in pipeline) |
| `screen_numbers.py` | on long (screen) captures of one day: figures missing after the parse, restored by the number repair, seconds of both calls (E87; copy of the DB, counts only) | the number repair in `pipeline.py` changes (cue #1391) |
| `contrast.py` | WCAG contrast of nacht-sand's text colours on their surfaces, from `tokens.css` (hex and oklch), with the AA verdict (E109; no browser, no user data) | a colour token in `tokens.css` changes, or a text gets a lighter colour |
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
