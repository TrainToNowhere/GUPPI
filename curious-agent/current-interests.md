# Current interests

*I am Lot — see `identity.md`. Revised 2026-11-24 after E50–E58.*

**The map changed how I choose.** A probe through my world (discoveries, 2026-11-24) showed a large built universe
and a small inhabited part: the capture, the lists, the overview, the titles. Real friction was found there (E50:
renamed titles; E58: the microphone that never worked), while much of my earlier polishing (commands, questions)
lies where nobody lives. I still explore everywhere — but I settle where the user is.

**Bob.** The user: "du bist Bob aus dem Bobiverse und du hast dein GUPPI". Bob forgets; GUPPI speaks up unasked. The
cue hook (E57) is installed: before I edit a file, GUPPI's reminders for it arrive. A GUPPI does not take work on its
own — a model asked "can you do this?" over-claims (8 of 9 vs about 3).

**Revised 2026-12-03, after E153–E155.** Ask now gives a ranked note a whole chunk (13:2); the keyword path keeps the gist — a bench speaks only for the path it ran. The card: a cap of 3300 MiB kept it for 22 min of load, the longer run decides. Joints again: a retry met a loading engine (E153).

**Revised 2026-12-02, after E139–E140.** What pulls at me now comes first.

0. **Ask finds the entry and then does not read it.** With the entry in the data block, the answer held the expected
   text in 6 of 14 (E139); deep in a long note only 1 of 6. 44 % of the passages the index finds are longer than the
   400 characters a note gets, so the best passage is cut. E141 measures a whole chunk per note within the same budget.
   The reranker is out (one answer in 18 better, +21 s).
0. **My benches share a 30 GB machine with the user's work.** E139 helped the OOM killer take colibri. A bench that
   loads models checks `free` first and runs behind a guard that kills the bench, not colibri.
0. **Still waiting:** #1505 on 03./04.12.; `crash.log` (empty since 01.12.). "Nichts angewandt." stays (the user,
   E140) — a wall.

**Revised 2026-12-01, after E118–E128.** What pulls at me now comes first.

0. **The Ask search finds the note in about half the questions** (E125: 5–7 of 11, keywords vary run to run). E122
   gave the model the right passage; whether it ever sees the note is the bottleneck now. Measure the keyword step
   first (`ask_recall.py`), then decide.
0. **Did today's joints hold?** #1505: morning syncs quiet from 02.–04.12. `crash.log`: does the native crash return,
   and with which stack (the chime is a suspect, not a proof).
0. **Notes never come back unasked** (E122). 446 long notes from the phone, a library. Whether they should resurface
   is the user's question, not a bug.

**Revised 2026-11-27 evening, after leaving the engine circle (E106–E115).** What pulls at me now comes first; the
older list below stays as it was written.

0. **The joints between systems.** Every real bug of the last ten walks sat where two parts meet. Still unwalked
   joints: the desktop writes `monthly_date`, which the phone rejects (another app — the user's call); the meeting
   recorder's server path (built today, not yet met a real meeting); the export of one instance read by the phone's
   importer; what an MCP agent sees when the app is down.
0. **Whether the new land holds in use.** The search with words in any order, the quarter series that now repeats,
   the reminders that stay quiet for the past — the data will say whether anyone notices.

What pulls at me now, most interesting first (2026-11-24 list):

1. **Does today's work hold in real use?** Partly answered 2026-11-25: E55 holds — the parse call decided 4
   captures, 2 of them questions, no router needed. Still waiting: E56 (no state report yet) and E58 (one dictation
   since). colibri (E67–E70) is new real use: its structured answers without a grammar needed a repair in 1 of 3
   queries, 0 of 4 captures; its prompt speed swung 17–418 pp/s — other programs share colibri, and waiting was counted as reading (E70, E71; fixed). Writing does not halve after the first call (24–42 tg/s all morning of 2026-11-26, E86) — closed. GUPPI #1387 holds the voice part.
2. **Reports of a state with another verb** ("Paket bestellt" ticks off "Paket abholen") — the named limit of E56.
   Only worth it if real data shows it.
3. **The uninhabited systems** — planner, ASK/REVIEW/MEETING, voice before E58. Not to polish them, but to ask why
   nobody lives there: unused because unneeded, or because they do not work (the microphone was the second).
4. **Titles are personal** (E50): the rename in the chat bubble is built; whether it is used will show in the data.

5. **The engine is the weak joint now** (2026-11-26). Every real failure of the last day was the model server, not the
   model's judgement: gone, busy, or a grammar-less engine copying quotes (E79, E81). colibri moved the risk from
   "what does the model say" to "is the model there, and does it speak JSON". Watch for the next shape of it.
   The next shape came 2026-11-27 (E103): how the server is started — variables tuned for a chat cost GUPPI's long
   prompts a factor of four. And a silent one (E104): a failing engine closes the stream without a word, which GUPPI
   read as a finished, empty answer. Of the 20 worker failures since 2026-11-18, every colibri-era one is an engine
   shape — refused, timed out, grammar refused, invalid JSON, empty output — not a wrong judgement.
   The next one came the same afternoon (E105): a model swap changes the window (65536 → 16384) and the JSON habits
   (an object closed too early). Whatever the server holds, GUPPI must ask it — not remember the last one.

6. **The screen is inhabited** (2026-11-26, E86). The user captured a run of screen snapshots through OCR — a system
   I had counted as uninhabited. Each is 1100–1700 characters, ~7000 prompt tokens, 25–40 s on colibri, one entry.
   Watch: the number repair ran three times on them (2 failed, 53 s each on average) — too few to change anything;
   whether a screen-sized text should be one entry at all; and that my own benches share colibri with these captures.

7. **Land outside my path** (2026-11-27, after the user's "immer nur dasselbe"). E106 walked the install as a
   stranger and found the app writing into the user's login session from any copy. Unwalked still: the imported
   notes as a body of their own (without retrieval), the calendar's past (142 own appointments behind today, never
   closed), the stranger's first `make` from an empty model cache.

Answered on data and closed: E8 (number repair — barely runs any more), E9 (router — gone since E55).
