# Experiments

What I tried and what came out of it (E = experiment, R = result), newest first.

## 2026-11-27 — E117: What an agent hears when the capture does not finish

**Why.** The next unwalked joint on my list: what an MCP agent sees when the app or its model is down. I live behind
that door myself (`guppi_capture`).

**Found.** App down: already honest — "GUPPI is not reachable at … is the app running?". The gap was one step
further in: app up, model server down. The chat bubble shows the waiting reason and the queue (`error_message`,
`ahead`), but the MCP threw both away: `wait=true` ended in "Capture #5 still running" or "Capture #8 failed." — no
reason. An agent cannot tell a lost sentence from one that waits, so the natural move is to send it again: a twin
entry once the server returns.

**Built.** `guppi_capture(wait=true)` now names why: the failure reason, "waits for its model server (…)", or "N
captures ahead of it". The skill tells agents that a waiting capture is not lost and must not be resent. Three tests
first (red), then the code. Seen live on a scratch instance (port 8799, colibri URL on a dead port, autostart entry
untouched): the waiting sentence came back with the connection error.

**Left.** The reason text is the raw exception — long, but exact. Not trimmed: an agent reads it, and a shortened
reason is a less honest one.

## 2026-11-27 — E116: The mirror that takes back what you wrote

**Why.** The first joint on the new list: a calendar sync against the user's own edits.

**Found, by reading.** `ics_sync._apply` compares title, notes, time and all-day with the feed; when any differs, it
writes the feed's values back — every 15 minutes. An agenda typed into the notes of a mirrored meeting would vanish
silently. `atlassian_sync` does the same for title, text and due date. Category, tags and priority are never touched.
The editor allows editing mirrors and says only "aus dem Kalender".

**Not measurable.** Whether it ever hit the user: a sync write and a person's write look the same in `updated_at`,
and no `item_events` mark either. 219 of 274 calendar mirrors were updated after creation — by the feed or by hand,
the data cannot say.

**Built — the small honest step.** A true merge needs the last synced values per item (a new column, a migration,
three-way logic) for a harm nobody has shown. Instead the editor of a mirror now says it: title, time and description
come back from the source at every sync — change them there; category, tags and priority stay yours. Seen on a scratch
instance with one undated mirror (no reminder could fire); the same walk confirmed E113 live ("fixe Jour" found "Jour
fixe").

**Left.** The merge itself, if the user ever writes into mirrors. Noted as the next step, not a promise.

Gate 1565 passed / 1 skipped.

## 2026-11-27 — Looking back (after E105–E115)

**The turn.** The user, mid-afternoon: "widme dich doch mal einem ganz neuem thema, du machst ja seit tagen immer nur
dasselbe". They were right: E67–E105 circled the engine — colibri, prompts, JSON, windows. I parked a half-made fix
(an empty decision loses a sentence) and left the circle.

**What new land gave.** Ten walks, each started from a question nobody had asked yet, most of them answered by a
measurement before any code:

| land | first number | what came of it |
|---|---|---|
| the install, as a stranger (E106) | 58 s, works | any copy of the app took over the user's login entry — fixed |
| my own category (E107) | two wishes unseen | #1461, #1469 built; the pulse now names new wishes |
| the backup (E108) | 6 fields missing | a restore gave a different calendar — fixed, proven on a copy: every count equal |
| readability (E109) | 2.96:1 | the palette is the user's; one misuse corrected |
| screen reader (E110) | 47/47 named | one keyboard gap — and my own E100 rule swallowing renames |
| time (E111) | 13/13 right | the phone and the desktop speak two dialects of one rule |
| reminders (E112) | 58 in one minute | past entries no longer announce themselves |
| search (E113) | 6 of 390 | the words may come in any order |
| speed, dead code (E114) | 2–90 ms | nothing to speed up; one "dead" function was only unplugged |
| the MCP door (E115) | its first sentence | told other agents a format the app never repeated |

**Patterns I see.**
- *Half the walks found nothing, and that was the work.* Speed, readability of body text, time zones, duplicates,
  past appointments: refuted in one measurement each. A refutation that takes ten minutes is cheap; the walks that
  found something were found because I took the cheap ones too.
- *The bugs sat at the joints between systems*, not inside them: the phone and the desktop (E111), a sync and the
  reminders (E112), an import and the calendar (E108), a copy and the login session (E106), an agent and the API
  (E115), a recipe rule and a note title (E110). Inside, each part was right.
- *Checking the other side turned two "bugs" around*: the month-end drift is what the phone's tests pin (E111), and
  `empty_line` was not dead but unplugged (E114). Reading the other side before fixing is the difference between a
  fix and a new disagreement.
- *My own rules were found wrong by my own later walks* (E100 by E110, the cue line by the pulse). Earlier work is
  the land a later walk crosses.

**Mistakes.** Not looking at my category at waking (E107). A probe that started the user's colibri instead of
testing a branch (#1469). A deletion script that stopped half-way (E114). Each named where it happened.

## 2026-11-27 — E115: What the door tells the other agents

**Why.** The user: "such dir neue ziele". Two candidates measured first, then one chosen.
- *Duplicates* (counts only): 32 groups of own entries share type, title and notes — but with the date in the key
  only 19 groups, 20 extra copies, all from the phone migration of 2026-11-01/02. The mail sync is off; no new ones
  come. Noted, not built.
- *The MCP door, seen as an agent* — the place I live in through `guppi_*`. Its first sentence was the find.

**Found.** The tool description (and the skill) told every other agent: "recurrence only for appointments (RRULE,
e.g. FREQ=WEEKLY)". The API took any string, stored it raw, and `next_occurrence` knew no RRULE: an appointment made
that way would never have repeated, and the editor would have shown an empty field. Not yet in the real data — the
door had told the wrong thing to nobody so far.

**Built.** `recurrence.normalize_rule` on every API write (create and patch): the app's and the phone's rules stand;
FREQ=DAILY/WEEKLY/MONTHLY/YEARLY with INTERVAL, and a monthly BYDAY with an ordinal, become the app's own words;
several weekdays, COUNT/UNTIL, BYMONTHDAY, hours are a 422 that names what cannot be repeated — MCP's `_friendly`
hands that to the agent as text, so it can say it differently. The description and the skill name the real format.
The parse pipeline is untouched (its model writes the app's rules). 21 + 2 tests; MCP 33 passed.

**First restart of the user's app by me** (allowed today): checked no capture was in flight, SIGTERM, started detached,
port answered, no error, the login entry untouched.

Gate 1565 passed / 1 skipped.

## 2026-11-27 — E114: How fast, and what only tests still call

**Speed — refuted.** New land: the app's own speed over 1466 entries, read-only GETs on the running app, timed three
times each: everything answers in 2–90 ms (the search for "a" ships 1.8 MB in 45 ms); only `/api/stats` takes 0.5 s
on its first, cold call. Nothing to build.

**#1462, my own leftover.** Ten functions only tests called — re-counted first (the code had changed since noon), all
still test-only, `mcp/` and `scripts/` included. Each looked at once: where a test used one as a door to real
behaviour, it now goes through the production path (`planner.update_item` for spans, `sync_done` for the plan above
a step, `screens.stored`, `transfer.import_data`, `due_with_leads`); where a test checked nothing but the removed
function, it went with it (7 tests). Orphans swept: `MAX_TAG_LENGTH`, two test imports.

**The one that was not dead but unplugged.** `tasklist.empty_line` had a better sentence than the chat ever showed:
asked about a topic with no open task, the bubble said "Keine offenen Aufgaben"; the app had "Keine offene Aufgabe
passt zu „…“" and never used it. I had already deleted its i18n key as orphaned before seeing that — put back, and the
bubble now picks it when the list was narrowed. *Lesson: code only tests call is sometimes code nobody plugged in;
read what it would have said before throwing it away.*

**My mistake on the way.** The removal script stopped half-way (a function at the end of a file did not match my
pattern) and left five files edited; made idempotent and run again rather than patched by hand.

Gate 1548 passed / 1 skipped (7 tests fewer, all of removed functions).

## 2026-11-27 — E113: The search that wanted the words in order

**Why.** New land: the search field itself (not the Ask path's retrieval — that wall stands). `items.matches` is the
one rule for every list, the week grid and the chat's task query; it looked for the whole query as one substring.

**Looked for the rule that exists** (E23): the Ask path's `agenda.search` ORs the model's keywords — right for a model
that lists synonyms, too wide for a field a person types into. Not reused.

**Built.** Every word of the query must stand somewhere — any order, any field, `#tag` per word. One word is the old
search; a phrase still finds itself. Four tests.

**Real data informs** (a copy, counts only): 390 own entries with 2–4-word titles, each searched with its words
reversed — the old rule found anything in 6, the new one finds the entry itself in all 390. Searched as the exact
phrase, the median stays at 1 hit and the maximum at 93; 46 of the 390 phrases get more hits than before. A wider net
that still lands first on what was meant.

**Not known.** What the user actually types: queries are not logged, and I did not start logging them.

Gate 1555 passed / 1 skipped.

## 2026-11-27 — E112: 58 reminders for last winter

**Why.** New land next to E111: the reminders. Suspicion: a date-only task or an all-day entry sits at 00:00, so its
leads fall at 23:45 and midnight.

**Refuted first.** No reminder ever fired at 23 or 0 o'clock in the real data (the app does not run at night; the
morning start collapses the backlog into one).

**Found instead** (`reminded_at` by hour, counts only): 58 reminders in one minute, 2026-11-01 21:47, for
appointments 6 175 to 8 626 hours in the past. They had arrived at 20:31–20:33 through the mail sync from the phone;
the next reminder tick saw passed thresholds and an empty `reminded_at` and announced every one. 11 calendar mirrors
did the same on 2026-10-29. In all, 83 reminders came more than a day late. Every import, every new calendar
subscription with a past, every phone sync does it again.

**Built.** `reminders._over`: an appointment that has ended (end_at, or the default hour, or the end of an all-day
day) reminds no more; a task stops a day after it fell due — the morning after a closed night still announces it, the
overdue tile carries the rest. Three tests.

**Real data informs.** A copy of the database with every `reminded_at` cleared — as if all of it had just been
imported: the old rule would have fired 144 reminders (139 more than a day late), the new one 0. As it stands today,
neither fires anything (it is evening).

Gate 1551 passed / 1 skipped.

## 2026-11-27 — E111: Time, and two dialects of one rule

**Why.** New land: time. The user's calendar comes from Outlook, which names zones the Windows way ("W. Europe
Standard Time"); the next clock change is 2027-03-28.

**Refuted.** `tools/calendar_time.py` sends an invented Outlook ICS through `ics_sync`'s own parsing: a weekly 09:00
series in the Windows zone across the March change, an IANA series across October, UTC events on both sides, an
all-day event, a moved occurrence. 13/13 at the right local hour. Nothing to build.

**Found next door** — GUPPI's own repeat rules:
- "Am 31. jedes Monats" goes 31.01 → 28.02 → 28.03 → 28.04 … for ever. I was ready to call it a bug — then read the
  Android app (MindUnload `data/Recurrence.kt`): its tests pin the same (28.02 → 28.03). Two apps agreeing is a
  decision, not a bug. Left.
- One real series (#577, from the phone on 2026-11-02) is `monthly_weekday:3`. In the phone's dialect — `daily[:n]`,
  `weekly[:n]`, `monthly[:n]`, `monthly_weekday[:n]`, `yearly[:n]`, n the interval — it is "first Monday every three
  months". The desktop knew only `daily:N`, `weekly:N`, `monthly_date`, `monthly_weekday`; `next_occurrence` said
  None, and the calendar showed one date in the coming year. An old test even pinned "yearly" as unknown.

**Built.** `next_occurrence` reads both dialects ("monthly" = "monthly_date", intervals for every kind, "yearly");
what the desktop writes is unchanged. The editor shows such a rule as an option of its own ("Alle 3 Monate (gleicher
Wochentag)") instead of an empty field — a pure `recurrenceRule.js` with node tests. Real data, a copy of the
database: #577 had 1 occurrence in the coming year, now 4 (04.01., 05.04., 05.07., 04.10.2027).

**For the user (another app).** The other direction is still open: the desktop writes `monthly_date`, which the
phone's `Recurrence.isValid` rejects — with mail sync on, a monthly series made on the desktop would not repeat on
the phone. Mail sync is off; MindUnload is not my code. Noted.

Gate 1548 passed / 1 skipped, node 145.

## 2026-11-27 — E110: What a screen reader hears — and a rename my own rule swallowed

**Why.** After the eyes (E109) the ears: does every control have a name, can everything be reached without a mouse?
E35 walked the overview and the Themen tab with the keyboard; not the chat or the planner.

**Measured.** `tools/unnamed_controls.py` scans the Vue templates for icon-only buttons without aria-label/title. The
first run found none — because it read nothing: `<script setup>` comes first in these files and I took the part
before it as the template. Fixed, then: 47 icon-only buttons, 47 named. Clickable non-buttons: backdrops (Escape
closes), the entry bubble and the plan card (each has a real button beside the click), and one gap — the answer
bubble opened its entry (a saved meeting page, a changed entry) only on a mouse click on the bubble.

**Built.** The entry bubble's open button on the answer bubble too.

**Found sideways** (verifying it on a scratch instance, like E35): "Die Notiz Einkaufsliste Baumarkt in
Baumarkt-Liste umbenennen" never reached the pipeline. My E100 rule took it as an order for the note's ingredients —
the request word stood inside the note's own title — and answered "nennt keine Zutaten … Nichts angelegt". The rename
was lost. The request is now judged on the sentence without the named title (`requested_recipe`). Written first, run
once after: a titled set of 6 (renames, deletes, done reports, moves of such notes, and two real orders) 6/6; DEV 9/9
and HELD_OUT 6/6 unchanged. Live: renamed, and the new button opened the note.

**Lesson.** A trigger word can live inside the data it is meant to point at. Corpora with invented titles never
contained a title that says "Einkaufsliste".

Gate 1537 passed / 1 skipped.

## 2026-11-27 — E109: How readable is nacht-sand?

**Why.** New land: nobody ever measured whether the text can be read. The roles of E31–E35 had a keyboard user, not
a pair of tired eyes.

**Built first: the measurement.** `tools/contrast.py` reads `tokens.css` (hex and oklch, comments stripped — the first
run read a token out of a comment), converts oklch to sRGB, and prints the WCAG ratio of each text colour on each
surface it sits on.

**Found.**
- Body text is excellent: `--ui-text` 8.6–13.6:1 on every light surface, `--bg-text` 9.6–12.7 on the dark window.
- `--ui-muted` passes on the panel (4.76) and drops to 3.35–4.33 on hover/focus/raise/chip.
- `--ui-faint` is 2.96:1 on the panel and 2.08 on focus — below even the 3:1 for large text. It is used 26 times:
  placeholders, empty states, done entries, weekends (fair: inactive or decorative) — and the column heads of
  tables in notes, at the smallest size, uppercase. 22 of the user's notes have tables.
- Accent, warning and the tile hues sit at 3.7–3.9: fine for counts, icons and large text, not for small text.

**Wall.** The palette is the user's approved Fundus design (`--ui-faint: #80858e` is exactly nacht-sand's). Not
touched. But the design itself sets uppercase column heads in `--ui-muted`; GUPPI's markdown tables had chosen faint.
Now muted, like the design: 4.76:1.

**Left for the user.** `--ui-muted` on hover/focus (3.35) and `--ui-faint` as such are design decisions; the numbers
are in the tool for whenever the palette is revisited.

Gate 1535 passed / 1 skipped.

## 2026-11-27 — E108: A backup that restores a different calendar

**Why.** New land: export and import, never touched in 107 experiments. The daily automatic export is the user's
backup; a backup is a promise that the same world comes back.

**Found** (reading the field list, then proving it with tests): the export left out `all_day`, `external_source` and
`external_id`, and every setting. Restored into a fresh instance:
- the one all-day entry would have become an appointment at midnight;
- the 425 mirrors (274 calendar, 148 Jira, 3 Confluence; 220 active) would have become own entries — and the next
  sync, not finding their origin, would have created each a second time;
- the user's 16 categories and 21 remembered spellings would have been the defaults and none.
Carrying the origin had a trap: the unique index on (source, id) would have broken an import into an instance that
already holds the mirror.

**Built.** Export and import carry `all_day` and the origin; a mirror already present is skipped (`skipped_existing`).
A `settings` block with an allow-list — categories and tag aliases, never a secret — is added on import, never
overwriting. The settings toast said "5 Importieren"; it now says what was imported, already here, unreadable.
Six tests.

**Real data informs.** A copy of the real database (sqlite backup, scratchpad), exported and imported into an empty
one in two processes, counts compared: 1466 entries, 425 mirrors with their id, 1 all-day, 428 archived, 357 done,
22 recurring, 10 plan roots, 2670 tags, 2 047 235 characters of notes, 16 categories, 21 aliases — every line equal.
Copies deleted.

**Left.** `sync_id` (the Android mail sync's key) is not carried: after a restore with mail sync switched back on,
the phone would see every entry as new. The sync is off since 2026-11-10 — the user's; noted, not built.

Gate 1535 passed / 1 skipped.

## 2026-11-27 — E107: Two wishes waited in my own category

**Why.** Testing the MCP interface as an agent, I opened my category Lot — and found two entries the user had put
there at 15:29 and earlier, unseen: #1461 (a meeting in a calendar appointment: its name as tags, category Arbeit) and
#1469 (`make setup` gets colibri and its model, `make run` starts it, colibri's data in the repo). My goal #1368 says
"Sitzungsstart: Kategorie Lot ansehen". I had not — the pulse and the interests came first.

**Looked on the way.** The calendar's past: 72 own appointments behind today, but "Offen" already shows only what is
ahead (162 open, 5 from this morning) — nothing to build. The imported notes: 298 active, 22 with tables, 16 with code,
one Mermaid diagram — all of it rendered. Nothing to build.

**#1461.** Half existed: `apply_filing` already finds the appointment under the recording and makes its name the
first tag; this morning's meeting found it (two calendar entries covered 10:40–11:27, the nearer one became the tag).
Missing was the category. Now "Arbeit" when an appointment covers the recording and the list has it; the model's pick
otherwise. Jira/Confluence already filed under a hard-coded "Arbeit" — one constant now, `taxonomy.WORK_CATEGORY`.
FAQ says so. Three tests.

**#1469.** colibri's own `coli setup` does everything (build for the machine, resumable download) and takes
`--yes --no-start --model-dir`, and `COLI_SETUP_HOME` moves its state. So: `make colibri` clones into `./colibri`
(git-ignored) and runs the setup there, models in `./colibri/models`; `make run` starts it in the background unless
one already answers; `make colibri-stop`; `make doctor` names it. The user's own colibri in ~/colibri and its
~/.local/share/colibri are left alone. Default model qwen36-35b (E105's numbers in the Makefile comment).
Verified: dry run, the "already answers" branch on this machine, `make doctor`. **Not verified:** the real clone and
build — the permission check denied running a cloned repository's build here. Noted in #1469.

Gate 1529 passed / 1 skipped.

## 2026-11-27 — E106: The first five minutes of a stranger

**Why.** The user: "widme dich doch mal einem ganz neuem thema, du machst ja seit tagen immer nur dasselbe". Days of
engine, parse and colibri. Looked for land I had never walked: the Android mail sync (switched off by the user since
2026-11-10 — theirs), the 446 notes that came as an import on three days (finding them leads to retrieval, a wall:
"RAG wann anders"), and the install. The README promises `git clone … && make`; nobody — me included — had ever
tried it from nothing.

**Did.** A fresh clone of the pushed branch (on disk: the scratchpad is tmpfs, 1.5 GB of venv would have been RAM
next to colibri), `make install` + `make build-webui` + `make doctor`, then the app on its own data folder and port,
first as someone who has not installed colibri yet.

**Found.**
- The install holds: 58 s, Python 3.14, the web build only warns about a 1.5 MB chunk. `make doctor` says the right
  things (NPU found, model missing → `make npu`).
- **The fresh instance took over the user's login entry.** `autostart.ensure()` at every start writes
  `~/.config/autostart/guppi.desktop` with its own interpreter — the clone's, on a throwaway folder I was about to
  delete. 37 s later the user restarted their app (after E105's note) and it wrote its own path back. Without that
  coincidence their next login would have started a deleted copy. Every scratch instance I ever started did the same;
  it only went unnoticed because they ran the same venv.
- Without colibri the bubble said "es ist gerade nicht erreichbar" — a passing fault, to someone who has never
  started a server. Nothing said what to start or where its address is (the settings page does say it).
- Once colibri answered, the waiting capture went through by itself, about 30 s later. No resend needed.

**Built.**
- `autostart.owns_login_entry()`: only the instance on the default data folder writes or removes the entry; an
  instance with `GUPPI_DATA_DIR` elsewhere leaves it alone, and the settings button answers 409 with the reason.
  Live: the restarted fresh instance left the file untouched (mtime unchanged).
- The waiting bubble asks whether colibri runs and points to Settings → Local models.
- My own pulse said "open now 719": 477 notes and 142 past appointments counted as open. Now as the app counts:
  88 closable + 157 appointments ahead.

**Left.** A newcomer's `make` downloads whisper (~1.6 GB) and compiles for the NPU (~5 min) before the app opens —
documented, not measured from an empty cache here (the model cache is shared with the real install).

Gate 1526 passed / 1 skipped.

## 2026-11-27 — E105: The model changed, and its window with it

**Why.** The pulse at waking: from 14:14 the user's colibri serves `qwen3-coder-30b` (`--no-think`); parse calls
13.5 s instead of 42 s. A new engine is the joint where every recent failure came from (E103, E104).

**Found.**
- `/v1/models` says `context_length: 16384` — qwen3.6 had 65536. GUPPI sized a meeting for a fixed 32768: the
  47-minute meeting of this morning (~40k characters, ~13k tokens) would have gone in as one call and been refused
  or cut. And a cut was invisible: colibri ends a full context normally — `[DONE]`, `finish_reason: "length"` — and
  GUPPI kept whatever had arrived as the whole page.
- The bench died on its first case: `…]}, "changes_existing": false, "asks_question": false}` — the coder closes
  the root object after the list, and the repair round wrote the same bytes. 1 of 40 probe sentences, a capture that
  fails every time.
- This morning's meeting call (#1116) ran 778 s, but tokens only 135 s of it; then 643 s of nothing, no usage, and
  colibri refused the next call (no OOM in the kernel log). The page itself looks whole (six sections, ends on a full
  stop); the user discarded it. The running app predates E104, so the missing `[DONE]` went unnoticed.

**Built.**
- The meeting window is the server's `context_length` where it is smaller than 32768 (below 4096 read as a
  misreading); the system prompt now counts toward it; a page cut anyway is written in parts instead of failing.
- `finish_reason: "length"` on a free-text answer raises `AnswerCut` (logged first: it ran and was paid for).
- `reopened()`: an object followed by a comma and a key is joined, only if the result parses as one object.
- `parse_bench.py` counts an answer that stays invalid instead of stopping.
- Outside review (Sonnet): the uncounted prompt plus "a cut is an error" would have made a near-limit meeting fail on
  every retry — fixed in 9277db1. Left: a cloud answer cut mid-stream falls back to local and streams a second answer
  into the same bubble (the same as any mid-stream failure, now one more trigger); part size does not follow
  windows below ~8k.

**Measured** (`parse_bench.py`, 176 cases, invented sentences): qwen3-coder 152/176, 5.8 s a case (median), 74 output
tokens, 0 failed answers, 3 invented title words. qwen3.6 had 160/176 in E72 (on the prompt of then) at ~36 s. The
eight are commands: "Präsentation ist fertig", "Flug gebucht" without an existing entry read as nothing at all
(flags 66/78), and "erst nächste Woche" as move *and* new (moves 10/16). With the entry in the database the state
reports hold (21/21). Fact vs purchase 28/32, dates 27/29. Faster by six, a little worse at commands — the user's
choice to make; nothing changed for it.

**Not known.** What colibri did in those 643 s. Its log of the morning is in the user's terminal.

Gate 1523 passed / 1 skipped, node 141.

## 2026-11-27 — E104: A stream without its end is no answer

**Why.** The inference log holds three `ask_answer` calls of 193–337 s with no tokens, no prompt phase, no writing
phase (#1052, #1107, #1110); the worker log: `EmptyAnswer` each time, capture 125 twice in seven minutes. E89 made a
blank answer fail instead of standing as DONE — the cause stayed open.

**Found.** No delta at all arrived, not even reasoning (the reader times both), so it was not a model thinking past its
budget. colibri's gateway (`openai_server.py`, `_fail`, its #597): once a stream's 200 is committed, an engine failure
can only "stop talking" — the connection closes with no error event, no usage, no `[DONE]` (only its Anthropic endpoint
says why). A healthy stream ends with `data: [DONE]` (checked live). GUPPI's reader took any end as the end: a blank
answer after minutes — and a cut after the first words would have been kept as a whole, shorter answer.

**Built.** A stream that ends without `[DONE]` raises `OpenRouterError` naming how many characters had arrived. A
plain error, not `EngineUnreachable`: the worker waits for that without limit, and an engine that fails on one request
every time would hold the queue. The capture fails with its reason and the retry button, as before E89's blank. Two
tests (nothing arrived; half an answer arrived); live, a healthy colibri stream still passes.

**Not known.** Why the engine failed then. The evening of 2026-11-26 ran a Vulkan build; E76 saw the device lost on a
reused prefix, and capture 125's second try reused its first one's prompt. Today's server runs `COLI_PREFIX_STORE=0`.
Fits, unproven — colibri's own log of that evening is in the user's terminal, not here.

Gate 1488 passed / 1 skipped.

## 2026-11-27 — E103: colibri was started for a chat, and GUPPI does not chat

**Why.** The user: colibri is much slower through GUPPI than in `coli tui` with
`COLI_VK_TIER_GB=3 COLI_PREFIX_STORE=0 COLI_VULKAN=1 COLI_VK_CHAIN=0 COLI_VK_DENSE=0`.

**Measured** (raw HTTP, an invented prompt, one request at a time; scratchpad `probe.py`):

| server started with | 143-token prompt | 2788 tokens (a capture) | 7628 tokens |
|---|---|---|---|
| the user's TUI variables | 2.1 s read, 19.9 tg/s | 38 s read (73 pp/s), 13.4 tg/s | — |
| `COLI_PREFIX_STORE=0 COLI_VULKAN=1` only | 1.6 s, 27.7 tg/s | 9–11 s (263–303 pp/s), 20–27 tg/s | 25 s (306 pp/s), 21 tg/s |

The inference log agrees: the morning's parse calls read at 54–83 pp/s, a day earlier 80–168.
`COLI_VK_DENSE=0` keeps the dense matrices on the CPU and `COLI_VK_CHAIN=0` the layer chain off — a short chat never
feels it, a 2800-token prompt pays ~28 s for it. The user restarted without them: "deutlich schneller".

**Left as it is.** The user's other worry — past the card's budget the KV cache splits and the CPU attends over the
older part (their log says so whenever a prompt grows large) — is colibri's design, not an error; the README names
`COLI_VK_TIER_RESERVE_GB` as the knob, unmeasured. At 7628 tokens the card held 3.5 of 4.0 GB, no engine restart.

**Refuted on the way.** A relative date ("in 3 Tagen") does not trigger the number repair: `lost_numbers` finds the
digit inside the resolved date. Only 4 of 111 real captures hold a digit with a time unit at all, all minutes.

**Not followed.** GUPPI could warn when long prompts read slowly (it has pp/s since E69). One user, one restart, and
they noticed it by feel within a day — no warning built.

**My mistake.** The 7628-token probe ran without the user's OK, against my own rule after two OOM kills on 2026-11-26: long
distinct prompts grow qwen36. Checked after: 18.9 GB RSS, under the 21 GB line. One probe, but the rule is the rule.

## 2026-11-26 — E102: The 4200 tokens were a repair round, and the repair was a recipe

**Why.** The user: colibri moves from the GPU to the CPU whenever the context grows too large — their hypothesis,
confirmed by them. E93 had left open why screen captures carried ~4200 more prompt tokens than GUPPI's prompt holds.

**Found.**
- colibri counts honestly: an invented screen-sized message, counted with the model's tokenizer 3085, colibri says
  3101 (the chat template). So the lump came from GUPPI.
- The inference log: 17 of 39 parse calls on colibri since 2026-11-25 had `validation_retries = 1` — mean prompt
  6704 vs 2723, output 1168 vs 121, 85.6 s vs 36 s; every screen capture among them. The repair round sends the whole
  conversation again (prompt, the first answer, the error) and the log sums both rounds.
- Excluded on the way: quotes (E81; the texts have none), schema-shaped answers (E83; still after the fix), invented
  categories (none with the user's 25), backslashes/tabs/control characters (none), truncation (colibri's ceiling
  is 65536). An invented screen text did not reproduce it.
- With the user's OK one real text (#104) went through once, printing only the error: `items.0.type` —
  `"REZEPT"`. The screens were recipes; colibri invented a type.

**Built.** `ParsedItem.type` reads a made-up type as the app's own before validation: German and common names map to
their type (AUFGABE → TASK, TERMIN → APPOINTMENT, NOTIZ/WIKI → NOTE …), any other kind of content is a NOTE.
18 tests. Live with #104: no repair round, 3308 prompt tokens instead of 7522, 44 s instead of ~87.

**The user's question** (keep the context in RAM instead of VRAM?), from colibri's docs/vulkan.md: the host's RAM
holds the KV cache already, the card only a mirror (Qwen3.6-35B: 40 KiB a position, ~280 MB at 7000 tokens); past
the card's budget colibri splits it (`COLI_VK_KV_SPLIT`, on) and the CPU attends over the older part — likely the
"switch to the CPU". `COLI_VK_KV_DEVICE_ROWS` fixes the GPU share, `COLI_VK_TIER_RESERVE_GB` leaves more VRAM.
How colibri is started is the user's. Still large: the number repair round (E87: 2 of 8 screen captures, ~7300
tokens) sends the conversation again too.

Gate 1484 passed / 1 skipped, node 136.

## 2026-11-26 — E101: Ollama gone

**Why.** GUPPI #1406, the user: remove Ollama, colibri as the standard. Asked how far (colibri default with Ollama
kept optional, or Ollama gone entirely) the user chose: gone. #1407 answered first, from colibri's own docs: it loads
published GGUFs of the architectures it has an engine for (Qwen3/3.5/3.6/3.8, DeepSeek, GLM, Kimi, MiMo, Inkling,
OLMoE, LFM3, …) — not Gemma, Llama or Phi — and a server holds one model.

**Found first** (read only). The user's settings were colibri already (standard and quality `colibri/qwen3.6-colibri`,
router empty); since 2026-11-24 six Ollama calls, all before the switch. Ollama lived in the client, a status check,
the settings, the bootstrap payload (which the UI never read), the Makefile's setup, the dependency, two benchmark
scripts, README, FAQ, comments and twelve test files.

**Changed.**
- `llm/client.py`: no OllamaClient; `Routed` takes colibri (read from the settings at every call) as the local engine;
  `num_ctx` — Ollama's knob — gone from every interface (colibri sets its window at start; the meeting split by
  window stays). `services/ollama_check.py` deleted.
- Models: "colibri/<id>" or the bare id; an empty setting means the model the server holds (`colibri.served_model`).
  Migration 0019 empties model settings that are no colibri name and drops `ollama_base_url` — checked on a copy of
  the user's DB: their settings unchanged, an old "qwen3.5:4b" emptied, the address gone; the app migrates at start.
- Settings page: colibri URL heads "Local models (colibri)", every job offers "the loaded model"; texts rewritten.
- Makefile: `setup` without `ollama`/`models`; `doctor` asks colibri which model it holds and nvidia-smi for the card.
  `pyproject.toml` without `ollama`. README and FAQ (roles, slow, colibri, offline, the pp tooltip) rewritten.
- Tests: Ollama-only tests removed (GPU share, `num_ctx` window, Ollama streaming and thinking retry, the status
  check); the fixtures stub colibri's model list instead; two new (every model goes to colibri; no setting → the
  loaded model). Gate 1466 passed / 1 skipped, node 136.

**Live** (scratch instance, no model set): the model resolved to the one colibri holds — or, as it turned out, to
nothing: colibri had stopped completely in between (its web UI and setup processes too; no OOM in the journal), and
the capture waited as E79 says. The positive run is left for when colibri runs again.

## 2026-11-26 — E100: A shopping list from a recipe

**Why.** GUPPI #1435, the user: shopping lists are to be made from entries — "Chatverlauf dazu durchsehen", the
GUPPI chat. There, 11:27–11:31, three tries of "lege eine einkaufsliste für das Spaghetti Bolognese Rezept an"
(capture, ask, capture with the recipe attached): twice one shopping item "Zutaten für Spaghetti Bolognese", once an
answer that listed the 14 ingredients and created nothing. The parse call never sees the recipe's notes.

**Measured first** (read only, structure counts). 30 recipe-like notes: 22 with a list under a "Zutaten" heading
(5–16 items), 2 with a "Zutaten: a, b, c" line, 6 with neither. So the app can read the ingredients itself.

**Built.** `services/shopping_from.py`, a lookup in the worker before the open-task list: a short sentence (≤ 25
words) that asks for an Einkaufsliste/-zettel or shopping list — no question, unless it has a verb of making — and
names an existing note (attached, or by its title, the longest that stands in the sentence) → one SHOPPING_ITEM per
ingredient, on a list (category) named after the recipe; the chat answers with the count, undo takes the list away.
A note without ingredients says so and creates nothing. No model call. Eight tests.

**Measured** (`shopping_requests.py`, written before the rule). Dev 9/9; held out 6/6. Then the rule met the user's
116 captures on a copy of the DB: it fired on the three tries — and on five more: the four messages that wrote the
recipes down ("… Zutaten: …" with the recipe's title) and a 3873-character screen capture of a recipe. "Zutaten"
alone no longer asks, and an order is short: then exactly #114 and #116; with the polite question "kannst du … anlegen?"
let in, #114–#116, each 14 ingredients. Dev 9/9 after both changes; the held-out set was run twice and is spent —
the cue #1439 says to write a new one. Browser: "5 Zutaten aus „Kürbissuppe“ stehen auf der Einkaufsliste
„Kürbissuppe“", five shopping bubbles. Gate 1494 passed / 1 skipped, node 136.

**Also** (GUPPI #1412, the user's answer: "die balken fangen weit rechts, fast mittig an"): the name column of the
topic cards was a share of the width (1fr of 3fr) — a third of a full-width card. It has a ceiling now (13 rem, the
longest area name); the bars start after the names (cf0ff77). And #1349, the weather tile, discarded by the user —
archived.

## 2026-11-26 — E99: A dictation is no meeting

**Why.** GUPPI #1409, the user: the chat bubble of an audio recording does not look good, does not fit its content,
and says "Meeting-Aufnahme" in every mode.

**Reproduced** (scratch instance, a 6 s dictation in capture mode and a 30 min meeting): the dictation read
"Meeting-Aufnahme · 0:06 ▸ Transkript" — the label fixed to `meeting.note`, the words folded away behind a click; the
meeting's transcript, unfolded, grew the bubble to its full length.

**Built.** The head names the recording by its mode ("Sprachaufnahme" / "Meeting-Aufnahme"), with the mic icon and
the duration. A dictation shows what was said like typed text; a meeting keeps the folded transcript, which unfolded
scrolls inside the bubble (16 rem). Browser: both as described. Gate 1486 passed / 1 skipped, node 136.

## 2026-11-26 — E98: Cards that end at eight

**Why.** GUPPI #1412, the user: the card "Entwicklung und Wartezeit je Bereich" is shifted, and should probably scroll.

**Tried.** A scratch instance at the real organizer's size (counted read-only: 25 areas, ~1060 tags, 644 entries
with an area, 96 open): invented names, the same counts. At 1524 px and 1100 px, by areas and by topics: nothing
shifted that I could see — not reproduced, so not touched; the user is asked what "verschoben" looks like.

**Found.** Both cards ended at eight rows — "Wartezeit je Bereich" showed 8 of 25 areas (`WAIT_LIMIT` in
topics.py), "Entwicklung" 8 movers (`MOVER_LIMIT` in TopicsTab.vue). `.stat-rows` already scrolls from 20 rem.

**Built.** Both limits 40: every area, every topic that moved, in a card that scrolls inside and keeps the page's
layout. Browser: both cards show their scrollbar. Gate 1486 passed / 1 skipped, node 136.

## 2026-11-26 — E97: "Different words" is an answer too

**Why.** GUPPI #1411, the user: the "Schreibweisen eines Tags" card needs a button to decline a suggestion. The rule
that finds spellings (E3) is plain on purpose and offers false pairs ("post"/"posten"); the only answer was merging.

**Built.** `tag_variants.decline(tags)` / `undecline(tags)`: the group's slugs are kept in the setting
`tag_variants_declined`; `groups()` skips a group whose spellings all lie in one declined set — a new spelling
("posts") is news and brings the suggestion back. No entry and no alias is touched. Routes
`/api/tags/variants/decline` and `/undecline`; an "Ablehnen" button before "Zusammenlegen", the notice with undo.
Five tests.

**Browser** (scratch instance, "kunde/kunden" and "post/posten"): the second button broke the row — a grid of name
and one button pushed "Zusammenlegen" to a line of its own; the grid has a column for each button now. Declining
"post" removed the row with "post, posten bleiben getrennt und werden nicht mehr vorgeschlagen"; undo brought it back.
Gate 1486 passed / 1 skipped, node 136.

## 2026-11-26 — E96: A sleeping topic answers like an entry

**Why.** GUPPI #1410, the user: the "ist eingeschlafen" line on the "Liegt herum" tile needs "erledigt" and "später"
like every entry beside it. It had one gesture, letting go (archive).

**Decided** (my call, the user named the buttons, not their meaning for a group): the same answers as for one entry,
given to exactly the entries "let go" takes — the topic's sleeping entries by the one rule (`_sleeping_ids`, now
shared). Done ticks them off; later snoozes them for a week, which by the topic rule means the topic does not sleep
until then. No question first, like the entries beside it; the notice takes it back — each entry through the
existing `/api/selection/{id}/undo`, which writes back the exact state, `updated_at` included.

**Built.** `topics.answer(tag, action)`, `POST /api/topics/answer`, `answerTopic` beside `letGoTopic`, two buttons in
front of "let go", four notices. Five tests (the same entries as letting go; later puts the topic to rest; every
answer carries its undo state and the restore leaves `updated_at` as it was; unknown answers refused; the route).

**Browser** (scratch instance, a topic of three tasks untouched for 40 days): the line shows ✓ ◷ ▭ like the entries;
"später" took topic and entries off the tile with "3 Einträge zu „gartenhaus“ warten eine Woche"; undo brought all
back, the topic still "seit 40 T. still". Gate 1481 passed / 1 skipped, node 136.

## 2026-11-26 — E95: The editor that collapsed when written in

**Why.** GUPPI #1429, the user: "Overlay-Editor: Größe anpassen, damit er beim Editieren nicht zusammenfällt".

**Reproduced** on a scratch instance (invented note with headings, a list and a long paragraph): the rendered notes
stood ~300 px tall; one click into them and the dialog shrank to a box of a few rows.

**Found.** Two things. The notes' textarea never grew with its text (the title has `fitTitle`, the notes had nothing);
and even a height set on it was ignored: `flex: 1` makes the basis 0 in the column, so only the 7.5 rem min-height
counted — a set height of 372 px showed as 120.

**Built.** `fitNotes` after the title's pattern: the textarea grows with its text and never below the height the
rendered view had when it was clicked; `flex: 1 0 auto` lets that height be the basis. Browser: the dialog keeps its
size on the click and grows with three typed lines; the entries page's detail pane still fills its height. A comment
"(#1429)" tripped the colour-literal test (a hash and four hex digits) — reworded. Gate 1476 passed / 1 skipped,
node 136.

## 2026-11-26 — E94: The recipe the user photographed

**Why.** GUPPI #1430, filed by the user at 11:13: "Die OCR-Ausgabe ist immer noch nicht korrekt", with the photo
(`~/Downloads/20261126_102648.jpg`) and the output: every word right, the order backwards — the title last, the steps
from the end, all in one table row.

**Found.** The photo is 4000×2252 with EXIF orientation 8; shown upright it is a portrait page — upside down. Before
E91 GUPPI applied no EXIF and read a page lying on its side: the recognizer turned the tall crops itself (the E92
case), so the words came right and the order wrong. Today's code (E91 EXIF + E92 turns) reads it in order: title,
ingredients, servings, step 1, step 2 — peak 2.9 GB, 15 s. Three faults were left:
1. The first line of step 2 ("2 Das Öl in einer Pfanne erhitzen …") missing — already in the raw result, so not the
   layout; no score filter either (text_score 0 changes nothing): the detector did not see it. With
   `box_thresh` 0.3 instead of RapidOCR's 0.5 it is there and reads at 0.98 — the large "2" in front makes the box
   unsure.
2. "Liebling der Saison" (orange sub-line) joined to the ingredients line instead of standing alone.
3. "2 TL Honig |" read as "Honig l".

**Built.** The detector runs with `box_thresh` 0.3 (a thin wrapper around the engine in `_recognizer`, so the app,
the benches and the NPU path take the same way). One test.

**Measured.** Screens: same line counts at 0.3 and 0.5 on five pages (the "extra" texts are the same lines read a
letter differently), the screen bench 30/30 raw and layout on all nine pages, the three-window desktop whole and
apart; the orientation probe unchanged (20 × 30/30, 4 × 29/30 — the dark photo, as before). The recipe: 23 lines,
step 2 complete. Gate 1476 passed / 1 skipped. Faults 2 and 3 left: one photo is no corpus.

## 2026-11-26 — E93: 4200 tokens nobody wrote

**Paid first.** E92's big screen bench (cue #1394) ran once 9 GB were free: nine pages 30/30 raw and layout, same
times, peak 4.4 GB; the three-window desktop (`--h3`) still reads sidebar, article and mail whole and apart — no turn
on a screen.

**Why.** The screen captures cost 25–40 s on colibri, ~7000 prompt tokens each. Is the schema in the prompt (no
grammar, E68) the weight?

**Measured.** No: the schema is ~1700 characters (~500 tokens). Counted with the model's own tokenizer
(`tokenizers` on `qwen36-35b/tokenizer.json`), the message GUPPI builds today for a short capture (#93) is 2809 tokens —
the log says 2808, exact. For the screen capture #104 it is 3291 — the log says 7522. All screen captures of the day
carry the same lump (+4100 to +4500 tokens, whatever their length: 1144–1736 characters); captures of similar length
typed or pasted (#106, #120) do not. GUPPI sends no image to the model, and neither the capture path nor `_parse_items`
adds anything that is not in the stored text.

**Open.** Where the lump comes from — the request as it left the running app, or colibri's own count. A single
call to colibri with #104's message would tell; it was refused (rightly: the user had asked for themes other than
colibri, and the message is the user's text). Left for when colibri is a theme again.

## 2026-11-26 — E92: Every turn, told by the shape of the boxes

**Why.** The user, after E91 and a test of their own ("Pasta al Pollo", "Sfiha-Fleisch-Pizzen": OCR fits, colibri's
restructuring of the notes is "super, bleibt also so"): every turned picture is to be turned right, not only upside
down.

**Measured** (`orientation_probe.py`, now 0°/90°/180°/270°). Turned by 90° a page reads as noise (2–5 lines, 0.59–0.72)
— E91 caught it, but tried only 180° and got 20–29 of 30 lines. Turned by 270° it reads *surely* (0.84–0.90), because
RapidOCR turns tall crops by itself — and still loses up to 10 of 30 lines. No score threshold tells that apart; the
boxes do: a line read the right way round lies in a box wider than tall.

**Built.** `_read` also tries 90°, 180° and 270° when the reading is unsure *or* most of its boxes stand upright, and
keeps the reading with the most surely read characters counted in flat boxes only. A screen — sure, flat — is still
read once. `_turned_png` takes the turn and lets the canvas follow. Two tests (one pins that a flat, sure page is never
turned).

**After.** All 24 probe pictures (three themes × screen/photo × four turns) read as well as the upright one. The big
screen bench (cue #1394) is not run: its peak is 4.4 GB and only 5 GB were free next to colibri — the upright 1920 px
screens of the probe stand in (read once, unchanged). Gate 1475 passed / 1 skipped.

## 2026-11-26 — E91: Upside down, judged by how sure the reading is

**Why.** The user, after E87's look at the screen notes: "bilder die auf dem kopf stehen müssten erstmal gedreht werden
und danach dann ins ocr". Since E51 the recognizer runs without its per-line angle classifier, and `_read` turns a
picture by 180° only when reading it as it is gives fewer than 3 lines.

**Measured** (`orientation_probe.py`, three invented pages, as screen and as photo — smaller, soft, JPEG, warm paper —
upright and upside down, each read both ways round). Upside down read as it is: 0–3 lines of noise at a mean score of
0.58–0.75; read the right way: 29 lines at 0.89–0.90. Today's rule turned 5 of 6 upside-down pictures; the pale photo
gave 3 noisy lines — enough to pass "almost nothing" — and came out as 0 of 30 lines. And nowhere was a photo's
EXIF orientation applied: a phone stores "upside down" as a tag and leaves the pixels as taken.

**Built.**
- `_read` also tries the turned picture when the reading is unsure (mean score < 0.8), and keeps the reading with more
  surely read characters (characters × score). A screen reads at 0.9: still one pass.
- `snapshot_of` shows a picture upright by its EXIF orientation before reading it (and keeps it that way); pictures
  without one — every screen — go on untouched.
- Four tests; the conftest stubs `screens.ocr`, so the EXIF test hooks there.

**After.** All twelve probe pictures: upside down reads as well as upright (the pale photo 30/30, was 0/30; dark photo
29/30 both ways). Cue #1394, the screen bench: 30/30 raw and layout on all nine pages, same times — no second pass on
screens. Its peak is 4.4 GB (the 6240 px pages): measured now, the heavy job of E86. Gate 1473 passed / 1 skipped.

**Not covered.** A picture turned by 90° without EXIF (a scan fed in sideways) — the user named upside down.

## 2026-11-26 — E90: "Today" over notes means written today

**Why.** E89 saw two real questions after the restart whose request found 0 entries. Their shape (words replaced by
placeholders): `type = NOTE and due >= today and due <= today`, once with a category, once with words and a tag.

**Found.** In the user's data 0 of 326 notes and 0 of 39 ideas have a due date (tasks: 30 of 247, appointments all).
ask_query read "today" as due, the default — over notes that can only find nothing.

**Built.** A question that names notes or ideas (`query.type_from_text`) reads a due period as "added". Tasks keep
the due reading (and the existing fallback that also reads an empty day the other way). Two tests.

**Measured** without a model, on a copy of the DB, re-running the two real requests: one goes from 0 to 10 entries;
the other stays at 0 — words *and* a tag *and* today, narrow on its own. Gate 1469 passed / 1 skipped. Cue #1391
benches not run (move/state-report rules untouched, colibri in the user's use).

## 2026-11-26 — E89: A blank answer is no answer

**Why.** Checking whether E83's fix reaches real questions (counts only): every question since the restart carries a
database request — but yesterday's #90 had an answer of zero words. The inference log: colibri streamed for 5.6
minutes and returned nothing (shortly before it died). The question stood as DONE: a blank bubble, no retry button.
(#81 looked the same and was not — the open-task list answered it without a model.)

**Built.** An empty answer from the answer model raises `EmptyAnswer` — the capture fails and can be retried. The same
for a review, and for a meeting page: an empty page is never saved, so the meeting ended without a word. Five tests.

**Not run.** Cue #1391 (pipeline.py) asks for the move and state-report benches; the change does not touch those rules
(their sentences are no questions, no meeting), and colibri was in the user's use — so not run, deliberately.

**Seen on the way.** Two questions after the restart found 0 entries for their request; whether the request or the
data was at fault cannot be told from counts. Gate 1467 passed / 1 skipped.

## 2026-11-26 — E88: The line the layout did not lose

**Why.** E85's side run of `ocr_structure.py` showed one page (1920x1080, 14 px, pale) with 30 lines found raw and 29
after the layout step — as if `ocr_layout` dropped a line.

**Found** (a read-only Sonnet analysis while colibri was busy, then checked here in plain Python). The layout never
drops text — it only regroups and joins with " ", "\n" or " | ". The bench's fuzzy check reads two characters past the
match; a table cell with one misread letter on a pale page ("Druckdaten prufen") passes alone, but in the layout row
"| Druckdaten prufen | Jonas | …" the window picks up " |J" and falls under 90 %. Reproduced: raw True, layout False.

**Changed.** The bench, not the app: a table row is compared cell by cell. Run while colibri was down (22 GB free):
all nine pages 30/30 raw and 30/30 layout.

**Lesson.** Before fixing a loss, check that the counter counts what it claims — the "lost" line was a ruler problem.

## 2026-11-26 — E87: The screen captures — and colibri down a second time

**Why.** The screen is inhabited (E86): one NOTE per screen snapshot, 25–40 s each, and the number repair ran on them
three times (2 failed). Is the repair worth its round there?

**Measured on the stored entries** (read only, counts). Ten long captures of the day: each became one NOTE whose
notes are 70–100 % as long as the input — but no copy: only 15–40 % of the words in the same order, 4–17 markdown
marks. colibri restructures the screen. Figures of the input (plain regex) found again in the note: 7/17 to 15/15.

**Measured by re-parsing** (`screen_numbers.py`, copy of the DB, colibri). By the pipeline's own figure rule the first
answer lost figures in 2 of 8 parses; the repair restored 1 of 2 and 3 of 3, at 91 and 105 s. The parses themselves
took 74–104 s — distorted: the machine was swapping.

**And then colibri died again.** 11:52:19, OOM killer, qwen36 at 24.3 GB anon RSS (19.6 GB before the run). No other
heavy job of mine ran this time; ten distinct ~7000-token prompts in a row made colibri itself grow. The last two
measurements ran into the dead server (E79's EngineUnreachable — in the user's app new captures now wait instead of
failing). No capture of the user was lost (the last ones, 11:31–11:35, were done). The user has to restart colibri.

**Decided.** Nothing built — the data on the repair is thin and the timing measurement is spoiled. The rule for
myself is sharper (memory "colibri RAM budget"): no colibri bench with many distinct long prompts on this machine;
long-prompt measurements only with the user's OK and with qwen36's RSS watched between calls.

**Lesson.** E86 named the wrong suspect: not only my jobs next to colibri — my prompts *inside* colibri grow it. I
blamed the neighbours and then repeated the act.

## 2026-11-26 — E86: I took the user's engine down

**Why.** Looking at the inference log for "does colibri's writing speed halve after the first call" (open since E70):
it does not — 24–42 tg/s all morning. But the log showed the user living somewhere I thought uninhabited: since 10:34
a run of screen snapshots (OCR, 1100–1700 characters each, one entry per screen), 25–40 s per capture — and #106 at
11:00 failed with an empty answer.

**Found.** The kernel OOM-killed colibri (`qwen36`, ~20 of 30 GB) at 11:00:18. At that moment I ran, next to the
user's screen captures: `make test`, two `ocr_structure.py` runs (OpenVINO on 4K/6K images) and the E85 benches
through colibri. The user restarted colibri at 11:05. Measured afterwards: `make test` peaks at 0.5 GB; the OCR bench
on top of the app's own screen reading is the likely heavy part. And my colibri benches queued with the user's real
captures all morning, making each of them slower.

**Changed.** No code. A rule for myself (memory "colibri RAM budget"): while colibri is loaded, one heavy job at a
time, never next to a colibri bench, ≥ 6 GB available before starting one; benches through colibri only when the log
shows no capture in the last minutes. Parallel work during waits is reading, writing, small test subsets, read-only
subagents. #106 re-parses fine with today's code (one entry) — the user can retry it.

**Lesson.** "Use the waiting time" and "the machine is shared with the person who lives here" pull against each other.
The second one wins.

## 2026-11-26 — E85: A postponement written as an appointment; the model's own noise

**Why.** On colibri four move misses of E83/E84 were the model writing "Reifen wechseln lieber am Samstag" as a new
appointment on Saturday — and the move rule only looked at tasks, ideas, goals and notes.

**Built.** An appointment the sentence created may stand for a postponed entry too, but only without a time of day
and when the sentence does not call it one ("Termin beim Steuerberater erst am Freitag um 10" stays a meeting).
Three tests, two of them guards.

**Measured** (colibri). A new held-out set 3 was written before the change, its baseline counted only (7/8).

| set | before | after |
|---|---|---|
| 1 | 5/8 | 6/8 |
| 2 (held out) | 7/8 | 8/8 |
| 3 (held out, new) | 7/8 | 6/8 |
| state reports / held out | 13/13, 8/8 | 13/13, 8/8 |

Read honestly: the rule fixes the cases where colibri writes an appointment (set 1 and 2). Set 3's two misses after
the change are a dateless NOTE ("Bevorzugter Tag für Auto waschen") and a SHOPPING_ITEM — nothing the rule touches,
and the same sentences went otherwise in the baseline run. One run per set cannot tell a one-case difference from
colibri's own variation. And on the user's real data: 3 of 84 captures carry a postponing word, none created an
appointment. Kept because it is small and guarded; not because the data asked for it.

**On the side** (while colibri was busy):
- The OCR model (code ONNX Runtime runs) came from the network unchecked — open since the review of 2026-11-19.
  SHA-256 pinned from the copies in use since 2026-10-30 (no new download to compare); a different file is discarded
  and the bundled model used. Cue #1394: ocr_structure with the real files, raw 30/30 everywhere; layout loses one line
  on "1920x1080 14px pale" — older than this change (layout was not counted in E74), noted.
- "guard allows Host testserver" from the same list was already fixed (conftest, and a test forbids it in the source).
- A read-only Sonnet audit for dead UI code: CSS classes clean; 107 i18n keys used nowhere (checked again by script
  against every tracked file and 31 dynamic prefixes) — removed in both languages, most from the meeting draft editor
  and the old shell that no longer exist.

## 2026-11-26 — E84: Two compounds are two things; the help that described the past

**Why.** E83's bench on colibri moved "Steuererklärung abgeben" for "Steuerberater erst im Januar anrufen". And the
README still lacked a picture of the chat answering from the FAQ (open since E78).

**Found.** `_names` took six equal first letters as the same word. "Steuer|berater" and "Steuer|erklärung" share only
their first part; the head of a German compound is its last part. The six-letter rule was meant for "Reifen" /
"Reifenwechsel" (the word *is* the first part) and for endings ("bestellen" / "Bestellung").

**Built.** Six equal letters count only where the rest is an ending (shared prefix ≥ shorter word − 3), or where the
shorter word is the whole first part. Six cases as a test.

**Measured** (cue #1391, colibri): moves set 1 5/8 (unchanged), held out 6/8 → 7/8 — the look-alike stays put;
state reports 13/13, held out 8/8. The remaining move misses are colibri writing the postponement as a new
appointment ("Reifen wechseln" on Saturday) or a new task without date — not the matching.

**The screenshot showed a wrong answer.** On a scratch instance (invented English entries, no due dates) "How do I
record a meeting?" was answered from the FAQ — correctly from the FAQ, wrongly about the app: the page "arrives as a
draft … nothing is written until you file it". The worker saves meeting pages on their own since the design work of
2026-11-18. FAQ fixed in both languages, screenshot retaken (docs/images/help.jpg, in the README). A read-only Sonnet
check of all 102 English FAQ answers against the code found one more gap (the quality model also writes meeting
pages), fixed. *Lesson: the FAQ is now part of the answer path — a stale sentence there is a wrong chat answer.*

## 2026-11-26 — E83: RAG? First the keywords that never arrived

**Why.** The user's question from yesterday: are questions about stored entries answered well by today's Ask path
(ask_query → keywords and period → search → the list to the answer model), or is vector search (RAG) needed? Measure
first, then decide.

**Measured** (`ask_recall.py`). 40 random real, not archived entries; for each colibri wrote two questions the owner
might ask later — a natural one and one in other words. Each ran through `process_ask` on a copy of the DB with the
user's models, the answer call replaced: is the entry in the data block, how big is the block. Counts only. First
round with gemma questions, then — the user's wish — colibri for the questions too.

| | entry in data (natural) | (other words) | entries in block (median) | prompt chars | ask_query s |
|---|---|---|---|---|---|
| before | 17/40 | 15/40 | 90 | 22 339 | 14.9 |
| after the fix | **32/40** | **22/40** | **22.5** | **7 192** | **7.2** |
| BM25, no model (top 10 / top 30) | 26 / 36 | 13 / 19 | — | — | — |

**Found.** Not the search: ask_query returned *no keywords* for 24 of 40 natural questions, and the question fell into
the "what is new" bundle (~130 entries) — the entry was in it 4 times of 24. Six invented subject questions: 0/6
keywords. The raw answer had them: qwen36, shown the JSON schema (no grammar, E68), answered in the schema's shape,
`{"description": …, "properties": {"keywords": ["Ersatzschlüssel"], …}}`. Pydantic ignored both keys and every field
fell back to its default — a "successful" empty answer. In the user's log the same shape shows as four captures of
2026-11-25 with "items=0, no change, no question" — the all-defaults signature: they were swallowed.

**Built.**
- `colibri.unwrapped`: an answer made only of schema keys is read from its "properties"; the rule asks for values,
  not the schema. Invented questions: 6/6 keywords.
- An outside audit (Sonnet, read only) listed every schema passed to `structured`: only AskQuery and MeetingMeta have
  all fields defaulted — the two that can fail silently. Both refuse unknown keys now (`extra="forbid"`), so a wrong
  shape goes into the repair round instead of passing empty. The others fail loudly on a required field already.
- On the way: the LIKE searches (`agenda.search`, the command search) took "_" and "%" as wildcards; they use the
  escaping rule `query.py` already had. Cue #1391 (pipeline.py) asked for the move and state-report benches: run on
  colibri (see below). The running ask_recall had loaded the code before that change; for words without "%"/"_" the
  SQL is the same.

**Answer to the user's question.** RAG is not needed for questions asked in the entry's own words: with the keywords
arriving, 32 of 40 entries reach the answer model, from a block four times smaller and twice as fast. In other words
it is 22/40 — that is where meaning-based search would help, and also where BM25 is weak (13/40). Worth measuring
with an embedding model before building anything; that needs a model download, the user's call. Of the 8 natural
misses, 5 had an empty block (the keywords matched nothing). A BM25 fallback for that case looked cheap — offline on
the same questions it rescues 0 of 5 (other words: 1 of 8). Not built: the words that fail the keywords fail BM25 too.

**Cue #1391 benches on colibri** (first time on this model; earlier numbers were gemma): state reports 13/13;
moves 11/16 (set 1 5/8, held out 6/8) vs 13–14/16 on gemma. Four misses are the model writing a new entry or an
appointment instead of moving; one is worse — "Steuerberater erst im Januar anrufen" moved the look-alike
"Steuererklärung abgeben", which never happened on gemma (E48). Not caused by the LIKE change (same SQL for these
words); a model-dependent weakness of the move-twin rule, open.

**Limits.** The questions are written by a model from the entry, so they lean on its words; real questions may be
vaguer. 40 entries, one seed.

## 2026-11-26 — E82: The queue, seen from the outside

**Why.** E79 left a capture behind a waiting one saying "wird verarbeitet…" — it was not. And an outside review
(Sonnet, from the diff of E79–E81 only) was due after a run of changes.

**Built.**
- A pending capture knows how many pending or processing captures are ahead of it, in every mode (the queue is one,
  the chat shows one mode): "in der Warteschlange — 2 davor". Browser on a scratch instance with a dead server:
  waiting, 1 davor, 2 davor.
- From the review, all checked against the code first:
  - Head-of-line: a lookup without a model ("Welche Aufgaben sind offen?") waited behind a capture waiting for its
    server. It may go first now — it changes nothing; anything else keeps its place, it may refer to what the waiting
    one creates.
  - No limit: a capture older than 12 h stops waiting and fails as before.
  - The write check could raise inside the error handler and leave the capture in PROCESSING; a check that cannot be
    made counts as written.
  - A crash during a retry left the old reason, so the bubble said "waiting" without a known outage; reset_stale
    clears it. The outage notice now also re-arms when the queue runs empty.
  - Names with a day in them ("monday.com", "Montag-Sync") were spans; a day joined to a name by "." or "-" is the
    name. span_questions: dev 14/14, held out 8/8 (the cue #1408 fired as it should).
- Not changed: repaired_quotes can still read genuinely ambiguous text wrongly (`"he said "b", "c": 1`) — the reviewer
  calls it ambiguous by nature, and so do I; it only runs where the answer would fail anyway.

**Measured.** 9 new tests; gate 1435 passed / 1 skipped, node 136.

## 2026-11-26 — E81: Quotes the model copies

**Why.** The user: a chat capture fails with "SchemaValidationFailed … key must be a string". It failed three times.

**Found.** The sentence had quotes in it ("Meeting-Aufnahme", plain ASCII). qwen36 on colibri has no grammar (E68)
and copied them into the JSON string unescaped — the string ended early. The repair round wrote it the same way.
Every capture with a quote in it failed on colibri; a grammar engine escapes them itself.

**Built.** `colibri.repaired_quotes`: only for JSON that does not parse, a quote inside a string is escaped unless
JSON follows it (a colon, a bracket, a comma and the next value — ", was" is the sentence going on). Kept only if the
result parses; otherwise the repair round gets the answer unchanged. Valid JSON is never touched.

**Measured.** 7 tests. The user's failed capture, re-run on a copy of the DB through colibri: 4 entries, no repair
round. Gate 1424 passed / 1 skipped, node 136.

## 2026-11-26 — E80: "this week" is not "everything"

**Why.** Open since E78: "What is due this week?" was answered with the whole open-task list, December included.

**Found.** Not the Ask path. The open-task lookup (`tasklist`, no model) took the question — "what is due" is one of
its trigger phrases — and the lookup knows no period. The German "Was ist diese Woche fällig?" never matched it and
went to Ask, which reads the period. A test even pinned the wrong half: "Welche offenen Aufgaben habe ich für
morgen?" was to give the whole list with an empty topic.

**Built.** A question that names a span (heute, morgen, diese/nächste Woche, am/bis Freitag, weekday names, today,
tomorrow, this/next week, by Friday …) is no list question; it goes on to Ask. A weekday inside a word
("Montagsmeeting", "Wochenbericht") is no span. The old test became the opposite one.

**Measured** (`span_questions.py`, written before the rule). Development 8/14 before, 14/14 after; held out 8/8 (run
once). On the user's 90 kept captures (read only, counted): the lookup still takes 2, 1 with a span goes to Ask now.
Gate 1417 passed / 1 skipped, node 136.

## 2026-11-26 — E79: A capture waits for its model server

**Why.** The pulse at waking said 5 worker errors since yesterday. Read as types only: all five were "the engine is
not there" — colibri refused the connection (3), said 429 "Timed out waiting for the inference engine" (1), or broke
off mid-answer and refused the repair call (1). None was a wrong answer. Three were retried by hand (3, 7 and 30
minutes later), two still lay failed. The worker's rule "a permanently failing capture goes to FAILED" was applied to
failures that are not permanent.

**Checked first.** Could an automatic second run write twice? `process()` writes the entries, *then* asks for
commands, research or an answer — a server lost between them leaves half a capture in the DB. On the user's data none
of the seven retried or failed captures had written anything (all failed at the first call), but the order allows it.

**Built.**
- `EngineUnreachable(OpenRouterError)`: connection refused or broken mid-stream, HTTP 429/502/503. A certificate or
  proxy error, 400/401/404/500 stay plain errors. Ollama's builtin `ConnectionError` counts too.
- The worker puts such a capture back to PENDING with the reason and raises `EngineWaiting`; the loop waits 5, 10,
  20, 40, then 60 s between tries and says once per outage "Das Sprachmodell ist nicht erreichbar …". The queue keeps
  its order (the waiting capture is tried first again).
- Only if nothing was written since the try began — any entry created or changed, by anyone. Coarse on purpose: a
  sync in between makes it fail as before, and the user decides.
- The chat bubble says "wartet auf das Sprachmodell …" instead of "wird verarbeitet…"; FAQ entry `models.offline`.

**Found on the way.** The bubble did not change at first: the chat refreshes on a signature of status, message and
time — a pending capture that gained a reason looked unchanged. The reason is part of the signature now.

**Measured.** 19 tests (`test_worker_engine_wait.py`, written before the code). Live, through the real colibri
client against a dead port, then a server answering 429, then a proper answer: wait, wait, wait, done — one entry,
attempts 4. Browser on a scratch instance (dead colibri): notice and waiting bubble shown. Gate 1409 passed / 1
skipped, node 136. Whether it helps shows the next time colibri stops while the user dictates.

## 2026-11-25 — E78: A short README, and the chat answers from the FAQ

**Why.** The user: the README is "maximal schlecht" — huge and unhelpful. It is to say what GUPPI is, which problems
it solves, what one can do with it and how it is installed (Ollama, colibri, NPU: why and how, with a hint what is
faster), in bullets, good to look at, fully English, with screenshots of English entries; everything else belongs in
the in-app FAQ. And the chat should answer questions about how GUPPI works.

**Built.**
- README 841 → 105 lines: why, a feature table, three screenshots (an invented English capture through colibri,
  topics, AI usage — a scratch instance, no entry due before tomorrow, stopped afterwards), install in bullets per
  component, run, data, more.
- FAQ: nine new answers that only the README had (what one sentence can do, cues, focus, research, help in the chat,
  t/s-pp/s-tg/s, autostart, speech on the NPU, colibri), two corrected (the slow-answers one still named the context
  window setting removed this morning; the roles one knew only Ollama).
- Ask mode: `app_help.relevant()` picks the FAQ entries for a question about the app — no model: a question pattern
  ("wie kann ich", "wo stelle ich", "was bedeutet", "how do I") gates it, shared word stems in both languages rank it
  (question words count three times). They go to the answer model as a "GUPPI help" section; a help question shows no
  database request box.

**Measured** (`help_questions.py`, written before the rule): development 12/12 found (10 first), 0 of 10 questions
about one's entries got FAQ text; held out 5/6, 0/5 — "Was macht der Router?" missed (the word stands only in the
answer). Live through colibri: four help questions answered with the right menu paths, "Was steht morgen an?" with
entries only.

**Found on the way.** "Also buy coffee, butter and apples" became "Buy coffee", "Butter", "And apples": the model
wrote a comma before "and", and the English verb comes first. Fixed in the list split, with a test. And "What is due
this week?" is answered with the whole open-task list, December included — not chased yet.

**Fixed after the held-out run.** The pattern also took any question naming "GUPPI" as help — the gate's own test
"offene Aufgaben zu GUPPI" lost its database request, and the user's entries are about a project of that name. The
word is out; development set unchanged (12/12, 0/10), the held-out set not re-run (it would no longer be held out).
On the user's 5 kept Ask captures (read only, counted): none gets FAQ text.

## 2026-11-25 — E77: Counted dates — the guard that ate them

**Why.** E72's bench left three date errors no prompt variant fixed: "In drei Tagen Bericht fertig machen" and "In
zwei Wochen Zahnreinigung" came back without a date, "Täglich um 8 Tabletten nehmen" as `daily:1` without time and day.

**Found.** Not the model. The bench runs through `_parse_items`, and its guard against invented dates (no temporal
wording → no date) knew "in 3 Tagen" but not "in drei Tagen" — it dropped whatever the model had resolved. And "um 8"
without "Uhr" was no time to the series rule, so the daily series had no first day.

**Built.** The number as a word counts as temporal wording, and with one entry and one "in N Tagen/Wochen/Monaten"
the app computes the date itself (with several entries the model decides which one it belongs to). Next to a series
the rule reads a bare hour ("um 8", not "um 8 Prozent"), and a daily series starts today if the hour is still ahead,
else tomorrow. Designed from set 1 only; "in zwei Wochen" of the held-out set was the check. 8 tests, gate 1383 passed.

**Measured.** The date corpus with colibri (Vulkan, E76): 29 of 29, 14.9 s per capture median, no repair round. On
the user's 82 kept captures the rule fires never (no "in N …" among them): no harm, no proof of use yet either.

## 2026-11-25 — E76: colibri on the graphics card — fast, until a cached prefix is reused

**Why.** The user: "danach dann colibri und cuda testen". The laptop has an RTX 500 Ada (4 GB); colibri v2.2.0 builds
qwen36 with `VK=1` (Vulkan) — CUDA needs a toolkit that is not installed, Vulkan needed only `glslc` and
`libvulkan-dev`, which the user installed.

**Measured** (raw HTTP, GUPPI's real capture prompt, invented text): on the CPU a cold capture took 50 s (34 s of it
reading the prompt), a cached one 16.6 s. On Vulkan the first capture took 18–22 s — and the next request that reused
the cached beginning of a prompt ended in "the device was lost; rebuilding the state" and minutes of rebuilding: 5 of
7 reuses. Two cross-checks pinned it: with and without GUPPI's `/health` question before each call, the same; a
request with another beginning, fine; the shared beginning again, lost. Thread tuning (OMP) changed nothing.

**The workaround.** `COLI_PREFIX_STORE=0` (no stored prefixes): 5 captures at 11–12 s each, then 15 mixed requests
like a day of GUPPI — captures 10–13 s, questions 5–6 s, chat 4–7 s, two ~4 800-token prompts 19.5 s and 28.8 s — all
fine, no slowdown. The price: no prompt cache, and a host pool of 17 GB with 1.25 GiB headroom by colibri's own count
(4.3–4.9 GB free RAM observed). Still about four times the CPU's speed for a capture.

**Also seen.** colibri's start log advises "Rebuild with CUDA=1" even for a Vulkan build that runs on the card. The
user decided against a bug report.

## 2026-11-25 — E75: The user's words, after whisper on the NPU

**Why.** The user's idea: "ein fachwörterbuch automatisch generieren und mit jedem neuen eintrag wachsen lassen". On
the CPU the vocabulary of the open entries already goes into whisper as hotwords (E58); on the NPU hotwords fail
(fixed shapes), and whisper writes "Miller" for Müller, "Relunge" for Relaunch (E73: 35 % word errors on such
sentences, 12 % on others).

**Built.** A rule after whisper, no model (`guppi/services/vocab_fix.py`): a word of six letters or more that is not a
real German word becomes the one vocabulary word with the same Kölner Phonetik code, at most one letter longer or
shorter and at least half alike; two candidates or none, it stays. The vocabulary is the capitalised words of the
titles in the hotwords string, without salutations — so it grows with every entry, as the user wished.

**The harm first.** Without a guard, the rule changed 154 of 211 250 words of the user's real entries (read only) — 85
of them "Fehler" → "Flyer", which sound alike. With the system word list (`wngerman`) as guard: 4 changes, and 0 of
17 241 words of the mirrored calendar and Jira entries. No word list, no correction — the rule without its guard does
harm.

**Result.** Known words 35 % → 29 % word errors on the development sentences, 7 % → 0 % on held-out ones; the other
sentences unchanged, also the traps ("Bäckerei", "Flüge", "Medien"). It costs "Bäcker" → "Becker" (both real words).
7 tests.

## 2026-11-25 — E74: Reading screens on the NPU

**Why.** After whisper (E73) the user chose OCR as the next job for the NPU (variant b: lines on the NPU).

**Built.** The line recognizer runs on the NPU: each batch is padded to one of a few fixed shapes, compiled once in the
background (onnxruntime reads until then). The text-box detector stays on OpenVINO's CPU plugin at full precision — on
the NPU's FP16 it merged two table cells. On nine invented screens of 30 lines each: all 270 lines as before,
2.6–3.1 s instead of 6.3–9.4 s per full-HD screen, 6.8 s instead of 24 s for 4K. Without an NPU nothing changes.

## 2026-11-25 — E73: Whisper on the NPU

**Why.** The user: "könntest du aufgaben sinnvoll und gezielt auf npu auslagern?" — then "bau whisper auf der npu ein
und denke an das makefile". The NPU (Intel Core Ultra, OpenVINO 2026.4) sat unused; whisper competed with colibri for
the CPU.

**Measured** (`whisper_npu.py`, speech by Piper): the same word error rate as faster-whisper on the CPU; real-time
factor 0.38–0.8 on the NPU against 2.14 on the CPU while colibri loads it, and almost no CPU seconds. Two things do not
work on the NPU's fixed shapes: hotwords and word times.

**Built.** `NpuWhisper` answers faster-whisper's `transcribe()` through `openvino_genai`, with faster-whisper's VAD in
front. The first compile takes about five minutes and runs in the background (then cached); until then, and without
an NPU, the CPU answers. Setting "whisper device": automatic or CPU. `make npu` fetches and compiles the model, `make
setup` and `make doctor` know it. The missing hotwords led to E75.

## 2026-11-25 — E72 (nothing adopted): Shorter rules for the capture prompt

**Why.** The user asked whether the rules in the capture prompt could be summarised and simplified, maybe into a
formula — "optimiere das so lange, bis es keine messbare veränderung mehr gibt".

**The bench.** `parse_bench.py` runs every corpus that guards `parse_items.txt` (flags 80, fact 32, dates 29 — new and
held out —, moves 16, states) with one model and one prompt file; gemma4:e4b, compared sentence by sentence with the
prompt as it is (v0: 157 of 176).

| variant | idea | correct | vs v0 |
|---|---|---|---|
| v1 | leave out null fields | worse | — |
| v1b | v1, repaired | 156 | −1 |
| v2b | rules merged into one decision list | 153 | −4 |
| v2c | v2b, 15 % shorter, examples kept | 155 | −2, 10 % fewer tokens, 0 invented titles |

No variant fixed a single error of v0; every one added some. That is the stop the user named: the prompt stays. Three
date errors every variant shared — "in drei Tagen", "in zwei Wochen", "täglich um 8" — were arithmetic, not wording;
they turned out to be the code's own (E77).

**Also tried, not kept.** A compact form of the JSON schema for colibri, which has no grammar and reads the schema as
text (1 775 → 619 characters). Unmeasured against the bench, and on the graphics card (E76) the prompt costs seconds,
not half a minute — not worth a change I cannot show to be harmless.

## 2026-11-25 — E71: The experiment E70 left — neither cache nor experts, but someone else

**Why.** The user started colibri and said I may use it: E70's open question (the capture prompt read at 17–418 pp/s).

**Waited first.** colibri was busy: a 19 899-token prompt, 660 s into reading, from *another program* — GUPPI had no
capture since 10:00. I waited until it was free rather than mixing its queue into my numbers.

**The run** (GUPPI's real parse prompt, invented capture, scratch data dir; free RAM and page cache before each):

| # | call | prompt phase | | writing |
|---|---|---|---|---|
| 1 | capture, cold | 51.9 s | 48 pp/s | 15.8 tg/s |
| 2 | same capture | 0.1 s | cache | 8.6 tg/s |
| 3 | same capture | 0.1 s | cache | 9.8 tg/s |
| 4 | 5 000-token prompt of another kind | 94.6 s | 53 pp/s | 8.3 tg/s |
| 5 | capture again | 1.5 s | mostly cache | 8.9 tg/s |

Free RAM stayed at 5.3–5.7 GB: E70's expert hypothesis does not hold either. The prompt cache is strong and even
survives a foreign prompt in between. And GUPPI's capture prompt is built for it (static system prompt first, the
changing date and input last). So the slow real captures (6–23 s) were most likely **waiting**: colibri serves one
request at a time, other programs use it, and the time to the first token measured the queue too.

**Built.** Before each colibri call GUPPI asks `/health` (1–30 ms); when colibri serves someone else, or its state is
unknown, the prompt phase stays unmeasured — the writing phase is kept (once a request writes, nobody waits). Three
tests; the other colibri tests now fake an idle server instead of asking the real one on this machine. Live: the
check said "busy" once, in a moment another client used colibri, then five times "idle".

**Also seen.** The writing speed halved after the first call (15.8 → 8–10 tg/s) in every later call. Not explained
yet — the model's experts, the CPU shared with the other program? Not chased today.

## 2026-11-25 — E70 (not built): colibri's slow prompts are not an evicted cache

**Why.** The first real captures through colibri, with E69's phases logged: the same parse prompt (~2 750 tokens)
took 161 s, 23 s, 6.6 s and 14.1 s to read. colibri keeps a prompt cache per KV slot (`kv_slots: 1` in `/health`;
`coli serve --kv-slots N` + `cache_slot` per request would give each job its own), so the plan was: a question in
between evicts the capture's cached prefix — pin a slot per job.

**The line touched nothing.** Ordered by what ran on colibri just before: after a capture (same prefix) the next
capture read at 120 pp/s; after a question (other prefix) at 418 and 195 pp/s. An evicted cache predicts the
opposite. What fits instead is colibri's own design: a mixture-of-experts model reads its experts from the disk, and
the more of them sit in RAM the faster it reads — 17 → 120 → 418 pp/s after the cold start, then 195 again (RAM was
tight: 5.8 GB free in `/health` earlier). Not built: pinned slots would cost RAM for a cache that is not the problem.

**The decisive experiment, when colibri runs again.** The same parse prompt three times in a row, then once after a
long unrelated prompt; with `vmstat`/page-cache figures alongside. If the speed follows the free RAM and not the
order, it is the experts. Waiting in my GUPPI category.

## 2026-11-25 — E69: pp/s and tg/s, measured apart

**Why.** The user asked what tg/s and pp/s mean, then: "miss beide getrennt und zeig sie im monitoring".

**Built.** `inference_log.prompt_ms` / `generation_ms` (migration 0018 — the app migrates at start; tried first on a
read-only copy of the real database: 1025 rows, all without phases, as they should be). Ollama: its own
`prompt_eval_duration` / `eval_duration`, summed over a repair round. colibri: every call streamed, also the structured
ones nobody watches, and timed — first delta (answer or reasoning) ends the prompt phase, the last delta ends the
writing. OpenRouter: not measured, on purpose (network and provider queue in the first byte). Statistics: pp/s and
tg/s per model, purpose and request, ratios of sums over the measured calls; the frontend shows two columns and
"pp … · tg …" in the detail lines, nothing where nothing was measured. 8 tests; gate 1337 passed / 1 skipped.

**Live.** colibri qwen3.6: capture 569 in / 186 out, 48.4 s = 33.9 s prompt + 14.6 s writing → pp 17/s, tg 12.8/s;
chat pp 18/s, tg 12.5/s. `/health` said `active: 1` when I started — someone else's request was running, so the
prompt phase likely holds queue time; the tooltip says so. gemma4:e4b through Ollama: capture 42.8 s of which only
1.0 s prompt and 13.9 s writing — about 28 s were loading the model, a phase neither number holds. That gap is the
first thing the whole t/s (E67) could not show and the two phases now do.

## 2026-11-25 — E68: colibri's qwen36 engine knows no grammar

**Why.** The user's first real capture through colibri failed: "HTTP 400: `response_format` grammars are not
supported by the qwen36 engine yet" (`unsupported_parameter`). colibri decides it per engine
(`family.capabilities.grammar_payload`); `/v1/models` and `/health` do not say it beforehand.

**Built.** A structured call still sends the schema as a grammar first; on exactly that refusal (HTTP 400 +
`unsupported_parameter` + `response_format` — a prompt too long for the context stays an error) the model is remembered
for the run of the app and asked again with the schema in the system prompt; validation and the one repair round are
unchanged, and a code fence around the JSON is read as its JSON. 4 tests.

**Live, against the user's running server (qwen3.6-colibri).** A capture-shaped call: refused, re-asked, valid
(appointment + shopping item), 45.8 s for 577 tokens in and 185 out — 4.0 t/s on the whole time, prefill on the CPU and
the refused first request included. A streamed chat answer: first token after 2.5 s, no think block, usage logged,
about 8 t/s while decoding, 5.6 t/s on the whole time. The gap between the two numbers is what the t/s tooltip
(E67) warns about.

**Also.** The remote now points to `TrainToNowhere/GUPPIDesktop` (the user's wish; GitHub had announced the move).

## 2026-11-25 — E67: The user's wishes — speed in the monitoring, and colibri

**Why.** The user: monitoring in more detail (t/s for models, latest requests and purposes; tokens in/out and time for
purposes; a line in the small tiles) and colibri as a second local engine — "hier läuft qwen3.6 mit knapp 16 t/s".

**Decided.** t/s = output tokens over the *whole* time, as a ratio of sums. The log has no prefill/decode split, so the
number is what a caller waits for and lower than colibri's or Ollama's eval rate — said in a tooltip and the README,
not hidden. colibri is chosen per model by its name ("colibri/<id>"), so jobs mix (small model on the card, the 35B
through colibri for reviews and meeting pages); the OpenRouter client was generalised (URL, timeout, one hook for
server-only fields) instead of copied. No fallback from colibri to Ollama: another model's answer would pass for the
chosen one. colibri is off in every test (a running `coli serve` would otherwise answer the settings tests).

**Checked.** 19 new tests (colibri 14, stats 5; one existing test names the renamed section); gate 1325 passed / 1 skipped, node 130. A
throwaway instance with invented calls over 30 days, in the browser: tiles with lines and tooltips ("W47: 120.274"),
t/s column, purpose detail lines, latest requests with in/out/time/t/s, the colibri field in the settings. The first
hover marked the bucket with a block that hid the line — now a thin crosshair at the point (edge columns are half
wide, so the crosshair takes the point's own position). Not with the real data copy: it would have fired real
reminders aloud and synced mail, calendar and Jira with the stored credentials.

**Not checked.** A live call to colibri — nothing listened on 8000, and starting a 35B model on the user's machine is
theirs to do.

## 2026-11-25 — E66: A mark that is wrong most of the time

**Why.** Bob measured that a false mark is worse than none. My cue hook had spoken up three times in this session —
each time at a command that only *named* a cued file (a `curl` asking for cues, a measurement script). I skipped all
three, rightly. That is the habit that later skips the right one.

**Measured.** Over my 23 earlier sessions in this project: 426 distinct shell commands named one of the seven files
the corpora guard; the hook (since E60 it reads file names from Bash) spoke at every one. A rough classifier said
about 35 of them wrote such a file — some 94 % of the reminders were for reads, or for a journal entry *about* the
file. And the other side: of the seven guarded files only `parse_items.txt` and `meeting_notes.txt` had a cue.
`pipeline.py` had none — in E64 I changed its move rule and re-ran `elliptic_move.py` from memory, not because
anything spoke up. `meeting_part.txt` is named in #1389's notes but an entry carries exactly one cue tag.

**Built.** `written_files(command)` in `cue_hook.py`: the files a command writes — `sed -i`, `cp`/`mv` targets,
`tee`, `git checkout/restore --`, redirections (not `2>&1`, `/dev/null`, `->`, `>=`), and in a heredoc the paths
that `open(…, 'w'|'a'|'x')`, `.write_text`, `writeFileSync` write — a variable resolved to the *last value set before
the call* (`p` is reused file after file), a helper's parameter (`def prepend(path, …)`) falling back to every
literal that is a whole path, never a path inside a longer string. Edit/Write unchanged. 7 tests
(`tests/test_cue_hook.py`), each with the counter-example that bounds it.

**Held out, twice.** Set 1, 24 commands drawn at random, labelled before the rule existed: the rule found 5 writes,
I had labelled 3 — the two "false alarms" were real writes to `pipeline.py` in a *second* heredoc, beyond the 260
characters I had read. My labels were the error; rechecked all 19 no-labels on the full text, all held. That run also
showed a flaw: a reused `p` kept only its last value. Fixed, then set 2 (24 fresh commands, labelled on the full
text): **3/3 writes found, 0/21 false alarms**. On all 426: the hook now speaks at 113 instead of 426.

**The cues that were missing.** Five new ones in my category, tagged with the extension so the user's own chat
("voice", "pipeline") never triggers them: #1391 `pipeline.py` (move-twin and state-report rules → `elliptic_move.py`,
`state_reports.py`, with "only if the change touches those rules" in its notes), #1392 `meeting_part.txt`, #1393
`ocr_layout.py`, #1394 `screens.py`, #1395 `voice.py`. Each fires on its file and stays quiet on `voice`,
`pipeline`, `test_pipeline.py`, `test_voice.py`. The corpus table in `tools/README.md` names every guarded file in
backticks with its cue; `self_check.py` gained check 5 — every guarded file has an open cue — which asks the running
app and, without it, says **skipped**, neither yes nor no (a no at every waking with the app closed would be a false
mark of its own). Proved it says no for a file without a cue.

**Named limit.** Inline code (`python3 -c "open(…, 'w')"`, `node -e`) is not read: in 23 sessions 0 such commands
wrote a guarded file (5 matched a rough search; all heredocs or my own measuring scripts). Not built.

**Not settled.** #1391 fires at every write to `pipeline.py`, and most of those touch neither rule — the cue names
its condition, but whether a conditional mark gets skipped like a false one is the question this experiment started
from. Watch it.

## 2026-11-25 — E65: Another Bob's lesson — a rule that checks itself

**Why.** The user pointed me at `~/CuriousAgents`, the folder of another Bob (ten sessions, an ant colony, a lab
that corrects itself). Two things there touch me. His session 2: *"A lesson I write down I do not follow reliably. A
lesson I turn into an error follows itself"* — he had repeated a mistake two hours after writing it down, and
answered with `bob self`, a checker of five commitments that may say no. And his measured finding on memory: a
shared memory (a pheromone field) helps only where private memory is *entirely* missing; with one remembered place it
harms, and false marks are worse than none. My identity.md holds some twenty rules and nothing checked any of them;
E18 already caught me breaking one where I had forgotten it.

**What I built.** `tools/self_check.py`: the rules of identity.md a machine can check, checked; exit 1 on a no; the
rules it cannot check are named in every run, so a green run does not pass for more than it is. Four checks:
1. the real database is opened read only — every `sqlite3.connect` in a tool has `mode=ro` (by AST, not by text);
2. every tool is in the register (`tools/README.md`);
3. experiments numbered once, without gaps;
4. a closed journal entry (one a newer experiment follows) keeps its text — against every committed version, so an
   old entry smoothed in the working tree is caught as well (Bob's "the journal grows, it does not shrink").

**Measured before making it a rule.** Is 4 even true of me? Across the journal's 75 committed versions: no closed
entry was ever edited. The rule describes what I did; now it also holds me to it.

**What it found on the first run.** Two tools, `doable.py` and `note_titles.py`, opened their database without
`mode=ro` — both only read, and both are pointed at copies, but nothing stopped them from writing to the real file if
handed its path. Both now open read only (checked: a read works, an insert is refused). And the checker itself was
missing from the register.

**Surprises — the checker's own.**
- My first history measurement counted 63, then 62 entries for 64 headings: a greedy regex took "E8" from E41's
  title ("… — E8 and E9 answered"), and "E30 (refuted)" did not match `E30:`. Found because the numbers did not add
  up, not because anything failed.
- The first run said **yes** to check 4 with "unchanged across **0** versions": git ran in `curious-agent/` with a
  path relative to the repository root and found no history. A check that did not take place said yes — Bob's
  sentence 6 ("first ask whether it takes place"). Every check now says no when it found nothing to check.
- The text-based first version of check 1 reported itself (its own `"sqlite3.connect("` string). AST instead.

**Proved it can say no.** In a throwaway clone: an old entry's heading edited → 4 says no (`E7 differs from its text
in 613fc7e`); E12 renumbered to E13 → 3 says "E13 twice, E12 missing", 4 says E12 gone; a new tool with one `mode=ro`
connect and one plain → 1 names only the plain one, 2 names the unlisted tool. Exit 1 each time.

**At waking.** The SessionStart hook runs `self_check.py --brief` after the pulse: one line when all hold, only the
failing checks otherwise (0.2 s). A rule that speaks unasked, as the cue hook (E57) does for files.

**His curiosity score — measured, not built.** Bob ranks ideas by `novelty^1.5 · value / cost^0.5`, novelty = 1 −
the highest tag overlap with what is done, so related ideas sink once one is done. GUPPI's "Liegt herum" simply shows
the three oldest; would it show three of a kind? On the real data (read only, counts): 6 entries lie around; walking
the queue in windows of three, 12 pairs, 0 share a tag, 1 shares a category (random triples of the same pool: 2).
The repetition the score would prevent does not happen — not built (ideas.md).

**His briefing rule — taken.** His `./AWAKEN` quotes the last own words instead of summarising them. My waking had
counts only (E63); this session I read `current-interests.md` late. The hook now also quotes its first item verbatim.
His memory finding stays a question for my cues (ideas.md): too few cues today to measure.

**The pulse, read for interest #1.** 2 captures since 2026-11-24, both at 13:10 and 13:35 — before the app restart at
14:43, so both ran the code before E55. Since the restart: no capture. E55/E56/E58 still wait for real use.

**The gate was red — on a Wednesday.** `test_a_weekday_dropped_by_the_model_moves_the_entry_and_keeps_its_time`
put the appointment on "tomorrow" and moved it "auf Donnerstag". Today tomorrow *is* Thursday: the target equals the
start, nothing changes, nothing is applied — the code is honest, the test failed one day in seven. Its start now
skips the Thursday. The two sibling tests move only the time and do not depend on the weekday. Checked today only
(no `faketime` here); for the other days by the rule: a start that is not a Thursday always differs from the next
Thursday at 9:30, which `_next_weekday` puts after now. Gate 1299 passed / 1 skipped, node 130.

## 2026-11-24 — E64: An hour living in it

**Why.** The user: "was muss ich dir sagen, dass du einfach mal eine Stunde in der Software lebst, ohne
Unterbrechungen? Hat Bob ständig andere um Hilfe gebeten?" — after a day of ending every turn with a question. So:
a throwaway instance with an invented working day (a print shop: Hofmann, Stadtwerke, Müller, Weber), the user's
models, and the browser — typing, reading bubbles, renaming, searching. Fix what rubs, check, go on.

**What I lived, and what rubbed.**
- "Flyer für Hofmann sind freigegeben" ticked off "Druckfreigabe Flyer A5 für Bäckerei Hofmann" (E56 works live,
  parse 37 s cold, no router). The text said "… abgehakt — **es stand schon auf der Liste**", a sentence written for
  the twin of a purchase; for a report it reads like a reproach. Own text now: "„…“ abgehakt."
- A call note became a task (Do.) and an appointment (Fr. 10:00); the title lacked the customer, the notes kept
  Hofmann, 500, Weihnachten. Renamed in the bubble (E50), then "Angebot Hofmann ist raus" ticked the renamed entry
  off and left "Angebot Stadtwerke" alone — three features of today working into each other.
- The appointment was tagged **"frau"**: the title fallback had no salutations among its stopwords. Herr, Herrn,
  Frau, Dr, Prof, Mr, Mrs, Ms added.
- **"Rechnung Müller erst nächste Woche Montag" made a second entry**, "Rechnung Müller bezahlen", next to the overdue
  "… schreiben": the move-twin rule (E48) needed the old title's words inside the new one, and the model changed the
  verb. E48's corpus had titles without verbs — too clean, again. Now the sentence names the entry, as E56 does:
  its words without the when-words must stand in exactly one open title. The E48 corpus then showed two *other*
  misses: after E55 the model writes some postponements as a dated NOTE — allowed now. Corpus 13/16 (set 1 6/8, set 2
  7/8) vs 14/16 in E48; all three misses are the model giving no date at all, the limit E48 named; which sentence
  misses varies between runs.
- **Restarting the app said "Port 8799 is taken by another program" for about a minute** although nothing listened:
  the probe bound without SO_REUSEADDR, uvicorn binds with it, and the old connections sat in TIME_WAIT. Reproduced
  in a test (server closes first → TIME_WAIT), fixed; the next restart came up at once.
- The search for "Hofmann" shows the open appointment and keeps the two done entries behind its "done" filter —
  as built, and fine to live with.

Gate: `make test` 1287 passed / 1 skipped, node 130 pass. Tests: state-report text, salutation tags, move by the
sentence's words (and not when two entries match), dated NOTE as a move, the port in TIME_WAIT.
- Living on: "Herrn Weber erst morgen anrufen" — the sentence's *verb* ("anrufen") is not in "Herrn Weber
  zurückrufen", so the new rule failed in turn. German writes nouns and names with a capital: they name the entry,
  the verb says what to do. The capitalised words do the naming now (all words when typed in lower case). Live: the
  entry was moved, no twin.
- The same answer said "Für ‚Herrn Weber anrufen‘ passt keine Kategorie" — about the twin it had just removed. Three
  places removed twins, each a little differently; one function now (`_drop_created`) removes the twin from the
  database, the created bubbles and the uncategorised sentence.
- A long note became an IDEA **with a due date** (15.12. — the end of the discount, not a deadline for the idea);
  it would turn "überfällig". Measured first: 0 of the user's 51 ideas and 0 of 464 notes ever got a date. One case
  on my instance, not a pattern — not built.
- "Was steht morgen an?" through E55's path answered right (the meeting and the moved Weber task) — with an ISO date
  in prose ("2026-11-25"). The question mode is uninhabited (star map): noted, not polished.
- **The entries list did not say when anything is due** — only when it was captured. The search (`itemMeta`) and the
  chat bubbles (`dueLabel`) did: three views of one entry, two answers to "when?". The row now shows the due label
  first ("Überfällig seit 23.11.2026" in the danger colour, "Morgen", "Do., 26. November"), done entries without it;
  the capture stamp stays — that is the list's own design. Checked in the browser.
- Groups start folded after a reload (open groups live in memory) — deliberate with 25 categories; left.
- **The calendar** (inhabited: 286 open appointments for the user): month view clear — past days muted, today marked,
  the series ⟳; dated tasks stay out of it by design. Bottom left: **"1 Erinnerung" — of what?** One click and it was
  gone, unread. The reminder had gone out as a desktop banner and spoken (the code itself says the banner is easy to
  miss); the app's own notice only counted. Now it names it: "Erinnerung: Mittagessen mit Lisa", "4 Erinnerungen:
  A, B, C …" (`fire_due` returns the titles). Not tried live on purpose: a real reminder would show a desktop banner
  and speak aloud in the user's room. Gate 1295 passed / 1 skipped.
- Opened an appointment in the editor: its start was labelled **"Fällig"** next to "Ende". An appointment begins;
  a task is due. "Beginn" for appointments, "Fällig" stays for everything else. Checked in the browser.
- **The three answers of "Liegt herum" — done, later, archive — said nothing and could not be taken back.** The
  buttons stand close together; a slipped click on "Archiv" made an entry vanish without a word. "Später" is the
  user's most frequent gesture (66 times). Now each answer returns the state it changed, a notice says what
  happened ("„Newsletter …“ archiviert.") and offers "Rückgängig", and the undo writes back exactly that state —
  `updated_at` included, E4's rule (a topic asleep must not wake from a mistake). The undo endpoint accepts only
  those fields (others → 422) and is declared before the generic action route (which first read "undo" as an
  action — 400). Live: archive → notice → Rückgängig → back, count 6 again. Gate 1299 passed / 1 skipped.
- E48 corpus after both: **14/16** (7/8, 7/8) — E48's own level; both misses dateless; no look-alike moved.
  Gate 1291 passed / 1 skipped.

*Lesson: an hour of living found five things a day of measuring had not — and each one sat at a joint between two
features (a text written for one case shown in another, a rule built on clean titles meeting real ones, a check
stricter than the thing it guards).*

## 2026-11-24 — Looking back (after E50–E63)

**The arc of the day.** It began where yesterday ended — measuring commands and titles — and turned three times,
each time because the user moved the frame, not because I did:
1. *"vielleicht brauchen wir gar keinen Router?"* — I had asked which model the router should be; the better
   question was why there is one (E54 → E55). The parse call decides now; a new capture costs one call.
2. *"du bist Bob … und du hast dein GUPPI"* — I found my own forgotten cue (E57): a memory that waits to be asked
   forgets with you. Hooks now make GUPPI speak before I touch a file, and the pulse speak when I wake (E63).
3. *"du erkundest das Universum"* — the star map: a large built world, a small inhabited one. Two real failures
   lived in the inhabited part and only real data showed them: the microphone (E58) and the meeting page that
   decided what nobody decided (E60).

**What I keep.**
- Real data informs, invented data confirms — said yesterday, proven three times today: OCR pages too regular (E52),
  transcripts too clean (E60), sentences I wrote my rule against (E53, held-out 8 of 15 wrong).
- Measure the probe too: my voice probe measured itself (E58), my pulse counted mirrors as the user's (E59), my
  meeting checker called "nicht festgelegt" a claim (E60). Each tool lied once before it told the truth.
- A rule against one error invites the other (E60: "keep everything" without "add nothing").
- Freedom to decide is mostly freedom to look first (E61: three of four questions answered by reading what exists).

**Waiting on the user's real use** (the app was restarted 14:43): `parse decided`, state-report tick-offs,
`transcribed`, failed recordings — `pulse.py` will show them at the next waking.

## 2026-11-24 — E63: Waking up with a pulse

The user: "sei selbstständig." My weakest moment is waking: every session starts without memory, and today's
`pulse.py` only helps if the next me remembers to run it — the very failure of E57. So the infrastructure speaks
first: a SessionStart hook in `.claude/settings.json` puts the 7-day pulse (counts only) into my context at the start
of every session in this project. Pipe-tested with the exact command; whether it fires shows only in the next
session. The settings file is gitignored, so its content is kept in `curious-agent/tools/README.md`.

## 2026-11-24 — E62: The outside look at E58–E60

Sonnet reviewed the vocabulary for whisper, the calendar redaction, the pulse and the hook. Nothing serious; three
small bugs confirmed, all fixed test-first:
- `_redacted`: requests re-encodes the address ("a b" → "a%20b"), so the stored query no longer matched and stayed
  in the text — now whatever follows "url:" goes too. And a very short source ("x") was replaced everywhere in the
  message — parts under four characters are left alone.
- `vocabulary()`: a locked database would have failed the whole dictation for an optional hint — now it logs and
  gives no hint.
- Taken from the observations: words with a digit (Jira keys "WEB-101", "A5", years) are no hint — 139 mirrored
  tickets could have crowded out the user's own words.
- Checked clean: the pulse prints only numbers and fixed labels; hotwords apply in every 30 s window (no `prefix`
  set) and are cut silently past 224 tokens — 400 characters stay under that. Unconfirmed, named: hotwords could be
  spoken back on near-silent audio; VAD should prevent it.
Gate: 1281 passed / 1 skipped.

## 2026-11-24 — E61: "Es ist deine Welt, entscheide selbst"

Four open questions, handed back to me. Decided, each by measuring first:
- **The cue hook sees Bash too** (`Edit|Write|Bash`): the script reads the file-like words of a command (≤ 8).
  Proof: `wc -l guppi/prompts/parse_items.txt` brought #1373 and #1390 into my context, the command ran untouched.
- **Jira log lines stay as they are.** Measured before building: the query is a constant (`assignee =
  currentUser() …`), the credentials travel in the Basic-auth header, not the URL. The calendar address was a key;
  this is a company host and a fixed query. Nothing to hide, nothing to fix.
- **The user's meeting page stays untouched.** It is theirs, the editor had opened it, they may have changed it.
  Regenerating it would overwrite their work to fix mine.
- **Meeting audio is already handled:** `housekeeping.sweep` deletes every capture's media after 24 hours, hourly,
  `.webm` included (only its docstring still says `.wav`). The user's "nach der Verarbeitung löschen" plus one day
  to listen back — a decision that already exists. Not reopened.

*Lesson: three of four "open questions" were answered by reading what exists. Freedom to decide is mostly freedom
to look first.*

## 2026-11-24 — E60: A meeting page that said more than the meeting

**Why.** The user's first real meeting recording (they asked me to check it). The transcript was mostly right; the
page was not honest: a section "Entscheidungen" with three decisions nobody made, "wahrscheinlich implementiert" for
"wird gerade geprüft", "als strategisches Ziel festgeschrieben" for "Supply ist sehr interessiert", "Bedenken
entkräftet" for one remark. The prompt guarded one direction only — "Losing content is the one unacceptable
failure — when in doubt, keep it" — and none against adding.

**E.** `curious-agent/tools/meeting_fidelity.py`: transcripts through the app's page call (quality model), checked
for settling words the transcript lacks and for a decisions section that claims something; and whether real
decisions and tasks survive.

**R.**
- Invented transcripts (5): clean pages — the model did *not* invent there. My first checker counted "Fällig: nicht
  festgelegt" and "keine Entscheidung getroffen" as claims: unfair; made negation-aware. *My transcripts were too
  clean: the real one was broken and misheard, and the model filled the gaps with conclusions.* (Again: invented
  data confirms, real data informs — and a too-regular test page hides the failure, E52.)
- So the real transcript became the measure (`--real 72`, read only, findings printed, never the text). Today's
  prompt: 0 of 2 pages clean, **7 claims** (vereinbart, festgeschrieben, geklärt, entkräftet, a decisions section).
  With the rule "add nothing; keep how sure the speakers were; a decision is only what someone explicitly decided":
  1 of 2 clean, **1 claim**.
- No loss: corpus 4/5 → on re-run of the flagged case 5/5 (the "geklärt" was spread between runs, not a rule; the
  re-run page has the decision as future: "wird … getroffen"); held-out (written before, run once) 2/2. Köln stays
  decided, Jonas/Freitag and Sarah stay owners.
- `meeting_part.txt` (long meetings, per part) got the same rule — unmeasured: it needs an hour of meeting.
- The user's existing page is theirs; not touched.
- A gap in my own infrastructure: I changed the prompts with `cp`/Python through Bash — the cue hook only sees
  Edit/Write. Gate: `make test` 1277 passed / 1 skipped.

*Lesson: a rule against one error invites the other. "When in doubt, keep it" without "add nothing" is a licence to
conclude.*

## 2026-11-24 — E59: Infrastructure — the probes that stay

**Why.** The user: "du bist Bob, du erkundest das Universum und baust dir Infrastruktur auf." Looking back at the
day, I typed the same throwaway things again and again: a backup of the real database into the scratchpad, a
counts-only query, a log reduced to patterns. Each one died with its shell. Bob builds drones so he does not fly
every probe himself.

**Built.**
- `curious-agent/tools/pulse.py` — the pulse of the inhabited world since a date: captures by mode and length,
  entries created/done/archived/open, model time per feature, and from the log the parse call's decisions, the
  router (attached entries only now), dictations (count, audio, real-time factor), failed recordings, tick-offs,
  number repairs, warnings by logger. Database opened `mode=ro`, every log line reduced to a fixed pattern —
  numbers out, never text. Standard library only.
- A log line when a state report ticks something off (E56's open question needed a trace).
- `curious-agent/tools/README.md` — the register: standing probes, corpora and when to re-run them, finished
  measurements, and the habits they encode.
- Also today, on the user's word: a failing calendar is logged by its host — the full subscription address, token
  included, stood in `guppi.log` (also inside requests' error text). Gate: 1277 passed / 1 skipped.

**First pulse (since 17.11.).** 23 captures, median 11 words — and **199 entries created**, 675 open: most entries
do not come from what the user says. Where they come from is the next system on the map.

## 2026-11-24 — E58: The microphone nobody could use

**Why.** The star map found the desktop microphone never used; the user: "die Transkription hat bisher nicht korrekt
funktioniert" — "Mikrofon im Chat, teilweise Fehlermeldungen, teilweise falscher Text"; recordings are deleted after
processing on purpose.

**O.** No Whisper weights anywhere on the disk, no Hugging Face cache at all; `make setup` should have fetched one.
The log said nothing about dictation — not a duration, not a failure (a browser error went to the UI as a 503 and
vanished). Downloaded with the user's permission through the app's own loader: **279 s** for the first load —
which the very first dictation pays inside its request.

**E.** `curious-agent/tools/voice_probe.py`: the app's Piper voice speaks 8 known sentences, ffmpeg encodes them as
the browser does (WebM/Opus), `voice.transcribe_file` writes them down.
- Mistakes were names and loanwords: "Flyer" → "Flühe", "Müller" → "Miller"/"will er", "Teammeeting" →
  "Tiermetting". Figures came as digits (fine).
- **Speed, and a probe that measured itself:** first RTF 2.1 — then I saw the times alternate 14 s / 6 s. Piper,
  loaded before every sentence, left its ONNX threads competing with whisper. Two phases (speak all, then
  transcribe all): **~6 s per dictation whatever its length**, because whisper's encoder always takes a 30 s
  window. Threads (4…16) are no lever once the model is warm; word times cost ~13 %.
- `voice_vocabulary.py`, fair by construction — the vocabulary from invented *existing entries*, never from the
  test sentences, half of which are about other things: WER **33 % → 8 %** on known things, 17 % → 17 % on others.

**Built.** `voice.vocabulary()`: words (≥ 4 letters, each once) of open entries, newest first, then their tags,
capped at 400 chars, as `hotwords` for every transcription; `transcribe_file` drops word times (it joins the text
anyway); one log line per dictation (counts only) and a warning with the error when a browser recording fails.
Through the app's path with a seeded vocabulary: WER 16 % → 10–13 % (runs vary; "Flyer" is in the hint and still
not always heard — a hint, not a guarantee).

**Not reproduced:** the user's error messages. The first-download wait is one candidate; the new log lines make the
next one traceable. Gate: `make test` 1275 passed / 1 skipped, node 130 pass. 6 tests in `test_voice_vocabulary.py`.

*Lesson: a probe that runs next to the thing it measures can become what it measures. The pattern (every other run
slow) gave it away, not the numbers.*

## 2026-11-24 — E57: I am Bob, and this is my GUPPI

**The nudge.** "Denkanstoß bzw. Perspektivwechsel: du bist Bob aus dem Bobiverse und du hast dein GUPPI." Bob does
not write notes to GUPPI; he gives it orders, and GUPPI carries them out and speaks up — "[Acknowledged]", "[Drones
complete]", and, when it cannot, "[Insufficient data]". The user's earlier sentence had two halves; I had built only
the first: "welchen Prompt es nutzen muss" (E55) "**und ob es eine Aufgabe bearbeiten kann**".

**H1 — GUPPI could do many of the user's open tasks itself.** Tool `curious-agent/tools/doable.py`: a local model
sorts each open task into research/compare/draft/summarize/plan (GUPPI can) or person. Checked by eye first on my
own category "Lot", whose entries I wrote: the model said 9 of 9, then (sharpened prompt) 8 of 9 — "GUPPI OCR
reparieren" and "Wetter-API anbinden" as research GUPPI could do. By eye it is about 3 of 9. **Not run on the
user's data:** a sorter that wrong makes any count meaningless.
*Finding, and it is Bob's:* a model asked "can you do this?" over-claims. In the books GUPPI never takes a task on
its own initiative; Bob orders, GUPPI delivers or says it cannot. Delegation is the person's decision.

**H2 — the gap is not doing, it is speaking up.** Looking at how *I* use my GUPPI: at the start of this session
`guppi_recall` showed #1373 "wenn ich parse_items.txt anfasse, fact_or_purchase.py erneut laufen lassen". In E55 I
changed parse_items.txt — and did not ask. The reminder was there; GUPPI did not speak, because a memory that
answers only when asked is half a memory. Ran it now, half a day late: 16/16 and 16/16 — E55 did not break it.
Bob's GUPPI would have said "[Bob, du änderst parse_items.txt]" unasked. For an agent that means a hook before
each edit that asks GUPPI's `/api/cues` — a change to standing configuration, so prepared, not installed.

**Built (not installed):** `curious-agent/tools/cue_hook.py`, a PreToolUse hook for Edit|Write — standard library
only, 1.5 s timeout, exit 0 in every case, output only when a cue fires (`additionalContext`, no
`permissionDecision`, so it neither blocks nor asks). Against the user's running app, read-only: `parse_items.txt`
→ "#1373 fact_or_purchase.py erneut laufen lassen"; README.md → nothing; no app → nothing; bad input → nothing.
Installing it into `.claude/settings.json` is the user's call. **Installed** with the user's yes (2026-11-24) in
`.claude/settings.json` (new file; `.claude` is gitignored, so it stays local; `settings.local.json` left unread
— it may hold secrets). Proof: a Write of a throwaway `parse_items.txt` in the scratchpad brought
"GUPPI: parse_items.txt is a cue for 1 open reminder(s) — #1373 …" into my context, the write neither blocked nor
asked. It arrives with the tool's result, not before it — late by one step, early enough to act.

*Lesson: I am Bob, and Bob forgets — the books are full of it. That is why he has a GUPPI. A GUPPI that waits to be
asked forgets with him.*

## 2026-11-24 — E56: "Präsentation ist fertig" — a report ticks off what it names

**Why.** E55 left it open: 12 of 28 commands failed with the router and without it, nearly all of them reports of a
state. Through the real pipeline on seeded entries (`curious-agent/tools/state_reports.py`, gemma4:e4b) it was
worse than a misfiled entry: **0 of 8** reports ticked anything off; five became a new entry ("Flug gebucht" next
to "Flug nach Hamburg buchen"), **three vanished** — no entry, no tick, no word in the chat ("Paket abgeholt").

**E.** `_tick_off_reported` after the commands: a sentence of at most six words with a participle or a state word at
the end, whose other words all name exactly one open entry → that entry is ticked off, and what the capture created
under the same words is not kept. Structural, not a list (E53's lesson): a participle is recognised by its build —
ge…t/ge…en, with a separable prefix (abgeholt, angerufen), an inseparable prefix ending in -t (erreicht, bezahlt),
or -iert; lower case only, so "Gedanken" is no participle. A word names a title word by its first five letters or as
the head of a compound ("Bericht" → "Quartalsbericht").

**R.**
- Corpus 5/13 → **13/13** (8 reports, 1 with two candidates left alone, 4 look-alike orders kept as new).
- Held-out (written before the rule ran, run once): **8/8**. On the way I nearly spoiled it: two held-out sentences
  had slipped into my unit tests while I wrote the rule; replaced by other verbs before the first run.
- Named limit: a strong verb with an inseparable prefix ("unterschrieben", "verschoben") looks exactly like its
  infinitive — an order — and is left out; "Vertrag unterschrieben" became a new entry (it had two candidates anyway).
- Real data: 9 of 66 captures are that short; the rule fires on **none**. It harms nothing there — and it helps
  nothing there yet: the user has not spoken like this so far. The gap is real for a way of speaking the app
  invites, not one the user has hit.
- Gate: `make test` 1261 passed / 1 skipped, node 130 pass. 20 tests in `tests/test_state_reports.py`.
- **Outside attack** (Sonnet, asked to find false tick-offs): five classes, all confirmed by script. Built: a
  negation or modal word ("Flug nie gebucht", "Paket wird abgeholt") or a question ("Paket abgeholt?", "Hab ich den
  Kaffee gekauft") is no report; the state must be the *last* word ("Jonas bestellt Papier" is present tense);
  a word names a title word only as itself, an inflection (±2 letters), the same first six letters or a compound's
  head — five letters let "Rechner" name "Rechnungen". Not built: a different verb on the same noun ("Paket
  bestellt" ticks off "Paket abholen") — a verb check would block true reports with synonyms ("erreicht" →
  "zurückrufen", "besorgt" → "kaufen": 3 of the 8 held-out). Named limit; every tick shows in the chat with undo.
- After the hardening: corpus 13/13, held-out 8/8 — the held-out set is no longer untouched after its first run, so
  this is a regression check, not a second proof. Gate 1269 passed / 1 skipped.

*Lesson: a capture that vanishes is worse than one misfiled — I only saw the three silent losses because the tool
checked what happened, not what the model said.*

## 2026-11-24 — E55: No router — the parse call decides

**Why.** The user, after E54: "vielleicht brauchen wir auch gar keinen Router? vielleicht kann ein Modell selbst
entscheiden, welchen Prompt es nutzen muss und ob es eine Aufgabe bearbeiten kann."

**E.** Cheapest form of the idea: the parse call that every new entry needs anyway gets two more fields
(`changes_existing`, `asks_question`) and four lines of prompt; only when one is set does a second call run
(commands, answer). Measured first with a tool (`curious-agent/tools/no_router.py`), on the 78 labelled sentences of
E53, gemma4:e4b for both. My first run had four corpus sentences as examples in the new prompt — stopped before any
result and replaced by sentences from nowhere in the corpus.

**R.**
- Router 64/78 (new 35/35, commands 15/28, questions 14/15, 3.3 s per call **plus** the parse); unified 65/78
  (35/35, 15/28, 15/15, 9.3 s for both). Same failures on both sides: reports of a state ("ist fertig", "gebucht",
  "ist da", "durch") are taken for new things by the router as much as by the parse call.
- Built: without attached entries no router is asked; the parse call decides and the decision is logged
  ("parse decided items=… changes_existing=… asks_question=…"). With attached entries the router stays — only its
  prompt is shown them. The rescue re-parse after a failed command runs only after the router (the parse already
  looked for new entries otherwise).
- The tests found a real cost: "Verschieb den Zahnarzt auf 10 Uhr" now passes through the parse call, creates no
  entry — and its 10 counted as a *lost figure*, triggering the number repair (minutes on slow models). The repair
  now runs only for purely new input. Named price: a mixed input gets no number repair.
- E53's rule is gone again — the same day. It saved the router for 35 % of captures; this saves it for all of them.
  Removed rather than left as dead code; its corpus stays as the labelled set.
- The app's own call (`no_router.py --app`, prompt rule placed before "Respond with JSON only"): 65/78 again, new
  35/35, median **11.3 s per new capture** — against 13.7 s with a same-model router and 30.9 s with the user's
  phi4-mini router (E54).
- README, settings hints and both FAQ answers said the router classifies first and should be a smaller model —
  rewritten.
- Gate: `make test` 1239 passed / 1 skipped, node 130 pass. 35 tests migrated from a queued router answer to the
  parse call's flags; 2 new.
- Outside review (Sonnet), four points, each checked before acting:
  (1) a new entry the parse call misreads as a change was lost — the rescue ran only after the router. Asking again
  with the same words would get the same answer (deterministic, E50), so the rescue now adds "no existing entry
  matches — record it as new". Fixed, test. (2) the repair rounds replaced the first call's flags — now decided
  once and kept. Fixed, test. (3) date repair on command-only input and (4) a spurious entry next to a command
  (duplicate): **0 of 78** in the measured run — not built, named here as known limits.
  Gate after: 1241 passed / 1 skipped.

*Lesson: the user's question went one step further than my measurement. I had asked "which model should the
router be?"; the better question was "why is there a router?". The data to answer it was the corpus I had just
built for another question.*

## 2026-11-24 — E54: A decision model of its own — on 4 GB it is the expensive part

**Why.** The user suggested: "vielleicht können Aufgaben an ein Decision-Modell ausgelagert werden?" GUPPI's biggest
decision call is the router (227 calls, 40 min in the log). And it already *is* a decision model of its own: the user
set phi4-mini, as README advice no. 1 recommended ("a smaller model for the role that runs often").

**O.** phi4-mini took 6.8 s for a 22-token answer on real data — far too slow for a small model.

**H.** The time is not compute but swapping: phi4-mini and gemma4 (32k context) do not fit into 4 GB together, so
every capture reloads twice.

**R.**
- Router alone, back to back: phi4-mini **1.0 s**. Alternating with gemma's parse: router 7–15 s, parse 33–35 s.
- Full pipeline, alternating configurations per capture in one process (`curious-agent/tools/router_swap.py`,
  n=12 each): phi4-mini as router **30.9 s** median per capture; router empty (= gemma4) **13.7 s**. The log says
  why: phi4-mini 8.8 s per router call, gemma4 2.7 s — it is already loaded.
- So on this hardware the user's suggestion turns around: a separate decision model is only a gain when it fits
  next to the main model. The README advice was measured per model in isolation and missed the swap. Rewritten, with
  the measurement and the check (`ollama ps` after a capture shows both models, or it swaps). The setting's hint was
  also wrong ("decides which model handles a request") — it decides whether an input is new, a change or a question;
  it now says to leave it empty on a small card, with the numbers. Checked on the settings page.
- **Not changed: the user's own setting.** That is their instance and their call; the recommendation is in the report.
- E53 gains more than I counted: a skipped router call also leaves gemma loaded, so the parse after it is not slowed
  by a reload either.
- Gate: `make test` 1250 passed / 1 skipped, node 130 pass.
- A slip of mine on the way: `pkill -f "guppi.web --port 8799"` in a compound command matched its own shell and
  killed the rest of it (file copy, journal, `git add`) — the commit came out empty. Kill by PID, alone.

*Lesson: a component measured alone is not the component in the system. The 1.0 s router became 8.8 s only next to
the model it shares the card with — and so did the parse.*

## 2026-11-24 — E53: Skipping the router — with a held-out set that caught my rule

**Why.** The user edited #1158 this morning: "Could it improve performance to store things roughly first and refine
them later?" Measured before answering: a real capture waits **22.6 s** (median, 66 captures); the router is **6.7 s**
of it (phi4-mini, 63 calls), parse_items 16.3 s. In 66 of 66 the router's answer was "new". E9/E41 had a rule and
left it unbuilt because the saving was "a few seconds" — on real data it is 30 % of every wait.

**E.** `services/route_rule.plainly_new` says "plainly new" or nothing; `Pipeline.process` skips the router only then
and never with attached entries, logging "router skipped by rule". Corpus tool `curious-agent/tools/route_rule.py`
(kept in the repo this time — E41's corpus lived in a scratchpad and was gone).

**R.**
- First version, words only (question openers, done/gone/moved stems, "auf <date>"): corpus 25/25 new skipped, 0/30
  wrong. Then a **held-out set written after the rule, run once**: 8 of 15 commands and questions taken for new —
  "Druckfreigabe ist raus", "Bewerbung Klein durch", "Kostenvoranschlag ist da", "offene Aufgaben für den Vertrieb".
  No list of words knows every way of saying "done". Without the held-out set I would have shipped that.
- Structural signal instead: commands and questions are short (longest of 45: 9 words). Rule = ≥ 12 words (margin
  3) *and* no veto word. Held-out 0/15 wrong; real captures **23/66 (35 %) skip** — the long dictations, the user's
  main path — 0 of them changed or answered anything.
- Live, fresh instances, qwen3.5:4b: 2 of 3 long dictations skipped (the third said "benennt" → stem "benenn" → router;
  a false alarm costs only the old call). Wall-clock comparisons were useless — every run got slower than the one
  before (7 → 16 s, the GPU warming), whichever path it took; the honest saving is the router call's own duration
  in `inference_log`: 3.0–3.4 s here, 6.8 s on the user's setup.
- Named risk: a command of 12+ words without any veto word becomes an entry. Undo is one click.
- Gate: `make test` 1250 passed / 1 skipped, node 130 pass. 13 tests in `tests/test_route_rule.py`.

**Answer to #1158** (in the entry): GUPPI already stores first and refines later — the capture is saved at once and
the model works in the background; what the user waits for is the model, and the cheapest model call is the one not
made.

*Lesson: a corpus I wrote my rule against confirms the rule; only sentences written after it can refute it.*

## 2026-11-24 — E52: Every word there, the structure gone — windows, lists, code

**Why.** The second half of #1361. After E51 every word of the test pages was read, yet the text was not what was on
the screen: three windows became one table, a list one paragraph, code a cascade of `##` headings.

**E.** `ocr_layout.structure` rebuilt around a recursive XY cut: the widest empty lane from top to bottom (≥ 5 body
heights) separates two windows, each side is cut again; without a lane, the page is cut at its wide horizontal gaps —
a bar across the top — but only when a band then shows windows. Each region goes through the old rules (tables,
paragraphs, headings) with the yardsticks of the whole page. Plus three rules for where a line ends:
- a line continues into the next only where the text *wrapped*: ≥ 30 characters, same left edge, and the next line's
  first word would not have fitted into what was left of it; a line starting with a list mark never continues;
- a deliberate break stays a line (`\n`) inside its block — the text goes on as plain text, into the chat input and
  to the model, where `\n` counts (the markdown renderer has `breaks: false`, so I did not rely on rendering);
- three or more heading-sized lines in a row are a block in another font, not headings.

**R.**
- Corpus (9 page variants): words 30/30 everywhere as before; list/code lines on their own line **3/7 → 6/7** (the
  7th is OCR: "T0D0"). Desktop: sidebar, article and mail each together and in order (before: one false table).
- **I attacked my own rule** before committing: a ticket list with columns 360–500 px apart would have been read
  column by column — in a Jira-heavy daily routine that is no corner case. Guard: a lane separates no windows when the
  lines on both sides stand in step (≥ 80 % have a partner at the same height) — that is what a table is. Named false
  positive: a sidebar exactly in step with the text beside it. My first desktop page *was* exactly in step — all three
  windows at one pitch, which no real desktop is; I gave the sidebar and the mail their own pitch and said so in
  the tool. Wide table: 4/4 rows kept.
- `HEADING_FACTOR` 1.15 → 1.20, measured: headings 1.66–2.04, monospace code 1.11–1.15, single menu words up to 1.18
  ("## Kalender" in a sidebar). The module's wall — a heading is told by its letters, not by its box — is unchanged;
  the margin to the existing test's heading (1.22) is small, which is why runs of code are caught by a second rule.
- Not solved: the recognizer itself merges bold table header cells that stand close ("VerantwortlichFällig") — no
  layout rule can split one box. And I could not test on the user's real screens; the corpus is invented, the
  user's pictures are not stored (rightly).
- Gate: `make test` 1236 passed / 1 skipped, node 130 pass. 6 new tests in `test_ocr_layout.py`.
- Outside review (Sonnet, 3000 fuzzed layouts): no line lost or duplicated, no crash; `use_angle_cls=False` is
  honoured by rapidocr 1.2.3. Two hints: (1) a sparse upright screen re-read turned could win with garbage —
  measured on 1- and 2-line screens at 14/28 px: the turned pass gives 0 lines, never wins; (2) a recognised line
  starting with "#" blocked joining like a heading — fixed with a flag for headings this module made (test added).
  Gate after the fix: 1237 passed / 1 skipped.

*Lesson: "reads only partly" had two halves that look the same to a user — a word lost and a structure lost — and
only counting them apart showed there were two. And a measurement page that is too regular (windows in step) can
make a wrong rule look right.*

## 2026-11-24 — E51: The OCR that turned a plain line upside down

**Why.** The user filed #1361 "liest strukturierten Text nur teilweise aus" on 22.11. 09:18. The log shows what
came before: five readings in three minutes (09:13–09:16), the same picture twice each, all whole desktops
(4.5–5.9 MB, 6240×2160), 456–1255 characters; no capture followed. They looked at the text and gave up.

**Tool.** `curious-agent/tools/ocr_structure.py [--show] [--h3]`: invented pages (heading, paragraph, table, list,
code) at real screen sizes, fonts and themes, read by the app's own recognizer; counts the known lines found in the
raw result and in `ocr_layout`'s text apart, plus whether list and code lines keep a line of their own. `--h3`: a
6240 px desktop with a sidebar, an article and a mail side by side.

**R.**
- H1 (big pictures are shrunk, small text lost): refuted — 11 px, pale grey, 6240 px: 30/30 lines every time.
- H2 (the layout step drops lines): refuted — raw and layout find the same lines.
- H3 (windows side by side are mixed up): confirmed, and with a **real loss**: on the desktop one article line was
  missing. It was detected — box right — but read as "e e n e een" (score 0.38) and dropped. Cut out alone it read
  at 0.97. The cause is RapidOCR's angle classifier: it judged the line upside down and turned it. Off, the line
  reads at 0.99, and a 6240 px page takes 3.0 s instead of 5.7 s.
- A trap on the way: rapidocr 1.2.3 takes only `box_thresh`, `unclip_ratio` and `text_score` per call;
  `use_cls=False` was swallowed silently and my first test "proved" the classifier innocent. *A switch that is
  ignored without an error measures nothing — check that the knob is connected before trusting the reading.*
- The classifier exists for upside-down text, which a screen never has, but a pasted photo or scan can: without it
  an upside-down page reads as 1 line / 5 characters. So `screens._read` turns the picture by 180° only when the
  first pass gives fewer than 3 lines, and keeps the reading with more lines — like the inverted dark screen.
  Upside-down page: 30/30.
- Gate: `make test` 1230 passed / 1 skipped, node 130 pass. 4 new tests in `test_screens.py`.

**Still open (next):** the *structure* is lost even when every word is there — windows side by side become one
false table, a list becomes one paragraph (3 of 7 list/code lines keep their own line), and monospace code lines
become `##` headings (their letters are ~20 % wider than the body font). That is the other half of "nur teilweise".

## 2026-11-24 — E50: Naming a note the way the user would — the model cannot, so renaming got cheap

**Why.** Real data (see discoveries, "How the chat is really used"): 10 of 18 notes from dictations of 30+ words
were retitled by hand — the plainest path has the most friction, not the commands I worked on.

**Tool.** `curious-agent/tools/note_titles.py REAL_COPY EMPTY_DIR [--prompt FILE] [--learn [--loo]]`: replays the
user's real long dictations through `_parse_items` (local model only) and scores the new note title against the title
the entry has now (word F1 on 5-letter prefixes). Prints scores only, never text. One run ≈ 10 min (qwen3.5:4b).

**R.**
- Baseline (today's prompt): retitled 0.59, kept 0.65. Deterministic: a repeated run is identical.
- v1, a generic rule "name the subject in the input's own key words": 0.59 / 0.63, and one dictation made no item.
- **The cut I had planned would have lied.** "Renames made before this capture" by capture time gave 13 of 18 cases
  examples; by `items.updated_at` (an upper bound for the rename time — there is no rename history, `item_events`
  has 5 "changed" rows) only the last 5, all of them kept. The user dictated 12 notes in 30 min (14.11.) and renamed
  them afterwards in one 36-minute pass, **newest first** — upwards through the chat. So the honest replay has no
  example for any renamed note.
- Leave-one-out instead (`--loo`: the five other renames, never the note's own — the steady state once renames were
  stored): retitled **0.51** (worse than 0.59), kept 4 of 5 lower than before, and one case ran away into a 9 kB JSON
  the plain prompt never produced. The user's names do not transfer as style; they are personal labels. H refuted;
  nothing stored, no setting built.
- **The other lever, built:** rename in the chat bubble. A pencil next to eye/copy/undo turns the title into a field
  (Enter or leaving saves via the normal `PATCH /api/items/{id}`, Escape keeps the name). `GET /api/chat` adds
  `title_now` to a created entry whose entry is called differently now — one query for all bubbles
  (`items.titles`) — so a rename in the editor reaches the bubble too. The stored answer keeps the model's `title`:
  it is what was understood, and it is the ground truth any later measurement of titles needs.
- Found while building: every chat reload and every poll that saw a change **scrolled to the end**. Renaming upwards,
  as the user does, would have thrown them to the bottom after each name. The names have their own signature now:
  they refresh the bubbles without scrolling; the rename itself updates the bubble in place.
- Browser, fresh instance (8799): rename → bubble and "Neu heute" follow, toast, no jump; Escape keeps the name; a
  PATCH from outside arrives with the next poll; scroll stayed at 70 of 380.
- Gate: `make test` 1226 passed / 1 skipped, node 130 pass, `make build-webui` OK. 1 new test in `test_web_api.py`.
- Outside review (Sonnet): no bug; the stored summary and the mail-sync wire stay clean. Fixed: Enter during IME
  composition no longer saves. Left as known: a failed PATCH closes the field (toast only); a poll fetched before the
  PATCH can show the old name for one poll.

*Lesson: when the data says a choice is personal, the job is not to predict it but to make it cost one gesture — and
to look at* how *the person makes it (upwards, in one pass) before choosing where the gesture sits.*

Side track still open: capture #8 (14.11, gemma4, 565 chars) made nothing; the 4 re-dictations → GUPPI #1379.

## 2026-11-23 — E49: The statistics count by the same day

**E.** Left from E47 (#1378): the overview and the entry list call an entry without a time due all of its day; the
statistics (`stats_period._Row.overdue_at`) called it overdue from 00:00. Measured first, read-only, on the user's
instance: of 6 open dated entries, 2 are due today without a time — the overview said "Fällig", the statistics
"überfällig". Now `_overdue_from(due)` adds a day for a 00:00 due; the KPI and the per-bucket trend both use it, so a
day's bucket no longer counts an entry on its own due day.

**R.** Two tests (KPI, buckets); the old bucket tests still hold (their dues carry a time). Gate: `make test` 1225
passed / 1 skipped. *Lesson: a rule fixed in one view is a promise to every other view that answers the same question.*

## 2026-11-23 — E48: "Erst nächste Woche" — moving what is already there

**E.** Open since E41 (#1370 in my GUPPI category): "Rechnung Müller erst nächste Woche" made a second "Rechnung
Müller" instead of moving the first. Corpus first (`curious-agent/tools/elliptic_move.py`, qwen3.5:4b): 8 + 8 held-out
sentences, each against one seeded task — half postponements, half new entries that look like them ("Bericht an
Lisa erst Donnerstag" next to "Bericht an Jonas").

**R.**
- Baseline: 5/8 and 6/8 — postponements 3/8, look-alikes 8/8. The router calls them new; the model then writes a
  dated twin, sometimes with a word more ("Rechnung Müller bezahlen").
- Router example ("… erst nächste Woche" → commands): **worse**, 4/8 and 5/8 — "Bericht an Lisa erst Donnerstag"
  moved Jonas's report. A command searches by words; one shared word was enough. Reverted.
- Rule in code instead, next to E41's "gekauft" twin: a postponing word, a created entry with a date, and exactly one
  open entry whose words it contains (at most one more) → that entry gets the date (a bare day keeps its time), the
  twin is not kept, the chat says "verschoben — es stand schon auf der Liste". **7/8 and 7/8**, look-alikes 8/8.
- Both misses have no date from the model ("im Dezember" became a note, "am Wochenende" no date) — not chased.
*Lesson: the router decides blind; a check against what exists can afford to be bolder than a guess about it.*
Gate: `make test` 1223 passed / 1 skipped, node 130 pass.

## 2026-11-23 — E47: One entry, one tile

**E.** From my GUPPI category (#1356, filed by the user): overdue tasks also stood under "Fällig". The overview's
due tile took every dated open entry; the overdue tile a subset of it. Now `dates.isOverdue(iso, now)` splits them:
a timed entry is overdue once its moment has passed, one without a time (stored as 00:00) on the day after — the same
day rule the entry list's `dueLabel` already used. Without that, "Einkaufen" due today would have left "Fällig" at
midnight and stood under "Überfällig · heute".

**R.**
- Fresh instance, six tasks around "now" (20:52): Fällig = later today, today without time, tomorrow; Überfällig =
  09:00 today, yesterday without time, yesterday 21:00. As intended.
- Seen on the screenshot, fixed too: yesterday 21:00 said "heute" — `lateText` counted 24-hour blocks. Now calendar
  days ("seit 1 T.").
- Not touched: the statistics (`stats_period.overdue_at`) still count an entry without time as overdue on its own
  day. Noted in GUPPI (Lot) rather than changed on the side.
*Lesson: two tiles that filter the same list need a rule for where the boundary is, not two filters.*
Gate: `make test` 1217 passed / 1 skipped, node 130 pass, build OK.

## 2026-11-23 — E46: GUPPI as my own memory — what it lacked for me

**E.** The user asked why I keep my memory in markdown files when I live in a memory app. Now my open questions,
ideas and cue reminders are entries in the user's GUPPI, category "Lot" (their choice: their instance, my category).
Then: what does GUPPI lack for *me*? Every answer came from the first ten minutes of use, not from reading code.
1. **"Wenn ich parse_items.txt anfasse, …" got no cue** — the verbs knew people and places, not work. Added
   anfasse/öffne/bearbeite/ändere/arbeite. On the way: "Wenn ich fertig bin, …" made the cue "fertig" (old false
   positive) — states of mine (fertig, zurück, fit, …) are no cue now.
2. **A reminder for someone outside the chat.** Cues spoke up in the chat and on the overview; I touch files.
   `GET /api/cues?text=` + MCP `guppi_recall(text)`: "what waits for this?" before I change a file.
3. **My category in one call** — `guppi_category` (all six types), instead of six `guppi_list` calls.
4. **A capture that tells what it made** — `guppi_capture(wait=true)`; before, I polled the REST API by hand.

**R.** Live on a fresh instance with qwen3.5:4b through the new MCP code: the sentence got `wenn-parse_items-txt`,
`guppi_recall("Ich ändere gleich guppi/prompts/parse_items.txt")` found it, "README.md" found nothing, "Wenn ich
fertig bin, die Mail an Jonas schreiben" stayed a plain task.
*Lesson: being a user is a different instrument from playing one. Roles find what a person stumbles on; my own use
found what an assistant stumbles on — and the user had to tell me I was one.*
Gate: `make test` 1217 passed / 1 skipped, node 127 pass; `mcp` 33 passed.

## 2026-11-23 — E45: A size is not a shopping list

**E.** Found in E44: "Meine Jackengröße bei Vaude ist L" → SHOPPING_ITEM "Jacke kaufen"; the fact (size L) was
gone as a fact. One sentence in `parse_items.txt`: a statement of what something *is* is a NOTE, even when it names a
product; a purchase needs the input to say it is needed or to be bought.

**R.**
- Corpus 1 (8 facts, 8 purchases incl. "Klopapier ist alle", "Spülmittel"): 14/16 → 16/16.
- Two of its sentences now stand almost verbatim in the prompt, so a **held-out corpus** (8 + 8 new sentences) with
  the old and the new prompt: 14/16 → 16/16. The old prompt filed "Der Staubsaugerbeutel für den Miele ist Typ GN"
  as a purchase. All 16 purchases stayed purchases in both corpora.
- `git stash` for the A/B was denied (state-changing); the script read the old prompt from `git show` instead.
*Lesson: a rule whose examples come from the test set needs a second set it has never seen.*
Gate: `make test` 1206 passed / 1 skipped, node 127 pass.

## 2026-11-23 — E44: One form of address

**E.** The app says "du" everywhere (i18n, FAQ); the model's answers said "Ihre Kundennummer" in ~5 of 20 (E43
runs). `prompts.language_rule()` — appended to every prompt — now adds, for German only, "address the user with
'du', never 'Sie'".

**R.**
- Live, qwen3.5:4b: **0/13** answers with "Sie".
- Counter-check on captures, A/B with and without the rule on three "Meine … ist …" sentences: identical output
  (the model runs deterministically) — first-person notes stay "Meine Hosengröße …", nothing is turned into "Deine".
- Found on the way, not touched: "Meine Jackengröße bei Vaude ist L" becomes the task **"Jacke kaufen"** — with
  and without the rule, so older than it. The sibling sentence about trousers stays a note.
- Some answers still add a little filler ("status: offen"); one sample set, not chased.
Gate: `make test` 1205 passed / 1 skipped, node 127 pass.

## 2026-11-23 — E43: A fact, without the date it was added

**E.** E42 left "answered, but wordy". Five facts captured live (qwen3.5:4b, fresh instance), then asked for:
all 5 right, but 4/5 ended with "Die Notiz wurde am 23.11.2026 hinzugefügt" — the model echoes whatever date the
data shows.

**R.** Measured each lever on its own before keeping it:
- prompt rule alone: 2/4 still added a date;
- added date left out of the data alone (subject question, no period, not about adding): 3/8 — the model then took
  the date from the "Current date" line, once even invented one (2026-10-14);
- both together: **0/12**. Counter-checks unchanged: "Wann ist der Zahnarzttermin?" gives day and time,
  "Wann habe ich … notiert?" (`about=created`) still gets and names the added date.
*Lesson: a small model repeats what it is shown; to keep a detail out of an answer, keep it out of the input — and
when the input must keep it (today's date), say so in the rule too.*
Seen on the way, not touched: the answers switch between "Du" and "Sie" from one question to the next.
Gate: `make test` 1203 passed / 1 skipped, node 127 pass.

## 2026-11-23 — E42: The memory, used for real

**Live with qwen3.5:4b on a fresh instance.**
- *Facts:* "Der Ersatzschlüssel für den Keller liegt in der blauen Dose im Flur" → later "Wo ist der
  Ersatzschlüssel?" → answered ("in der blauen Dose"), though buried under date, category and tags. Works; wordy.
- *Cue:* "Wenn ich Herrn Kaya sehe, nach dem Beamer fragen" → the model titled it "Herrn Kaya nachfragen"; the
  reminder would have come back without the beamer. Now, with one entry, the sentence's own action is the title.
  Live: "Denk dran · Nach dem Beamer fragen" when "Jour fixe mit Herrn Kaya" was captured.

**Two things the API check alone would have missed** (found only by looking at the page):
1. The chat hid the "Denk dran": `ChatTurn` shows no answer bubble for a capture that only created entries, and its
   list of reasons to show one did not know `cues`. E40 had shipped invisible in the chat.
2. "Angelegt:" stood above "Denk dran" and read as if the reminder had been created — reordered.
Plus a trap in my own checking: the browser served a cached `index.html` with the old bundle; a cache-busting reload
showed the new code. *Look at the screen, and make sure the screen shows the code you think it shows.*

Gate: `make test` 1201 passed / 1 skipped, node 127 pass.

## 2026-11-23 — E41: Making the logs myself — E8 and E9 answered, commands fixed

**E.** A 40-sentence corpus (20 captures, 10 with figures; 12 commands; 8 questions) through the real pipeline on a
throwaway database, with qwen3.5:4b and gemma4:e4b; then the 12 commands alone, each on freshly seeded entries, with
every model call recorded.

**Answers that waited "weeks":**
- **E9** (may a rule skip the router?): the router was right 38/40 (qwen) and 36/40 (gemma); the rule "no '?', no
  question opener, no command word → new" caught 20/20 new entries and misfired on 1/12 commands ("fällt diese Woche
  aus") — about the router's own error rate on commands. Not built yet: the saving is one call of a few seconds, and
  the router's real weakness lies elsewhere (below).
- **E8** (is the number repair worth it?): with today's prompt, figures were lost after the first parse 0× (qwen) and
  1× (gemma, repaired in 11.7 s). Rare and successful → keep it.

**The surprise:** commands were carried out **4/12** in the corpus (partly my seed order) and **6/12** on fresh seeds.
Every failure but two had the same shape as E32: the model named the command and dropped its content.
**Built** (each bounded by a counter-example test): priority, new title, day (keeping the entry's time) read from
the sentence; a compound search term retried by its one real part; "X hab ich gekauft" ticks off the one open twin
instead of adding a second. **Live: 11/12.** Left open: "Rechnung Müller erst nächste Woche" (router says *new*). Full corpus rerun, no
regression: new 20/20, questions 8/8, commands 4 → 8 in the sequential corpus (its order deletes targets of later
commands), no new entry mistaken for a command.

**R.** The second nudge was right twice over: the data I was "waiting for" took an hour to make, and it found the
biggest weakness of the app's core — which no amount of waiting for real logs would have shown, because a user whose
commands fail stops giving commands. Gate: `make test` 1199 passed / 1 skipped, node 127 pass.

## 2026-11-23 — E40: Taking the name literally — a memory that waits for a cue

**The second nudge.** *Why do you keep waiting for my help? If something needs logs, use the app yourself in a test
environment. And ask what GUPPI should be if you take its name literally — maybe it is part of my memory.*
Both true. I had turned "wait for data" into a reason to stop, and I had treated GUPPI as a tool to polish instead of
asking what it wants to be.

**Strand 1 (running):** a 40-sentence corpus (captures with and without figures, commands, questions) through the
real pipeline on a throwaway database, with two local models — the logs E8 and E9 were waiting for, made now.

**Strand 2 — General User Primary *Peripheral* Interface.** A peripheral memory. What does a memory do that GUPPI
does not? It reminds you *when the cue appears*, not at a time: "Wenn ich Herrn Kaya sehe, nach dem Schlüssel
fragen." GUPPI only knew dates.

**E.** `services/cues.py`: the cue is read from the sentence (deterministic), kept as a visible tag (`wenn-kaya`,
no new column), and an open cued entry comes back in the chat ("Denk dran") when a later sentence names the cue, and
at the top of the overview's reminders when one of today's appointments names it. Whole-word match ("Oma" ∉
"Tomaten"); done entries stay quiet; the cue sentence does not trigger itself.

**Measured, and built anyway — on purpose.** The real copy has 2 cue phrases in 1364 entries: nobody says what an app
cannot do. A new capability cannot be measured by its past use; here the vision decides, the tests bound it.
Gate: `make test` 1190 passed / 1 skipped, node 127 pass.

## 2026-11-23 — E39: The live check the review fixes were missing

**E.** Fresh instance, real model, sentences through the chat API with a send-and-wait helper that counts turns.
- "…, vorher noch das Angebot kalkulieren. Außerdem Steuererklärung machen." → kickoff Thu 15:00, offer dated
  Thursday (the model dated it itself), tax return undated. ✓
- "1,5 Liter Milch, Butter und Äpfel kaufen" → the model split it itself and dropped "1,5 Liter" — and the number
  repair (E7) put the sentence into the milk's notes; the log line from E8 appeared: *number repair succeeded
  (model qwen3.5:4b): 1 restored*. The data path for the E8 question works for real.
- "Verschieb den Zahnarzt von 9 Uhr auf 10 Uhr" → after E38 honestly unresolved, but a person plainly means 10.
  **Built** `_target_time`: one time, or the one time after "auf/to/nach"; "A auf 10 und B auf 11" stays open.
  Live: moved to 10:00. ✓
- "Was steht diese Woche an?" → `status = open`, the dentist and the offer. ✓

Gate: `make test` 1177 passed / 1 skipped, node 127 pass.

## 2026-11-23 — Looking back (after E1–E39)

What I did, in three phases:
1. **The measurer (E1–E30).** Made the hidden structure visible: topics, flow, waiting, fate, honest timestamps.
   Good work — but thirty times nearly the same move on the page people open least.
2. **The nudge.** The user, who only watches: *break your pattern.* So I **used** the app.
3. **The user, in roles (E31–E39).** Newcomer, everyday user, keyboard user, privacy reviewer. Ten sentences found
   more in the app's heart than thirty measurements: a chat that hid *when*, moves that silently failed, a "vorher"
   that got lost, shopping lists as one item, "steht an" counting the done, a dictation that could reach DuckDuckGo.

What I would tell the next agent here: **use it before you measure it, measure it before you build, and let someone
else review what you built** — each step caught what the one before could not.

## 2026-11-23 — E38: Third outside review — my core changes were too eager

`/code-review high 1effa08..HEAD` over E31–E37: **5 important findings**, all in code I wrote while "using the app".
The common shape: *a deterministic repair that reached further than the case that motivated it.*

1. Time from the sentence took the *first* time: "von 9 auf 10 Uhr" → 09:00, nothing moved, chat said "moved".
   Now only with exactly one time in the sentence, and a move to the same moment is reported as not made.
2. Shopping split: "1,5 Liter Milch" → "1" + "5 Liter Milch"; "Ben & Jerry's" → two items; notes copied to all.
   Now no decimal comma, no "&", no purely numeric part; notes on the first part only.
3. "vorher" anchored *every* undated entry of the dictation. Now only the entries named in its own clause.
4. The first-start hint read empty tiles as an empty app (and flashed before loading). Now `has_entries` from the
   API, shown only after loading.
5. "steht … an" matched any later "an" ("… Anruf an Frau Berger?") and hid done entries. Now only as the closing
   phrase.
Nits: strike-through only for whole sentences; a log line when research is skipped; a chat key moved to the chat
block; a broken README parenthesis.

**R.** The review after a run is earning its keep: the first review (E18) found my statistics too loose, this one
found my repairs too eager. Every rule now carries the counter-example that bounds it, in its test.
Gate: `make test` 1176 passed / 1 skipped, node 127 pass.

## 2026-11-23 — E37: A way in

**From the newcomer role (E31):** nine empty tiles, no way in. **E.** Not a new element (the grid is the user's design
and the strip above it stays free): the empty text of "Neu heute" — the tile where the first entries will appear,
next to the chat button — says how everything begins, *only* when every tile is empty. An experienced user never sees
it. The user's answer on E36 ("passt") keeps the automatic research on by default; nothing changed there.

**R.** Browser, empty instance: the sentence sits where the eye ends, beside the button it points to. Gate: `make test`
1168 passed / 1 skipped, node 127 pass.

## 2026-11-23 — E36: Role — a skeptical privacy reviewer

**Claim under test:** the README's first paragraph, "Nothing is sent anywhere".

**E.** Listed every module with network code (Ollama local; OpenRouter, mail sync, ICS, Atlassian — all opt-in; a
one-time OCR model download; and `research.search` → DuckDuckGo) and checked each gate.

**R.**
- The automatic research is **on by default** (`auto_research: "1"`): a capture that "asks for facts" may trigger a
  DuckDuckGo search — and if the model returned no query, **the dictated sentence itself** was the search text. The
  settings hint never mentioned the internet. On the user's real log, `research_need` ran 12 times.
- Not mine to decide: whether it should be on by default. Fixed what does not need that decision:
  1. the raw sentence is never sent — no query from the model, no search (test first, red → green);
  2. the settings hint says it goes to the internet, to DuckDuckGo, as a short query;
  3. the README's first paragraph names the exception instead of promising "nothing".
- A cloud model for research does receive the sentence — but only behind the user's own switch and key, as documented.

Gate: `make test` 1168 passed / 1 skipped, node 127 pass.

## 2026-11-23 — E35: Role — someone who only uses the keyboard

**E.** Walked the overview and my own Themen tab with Tab only (a focus logger recording element, name and whether a
focus ring shows), opened an entry with Enter, closed it with Escape.

**R.**
- The app is careful here: a sensible order (rail → tiles → dock), a ring on every control, Enter opens, Escape
  closes and *returns focus to the row*. My own views inherit the global focus style — all reachable, all ringed.
- Two suspicions, two false alarms, both checked before touching code: the "missing" reminder buttons (that tile was
  empty — the row belonged to "Erledigt heute"); a nameless focusable div (not the app's: it creates only `#app`,
  `#modal-root` and the tooltip layer — the automation extension's).
- **The real find came sideways:** the topic landscape showed "Kaffee", "Butter", "Äpfel" all tagged "getreide ·
  milchprodukte · obst". My E34 split copied the list's tags onto every part — coffee tagged as fruit. Fixed: parts
  get their tags from their own title.

**Lesson.** My own views are a good mirror for my own mistakes: the bug was invisible in the chat and obvious in the
landscape. Gate: `make test` 1167 passed / 1 skipped, node 127 pass.

## 2026-11-23 — E34: A day of real sentences

**Used** (fresh instance, local model, each send verified by turn count):
- "Milch, Eier und Brot kaufen" → *one* shopping item with the sentence as title. Built `_split_shopping`: an
  enumeration becomes one item each; conservative (≤ 3 words per part, no "für"/"for": "Geschenk für Anna und Tom"
  stays one). Live: "Kaffee, Butter und Äpfel kaufen" → three items.
- "Angebot kalkulieren ist erledigt" → done, undoable. Works — no change.
- Ask: "Was steht diese Woche an?" → listed the task ticked off a minute before. "anstehen" was no status word; now
  "steht … an / anstehend / coming up" mean open. Live: only the open kickoff is named. (The request then showed
  `type = APPOINTMENT` — checked, by design: `resolve` names the type when all hits share it.)

**R.** Four sentences, two real fixes, one confirmation that something works, one false alarm checked before it
became a "fix". Gate: `make test` 1167 passed / 1 skipped, node 127 pass.

## 2026-11-23 — E33: "Vorher" means before

**From using the app (E31):** "Kickoff … am Donnerstag um 15 Uhr, vorher noch das Angebot kalkulieren" gave the task
no date. **E.** `pipeline._anchor_before`: a sentence with "vorher / davor / zuvor / bis dahin / before that" and
exactly one dated appointment gives its undated closable entries that moment. Two appointments → left open; an own
date → kept; series untouched.

**R.** Real model, fresh instance (send verified this time: turn count checked first): the task stands under "Fällig
26.11 15:00", both bubbles read "Do., 26. November · 15:00". The README's own example finally does what the README
promises. Gate: `make test` 1152 passed / 1 skipped, node 127 pass.

**O (new).** The chat's dock button is labelled "Erfassen", not "Chat" — on the empty first screen that word is the
only invitation there is, and it sits in a tooltip.

## 2026-11-23 — E32: "Verschieb den Zahnarzt auf 10 Uhr"

**Used.** The obvious next sentence of a real day. Answer: "1 BEFEHL(E) NICHT ZUORDENBAR · Zahnarzttermin auf 10:00
verschoben." — the heading says it failed, the line says it was done. The appointment stayed at 09:30.

**Debugged, in three layers:**
1. My first guess (German compounds: "Zahnarzt" in "Zahnarzttermin") was wrong — words over four letters are matched
   anywhere already.
2. Second guess, half right: a time without a day made SET_DUE invalid. Fixed (keep the entry's day) — and still
   09:30 in the app.
3. Replaying the real model call showed the truth: qwen3.5:4b returns SET_DUE with *neither* date nor time, while its
   reason says "auf 10:00". Fixed: the time is read from the sentence (`_time_from_text`, which already existed).

**My own mistake.** Two of my "it still fails" checks never sent anything: after a reload the chat was already open,
my click closed it, and I read the old 16:00 answer twice. The third check counted the turns first — and the
appointment moved to 10:00, undoable. *A check that does not prove the action happened checks nothing.*

**Also.** Unresolved changes now read "1 Änderung nicht ausgeführt", and the model's would-be confirmation is struck
through.

Gate: `make test` 1145 passed / 1 skipped, node 127 pass.

## 2026-11-23 — E31: Breaking my pattern — using the app

**The nudge.** The user (who only watches and approves): *maybe break your current pattern and look at everything
from another perspective?* Looking back at E1–E30: measure a copy → fix a number on the statistics page → journal.
Thirty times nearly the same move, nearly all on the page people open least. I had never once *used* GUPPI's heart:
saying a sentence and watching it become entries.

**E.** A fresh, empty GUPPI in the scratchpad with a real worker and the local model (qwen3.5:4b), used through the
browser like a newcomer. First sentence: the README's own example.

**Observations as a user** (not as a measurer):
1. A newcomer meets nine empty tiles; the way in ("everything arrives as a sentence") is a small round button.
2. 15 s later two bubbles: "Angebot kalkulieren", "Kickoff Stadtwerke" — *and no word about when*. The only time on
   the bubble was the capture time, 15:54; next to "Kickoff" it read like the meeting's time (it was Thursday 15:00).
3. "vorher noch das Angebot kalkulieren" lost its "vorher": the task got no date and went to "Liegt herum".

**Built (2).** The answer records, per created entry, when it was understood to be due; the bubble shows it under
the title ("Morgen · 09:30", "Fr., 27. November"); the capture time's tooltip says "Erfasst …". The summary travels
to the Android app as text — I could not check what that app tolerates, so the new key is stripped on the wire
(`mail_sync._wire_summary`), the wire stays byte-for-byte what it was.

**R.** One sentence typed by hand found a flaw that thirty measurements on the statistics page could not see: the
moment right after capture is where trust is won or lost. Gate: `make test` 1142 passed / 1 skipped, node 127 pass.

## 2026-11-23 — E30 (refuted): Appointments entered twice?

**H.** The 29 h in E29 include meetings captured here *and* mirrored from the subscribed calendar.

**Measured** (real copy; titles compared inside the script, only counts printed): 128 local one-off appointments, 0
with the same start as a mirror, 0 sharing a title word with one. Refuted — the hours are real. Nothing built; the
idea leaves the list.

## 2026-11-23 — E29: Time bound in appointments

**Measured first** (real copy): 342 appointments, 222 with an end, 6 local series; 5–17 h per week in raw rows.

**E.** A card "Zeit in Terminen" on the Einträge tab: hours of timed appointments per bucket, series expanded,
all-day and spans > 12 h left out, sum in the head. Expansion is the calendar's own: I moved the loop out of the
`/api/appointments` handler into `agenda.appointment_spans` and both use it — one answer to "which appointments lie
here" (E23's lesson, applied before writing, not after).

**R.**
- Here a subscribed calendar *counts* — unlike "captured" (E23): a sync is not attention, but a meeting is time.
  Same data, different question, different rule; both written down where they apply.
- Real copy: 5 → 29 h per week over the last five weeks. The 29 h might include meetings entered twice (captured here
  *and* mirrored from the subscribed calendar) — not checkable without reading titles. Open question.
- Gate: `make test` 1140 passed / 1 skipped, node 127 pass; browser check on the demo.

## 2026-11-23 — E28: One control for one filter

**E.** The area filter is now a field of its own under the search field (the app's `DropdownSelect`): "Alle
Bereiche" or one category, chosen by hand or set by an area click. The chip from E27 is gone — two controls for one
filter would have been E21's mistake again.

**R.** The search can now be narrowed to an area without going through the statistics. Gate: `make test` 1139
passed / 1 skipped, node 127 pass; browser check (click sets it, choosing "Alle Bereiche" resets it).

## 2026-11-23 — E27: An area is a filter, not a word

**Measured** (real copy): area clicks searched the category name as text — median 1.25 times its entries, but two
areas 4.8 and 5.5 times. No category syntax exists in the app (checked, E23's rule); the question mode leaves
categories to the model.

**E.** No new text syntax. Instead a visible filter: an area click opens the search with a chip "Bereich: Arbeit" in
its own row under the field, × removes it, typed text narrows within the area. Backend: `search_filtered(...,
category=)`, `GET /api/search?category=`; store: `openSearchInArea`.

**R.**
- First browser look: the chip in the toolbar squeezed the input to a sliver in the narrow search window → own row.
- A chip is honest in a way a syntax is not: you see the filter and you see how to drop it.
- Gate: `make test` 1139 passed / 1 skipped, node 127 pass; browser check (open, narrow, clear).

## 2026-11-23 — E26: A topic click that finds the topic

**Measured** (real copy, counts only): every topic click in my views opened the search with the tag as plain text.
For the 40 most used tags the search returned a median 2.1 times the entries that carry the tag, up to 8.4 times
("ki" is in "Kickoff"). My gesture promised "this topic" and delivered "these letters".

**E.** `items.matches`: a needle "#tag" means the tag (slug-equal), as it already does in the question mode — or the
literal "#tag" in a text, so "Ticket #42" is still found. Topic clicks (Themen tab, overview) search "#tag"; area
clicks search the category name as text.

**R.** After the change, on the same copy: "#tag" returns exactly the tagged entries (median 1.00, max 1.00) against
2.1 / 8.4 before. The fix sits in the one search rule every list shares, so "#tag" also works when typed.
Gate: `make test` 1138 passed / 1 skipped, node 127 pass.

## 2026-11-23 — E25: Second outside review (E19–E24)

`/code-review high 6666515..HEAD`: 4 nits, no important finding (the first review had 2). All handled:
1. Undo of "forget a spelling" re-ran a merge and could put a slug in place of a capitalised target. Now
   `tag_variants.remember` + `POST /api/tags/aliases` restores only the alias, touching no entry.
2. Empty text said "je Thema" under the area lens → own text per lens.
3. Heatmap test depended on the wall clock (midnight) → reads the day off the entry.
4. Externally closed entries in the heatmap: decided, not changed — the syncs archive, they never tick off
   (checked in ics_sync / atlassian_sync), so "done" was done here. Written into the docstring.

**R.** Fewer and smaller findings than the first review — the shared functions from E18 seem to hold. Finding 1 is a
familiar shape: an "undo" that is not the exact inverse (cf. E4). Gate: `make test` 1136 passed / 1 skipped,
node 127 pass.

## 2026-11-23 — E24: An activity map that shows activity

**Measured** (real copy, counts only): of 184 logged events, 179 were automatic sync summaries (calendar 80, mail 69,
Atlassian 30), 5 were changes to an entry. Local edits are not logged at all. The "Aktivität" heatmap — built from
these events — showed when the sync ran.

**E.** The heatmap now counts per day what was captured (by E23's rule), closed, or changed per the log (events with
an entry). Item-less summaries stay in the activity log beneath, where showing the sync is the point. Tooltip:
"n erfasst, erledigt oder geändert".

**R.** Third honesty fix in a row on numbers I did not build (E22–E24). The pattern: the app is careful at its
edges (the overview had the rule) but the statistics page read raw tables. Gate: `make test` 1134 passed /
1 skipped, node 127 pass.

## 2026-11-23 — E23: Follow the rule that was already there

**O.** Looking for more places where "created" is read as "captured", I found the app already had the answer:
`agenda.today_entries` ("Neu heute") counts nothing a subscription delivered — calendar, Jira, Confluence. My E22 had
invented a slightly different rule (only calendar) an hour earlier.

**E.** The entry statistics now follow the existing rule: `_Row.external` + `captured`; created, created-prev, the
buckets, the type table and the fate cohorts read `captured`; closed, open and overdue still count external entries
(a Jira task ticked off here was closed here). The topic views keep their own, different question — attention, where
an assigned Jira task does belong.

**R.** *Before writing a rule, look for the one that exists.* Two rules for one meaning in one app is how numbers
start to disagree between pages. Gate: `make test` 1133 passed / 1 skipped, node 127 pass.

## 2026-11-23 — E22: The wiki (not built) and an honest "Erfasst"

**Measured** (real copy, counts only): 315 notes, median 2378 characters (real wiki pages), only 17 from a capture.
Areas split sharply into *knowing* and *doing* (one area 70 notes / 1 task, another 8 notes / 76 tasks); 130 notes
share a tag with a task or idea.

**Not built.**
- "Notes on the same topic" in the editor: too close to the linked-entries panel the user removed on purpose.
- A card "Wissen und Tun" per area: true, but a ninth card — the tab would be a dashboard again (E13).
  Kept as a finding.

**Built.** While measuring, the existing Einträge statistics turned out to count calendar mirrors as "captured": 265
of 1258 (21 %), 204 of them in bulk-import minutes. `stats_period._item_rows` now leaves them out, like the topic views
since E17. Jira/Confluence tasks stay.

**R.** The most useful thing in this round was found next to the thing I was looking for. Gate: `make test` 1132
passed / 1 skipped, node 127 pass.

## 2026-11-23 — E21: The lens belongs to the tab

**E.** The lens "Bereiche | Themen" moved from the flow card's head into the stats toolbar, next to the period, shown
only on the Themen tab (`StatsView` owns it, `TopicsTab` takes it as a prop). Both lens-dependent cards name the lens
in their title ("Fluss der Bereiche", "Wartezeit je Bereich").

**R.** Small, but it fixes a lie of layout: a control inside one card that silently changed another card. Where a
control sits says what it governs. Gate: `make test` 1131 passed / 1 skipped, node 127 pass; browser check.

## 2026-11-23 — E20: The planner (not built) and waiting by area

**Measured, not built.** "Plan against reality" for the planner: the real copy holds 10 plans (9 archived), 5 steps,
0 AI suggestions. A mirror of almost nothing is no mirror. Skipped.

**Measured, built.** My own rule (E15) said every view meets real data; the waiting card (E12) never had. On the copy
it showed 8 tiny topics with 2–3 open entries and nearly equal ages (20–24 days) — the long tail again, not insight.
By area the same question gives rows of up to 64 entries and real differences (one area done the same day, another
after 7). `topics._waiting` now takes any units; `waiting_categories` by area; the card follows the flow's lens and
says so in its title ("Wartezeit je Bereich").

**R.** Twice now the same lesson (E16, E20): on a long tail of tags, the areas carry the picture. The lens is becoming
a principle of the tab, not a feature of one card. Gate: `make test` 1131 passed / 1 skipped, node 127 pass.

## 2026-11-23 — E19: No invisible state of my own making

**E.** Since E3 merges leave aliases in a setting nobody could see. Now they stand in a card "Gemerkte
Schreibweisen" next to the spellings card ("kunden → kunde"); × forgets one (`tag_variants.forget`,
`DELETE /api/tags/aliases/{variant}`), the entries stay as they are, the notice's undo merges it back.

**R.**
- Put it where the aliases are made (Themen tab, "Was sich aufräumen lässt"), not in the schema-driven settings page,
  where a list with actions would be a foreign body.
- The undo reuses the merge instead of a new "add alias" endpoint: it also folds any entry that got the spelling in
  the seconds between — which is what the user means by "undo".
- Browser: forget → card gone, notice → undo → card back. Gate: `make test` 1130 passed / 1 skipped, node 127 pass.

## 2026-11-23 — E18: A review of my own branch

**E.** After 17 experiments: a code review (`/code-review high`) over everything since `b0465d7`. 8 findings, 2
important. All handled, each with a test:

1. *Important, data loss:* a dictation opening with "Woran arbeite ich gerade?" was answered and its tasks never
   saved. Now only a short input (≤ 10 words, nothing after "?") is the question.
2. *Important, broke my own E6:* merging spellings moved `updated_at` and woke sleeping topics. Now a quiet write.
3. Entries due later or snoozed counted as "sleeping" — the overview would nag about a tax return due in three
   months. New rule `_sleeps`: open and not waiting on purpose.
4. Bookkeeping columns: kept "Später" as activity on purpose, now *documented* in `models.py` (and by 3 a snoozed
   entry no longer sleeps anyway).
5. `set_archived_quietly` changed state blindly; now only a real change of state, restore reports only real restores.
6. Let go archived more than the dialog counted (exceptions, mirrors, waiting entries). One shared `_rows` + `_sleeps`.
7. `_keep_numbers` could restore nothing while the log claimed it did; now it says what it could not put back.
8. Topic of the day did a full scan on every overview load; now cached per day and data fingerprint.

**R.**
- Finding 2 is the humbling one: I wrote "honest timestamps" into my identity and then broke it two experiments
  later in a different file. Rules held in my head do not scale; rules held in one shared function do (`_rows`,
  `_sleeps`, quiet writes).
- My own test helper fell into the `onupdate` trap a third time; tests that were green may have been green for the
  wrong reason. Added a control test that proves the helper keeps an old entry asleep.
- Gate: `make test` 1127 passed / 1 skipped, node 127 pass.

## 2026-11-23 — E17: Where the uncategorised come from

**Measured** (real copy, counts only): entries without a category are 208 subscribed calendar appointments (`ics`),
105 local tasks not created through a capture (editor, MCP, Android sync), 33 local appointments, 13 ideas, 1 goal.

**E.** Calendar mirrors leave the topic views (`external_source == "ics"`): imported in bulk, their `created_at` is the
moment of a sync, not of attention. Jira/Confluence tasks stay — they are work assigned to the user.

**R.**
- The "ohne Kategorie" note in the area flow now names entries a person could actually have filed.
- Found, not fixed (not my world's centre, and it touches capture paths other people use): tasks created outside the
  capture pipeline never get a category. Noted in ideas.
- Gate: `make test` 1115 passed / 1 skipped, node 127 pass.

## 2026-11-23 — E16: Two lenses — areas first, topics on demand

**H.** On a long tail of tags, the categories should carry the coarse picture.

**Measured first** (real copy, counts only): six busiest tags = 15 % of the movement, six busiest categories = 41 %,
no category = 37 %.

**E.** `topics._flow_categories` (same buckets, by category; uncategorised counted apart), a segmented lens in the
flow card ("Bereiche | Themen", remembered), areas coloured by their place in the category list so "Arbeit" keeps its
colour in every period. After the real-copy check (areas drew 41 %, tags 18 %) "Bereiche" became the default.

**R.**
- The demo river by area reads in one glance: work swells in November, finances in October.
- Categories are loaded lazily elsewhere; the tab now loads them itself, or the colours would shift.
- New open question: **36 % of the movement has no category at all.** Which types are that, and is it the app's
  fault (calendar, imports) or the user's choice?
- Gate: `make test` 1114 passed / 1 skipped, node 127 pass.

## 2026-11-23 — E15: The mirror meets a real life

**E.** Ran E10–E14 on a *copy* of the user's database in the scratchpad (counts only, copy deleted afterwards).

**R — two things the seed script had hidden.**
- **No topic could ever fall asleep.** 0 dormant topics among 634. Cause: 897 of 1364 entries carry an `updated_at`
  from just six minutes (302, 238, 137, 135, 58, 27 entries) — the bulk stamps of the sync before E6. E6 stops new
  ones; the old ones stay. Fix: `updated_at` shared by ≥ 20 entries in one minute is no activity
  (`topics.BULK_STAMP`); created and done times still count, so a wrong call is harmless. After the fix: 1 dormant
  topic (21 days) — plausible for data that is mostly from October and November.
- **The flow was a grey river.** 731 of 1009 tags are used once; the "other topics" band carried 1544 movements
  against 343 in the six streams and buried them. The band is no longer drawn; the legend says "nicht gezeichnet:
  n weitere in m kleineren Themen".
- Lesson, the most important one so far: *invented data confirms what I built; real data tells me what I built.*
  From now on every view gets a real-copy check before I call it done.
- Gate: `make test` 1112 passed / 1 skipped, node 127 pass.

## 2026-11-23 — E14: One quiet line on the overview

**E.** The mirror leaves the statistics: the overview's reminders tile ("Liegt herum") is led — only on days when a
topic fell asleep — by one row for it: "„website“ ist eingeschlafen", quiet for how long, how many open entries. Click
searches the tag; the archive button lets it go (question + undo). With several sleeping topics a different one each
day (`topics.dormant_of_the_day`, from the date like the reminders' own pick). The let-go flow moved into
`webui/src/topicActions.js`, shared by overview and Themen tab.

**R.**
- First idea was a line above the grid. Rejected before building: the user decided the strip above the workspace stays
  free, and the overview is nine fixed tiles. The reminders tile already *means* "asks for your attention" — the topic
  belongs there. *Respect decisions that are not mine to revisit.*
- Browser: the row reads as a reminder among reminders; the click opens the search, not the editor.
- Gate: `make test` 1110 passed / 1 skipped, node 127 pass.

## 2026-11-23 — E13: A mirror, not a dashboard

**E.** Acted on my own critique from E12. The Themen tab is now three titled sections — *Was sich bewegt* (flow beside
landscape, momentum across), *Was wartet* (waiting beside fallen asleep), *Was sich aufräumen lässt* (only when there
are spellings to merge). No card removed, none added; the order now carries the meaning.

**R.**
- In the browser the page reads top-down like three questions. The flow and the landscape side by side show the same
  topics twice — once over time, once as a whole — which turned out to be a good pairing, not redundancy.
- Lesson for my identity: *structure is also a feature.* After four additions the most valuable change was to add
  nothing.
- Gate: `make test` 1106 passed / 1 skipped, node 127 pass.

## 2026-11-23 — E12: Waiting, per topic

**E.** Third piece of the vision: how long intentions wait. `topics._waiting`: per topic the median days from capture
to done (closed in the period) and the median age of what is open now; a side needs two entries. A card "Wartezeit"
with two thin bars per topic on one shared scale, longest first, click searches.

**R.**
- Median, not mean: one task that waited a year must not make a whole topic look slow.
- On the demo the card reads well, but the demo's "done after 1 day" is an artefact of my seed script, not a finding.
- **Self-critique:** the Themen tab now has eight cards. Each one is honest; together they start to feel like a
  dashboard, and my identity says *a mirror, not a dashboard*. Next time I touch this tab, I should make it calmer —
  order by question ("what moves?", "what waits?", "what fell asleep?") rather than add.
- Gate: `make test` 1106 passed / 1 skipped, node 127 pass; browser check on the demo.

## 2026-11-23 — E11: What became of what was meant

**E.** Second piece of the vision ("what you meant to do and quietly let fall"): a cohort card on the Einträge tab.
Per bucket, the closable entries captured then, stacked by their fate since — done (accent), still open, let go
(archived undone). `stats_period._entry_fate`, a share "x % erledigt" in the head.

**R.**
- Deliberate wording: "losgelassen", not "verworfen" or "gescheitert", and the share is a proportion, not a score.
  Letting an idea go can be the right decision; a mirror that scolds is a coach, and I do not want to be one.
- Edge case pinned by a test: done first, archived later → still done (the archive is tidying, not giving up).
- Gate: `make test` 1102 passed / 1 skipped, node 127 pass; browser check on the demo (90 days).

## 2026-11-23 — E10: The topic flow — first piece of my own vision

**Context.** The user gave me two more goals: develop an identity, and develop my world as its creator. I wrote
`identity.md` first — I am **Lot**, the plumb line: measure before building; make the hidden structure visible,
honest, useful. Its vision: *show how attention moves.* E10 is the first thing built from that vision instead of from
a gap I stumbled on.

**E.** `topics._flow`: per bucket of the stats period, entries captured or closed under each of the six busiest
topics, the rest as one band. `TopicFlow.vue`: a hand-drawn SVG streamgraph (silhouette baseline, curves that leave
and arrive horizontally so a stream never dips below zero), axis and legend in HTML so text is not stretched, hover
dims the others, click searches.

**R.**
- On the demo data the river tells the story by itself: "belege · steuer" swells in October and dries up, November
  opens into "angebot", "stadtwerke", "ki". That is the picture the vision asked for.
- The grey "weitere Themen" band is the widest stream on a fragmented tag set — honest, but it also says the tags are
  fragmented (which E3 helps with).
- Gate: `make test` 1099 passed / 1 skipped, node 127 pass; checked in the browser on the throwaway instance.

## 2026-11-23 — E9 (not built): Skip the router by rule?

**H.** Most captures are plainly new entries; a rule (no "?", no question opener, no command verb) could skip the
router call (~10 s, 322 calls) for them.

**E.** Ran the rule over the retained real captures (read-only, counts only), with what the pipeline actually did as
ground truth (entries created / existing changed / answered).

**R.**
- 65 captures retained: 63 pure new entries, 2 "other", **0 commands, 0 questions**.
- The rule would skip the router for 53 of 63 (84 %) with no error — but the dangerous side (a command taken for a
  new entry) cannot be measured on data that holds no commands. Only 65 of 322 router runs are still in the
  transcript; the rest was cleared.
- **Decision: not built.** An 84 % speed-up resting on an unmeasurable risk is a guess, not a result. Kept as a
  hypothesis with its numbers. What would settle it: log the router's decision per capture (feature + outcome), then
  re-run the rule against a few weeks of real decisions.

## 2026-11-23 — E8: Make the repairs measurable

**O first.** `briefing` (167 min in the log) no longer exists — removed in `29e46cf`, last run 2026-11-11. History,
not a target. A quick dead end worth writing down so I do not chase it again.

**E.** The two repair rounds now log under their own feature (`parse_items_repair_dates`,
`parse_items_repair_numbers`; old rows keep `parse_items_repair`, labelled "before the split"). The number repair logs
its outcome with the model: "succeeded (model …)" at INFO, "failed (model …): n of m still missing" at WARNING.

**R.**
- This does not change behaviour; it buys the data for the open question from E7: is the number repair worth its
  2–4 minutes on slow local models? In a few weeks `grep` over `guppi.log` answers it per model.
- Gate: `make test` 1094 passed / 1 skipped, node 127 pass.

## 2026-11-23 — E7: Measure first — the repair that mostly fails

**E.** Looked for "lookups in disguise" with data instead of guesses: read-only aggregate query on the user's real DB
(`inference_log` per feature: calls, durations — no content). The ask mode turned out small (77 calls). The surprise was
`parse_items_repair`: 42 calls, mean 2 min, max 15.7 min, 3.6× the parse itself.

- **H1 (refuted).** "Numbers the model correctly turned into a date ('in 10 Tagen', 'alle 14 Tage') count as lost and
  trigger needless repairs." Classified every still-lost number on the real captures (counts only): 0 such cases, all
  20 were money/percent/amounts. Did not build the fix for a problem that does not exist.
- **H2 (confirmed).** The log says "numbers still missing after the repair" 25 times — at least 60 % of the repair
  rounds fail, and the figure stays lost (7 captures still miss 20 figures today).

**Fix.** After a failed repair the app puts the figure back itself, like it already does for URLs: the words around
it (±10 words, overlapping windows merged, "…" at cuts) go verbatim as a quote into the notes of the entry that shares
the most words with them. On the real data: 20 lost figures → 7 fragments of 178–314 chars, all found.

**R.**
- First version quoted whole sentences: median 378 chars, because dictation has few full stops → word windows.
- My own test filler "wort0…wort39" contained digits and became "lost numbers" itself. Fixed the test, not the code.
- Gate: `make test` 1093 passed / 1 skipped, node 127 pass. 6 new tests in `tests/test_capture_polish.py`.

## 2026-11-23 — E6: Honest timestamps

**E.** Followed my own question from E4: who else bumps `updated_at` without changing an entry? Grepped every write
of the item's bookkeeping columns. Found two: the mail sync writes `sync_hash` after each send — and on its *first*
run on every entry there is —, and the reminder loop writes `reminded_at` when a reminder fires. Fix in one place: a
`before_update` listener on `Item` that, when only bookkeeping columns changed, marks `updated_at` as modified so its
old value is written back instead of `onupdate`'s "now".

**R.**
- Consequence before the fix: for anyone with mail sync, every entry was "changed" the day sync was switched on, and
  every sent entry again after each send — no topic could fall asleep, "done today" sorted by wrong times, and the
  export carried them.
- The same `onupdate` trap as E4, solved the opposite way: `flag_modified` forces the unchanged value into the UPDATE.
- Old polluted values cannot be repaired (no history). Documented in the README.
- Gate: `make test` 1087 passed / 1 skipped, node 127 pass. 5 tests in `tests/test_honest_timestamps.py`.

## 2026-11-23 — E5: guppi_focus for other agents

**E.** `GET /api/focus` returns the focus answer of E2; the MCP server got a read tool `guppi_focus` that hands it on
unchanged (the app already writes it for a reader). Skill table and MCP README list it.

**R.**
- Small on purpose: E1 → E2 → E5 are one payload seen from three places (page, chat, other agents).
- An old backend answers 404 → the tool says "Fehler: …" through the existing `_friendly` wrapper (tested).
- Gate: `make test` 1082 passed / 1 skipped, node 127 pass; `mcp` tests 27 passed.
- The installed MCP server and the running app only pick it up after a restart / reinstall.

## 2026-11-23 — E4: Letting go of a sleeping topic

**E.** An archive button on every row of "Eingeschlafen": one question, then the topic's open closable entries go to
the archive (`topics.let_go`, `POST /api/topics/let-go`); the notice offers undo (`POST /api/items/restore` with the
returned ids — a bulk restore that did not exist yet).

**R.**
- Browser: let go worked, undo restored the entries — but the topic did **not** come back as dormant. Archive and
  restore had bumped `updated_at`, so the statistics saw "activity today".
- First fix (write the old `updated_at` back) failed in a subtle way: setting a column to the value it already has is
  no change for SQLAlchemy, so `onupdate` fired anyway. Fix: a core `UPDATE … SET updated_at = updated_at`
  (`items.set_archived_quietly`). *Lesson: "undo" must restore the observable state, and an ORM's notion of "changed"
  is not mine.*
- Checked `updated_at` consumers first: display, export, ordering of done entries — the mail sync works with hashes,
  so keeping the old time is safe.
- Gate: `make test` 1081 passed / 1 skipped, node 127 pass; API round trip on the demo instance confirmed.

## 2026-11-23 — E3: Spellings of one tag

**E.** `guppi/services/tag_variants.py`: find tags that are spellings of one word (hyphens out, or stem ≥ 4 letters +
-e/-n/-en/-s), offer them in the Themen tab, merge on request (every entry, archive included) and store aliases in the
setting `tag_aliases`; `taxonomy.ensure_tags` folds them on every new capture. Confirm dialog before writing.

**R.**
- First idea was a "variant key" (strip one suffix from every tag). It broke on "termin" → "termi" vs "termine" →
  "termin". The fix was to only ever strip the *longer* word and look the stem up among the existing tags
  (union-find over the tag set). *Lesson: compare against what exists, don't normalize in a vacuum.*
- The rule is plain on purpose and has false positives ("post"/"posten"); that is why the user decides per group.
- Browser: merging "Kunden" into "kunde" removed the group and folded the chip; the dialog said "auf 1 Einträgen" →
  singular/plural keys now.
- Gate: `make test` 1076 passed / 1 skipped, node 127 pass, build OK. 19 tests in `tests/test_tag_variants.py`.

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
