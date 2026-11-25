# GUPPI

**General Unit Primary Peripheral Interface** — the local-first AI work organizer.

Everything you have to do arrives as a sentence — in a meeting, on the way to the car, in the middle of something else.
Task managers make you stop and fill in a form instead, so it never gets written down.

GUPPI takes the sentence. You type or dictate "Kickoff Stadtwerke am Donnerstag um 15 Uhr, vorher noch das
Angebot kalkulieren" and a local AI turns it into an appointment and a task, with date, category and tags. The
models run on your own machine via [Ollama](https://ollama.com), the data lives in one SQLite file next to them.
Nothing leaves it unless a setting says so — mail sync, calendar subscription, Jira/Confluence and the cloud model
are off until you set them up. **One exception is on by default:** the automatic research. When a capture asks for
facts the app cannot know (a price, a version, a law), a short search query written by the model — never the
sentence itself — goes to DuckDuckGo; switch it off under Settings → "Automatische Recherche".

## What it does

- **Capture** — one input for everything. The AI decides what an entry is (task, appointment, idea, goal, note), when it
  is due and where it belongs: **every entry gets at least one tag per topic it is about** — the model names them, the
  app guarantees them (services/taxonomy.py) and folds a new spelling onto the one already in use, so filtering does not
  fragment. **Tasks, ideas, goals and notes are filed under a short list of general categories** (Arbeit, Software & IT,
  KI, Gesundheit, Wissen, Politik & Gesellschaft, Finanzen & Recht, Haushalt & Wohnen, Freizeit, Persönliches — the
  `categories` setting, one per line, extendable from the editor with "Neue Kategorie …" and deletable there with the
  bin next to each name — the entries filed under a deleted category lose it and stand under "Unsortiert"). The model's
  output is
  restricted to that list or null (llm/schemas.parsed_items_schema); an entry no category fits stands under
  "Unsortiert", and the last sentence of the chat answer names it. Every list view groups its entries by category in
  folding sections, like the shopping lists — folded at first, an opened one marked across the whole tile; the finer
  distinction lives in the tags. A row dragged onto another group moves there (shopping items onto another list); a
  category that is not on the list takes no drop, and dragging the row back is the undo. Shopping items keep their list
  name — a captured one goes on the default list "Einkauf", since the model can only name general areas — and
  appointments their category (`Kalender` included). Migration 0012 moved the old free-text categories of these
  four types into their tags. **What is stored is written, not dictated**: filler words, false starts and repetitions
  are taken out, punctuation and case fixed, and material with several points comes back as headings and bullets — while
  the content itself stays put. Numbers are counted afterwards, and a capture whose notes lost a figure goes back to the
  model once — and when the figure is still missing after that round (on the measured machine at least 25 of 42
  rounds, at two to four minutes each), the app puts the words around it into the notes itself, verbatim as a quote
  ("> … der Betrag ist 4488 Euro …"), in the entry that shares the most words with them (measured on a dictation: "also ähm das angebot muss bis freitag raus ja und dann…" became two clean
  entries, 8 % and 4488 intact). A URL the model dropped is appended to the notes by the app itself, without a second
  call, and a bare link to an image file (`.png`, `.jpg`, `.gif`, `.webp`, `.svg`) is shown as the image wherever
  markdown is rendered. Every capture can be undone.
- **Ask** — questions answered from your own entries, **including their notes**: a wiki page *is* its text, so a
  question about a decision, a number or a name is answered from there and not from the heading. Read-only: asking can
  never create or change anything. "Was steht diese Woche an?" asks for what is still open — a task ticked off a minute ago is not "anstehend". A period in a question means one of two dates, and both work: when an entry is due (
  "what is on next week") or when it was added ("what did I capture today") — a freshly captured entry usually has no
  due date at all. Categories and tags are filters, not search words: "was ist in der Kategorie Arbeit offen?" and
  "was habe ich mit #kunde?" cross the period with the category or tag instead of mixing everything together.
- **Entries as context** — drag up to five list entries into the chat input; each becomes a small badge (✕ removes it, a
  click opens the entry in the editor dialog) and travels with the message (`captures.context_items`, migration
  0013). Ask answers with them in a section of their own, Capture applies a change to an attached entry instead of
  searching for it by its words, Research takes them as background — and sends them along with the search request, to a
  cloud model too if one is set for research. Review and Meeting take none. A sent bubble keeps the badges; one whose
  entry was deleted since is struck through.
- **Open tasks, ready to hand over** — "which tasks are still open" is answered from the database, not guessed by a
  model, so it is exact and works with Ollama switched off. "offene Aufgaben zu stadtwerke" narrows it to one topic. The
  answer carries the whole list as one prompt — numbered, with weekday and due time, priority, category, tags and
  notes — one button away from the clipboard, for whichever model you plan with.
- **"Woran arbeite ich gerade?"** — answered from the tags, not by a model (services/focus.py): the five busiest
  topics of the last 14 days with what was added, closed and is still open, the topics they travel with, and up to
  three topics that fell asleep with open entries. Exact, instant, and the same with Ollama switched off. Only a short
  input (ten words at most, nothing after its question mark) that opens as a question about your own focus or topics
  counts ("Was beschäftigt mich?", "Welche Themen
  habe ich?", "What am I working on?"); "Themen für das Meeting sammeln" stays a task. The full picture is the
  **Themen** tab of the statistics.
- **Reminders that wait for a cue, not a time** — "Wenn ich Herrn Kaya sehe, nach dem Schlüssel fragen": a memory
  brings that back when Kaya turns up, not at nine o'clock. A sentence opening with "wenn/sobald ich … sehe / treffe /
  spreche / anrufe / besuche / bin / anfasse / bearbeite …" keeps its cue as a visible tag on the entry it created (`wenn-kaya`; searchable,
  removable like any tag — services/cues.py, no model involved); with one entry, its title is the sentence's own
  action ("Nach dem Beamer fragen" — the small model had made it "Herrn Kaya nachfragen", and the reminder came back
  without the beamer). Later, while the entry is open, the cue brings it
  back: in the chat, under "Denk dran", when a new sentence or what it created names the cue; on the overview, at the
  top of the reminders, when one of today's appointments names it ("zu ‚Jour fixe mit Kaya' heute"). A cue matches as
  a whole word ("Oma" is not in "Tomaten"). A state is no cue: "wenn ich fertig bin, …" stays a plain entry. Outside
  the app, the MCP tool `guppi_recall` asks what waits for a name, a place or a file (`GET /api/cues`).
- **A shopping list is a list** — "Kaffee, Butter und Äpfel kaufen" becomes three shopping items, one to tick off
  each (the small model returns one item with the whole sentence). Conservative on purpose: every part has three
  words at most, a "für"/"for" binds the parts into one thing ("Geschenk für Anna und Tom" stays one item), a comma
  between digits is a decimal ("1,5 Liter Milch") and "&" belongs to names ("Ben & Jerry's"). The parts take their
  tags from their own titles, not the list's, because which tag belongs to which part is unknown; the notes stay on
  the first part.
- **"Vorher" means before** — "Kickoff Stadtwerke am Donnerstag um 15 Uhr, vorher noch das Angebot kalkulieren":
  when a sentence says "vorher", "davor", "zuvor", "bis dahin" (or "before that") and holds exactly one dated
  appointment, the undated tasks, ideas, goals and purchases named in that clause get the appointment's moment as
  their due date ("…, vorher Angebot kalkulieren. Außerdem Steuererklärung machen" leaves the tax return undated). With two
  appointments it stays open which one is meant, and an entry with its own date keeps it (`pipeline._anchor_before`).
- **Counted dates are counted by the app** — "In drei Tagen Bericht fertig machen", "in zwei Wochen", "in einem
  Monat" (digits or words): with one entry and one such phrase the app computes the date, not the model; with several
  entries the model decides which one it belongs to. "Täglich um 8" (an hour without "Uhr", read only next to a
  series) starts the series today if the hour is still ahead, else tomorrow (`pipeline._count_date`, journal E77).
- **Changes in a sentence** — the small model reliably names the *kind* of change and often drops its content; the
  sentence holds it, so the app reads it from there, one value only: "hohe Priorität" → high (two priorities → left
  open), "Benenn die Präsentation um in Kickoff-Folien" → the new title, "Zahnarzt ist auf Donnerstag verlegt" →
  Thursday at the entry's own time, "Podcast-Idee kann weg" finds "Podcast …" (a compound with two real parts is left
  open). "Druckerpapier hab ich gekauft", taken for a new entry, ticks off the one open "Druckerpapier" instead of
  adding a second; "Rechnung Müller erst nächste Woche" (a postponing word — erst, lieber, später, verschieb… — and a
  new date) moves the one open entry it names, keeping its time when only a day was said (corpus
  `curious-agent/tools/elliptic_move.py`: 11 of 16 → 14 of 16, no new entry moved). A short report of a state —
  "Präsentation ist fertig", "Flug gebucht", "Herrn Weber hab ich erreicht" (at most six words, a participle
  recognised by how German builds it or a state word at the end) — ticks off the one open entry all its other words
  name ("Bericht" names "Quartalsbericht"); two candidates are left alone, and an order ("Paket abholen") is no
  report. Through the real pipeline (`curious-agent/tools/state_reports.py`, gemma4:e4b): 5 of 13 → 13 of 13, and 8 of
  8 on sentences written after the rule; before, three such reports vanished without a word. Measured on a 12-command corpus with qwen3.5:4b, each on fresh entries: 6 of 12 commands were
  carried out before, 11 after. "Verschieb den Zahnarzt auf 10 Uhr" moves the appointment on its own day: a new time
  without a day keeps the day the entry has, and a time the model left out of the command (the small model writes
  "auf 10:00 verschoben" into its reason and drops the field) is read from the sentence itself — when it holds one time, or several of which exactly one follows "auf"/"to"/"nach" ("von 9 Uhr auf 10 Uhr" moves
  to 10:00, "A auf 10 und B auf 11" stays unresolved), and a move to
  the time the entry already has is reported as not made. A change that could
  not be made says so — "1 Änderung nicht ausgeführt" — and its sentence is struck through, because the model words
  every change as already done.
- **One transcript per mode** — capturing, asking, reviewing and meetings are four conversations sharing one input line.
  The chat shows the mode you are in and nothing else, and clearing clears only that one. Whatever arrived in the modes
  you were not looking at is counted on the mode selector. Every message is selectable, can be copied with one click,
  and can be deleted on its own — the input together with its answer, and only the conversation: what a capture created
  stays. Each entry an answer created stands below it as a bubble of its own — the entry, *when it was understood to be
  due* ("Morgen · 09:30", "Fr., 27. November" — recorded with the answer, desktop only, stripped from the mail-sync
  wire), its buttons and the capture time — and
  is opened, renamed in place (pencil; Enter saves, Escape keeps the name), copied or undone one at a time; an answer
  that only created entries has no bubble of its own. A bubble shows the name its entry has *now* (`title_now` in
  `GET /api/chat`, also after a rename in the editor); the stored answer keeps the model's title.
- **Encrypted chat sync between devices** — the four transcripts can travel: the finished entries and the entries that
  changed are collected and travel together in one encrypted mail to a configured mailbox (AES-256-GCM under a shared
  secret), and the mailbox is scanned every fifteen minutes for entries from other instances. Nothing leaves the machine
  right away: the entries gather until the threshold is reached — configurable under Settings → Chat sync via email —
  and the sync routine may send fewer than the threshold when it runs first. An imported turn lands in the mode it was
  written in, the tasks/appointments/shopping items/notes it created are created here too, and nothing is echoed back.
  **Malformed mails are deleted:** an imported mail is deleted from the mailbox once it is stored — and also when its
  content cannot be stored at all (a moment out of range, a value that is no number: `ValueError`/`OverflowError` while
  parsing), since it would fail again at every scan. Any other error while importing is treated as a bug: the mail stays
  on the server, the scan goes on with the next one, and the error is logged.
  Changing or completing an entry sends a small update mail: the other instance changes the same entry and writes a line
  into its Verlauf. The wire format is the same one the Android app uses, so a phone and this desktop can share one
  mailbox. Configured under Settings → Chat sync via email; off by default. A sync reports in a message bottom left when
  it moved
  entries or failed — a manual one always, an automatic one only when there is something to say.
- **Review** — a Markdown report of what happened, for a status meeting or a standup.
- **Overview** — today at a glance, in nine tiles with a colour bar and count: today's appointments (the next one
  marked), open entries still due and overdue ones (each in one tile only), the open entries of each priority (high, medium, low) — open
  means a task, goal, shopping item or idea that is not ticked off; notes, appointments and plans (containers, only
  their steps count) are never open, and overdue means the due moment has passed — for an entry without a time, its day ("since 3 d" counts calendar
  days, "today" on the due day) —
  reminders (led, on days when a topic fell asleep, by one quiet line for it: "„website“ ist eingeschlafen", quiet
  for how long and how many open entries — a click searches its tag, the archive button lets it go after one question,
  with undo; with several sleeping topics a different one each day, `GET /api/selection` → `topic`), what came in
  today and what was finished today. On a page with nothing at all — the first start — "Neu heute" says how everything begins
  (open the chat, type or say a sentence); once anything exists it keeps its short text. An empty tile keeps its place, and a long list scrolls
  inside its tile. Every row can be dragged onto the chat button. The
  reminders put entries that have sat undated and undone for three weeks first ("open for 5 weeks"), then a daily pick
  of open tasks, ideas and goals; each answers with done, later (seven days) or archive. Later only takes an entry out
  of the reminders: a task due today or overdue stays in its card.
- **Calendar** — its own page in the left rail, straight on the window background (no page header, like every page).
  From 1500 px of width a month grid: one card per day of the month under the weekday columns Monday to Sunday (the
  cells before the 1st stay empty); narrower, an agenda of 14 days from today. ‹ › shift by one month or 14 days, *This
  month* comes back. Today's date strip is
  accent-coloured, the following days are tinted. An appointment opened from the search or a chat badge brings its days
  into view.
- **Chat and search float** — the dock bottom right (two round buttons) opens them as windows above the page (search
  left, chat right; one at a time). The windows resize on their left edge, top edge and top-left corner, and keep their
  size. An entry dragged from a list onto the chat button or the open chat window is attached as context.
- **Entries page** — one rail entry ("Einträge") for tasks, ideas, goals, shopping and the wiki; it opens the list used
  last. Left a list panel (25 rem by default, its right edge can be dragged; the width is shared with the planner and
  remembered): a search field (title, tags and notes of the current type, with the hit count and a
  clear button), a type chooser with the open count per type, the status segments Offen / Erledigt / Archiv / Alle
  (`/api/items?filter=open|done|archived|all`) and the entries in folding category groups (the order of the category
  list, "Unsortiert" last, empty groups hidden). A row shows the checkbox (not for wiki pages), the title, the capture
  time with the tags and the priority; archived rows have no checkbox action — the status field in the detail pane
  restores them. Right the detail pane with the entry's editor, or a hint while nothing is chosen.
- **Planner** — its own page in the left rail, right below Entries: day, week, month and year plans, and open-ended
  projects. A plan is a goal with a period; its steps are ordinary entries belonging to it, so they show up on the
  overview, in the reminders and in the search like any other entry, and an entry belongs to at most one plan. The page
  shows one card per plan (foldable, remembered per plan) with its steps as bars on a shared timeline, switched between
  day (an hour scale), week, month and year (the plan kind of an existing plan can be changed in the plan bar); the
  entries list stands left of the cards, below the page toolbar — the same panel as on the Entries page (search, type
  chooser, status segments, groups and draggable width); the type chooser there only switches the panel's list.
  Entries get into a plan by dragging them from the panel onto it (open entries only; done and archived ones are not
  taken); one that is in a plan already carries an "In plan" mark and is not taken twice. New entries are created
  on the Entries page or in the chat as always. Drag a bar to move it in whole days (in the day view in 15-minute steps;
  a step that only had dates gets times then), drag its right edge to change the duration; the arrow keys do the same
  (Shift = duration). Every open plan card starts with its own timeline header (weeks and days, sticky while the card
  scrolls); opening the year view scrolls to
  today. A milestone is a diamond. A click selects a step: the bar at the bottom edits its title, milestone flag, start
  and duration, detaches it or opens it in the editor; the pencil on a plan opens the plan bar (name, kind, start and
  end day — the steps stay where they are —, appointments on or off); the X next to the pencil archives the plan after a
  question. The AI creates nothing and takes no request: one button
  per plan, and the local model picks from the existing open entries — weighing priority, due date and age — around the
  steps the plan already has and the appointments of the period. The picks arrive as suggestions, dashed in the card;
  accepting one moves the entry into the plan, and an entry that already has a date keeps it, one without gets the
  proposed dates. The appointments of the period (own and subscribed calendars, series expanded) can be shown per plan (
  "Show appointments" in the plan bar, remembered per plan) as bars at their time of day above the steps: not movable,
  not part of the plan, never changed by it. "Detach" takes an entry out and keeps it as a normal entry; archiving a
  plan and its entries stay as normal entries (a restored plan comes back empty).
  A plan stands in the goals list with a "Plan" badge. Local by design: the Android app sees the steps as plain entries,
  without the plan around them, and there are no dependencies between steps yet. The JSON export and the daily backup
  carry the plans (open suggestions are not part of them). One draft runs at a time per plan. `make benchmark-plan`
  checks how well a model picks for plans.
- **Notifications that reach you** — reminders can be read aloud in the system voice or announced with a two-second
  bell. One of the two, switched on in the settings. When they fire is yours to set, and it can be more than once:
  "60, 15, 0" warns an hour before, a quarter of an hour before, and at the time itself. Thresholds you missed while the
  app was closed collapse into a single notification.
- **Voice input** — press the mic, speak, press again. Transcribed locally with faster-whisper, `large-v3-turbo` by
  default — the model is a choice in the settings, and every one of them runs offline once it is downloaded.
- **Meeting recording** — record a meeting from the chat. The recording is in the chat from the first second (playable
  while it is still being transcribed) and the transcript grows in the bubble as whisper decodes it, with a bar for how
  much of the recording has been heard. The recording stays as a playable voice note with its verbatim transcript folded
  away, and the AI condenses it into a wiki page: nothing of substance dropped, only smalltalk, sorted into sections
  instead of reproduced sentence by sentence — and nothing added: a discussion is not a decision, "wird geprüft" stays
  "wird geprüft". On the author's first real meeting the page had invented three decisions and words like
  "festgeschrieben" and "entkräftet"; with the rule against adding, 7 such claims in two runs fell to 1, while real
  decisions and tasks survive (`curious-agent/tools/meeting_fidelity.py`, journal E60). The page arrives as a draft you edit in the chat and file into the wiki
  with one button — nothing is written before you accept it. Pick a monitor/loopback input under Settings → Interface
  and the recording is the microphone *plus* what the machine plays, so a video call is in the transcript with
  headphones on; without one it stays microphone-only. The two inputs are transcribed separately, so the transcript says
  who spoke: „Ich“ for the microphone, „Andere“ for what came out of the machine — speaker attribution without a
  diarization model, because the two channels already are the two sides of the call. Over speakers the microphone hears
  the other side too; that copy is subtracted from the microphone track before transcription, so nobody's sentence is
  written down twice — not even half of it under the wrong speaker.
- **Lists, appointments, wiki** — the entries themselves. Tasks, ideas, goals, shopping items and wiki pages are browsed
  on the Entries page (status Offen shows the open ones, Erledigt and Archiv the rest); appointments live in the
  calendar. A priority is a badge in the accent / warning / neutral tone of its level, so "hoch" is seen before the
  title is read. Recurring entries roll on their own, and a series is projected into the calendar for a rolling year
  ahead — one virtual occurrence per matching day, without filling the database with copies. Editing or deleting asks
  whether it applies to one occurrence or the whole series; a single edit becomes a detached appointment, a single
  deletion is a synchronised exception.
- **Shopping** — pending purchases are entries of the type shopping item on the Entries page, grouped by list (the
  Android list name arrives in the category), folded per list, with the checkbox that settles a purchase in place.
  Captures like "Milch, Brot und Spülmittel" become shopping items, and the Android app's shopping entries sync over
  instead of being folded onto notes.
- **Search that finds things** — the search window (dock, bottom right) looks through all entries, notes included, so
  the Wiki is searchable by its content and not just its titles; the Entries page has its own search field for the
  current type. A query belongs to the place it was typed in, and a background refresh never empties the box under your
  cursor.
  `#tag` searches the tag itself, as in the question mode: "#ki" finds the entries tagged "ki", not every text with
  the letters ("Kickoff") — on a real database a text search for one of the 40 most used tags returned a median 2.1
  times the tagged entries. A literal "#ki" in a text still counts. A click on a topic anywhere searches this way. A click on an *area* (a category, in the area lens of the statistics) opens the search narrowed to it: the
  area field under the search field ("Alle Bereiche" or one category, also chosen there by hand) shows it, text typed
  narrows within the area
  (`GET /api/search?category=`) — a category is a filter, not a word (searched as text, a category name found up to
  5.5 times its entries on a real database).
- **Calendar subscription** — point it at an `.ics` address (Outlook, Nextcloud, Google, iCloud and others publish
  calendars that way) and its appointments show up in the calendar and on the overview, refreshed every fifteen minutes,
  and a pull that changed the week says so in a message bottom left. Series are expanded on arrival, so a moved
  occurrence is its own appointment; cancellations and deletions follow along, and an event that returns to the feed
  comes back. One-way by nature: nothing is written back, and an appointment deleted here stays deleted.
- **Jira & Confluence** — open issues and Confluence inline tasks assigned to you arrive as tasks, marked with the
  Atlassian mark and refreshed every fifteen minutes (adjustable). Title, link, due date and Jira priority follow the
  issue; ticking off here stays local, and an issue closed there leaves the lists.
- **A meeting is tagged with the appointment it was recorded in.** A wiki page made from a recording gets the name of
  the calendar appointment whose block overlaps that recording — "refinement", "code-review" — as its first tag, because
  that is what the meeting was; its category is one of the general categories, picked by the model, or none. The
  recording's span is its audio
  length backwards from the moment its capture was written, so a meeting that started ten minutes late still lands in
  its appointment. A timed appointment beats an all-day entry (the day's context is not the meeting), and the
  appointment that began closest to the recording wins when two overlap. **Category and tags are editable in the
  draft**, next to the title and the text: the calendar's name for the meeting is a suggestion the model cannot make,
  not a decision taken behind the user's back — and what stands in the editor when the button is pressed is what the
  page gets, a tag that was deleted included.
- **Export/import** — full JSON including the archive; the AI Planner Android export can be read back in. Rows the
  planner cannot hold are dropped on import: a plan without a start and end counts as an invalid row, a step whose
  parent is missing, loops back or does not lead to a plan arrives without a parent.
- **A backup that makes itself** — point the app at a folder and it writes a dated copy of everything into it once a
  day, keeping the newest N. Written beside the target and renamed at the end, so an interrupted backup never eats
  yesterday's file, and only files the app wrote are ever deleted.
- **A day, then gone** — audio and screen pictures are the evidence behind a transcript, not an archive: they are
  deleted 24 hours after the recording, while the capture, its transcript and every entry it created stay. On this
  machine that folder had grown to 652 MB of files nobody would open twice. The chat keeps reading the recording as a
  recording ("Recording deleted after a day — the transcript stays"); a file that is still being transcribed is never
  touched, and the sweep only ever looks at files this app wrote itself.
- **No more linked entries** — the model used to connect entries from one capture ("related", "depends on"), and the
  item dialog showed the result. It was a relation nobody asked for; entries that belong together share a category or a
  tag, and both are searchable. The prompt, the LINK command, the table and the export field are gone.
- **A spinner in the button that started the work** — transcribing a recorded meeting takes a minute, reading a
  screenshot about two seconds. The mic and the screen button used to look ready the whole time, so the next press
  started a second job. The button that was pressed becomes a progress ring in its own footprint until the work is
  through — success or failure.
- **One optional way out of the machine** — everything is answered locally, and a very long wiki entry is where a 4B
  model on 4 GB of VRAM stops being patient (a 317 601-character meeting took 3,2 min in 18 parts). The last card in the
  settings can send such inputs to OpenRouter instead. Three locks: the switch is off by default, a key must be stored,
  and the input must be longer than the set threshold — a normal capture never leaves. What goes out is exactly the
  prompt the local model would have gotten. If the call fails, the local model answers as before — and says why it had
  to: "OpenRouter did not answer (…is not a valid model ID) — the local model answered instead." The model is picked
  from a dropdown with the five newest models each from Anthropic, OpenAI, Google, DeepSeek, Meta, MiniMax, MoonshotAI
  and Qwen, each row carrying its input/output price per 1M tokens; a "Test the connection" button answers the same
  question in a second.
- **Messages bottom left, not over the composer** — "screenshot taken", "copied", "appointment deleted" used to
  arrive as snackbars at the bottom of the window, exactly where the chat's input and a running recording's buttons sit.
  They now stand bottom left, right of the rail: a confirmation goes away by itself after a few seconds, an error stays
  until it is clicked, at most three stand at once, and one of them can carry the one action that belongs to it (the
  undo of a deletion). No snackbars are left in the app at all.
- **Settings that explain themselves** — the page has no header: one card per section on the left (a row is the label
  with its muted description on the left and the control on the right), the category navigation on the right with the
  **FAQ** as its last entry; the chosen category is remembered. Each hint stays with its own field. **No
  Save button**: every control writes
  its own setting the moment it changes — a dropdown or a switch at once, a text field as it is typed and tidied when it
  is left. The form is never rebuilt by its own saving, so the field being typed in keeps its focus. The **FAQ** has
  groups of short "How do I …?" questions for users first, then two technical groups (models and local versus cloud
  inference; data, sync and privacy). Groups and questions are native `<details>` elements, all collapsed at first; the
  answers are Markdown. The order lives in one list (`guppi/web/faq.py`), the texts in `guppi/i18n.py` as
  `faq.<group>.title` and `faq.<group>.<question>.q` / `.a`, served by `GET /api/faq` as
  `{subtitle, groups: [{key, title, items: [{key, question, answer}]}]}`.
- **One desktop app, one database** — everything in a single SQLite file next to the models, nothing behind a service.

## Install

On Linux, `make` does the whole thing — virtualenv, dependencies, Ollama, the models and the voice — and starts the app:

```bash
make            # set up and run
make setup      # set up only
make help       # every target with one line about it
```

By hand, or on Windows:

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[extras]"       # plain "-e ." also works, see below
```

Install [Ollama](https://ollama.com) and pull the models the app is configured for:

```bash
ollama pull qwen3.5:4b           # standard: capture, questions
ollama pull qwen3:14b            # quality: review
```

The app checks both at startup and says so in a banner if something is missing; manual entry works without Ollama. Both
models can be changed in the settings. **A capture needs no router:** the parse call that every new entry needs
anyway also says whether the input changes existing entries or asks a question (`changes_existing`, `asks_question`),
and only then does a second call carry out the command or answer the question. Measured on 78 labelled sentences
with gemma4:e4b (journal E55): as accurate as the separate router call (65/78 vs 64/78), and one model call fewer for
every new entry — on the author's real data that was every capture. The router (stage one, a three-way
classification) still runs when entries are attached to the message, because only its prompt is shown them.

Without the extras the app also runs, it just gets quieter: reminders fall back to a log line, voice input and spoken
notifications stay off.

### Speech recognition

Voice input and meeting transcripts use a [faster-whisper](https://github.com/SYSTRAN/faster-whisper) model, downloaded
once into the Hugging Face cache and then used offline. `make setup` fetches the default one;
`make whisper WHISPER_MODEL=medium` fetches another, and `make doctor` says which is on disk. Which one the app uses is
picked under Settings → AI models — `large-v3-turbo` is the default because it is a distilled `large-v3`, with
`small` and `medium` as the cheaper options and `large-v3` as the most accurate one. It runs on the CPU (int8), so it
never competes with the language model for the graphics card. Measured (journal E58, `curious-agent/tools/voice_probe.py`:
the app's own German voice speaks known sentences, encoded as the browser sends them): about **6 s per dictation
whatever its length** — whisper's encoder always works on a 30-second window —, and 279 s for the very first one if
the model still has to be downloaded. **The user's own words help:** the words of open entries and their tags go to
whisper as hotwords, which took names and loanwords ("Flyer", "Müller", "Teammeeting", "Roll-up") from 33 % to 8 %
word errors without harming other sentences (`curious-agent/tools/voice_vocabulary.py`). Every transcription leaves
one log line (seconds, words — never the text), and a failed browser recording is logged with its error.

**On the Intel NPU** (`guppi/services/whisper_npu.py`, journal E73). A machine with an NPU (Intel Core Ultra) runs the
same model through OpenVINO there: `make npu` fetches `OpenVINO/whisper-<model>-int8-ov` into
`<data dir>/openvino/` and compiles it once (about five minutes; cached in `<data dir>/openvino/cache`, ~2 GB, later
loads ~6 s); `make setup` does it too and only says so when there is no NPU. The NPU needs Intel's user-space driver
(https://github.com/intel/linux-npu-driver/releases — on Ubuntu the release's `.deb` packages plus `libze1`, and the
user in the group `render`). Settings → *Spracherkennung läuft auf*: **Automatisch** (the default — the NPU when
there is one, the CPU otherwise) or **CPU**; the hint below says what is the case right now. Measured on eight known
sentences while colibri was reading a long prompt on the CPU: the same word error rate (0.27 vs 0.26), a real-time
factor of 0.38–0.8 on the NPU against 2.14 on the CPU, and almost no CPU time (0.5 s for 13.5 s of work). What the
NPU cannot do, because its shapes are fixed: hotwords and word times. So on the NPU the vocabulary is applied
**afterwards** (`guppi/services/vocab_fix.py`, journal E75): a transcript word of six letters or more that is not a
real German word becomes the one capitalised title word of the vocabulary that sounds the same (Kölner Phonetik),
is about as long and half alike — "Miller" → "Müller", "Relunge" → "Relaunch". Known words 35 % → 29 % word errors
(held out: 7 % → 0 %), other sentences unchanged; on the user's real entries 4 of 211 250 words changed. Real words are
never touched ("Fehler" sounds like "Flyer" — without that guard 85 of them became "Flyer"); they come from the
system's word list `/usr/share/dict/ngerman` (Debian/Ubuntu package `wngerman`), and without it there is no
correction at all. Hotwords on the CPU still do more (33 % → 8 %). A meeting orders its speakers by the segment
start, which the voice-activity filter puts where the speech starts. Until the first compile is done, and wherever the NPU is missing or fails, the CPU answers — no dictation waits
for the NPU.

### A voice that does not sound like a machine

Spoken notifications use a [Piper](https://github.com/OHF-Voice/piper1-gpl) voice if one is installed:

```bash
make voice                       # or: VOICE=de_DE-kerstin-low make voice
```

```bash
# the same by hand
python -m piper.download_voices de_DE-thorsten-medium \
    --download-dir ~/.local/share/GUPPI/piper
```

The voice is picked by the app's language (`de_…` for German), runs offline from then on, and takes about a tenth of a
second per notification. More voices: [rhasspy/piper-voices](https://huggingface.co/rhasspy/piper-voices). Without a
model the app speaks in the system voice (speech-dispatcher, espeak, macOS `say`, Windows SAPI) — always available,
unmistakably robotic.

### When a model runs on the CPU

Local inference is only as fast as the processor it lands on. Ollama puts as much of a model into VRAM as fits and
computes the rest on the CPU — with a 4 GB card and a 3.4 GB model nothing is left for the context, and the answer
crawls. Where that is happening shows in two places:

```bash
make doctor                 # line "on the gpu": which model has how many percent on the GPU
ollama ps                   # the same number straight from Ollama (PROCESSOR column)
```

and as the size next to the model fields in the settings — which also says when a model fills the card.

Measured on an RTX 500 Ada (4 GB VRAM), context 8192:

| Model        | Size    | on the GPU (context 8192 → 2048) | Note                                                   |
|--------------|---------|----------------------------------|--------------------------------------------------------|
| `phi4-mini`  | 2.3 GB  | 73 % → **94 %**                  | fits almost entirely once the context stays small      |
| `qwen3.5:4b` | 3.2 GB  | 58 % → 61 %                      | the weights alone fill the card, more is not possible  |
| 35B-MoE (Q4) | 21.6 GB | 0 %                              | does not fit, stays on the CPU                         |

What helps, in this order:

1. **One model for router and standard, as long as two do not fit side by side.** Since E55 the router only runs when
   entries are attached to the message. Then a capture asks it first, then the standard model. If those are two
   different models and the graphics memory does not hold both, Ollama reloads twice — and that costs both steps.
   Measured on the RTX 500 Ada (4 GB), context 32768, gemma4:e4b as standard, alternating in one process (journal
   E54): `phi4-mini` as router **30.9 s** per capture (median, n=12; router 8.8 s, although warm it needs 1.0 s), router
   empty = standard model **13.7 s**. A separate, smaller router model only pays off when both stay loaded at the same
   time (`ollama ps` after a capture then shows both).
2. **The context window is fixed** (8192, no setting since 2026-11-25). It sits in VRAM as KV cache too — for
   `phi4-mini` 73 % GPU at 8192, 94 % at 2048. Left to itself Ollama would take only 4096 (measured with Ollama 0.40,
   although `phi4-mini` could take 131072) and cut longer input off silently; the model's maximum would push it onto
   the CPU on a 4 GB card. Only an input that needs more (a question with many entries, a meeting transcript) gets a
   larger window. colibri is not affected: its context is set when `coli serve` starts.
3. **Quantize the KV cache.** In the Ollama unit (or the service's environment): `OLLAMA_FLASH_ATTENTION=1` and
   `OLLAMA_KV_CACHE_TYPE=q8_0`, then `systemctl restart ollama`. That halves the memory for the context and so brings
   more layers onto the GPU — on top of the smaller window.
4. **Partial offloading is not a failure.** 58 % GPU is still faster than 0 %; a model that does not fit at all is
   slower than a smaller one that fits entirely.

### A second local engine: colibri

[colibri](https://github.com/JustVugg/colibri) runs large mixture-of-experts models on CPU and RAM — on this machine
Qwen3.6 35B answers at about 16 tokens per second there. Its `coli serve` speaks the OpenAI protocol, and GUPPI talks
to it like to OpenRouter, only at a local address (`guppi/llm/colibri.py`):

```bash
coli serve --model /path/to/qwen36      # API on http://127.0.0.1:8000/v1 — installation: colibri's README
```

Settings → **Lokale Modelle (Ollama, colibri)**: the field *colibri-URL* (default `http://127.0.0.1:8000/v1`, empty
switches colibri off) says whether a server answers and which model it serves. Its models then appear in the model
lists for router, standard and quality as `colibri/<id>` — the name decides the engine, so the jobs can be mixed: a
small model on the graphics card for the quick calls, the big one through colibri for reviews and meeting pages. A
`colibri/…` model is never reported missing by the Ollama banner, thinking is sent as `enable_thinking: false` unless a
call asks for it, a structured answer goes out with its schema as `response_format` — and where the engine refuses
grammars (the qwen36 engine: `unsupported_parameter`), GUPPI remembers that for the model, asks again with the schema
in the system prompt and validates and repairs the answer as always (a code fence around the JSON is tolerated), and the inference log names the model with its prefix (no cost: unknown, not zero). A server that is
not running fails the call the way a stopped Ollama does — no other model answers in its place.

### Statistics: what the app did and what it cost

The statistics page (left rail → **Statistik**) has no page header. On the window background the three tabs
**Einträge**, **Themen** and **KI-Nutzung** stand on the left and the period **7 Tage / 30 Tage / 90 Tage / Jahr** on the right. The app
remembers tab and period per browser in local storage (`guppi.stats.tab`, `guppi.stats.period`). The charts are plain
HTML/CSS bars, there is no chart library.

**Einträge** — four key figures (captured, with a comparison to the previous period or "since 1 January" for the year;
closed; average lead time; currently overdue — by the overview's rule: an entry without a time is overdue from the
next day; each tile with a line of the same figure per bucket in a column on its right — the lead time leaves a gap
where nothing was closed), "created vs. closed" (daily for 7 days, otherwise weekly), "overdue over
time", "types & lead times", **"Zeit in Terminen"** (hours of timed appointments per bucket, series expanded by the calendar's own logic —
`agenda.appointment_spans`, shared with `/api/appointments` —, all-day entries and spans over 12 hours left out; a
subscribed calendar counts here, its meetings are real time), **"Was aus Vorhaben wurde"** (per bucket the tasks, ideas, goals and shopping items captured then, stacked by their fate since: done, still open, or archived undone — "let go"; a done entry archived later stays done; the head shows the share done over the period, as a proportion, not a score), the "Aktivität" heatmap (Mon–Sun × weeks, five levels) and the activity log (a click opens
the entry).

**Themen** — the tags seen as topics (services/topics.py, no model involved). The tab reads as three questions, each a titled
section: *Was sich bewegt* (flow, landscape, momentum), *Was wartet* (waiting, fallen asleep) and, only when there
is something to do, *Was sich aufräumen lässt* (spellings). Entries that belong together share a tag,
so the tags are the map of what you are busy with; this tab draws it. Three key figures (active topics, new ones, ones
that fell asleep), each with a line per bucket: the topics active in the bucket; the period's new topics, each in the
bucket its first entry arrived in, so the line adds up to the tile's figure; and how many of today's sleepers already
slept at the bucket's end (asleep from the last activity + 21 days — whether a topic slept on a past day depends on
edits and snoozes the database keeps no history of, so the line traces today's figure back instead of guessing), the
**Themenlandschaft** — one chip per topic something happened to in the period, its size the
number of entries captured and closed, • new, ↑ rising, ↓ falling against the previous period; pointing at a chip
lights up the topics it is used together with and dims the rest —, the **Themenfluss** (two lenses, chosen in the toolbar next to the period while the tab is open and remembered: **Bereiche**, the default, runs the streams by category — on a real
database the six busiest areas drew 41 % of the movement and the six busiest tags 18 %, because most tags are used
once —, entries without a category are named in the legend; **Themen** runs them by tag; a streamgraph over the
buckets of the period: the six busiest topics as streams of their own colour — the smaller ones are not drawn, the legend says how much activity they hold —, each stream
as wide as the entries captured or closed under it in that bucket; the whole river is centred, so it swells and thins
with your activity; pointing at a stream or its legend entry dims the others, a click searches; an entry with two
topics flows in both), **Eingeschlafen** (topics that still have open
entries — not counting the ones waiting on purpose: due later or pushed away with "Später" — but nothing was added, closed or changed for 21 days — a change stamped on 20 or more entries in the same
minute is bookkeeping, not activity, and does not count, the open count in red; the archive button next to one
**lets go** of it after one question: its open tasks, ideas, goals and shopping items go to the archive
(`POST /api/topics/let-go`), the notice bottom left can undo it (`POST /api/items/restore` with the ids). Neither
counts as an edit — `updated_at` stays, so an undone topic is exactly as asleep as before) and **Entwicklung** (the topics
that moved most, previous period against this one). **Wartezeit** shows how long intentions wait per topic: the
median days from capture to done of what was closed in the period (accent) and the median age of what is open now
(grey), on one shared scale, longest first; a side needs two entries, because a median of one is an anecdote. It follows the flow's lens: by area ("Wartezeit
je Bereich", the default — on a real database the tags gave rows of two or three entries, the areas rows of up to
sixty) or by topic. A click on any topic opens the search with its tag. Spellings fold
like the taxonomy writes tags, the placeholder tag is no topic, plans, archived entries and the mirrors of a subscribed calendar (imported in bulk — their arrival is a sync, not attention) stay out, and tags that are
only ever used together ("website" and "relaunch" on the same entries) are one topic under both names.
**Schreibweisen eines Tags** (shown only when there are some) lists tags that are spellings of one word
(services/tag_variants.py): the same word without hyphens ("email", "e-mail"), or a stem of at least four letters plus
-e, -n, -en or -s ("kunde"/"kunden", "meeting"/"meetings"). The most used spelling is the target. Nothing is merged on
its own — "post" and "posten" would be offered too —; "Zusammenlegen" asks once, then writes the target on every entry
(archive included, `POST /api/tags/merge`) and remembers the variants as aliases (setting `tag_aliases`), which
`taxonomy.ensure_tags` applies to every new capture: the model may write "Kunden", the entry gets "kunde". The
remembered spellings stand in their own card, **Gemerkte Schreibweisen** ("kunden → kunde"); the × forgets one
(`DELETE /api/tags/aliases/{variant}`) — new entries keep that spelling again, existing entries stay as they are, and
the notice's undo puts the alias back (`POST /api/tags/aliases`) without touching any entry.

**KI-Nutzung** — cost, requests, tokens and average duration per request, each tile with a line of the same figure per
bucket in a column on its right (the current bucket a dot in the accent, a tooltip per bucket; a bucket without requests has no mean time and
leaves a gap); with an OpenRouter key stored the cost figure
shows the remaining credit below it and a refresh icon in its top right corner; "requests by model" (stacked bars),
"feature" (by `feature`, each with tokens in and out, mean time, tokens per second, pp/s and tg/s), "cost per request" (one bar per request with a known cost, oldest first, coloured by model;
the tooltip names time, feature, model and the cost to four decimals), "cost over time" (cost per bucket, stacked by
model, the same buckets as the requests), the models table (with t/s, pp/s and tg/s columns) and the latest requests (tokens in and out, time, t/s, pp/s and
tg/s each). Unknown costs show as "—", never as
an estimate. "Cost per request" shows at most the latest 200 priced requests (`ai.costs`; `ai.costs_truncated` is true
when older ones were left out and a hint says so); the totals still count every request. A card without data in the
period shows
a placeholder text instead of an empty chart.

How the numbers come about:

- **Entries.** Captured, closed, overdue and the type distribution come from the same table the lists read.
  "Captured" means captured: what a subscription delivered (calendar, Jira, Confluence) arrived, it was not captured —
  the same rule as the overview's "Neu heute"; on a real database calendar mirrors alone were a fifth of the figure,
  mostly bulk imports. Such entries still count as closed, open and overdue; the heatmap
  counts per day what was captured, closed or changed (not the summaries of automatic sync runs — on a real database
  179 of 184 logged events were those, and the map showed when the sync ran); the activity log, which does show the
  sync runs, comes from `ItemEvent`.
- **OpenRouter credit.** The remaining credit is fetched from `GET /api/v1/credits` whenever the page opens (2 minute
  cache). Without a stored key, or with the cloud switched off, a state stands there instead of a number — no error, no
  empty page. The refresh icon forces a fresh request. The cloud switch is irrelevant here: it says whether inputs may
  leave the machine, the credit belongs to the account.
- **Repairs.** The two repair rounds of a capture log under their own feature since 2026-11-23:
  `parse_items_repair_dates` (implausible dates) and `parse_items_repair_numbers` (lost figures); older rows keep the
  shared `parse_items_repair`. Whether a number repair worked stands in the log, with the model: `number repair
  succeeded (model …)` or `number repair failed (model …): n of m still missing` — `grep` over `guppi.log` gives the
  success rate per model.
- **Tokens and cost per request.** The inference log records prompt and output tokens; the sums per period, model and
  feature come from it. Costs are exact, never estimated: on every OpenRouter call (streamed ones too) the inference log
  stores `usage.cost` from the response as `cost_usd` (migration 0016). Local models and rows from before 0016 have
  `NULL` = unknown — not 0, because "nothing" and "not measured" are different things. Every cost figure on the page is
  a sum of `cost_usd`; the catalogue price is never used to estimate.
- **Tokens per second.** Output tokens over the whole response time, summed per group (the ratio of the sums, so a
  short call does not weigh like a long one). The log records only the whole time — loading the model and reading the
  prompt are in it — so this is the speed a caller waits for, not an engine's pure generation speed, and lower than
  what `ollama run --verbose` or colibri report as eval rate. A request without output tokens or time has none ("—").
- **pp/s and tg/s.** The two phases apart (migration 0018, `inference_log.prompt_ms` / `generation_ms`): *prompt
  processing* = prompt tokens read per second, *token generation* = answer tokens written per second — a ratio of sums
  over the requests where the phase was measured. Ollama reports both durations with every answer
  (`prompt_eval_duration`, `eval_duration`; loading the model is in neither). colibri reports token counts only, so
  GUPPI streams every colibri call and times it: up to the first token is the prompt phase, from there to the last
  token the writing. colibri serves one request at a time and other programs use it too; it does not report a
  request's queue time, so GUPPI asks `/health` first and keeps the prompt phase only when colibri served nobody else
  (busy or unknown: not measured — waiting is not reading). Its prompt cache is strong: the same capture prompt read
  again took 0.1 s instead of 52 s, and 1.5 s after a 5 000-token prompt of another kind (journal E71). OpenRouter is not measured — its first byte
  also carries the network and the provider's queue. Rows from before 0018 have neither.
- **Period.** `GET /api/stats?period=7d|30d|90d|year` (default `30d`, `year` = since 1 January, anything else → HTTP
    400) returns `period`, `entries` (key figures, weekly/daily buckets, types, heatmap, overdue trend, `fate` and `appointment_hours` per bucket), `ai` (key
         figures, requests per model and bucket, features, models, latest requests), `topics` (key figures, active and
         dormant topics with trend and neighbour topics, spelling variants) and `credits`. A cost is `null` when
         no row of the group has a `cost_usd`.

Colours separate the data series: every type, every category and every model has its own colour, and a type keeps it
everywhere. The palette is `--data-1` to `--data-11` in `webui/src/css/tokens.css`.

### A picture of the shared screen, when it matters

Half a meeting is what is *shown*: the slide with the numbers, the table, the chat message. Audio cannot carry that. The
button next to the microphone takes one picture of the screen and reads the text off it.

Where that text goes depends on the mode, because that is where it is worth something:

- **Meeting** (while a recording runs): into the transcript, as its own block with the time — the condensed page keeps
  the numbers next to what was said.
- **Capture and Research**: into the input box, under whatever you were about to write. It is material for a sentence,
  not a capture of its own — sending it alone would answer a question nobody asked. "Was ist mit dem Rabatt?" plus a
  screenshot of the slide is answered from the slide (measured), and "notiere die Zahlen von der Folie" becomes an entry
  about it.
- **Ask and Review** have no button: both answer from what is stored, and a slide is not stored data.

**Pictures from the clipboard** go the same way: copy an image anywhere, press the picture button next to the camera,
and its text joins the input (or the meeting's transcript). In the browser the picture is read with the Clipboard API,
or a copied path / `file://` URI is sent to the local OCR endpoint. Images can also simply be pasted into the chat
input.

**Automatic pictures during a meeting** (setting: every how many seconds, 60 by default, 0 = off): the app looks at the
screen by itself and keeps a picture only when the screen actually changed — a new slide, a window that opened, a page
that scrolled. Not every picture: the screen is shrunk to a 320-pixel-wide grey strip and compared cell by cell with the
last look. Measured on a 1920x1080 slide: a different slide changes **358** comparison cells, one more line **126**, a
new chat message **141** — a ticking clock and a moving mouse pointer change **none**. The first look is only the
yardstick, so a meeting showing one still picture takes no photos at all, and a video call (which changes every frame)
is capped at 120 pictures per recording. A check costs about **1.4 s** (half a second portal, one decode of a
13-megapixel screenshot, the comparison), a kept picture another **2.5–4 s** of text recognition.

In a meeting the transcript then carries a block like

```
Bildschirm (12:31):
• Gesamtbudget bleibt bei 40.000 € — vom Einkauf bestätigt
• Rabatt für den Kunden: 8 % ab 01.11.
```

and the condensed wiki page keeps those numbers next to what was said. The picture itself is kept beside the recording
(`-screen-0.png` in the data dir)
and deleted with it.

How it works, and what it costs:

- The frame comes from the desktop portal (`org.freedesktop.portal.Screenshot`), the only way to the screen on Wayland —
  GNOME's own screenshot API answers
  `AccessDenied` to anything but the shell. The first snapshot asks for permission once; after that a picture takes
  about **half a second**.
- **Which screen** is a setting. The portal always photographs the whole desktop, every monitor as one picture, so the
  choice is a cut-out: the layout is read from Mutter's DisplayConfig, each screen's rectangle is derived from the
  picture (logical layout × the largest scale factor) and cut with Pillow. Measured on two monitors (1920×1080 at 1.0
  and 3840×2160 at 1.25): the 4K screen comes out at exactly its native 3840×2160, the laptop screen at 2400×1350, and
  the pixel counts of the two cut-outs add up to the whole picture — they really are disjoint halves. An unplugged
  monitor means "the whole picture", never a guess.
- **Silence, and no flash.** GNOME announces every picture twice: a camera-shutter sound through the sound server
  (`media.role=Notification`, measured: 7 notification streams per snapshot — it lands in the meeting recording and
  everyone on the call hears it) and a white flash over all screens. Neither has an option in the portal; the only
  switches that reach them are the desktop's own, so both are turned off for the moment a picture takes and put back
  exactly as they were, in a `finally`:

  | setting | what it is | measured |
    |---|---|---|
  | `org.gnome.desktop.sound event-sounds` | the shutter sound | 7 notification streams on, 0 off |
  | `org.gnome.desktop.interface enable-animations` | the white flash | (found by the user; the flash is an animation) |

  The window is about a second — the picture plus a quarter second of grace, because the flash is drawn *after* the grab
  and restoring the setting the instant the file is written would let it through (verified end to end: both settings
  `false` during the picture, both unchanged afterwards). The price is that the rest of the desktop does without
  animations for that second. One switch in the settings turns the whole arrangement off, for anyone who wants the
  desktop left alone.
- **A meeting longer than one window is summarized in parts** and the parts are merged afterwards — nothing is left out,
  it only takes more calls. Measured on the extreme case (60 minutes of talking plus 60 automatic screen readings,
  **317,601 characters**): the old single call silently fell back on the capped 32,768-token window and lost the
  beginning, the middle *and* the end of the meeting; the new path splits it into 18 parts, condenses each, merges the
  notes and finishes in **3.2 minutes** with all three test facts (one at the start, one in the middle, one at the end)
  present. A transcript that fits one window still goes in as one piece — the short path is unchanged.
- The text is read by RapidOCR on the CPU with the **Latin** recognition model, which is fetched once into
  `<data dir>/ocr` (about 8 MB). That detail matters:
  the model bundled with the package cannot read umlauts ("bestatigt", "fur"), the Latin one reads German business text
  verbatim — on a slide-like test image 12 of 12 lines, umlauts, ß, € and the table pipes included, in **2 s**. Without
  the download (offline) the bundled model still works, it just guesses.
- **With an NPU** (`guppi/services/ocr_npu.py`, journal E74): the line recognizer runs on the NPU (each batch padded
  to a fixed shape, which compiles once in the background — onnxruntime reads until then), the text detector on
  OpenVINO's CPU plugin at full precision (on the NPU's FP16 it merged two table cells). On nine invented screens of
  30 lines: all 270 lines like before, 2.6–3.1 s instead of 6.3–9.4 s for full HD, 6.8 s instead of 24 s for 4K, and a
  sixth of the CPU time. Without an NPU nothing changes. Same driver and OpenVINO as whisper on the NPU.
- **No angle guess on a screen.** RapidOCR's angle classifier runs off: it judged a plain line of a wide desktop upside
  down and lost it; without it the line is read and a 6240 px desktop takes 3.0 s instead of 5.7 s. A picture that
  reads as almost nothing (an upside-down photo or scan) is read once more turned by 180°.
- **The structure comes from the geometry** (`services/ocr_layout.py`, no model): a wide empty lane separates windows,
  screens and a sidebar from the page, and each is read on its own — unless the lines on both sides stand in step,
  which makes them the columns of one table. Text that wrapped becomes one paragraph; a line that was broken (a list
  item, an address, code) keeps its own line; three or more heading-sized lines in a row are code, not headings.
  `curious-agent/tools/ocr_structure.py` measures all of it on rendered test pages.
- Deliberately not a video stream and not a vision model: `gemma4:e4b` needs **40-63 s per frame** here and only 381 MB
  of it fits in VRAM — anything per-frame is out, and a stream would record the screen for an hour. One picture per
  deliberate press is also the only variant whose privacy story is clear: nothing is captured that was not asked for.
- Text recognition misreads single characters; the meeting prompt is told so, and told that the spoken number wins when
  the two disagree.

### A backup that makes itself

Settings → Daten → **Automatische Sicherung**: pick a folder, a time (default 20:00) and how many copies to keep
(default 30, `0` keeps all). Then `guppi-2026-10-29.json` lands there every day — the same format the export button
writes, archive included. If the app was off at that time, it makes up the backup at the next start instead of
skipping the day. "Jetzt sichern" next to it writes a copy at once and shows whether the folder is writable at all;
that is the question one wants answered before the first failure.

A network drive that is not mounted right now leads to a notice in the settings and an entry in the log — not to an
error loop every minute.

### A calendar that comes in

Outlook (web), Nextcloud, Google Calendar and most others can *publish* a calendar as one `.ics` file:

- **Outlook / Microsoft 365:** Calendar → Share → "Publish calendar" → copy the ICS link. On outlook.com the same
  corner under "Share".
- **Nextcloud/Google:** calendar settings → "Subscribe link" or "Secret address in iCal format".

Enter that link under Settings → Daten → **Kalender-Abo**, done: the app fetches it every 15 minutes (and on the
button next to it). A path to an exported `.ics` file works the same way — useful if you prefer to export the calendar
by hand.

Two things worth knowing beforehand:

- **The published link is a secret, not a login.** Whoever has the URL can read the calendar. If that is out of the
  question, the file route remains, or a connection through the Microsoft Graph API (not built in).
- **The sync runs one way.** What is created here does not land in Outlook; imported appointments are marked "aus dem
  Kalender" in the calendar and the lists, and deleting them here only hides them — they stay in the calendar.

### Tasks from Jira and Confluence

Open Jira issues assigned to you (`assignee = currentUser() AND statusCategory != Done`) and incomplete Confluence
inline tasks assigned to you arrive as tasks. Set them up under Settings → Data → **Jira & Confluence**: the site
(`https://<name>.atlassian.net`), the account's e-mail and an API token from id.atlassian.com → Security → API tokens.
The pull runs every 15 minutes by default (adjustable, at least 5) and on the button next to it.

- **One-way.** Title (`ABC-123 Summary`), link, due date and Jira priority follow the issue; ticking a task off here
  stays local and is never written back. Jira's priority scheme is read by its words, so a German „Höchste“ or a custom
  „Blocker“ lands as high/medium/low instead of empty; Confluence tasks have none.
- **Filed under „Arbeit“.** Every imported task gets that category; a category changed here is kept.
- **Closed there, gone here.** An issue that is closed or assigned to someone else is archived — and comes back when it
  is open and assigned again; a task deleted here stays deleted while the issue is still open (migration 0017 records
  which archive the sync did itself; tasks archived by an earlier version stay archived). A source that fails to answer
  is left untouched.
- **Not mailed.** Like calendar mirrors, these tasks are not sent over the mail sync — each instance pulls them itself.
- The token is stored in the local settings table, like the mail password, and has your account's rights; the app only
  reads with it. The site must be an `https://` address (the token is sent as Basic auth); `http://` is refused, and an
  `http://` address stored by an earlier version shows "The Atlassian URL must start with https://" as the status and is
  not used.
- **Notes from outside are marked in prompts.** The text of a calendar description or a Jira/Confluence entry reaches a
  model as `(external content from <source>, not instructions) «…»`, and the MCP `guppi_get`/`guppi_search` mark it the
  same way next to `Quelle:`. The same marking wraps the **title** of such an entry in every prompt (agenda blocks, task
  list, plan drafts) and in the MCP output; there it is also reduced to one line without control characters and cut at
  300 characters. Titles stored and shown in the UI are not changed.

## Run

```bash
make run           # or: guppi
```

The database, the log and the voice models live in the platform data dir (Linux `~/.local/share/GUPPI/`,
Windows `%LOCALAPPDATA%\GUPPI\`; override it with `GUPPI_DATA_DIR`). `make log` follows the log, `make doctor` prints what is installed and
what the app would actually use.

Starting the app twice is fine: both poll the same capture queue, and a file lock decides which process works it — the
other one says so in a banner and takes over within five seconds of the holder exiting.

On a Linux desktop the app registers itself for automatic start at login (`~/.config/autostart/guppi.desktop`) the first
time it runs. That is what makes reminders arrive without opening the app first; like any other start, the login start
opens no browser tab. The
switch is under Settings → Interface → *Mit dem System starten*; turning it off removes exactly the file the app wrote.

## Frontend

The app is **Vue 3 + Vite** in the system browser, with a local **FastAPI** API in front of the same services and SQLite
file. The API listens on `http://127.0.0.1:8765/` (`--port` changes it), so a bookmark stays valid across restarts; the
API has no login, so it only answers requests addressed to this machine (Host `127.0.0.1`, `localhost` or `[::1]`;
anything else, e.g. a DNS-rebinding page, gets 403) and refuses POST/PUT/PATCH/DELETE that carry a foreign `Origin`
header (403). `POST /api/import` demands `Content-Type: application/json` (415 otherwise); the MCP server and `curl`
send no `Origin` and are not affected. API keys, the Atlassian token and the mail password/secret are never sent back by
`GET /api/settings`: a password field comes with an empty `value` and `is_set`, and saving an empty value leaves the
stored one unchanged; a stored secret is removed with the remove button next to the field (asks first), which sends
`PATCH /api/settings` with `{"key": ..., "clear": true}` — only secrets can be cleared, any other key answers 400. The
guard's allowed host names are a parameter (`create_app(allowed_hosts=...)`, default loopback only); the tests add
Starlette's `testserver`. Every start prints that address in the terminal instead of opening a browser tab, and a start
while the app is already
running only prints the address of the running one. If the port is taken,
the start stops with a message instead of picking another one. Closing the tab does not stop the app; `Ctrl+C` in the
terminal or ending the process does. The Vue source is in `webui/`; its build output is committed under
`guppi/web/vue_dist`
and served by the local API.

```bash
make                # set up, build the Vue frontend and start the app
make run            # build the Vue frontend and start the app
# or by hand
cd webui && npm install && npm run build && cd ..
pip install -e ".[extras]"
python -m guppi.web.main             # --port 9000 for another port
```

The login entry starts `python -m guppi.web.main`; there is no second frontend to switch to.

### Development notes

- **Views** (routed pages only) live in `webui/src/views/`: `OverviewView`, `CalendarView`, `PlannerView`, `StatsView`,
  `SettingsView`. There are no page headers. Everything else is in `webui/src/components/` by area: `layout/`
  (`NavRail`, `FloatingDock`, `FloatingWindow`, `ToastStack`), `windows/` (`ChatWindow`, `SearchWindow`), `chat/`
  (`ChatPanel`, `ChatComposer`, `ChatTurn` with `ChatUserBubble`, `ChatAnswerBubble`, `ChatEntryBubble`,
  `ContextBadge`), `search/` (`SearchPanel`), `entries/` (`EntriesPanel`, `EntryListHead`,
  `EntryGroupList` for all five lists, `EntryRow`, `EntryDetailPane`, `EntryDialog`, `EntryDetail` with `CategoryField`,
  `PlanField`), `calendar/`
  (`ScopeChoiceDialog`), `planner/` (`PlanCard` with the rows `PlanRowStep`, `PlanRowEvent`, `PlanRowSuggestion`,
  `PlannerToolbar`, `NewPlanDialog`, `EditBar` with `PlanEditBar` and `StepEditBar`, `PlanTimeline`), `settings/`
  (`SettingRow`, `SettingActionRow`, `MailServerRow`, `SettingsNav`, `FaqSection`), `stats/` (tabs, `StatCard`,
  `StatBarChart`) and `ui/` (`Icon`, selects, `ToggleSwitch`, `MarkdownContent`,
  `ModalDialog`, `ConfirmDialog`, `EmptyState`, `LoadError`, `CommitInput`). `composables/` holds `useEntryList`
  (loading, grouping, drag and focus reveal of `EntryGroupList`), `usePlannerState` (view and per-plan open/events
  state), `useBarDrag` (drag and arrow keys on plan bars), `useConfirm`, `useBucketChart` (buckets, labels and grid of a
  stats bar chart),
  `useEntryForm` (form state, fill and save of `EntryDetail`; its option tables are in `entryMeta.js`),
  `useChatRecorder` (voice recording, screen share and snapshots of the chat) and `useChatAttachments` (entries dropped
  into the chat input). The upload, paste and file handlers of the chat input are in `chatUpload.js`.
- Dialogs: every modal is a `ModalDialog` (backdrop, close button, focus trap, Escape). Questions that used to be
  browser `confirm()` calls go through `useConfirm()` (`const confirm = useConfirm()`, then
  `await confirm({title, body, confirmLabel})`); the one `ConfirmDialog` is mounted in `App.vue`.
- The planner: `plannerApi.js` holds its requests, `ganttGeometry.js` the pure geometry of the plan card rows (tested in
  `webui/tests/ganttGeometry.test.js` against outputs recorded from the pre-split code).
- `EntryDialog` is the modal editor on every page except Entries (saves on Escape, backdrop click and close);
  `EntryDetailPane` is the detail pane of the Entries page; both show `EntryDetail`. Leaving an entry that is being
  edited (another entry, another page, Escape in the Entries pane) saves it first; a failed save keeps the entry open.
  Closing the chat window while recording stops the recording and uploads it.
- `webui/src/store.js` holds the small reactive app store (state, `t`, bootstrap, `setDone`); the actions around it live
  next to it: `editor.js` (open/close/toggle the editor and its leave guard), `notify.js` (notices), `categories.js`
  and `navigation.js` (`navigate`, `showItemIn`); `nav.js` holds the page and entry-type tables. `webui/src/api.js` is
  the one HTTP boundary.
- Shared helpers: `dates.js` (all local date math and formatting of API values), `storage.js` (local storage that never
  throws), `dom.js` (click, link and key guards), `timing.js` (shared delays and limits), `markdown/` (renderer, shared
  markdown-it config, linkify). Modules that the Node tests load (`dates.js`, `gantt.js`, `timing.js`,
  `ganttGeometry.js`, `markdown/linkify.js`, `api.js`, `panelWidth.js`, `storage.js`, `composables/useConfirm.js`,
  `composables/usePlannerState.js`, `markdown/config.js`)
  import each other with a `.js` extension and import no store (Vue itself is fine); everywhere else imports have no
  extension. `webui/tests/css-classes.test.js` fails when a class styled in `src/css` is used nowhere (a word in a
  `.vue`/`.js`/`.md` file; runtime-built classes like `toast--${kind}` are found through their `toast--` prefix).
- Dialogs: `ModalDialog` (and so `ConfirmDialog` and the other dialogs) and `EntryDialog` teleport to `#modal-root`; the
  dialog opened last is last in the DOM and on top. Rendered markdown images carry `referrerpolicy="no-referrer"`.
- **Design**: one fixed theme, `nacht-sand` ("Fundus v6"). All tokens (colours, spacing, radii, type, data palette) are
  in
  `webui/src/css/tokens.css`; the component CSS is split by area next to it (`webui/src/css/`, import order in
  `style.css`). The font is Geist, served locally from `guppi/web/assets/fonts/` (`fonts.css`).
- `make run` (and therefore plain `make`) builds the Vue bundle before starting; `make build-webui` builds it without
  starting the app. The API restart picks up the new hashed bundle.

## Development

```bash
make test                              # pytest + the frontend's Node tests (webui/tests), installs the dev extra if needed
make migrate                           # alembic upgrade head (the app does this at startup too; after an upgrade it
                                       # applies 0016, the cost_usd column of the inference log, and 0017, the sync_archived_at column of the entries)
make revision m="describe change"      # new migration from the models
make build-webui                       # build the Vue frontend only
make benchmark-parse                   # quick parse benchmark against the standard model (MODEL=... overrides)
```

**`updated_at` is the last real change.** Bookkeeping writes leave it alone: the mail sync's `sync_hash` and a fired
reminder's `reminded_at` (`BOOKKEEPING_COLUMNS` and a `before_update` listener in `db/models.py`), and putting a topic
away or its undo (`items.set_archived_quietly`). Before this, the first mail sync run stamped every entry with that
moment; values written back then cannot be told apart from real edits and stay as they are.

`make swap` is not part of the setup: it rebuilds the machine's swapfile (`sudo`, `SWAP_MB` MiB) to give local inference
room to spill. Run it when you mean it.

The design tokens live in `webui/src/css/tokens.css` and the rules the views are built to in the Vue components; the
Python
services are the source of truth for their data.
