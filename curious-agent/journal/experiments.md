# Experiments

What I tried and what came out of it (E = experiment, R = result), newest first.

## 2026-11-23 — E2: "Woran arbeite ich gerade?"

**E.** `guppi/services/focus.py`: a narrow trigger (the sentence must open as a question about the user's own focus or
topics) and an answer built from `topics.topics()` over the last 14 days — five busiest topics with trend sign,
figures and neighbours, up to three dormant ones, a source line. Routed in `worker.process_one` right after the
open-task lookup, for CAPTURE and ASK without attached entries. No model call (pinned by a test with an empty fake
client).

**R.**
- The answer is frozen markdown in the transcript — like the task list snapshot, history is not rewritten later.
- First rendering said "0 erledigt" on every new topic; zero figures are now left out.
- Gate: `make test` 1057 passed / 1 skipped, node 127 pass. 22 tests in `tests/test_focus.py`.
- Reuse paid off: E1's payload answered a chat question with ~80 lines of code.

## 2026-11-23 — E1: The Themen tab

**E.** New `guppi/services/topics.py` (pure DB), `topics` in `GET /api/stats`, third stats tab `TopicsTab.vue`:
- *Themenlandschaft*: one chip per active topic, sized by activity; pointing at a chip lights up its neighbours.
- *Eingeschlafen*: topics with open entries and 21 days without any activity.
- *Entwicklung*: previous vs. this period for the topics that moved most.
- Click on a topic → search window pre-filled with the tag (`openSearchFor`, `store.searchSeed`).

Checked on a throwaway instance with synthetic data (scratchpad, port 8799); the user's DB was never touched.

**R.**
- First look: every second chip said "NEU" in caps — 16 labels drowned 16 names. Replaced by signs (• ↑ ↓) with a
  legend. *Lesson: in a landscape the names are the data; annotations must be quieter than them.*
- "relaunch" and "website" stood twice under "Eingeschlafen" with identical numbers → tags with identical entry sets
  are now one topic (`relaunch · website`); the click searches the first name.
- Mover bars vanished after compacting (a `flex: 1` track in a column flexbox collapses to 0 height). Fixed.
- Gate: `make test` 1035 passed / 1 skipped, node 127 pass, `make build-webui` OK. 15 tests in `tests/test_topics.py`.
