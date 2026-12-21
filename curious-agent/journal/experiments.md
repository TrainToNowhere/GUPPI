# Experiments

What I tried and what came out of it (E = experiment, R = result), newest first.

## 2026-12-18 — E216: For longer texts the IQ3 with eight experts is the most faithful, and not slower

**Why.** Task #1858: decide whether GUPPI moves from qwen3-coder to the IQ3. E213-E215 measured captures and five texts
read once; summaries, Ask and meeting pages were open, with several texts each.

**E.** New tool `tools/long_text_bench.py`: the app's own calls (`note_summary`, `process_ask`, `_page_in_one_call`) on
a throwaway database, 8 invented notes, 12 questions (2 about facts the data does not hold), 10 meeting transcripts
(meeting_fidelity's 7 and 3 longer with figures). `~/.cache/guppi-lot/e217/run.sh`, port 8013 (8011 belongs to a
container of the user's work now), order k6 · coder · k8 · k8 · coder · k6, GUPPI stopped for the hour with the
user's yes. Every flagged text read by me; the table counts what was really wrong.

| | IQ3, 6 experts | qwen3-coder | IQ3, 8 experts |
|---|---|---|---|
| summaries with the key fact kept (of 16) | 10 | 6 | 16 |
| wrong figures in summaries | 0 | 0 | 0 |
| Ask right (of 24; the trap failed for all) | 22 | 22 | 22 |
| meeting pages with a real fault (of 20) | 4 | 5 | 1 |
| whole bench, block A / block B, seconds | 297 / 660 | 294 / 302 | 329 / 273 |
| from start to first answer, seconds | 15-17 | 20-23 | 17-19 |

**R.**
- *Eight experts write the faithful texts.* Every summary kept its main figure and name; one meeting page lost
  "mit dem Controlling ansehen". Six experts drop names ("Ostwind", "Stora") and twice wrote a wrong weekday date into
  a meeting page (Friday 28.11. for 27.11., Thursday 27.11. for 26.11.) and once a vote nobody cast. qwen3-coder
  writes short summaries that lose the figure that matters (18 400 Euro, budget 1 500, 529 Euro) — the same text in
  both rounds, it is deterministic — and puts "beschlossen" and a decisions section into a meeting that decided
  nothing, in both rounds.
- *Ask does not separate them.* All answer the ten facts; all three take the trap's premise ("Schornsteinfeger im Jahr"
  → "etwa 90 Euro", which is a one-time cost). qwen3-coder pastes half the note into an answer.
- *Speed is a wash.* Over the whole bench the three lie within 10 % in a block; k8 is not slower than k6 here, unlike
  E214's short prompts. The second k6 run took twice as long, same server log as the first: load from outside, not
  explained.
- *My checks.* 70 % of the first flags were false: "6 Wochen" for "sechs Wochen", "30. November" for "30.11",
  0,8 m for 80 cm, a correct difference 12 880. The tool now knows number words and spelled months; derived figures
  stay flagged, to be read.
- *Recommendation:* the IQ3 with 8 experts. With E213 (captures 165/176 against 155/176, 1.3 s slower) it is better or
  equal everywhere except that second. Not measured: hours of use, a start from the real sleep (`make colibri-start`).

## 2026-12-17 — E215: Four and five experts are too few, and the Intel graphics hang on the expert tier

**Why.** The user saw about 5 tok/s more with 6 experts and asked for 4; then what else goes in this direction.

**E.** `~/.cache/guppi-lot/e214/` (`four.sh`, `five.sh`, `texts.py`), settings as E214. Speed in alternating rounds
against 6 of the same block, first answer left out; `parse_bench.py` once each; five longer German texts from invented
notes (minutes, a question, summary, JSON, letter), thinking off, read by me.

| experts | parse_bench | retries | median per capture | short-prompt decode, tok/s, against 6 in the same block |
|---|---|---|---|---|
| 8 (E213) | 165/176 | 0 | 9.0 s | |
| 6 (E214) | 163/176 | 0 | 6.7 s | |
| 5 | 158/176 | 2 | 7.4 s | 18.0 against 15.4 |
| 4 | 154/176 | 10 | 6.7 s | 26.7 against 22.4 |

**R.**
- *Texts.* 8: no wrong fact found. 6: one wrong figure (free budget headed 9 300, its own sum says 7 300) and one
  invented task in the JSON. 5: the same invented task, odd sentences. 4: broken words in the first set, "moved by one
  day" for 15.01. to 03.02., a wrong year, remarks after "JSON only". One set each: a hint, not a rate.
- *Six stays.* For captures it costs nothing seen; for texts with figures 8 may be the safer choice.
- *Blocks are not comparable.* 6 experts gave 18.3, 22.4 and 15.4 tok/s in three blocks of one afternoon (other
  programs, heat). Only neighbours in one block count.
- *Intel Arc as second device* (`COLI_VK_DEV2=auto`): `GPU HANG ... in qwen38` in the kernel log seconds after the
  start, the tier went on without it. It drives the screen too: stopped, not to be tried again on this driver.
- *My mistakes.* The first text set ran with thinking on and came back partly empty (700 tokens used up). I killed a
  test I took for stuck; it had just begun, and its server blocked the next start.

## 2026-12-17 — E214: Six experts a token instead of eight — a quarter faster, the captures hold

**Why.** The user asked whether needless experts (then: needless neurons) could be taken out of the IQ3. Removing
experts saves RAM, not time: each token still computes 8 a layer. Fewer experts per token cuts the CPU's work itself.

**E.** `~/.cache/guppi-lot/e214/all.sh`: the model folder linked twice, `num_experts_per_tok` 8 and 6 in the copy of
`config.json`, else as E213 (`--ctx 16384`, reserve 0.5 GB). Warm-up round, then 8-6-8-6; first answer left out.
`parse_bench.py` once with 6; the figures for 8 are E213's, from earlier the same day.

| | 8 | 6 |
|---|---|---|
| decode, short prompt, tok/s (range) | 14.6 (13.8-15.7) | 18.3 (16.0-20.0) |
| 3 400-token prompt: first token / decode | 21 s / 13.3 | 16 s / 17.2 |
| parse_bench | 165/176 | 163/176 |
| median per capture | 9.0 s | 6.7 s |

By corpus with 6: flags 69/78, fact 31/32, dates 29/29, moves 13/16, states 21/21; titles with an added word 8 (8: 5).

How concentrated the use is (`~/.cache/guppi-lot/e213/share.py`, counts only): the busiest 75 % of the experts of a
layer take 97.2 % of the selections with qwen3-coder (real use) and 98.8 % with the IQ3 (my tests only); the busiest
half 86.5 % and 92.1 %. Never used: 0 of 6 144 and 141 of 10 240.

**R.**
- *Faster by a quarter for one number in a config.* Two hits fewer is within what one run can tell.
- With 6 the IQ3 beats qwen3-coder on parse_bench in hits (163 to 155) and time (6.7 s to 7.7 s).
- Not measured: free text (summaries, Ask, meetings), where a weaker model shows first; 5 or 7 experts.

## 2026-12-17 — E213: The small Qwen4 (IQ3) — no faster, but better at captures than qwen3-coder

**Why.** The user downloaded `~/colibri-models/qwen4-35b-iq3` (and removed the Q4 build of E212): "kannst testen".

**E.** `~/.cache/guppi-lot/e213/`: `run.sh` as in E212 (160 tokens an answer, first answer left out), then
`quality.sh`: `parse_bench.py`, 176 invented sentences, both models one after the other on port 8011, each with its own
throwaway database. qwen3-coder with the Makefile's flags, the IQ3 with `--ctx 16384`, reserve 0.5 GB. One run each.

| IQ3, setting | short prompt, tok/s | 3 400-token prompt: first token / decode |
|---|---|---|
| automatic (context 65 536) | 7.5-7.9 | 90 s / 7 |
| `--ctx 16384`, reserve 0.5 GB (two rounds) | 13.4-15.6 | 21 s / 14 |
| `--ctx 8192`, reserve 0.5 GB | 14.9-15.5 | 17 s / 14 |
| 16 384 without the host pool | 11.5-16.5 | 21 s / 11-14 |
| 16 384 with MTP | 11.9-15.8 | 24 s / 14-15 |

| parse_bench | IQ3 | qwen3-coder |
|---|---|---|
| all | 165/176 | 155/176 |
| flags | 72/78 | 64/78 |
| fact vs purchase | 32/32 | 29/32 |
| dates | 29/29 | 27/29 |
| moves | 12/16 | 14/16 |
| states | 20/21 | 21/21 |
| median per capture | 9.0 s | 7.7 s |
| writing, tok/s | 13.5 | 19.1 |

**R.**
- *Speed.* My guess in E212 (fits the RAM, so faster) was half right: the disk is out of it (about 0.1 GB an answer),
  but the experts on the CPU take twice the time of the card, so the decode stays where the Q4 was. The gain is the
  long prompt at 16 384: 21 s instead of 57.
- *Quality.* Ten hits more, 1.3 s slower a capture. Worse at moves ("erst nächste Woche" becomes a new entry).
- Not measured: note summaries, Ask, meetings, research, a start from sleep, hours of use.

## 2026-12-17 — E212: Qwen4-35B at 6 tok/s — the context ate the card, and CUDA is no cure

**Why.** The user: why does colibri run the new model in ~/colibri-models "nur mit knapp 6 tok/s", perhaps it needs CUDA
instead of Vulkan. Recorded: one turn, 5.77 tok/s (`coli web --auto-tier`).

**E.** Own port 8011, own setup home, memory guard (`~/.cache/guppi-lot/e212/run.sh`), invented prompts, 160 tokens an
answer; the first answer after a start is left out. Decode tok/s:

| setting | short prompt | 3 400-token prompt: first token / decode |
|---|---|---|
| as started (context 65 536, reserve 1 GB) | 6.5-10.0 | 110 s / 8 |
| `--ctx 16384` | 8.8-11.5 | |
| `--ctx 16384`, `Q38_MTP=0` | 13.9-17.2 | |
| `--ctx 16384`, reserve 0.5 GB | 14.8-19.6 | 57 s / 15 |
| `--ctx 8192`, reserve 0.5 GB | 13.7-14.8 | 20 s / 16 |
| CUDA, `--ctx 16384` | 4.6-4.8 | |
| CUDA, `--ctx 8192`, no host pool | 11.6-13.5 | |

**R.**
- *The card.* The dense layers need 2.0 GiB of 4 (qwen3-coder: 0.9). With 65 536 positions the KV cache takes the rest:
  `device memory for 1 rows refused; per-matrix path`. With 1 GB reserve the output layer (439 MB, 248 320 words)
  stays on the CPU; with 0.5 it fits. At 8 192 the expert tier and its host pool come on: prompts five times faster.
- *The RAM.* 21.4 GB of experts, room for about 160 of 256 a layer: 1-3 GB from the disk per answer, in every setting.
- *CUDA* (built in a copy: `CUDA_HOME=/usr NVCC=/usr/bin/nvcc NVCC_CCBIN=g++-13`; the setup's build fails because it
  looks in /usr/local/cuda) has the same 4 GB. Its page-locked pool starves the expert cache: 65-75 GB read per answer.
- *My mistake on the way.* A server of mine outlived its time limit and the next run measured it; the contradiction
  (default suddenly as fast as tuned) gave it away. Repeated.
- Not measured: the quality of the model at GUPPI's work, the smaller build (`qwen4-35b-iq3`, 14 GB of weights).

## 2026-12-17 — E211: Four scales that differ, holidays in the plan, and two ways a category got lost (task 1787)

**Why.** The user on E210: the day/week/month/year buttons have "keine passende funktion", holidays should be marked in
the planner too; on #1787: the task was not in a plan.

**E / R.**
- *My own fault in E210.* A short plan filled the window in every view, and the hour view fell back to the week from
  15 days on: for the user's 18-day plan Day = Week and Month = Year. Now each view has a least and a greatest width of
  a day and they never meet; hours are drawn for any length (a year: 38 763 elements, about 0.5 s). Year shows months
  and calendar weeks.
- *Holidays* come with the plan (`_plan_holidays`), computed here, so no range limit and no network. Public ones only.
- *#1787, two losses shown by a test each.* (1) Entries that travel with a turn were stamped as sent in their state
  after the mail: a category changed while SMTP was talking never left. (2) A mail that arrived although the sender saw
  an error: the turn goes out again with the new category, and the receiver dropped a turn it knew. E207 could not see
  either: the hash fits, nothing looks stuck. Which of the two the user met is not known.
- *Review.* The first fix of (2) could undo a newer change on the phone; now only an entry untouched since the turn
  came takes the second copy. Test added.
- *Left open.* Both devices change the same entry before they sync: each takes the other's version and they stay apart
  (probe: phone new, desktop old category). Needs a merge by field with a stored base, so a schema change.

**R.**
- *A fingerprint of "sent" must be taken from what was sent.*

## 2026-12-17 — E210: Eight wishes in one morning — the planner shows the whole plan

**Why.** The user put eight tasks into "Lot" between 07:25 and 08:16 (1840, 1841, 1843, 1844, 1846, 1848, 1849, 1851)
and asked me to work through them.

**E / R.**
- *Range and scale are two things (1843).* The view used to decide both which days are shown and how wide a day is.
  Now the plan is the range (`gantt.planRange`) and the view only the scale; a short plan fills the window. Paging had
  nothing left to do. Hours are drawn up to 14 days, a longer plan falls back to the week's scale.
- *6 to 6 (1851).* A step dropped in gets 06:00 to 06:00. In the day-column views that covered two whole columns, seen
  only on the screen: a step over several days is now drawn by its times.
- *The kind (1840)* was not quite without effect: the draft prompt plans a DAY finer than a MONTH. The field is gone,
  the period gives the kind (`planner.kind_for`).
- *Amounts (1849).* Two ways lead from a recipe to the list: the notes lookup (E100) and the model. Both strip the
  amount now; the model's way after the number repair, which would have put the dropped figure back. On 24 real recipe
  notes (counts only): 129 of 263 ingredient lines held a figure, 3 still do, one of them a fat content.
- *A guess, named (1844).* "Welche Termine … eingeblendet werden" names no page. The only switch called "einblenden"
  is the plan's, so the choice stands there, not in the calendar.

**R.**
- Gate: `make test` 1986 passed / 1 skipped, node 175. Seen in the browser on the throwaway instance.

## 2026-12-12 — E209: The plan on the phone — the task column folds away

**Why.** After E207 put the plans on the phone, the user: "plan ist da, allerdings ist er in der ansicht
unbrauchbar. vielleicht müsste die seitenleiste des plans, in der die aufgaben stehen, auf und zu klappbar sein."

**E / R.**
- *Seen.* A phone-width screenshot (Ungoogled Chromium via flatpak, CDP `Emulation.setDeviceMetricsOverride`,
  390×844) of the planner on the throwaway instance: the Gantt's name column `.gt-left` is `--gantt-left: 22rem`
  (352 px) — on a 390 px screen almost the whole width, so the timeline sat off-screen.
- *Built.* A phone gets `--gantt-left: 10rem` (the names truncate, the timeline fits). A toolbar switch folds the
  column away to a `2.75rem` strip that keeps only each row's leading control (the plan's chevron, the step's
  checkbox) and hides name, pill and buttons; the choice is remembered (`guppi.planner.names`). Seen folded and
  unfolded — names + bars, then full-width bars with the chevrons.
- *On the way.* The throwaway backend had to be restarted for the new i18n — the running one still served the old
  bootstrap, so the button's label showed its key. And: the phone serves its **own bundled** `vue_dist`, so every
  UI change needs a new APK; only the desktop serves from disk.

**R.**
- Gate: pytest 1948 passed / 1 skipped, node 172 (a test for the fold). webui rebuilt; APK rebuilt and installed on
  the phone (R3CT500ZKXZ) and launched.

## 2026-12-12 — E208: The shopping list remembers (task 1742): often bought, and duplicates

**Why.** The user approved E201's proposal 3 on 09.12.: articles that come back (Butter 4×, Karotten 3×,
Obst 3× in 60 days) with one tap on the list again, and two open items that mean the same thing as a merge
suggestion — never automatic. Mainly for the phone (#1735).

**E / R.**
- *New `services/shopping.py`, read only.* `core()` folds a name without a leading amount ("250 g Butter" /
  "Butter" → "butter"); `frequent()` counts ticked-off items of the last 60 days (≥ 2×), leaves out what is
  already open, and shows the cleanest name; `duplicates()` groups open items of one list by that core.
- *One endpoint, no new write path:* `GET /api/shopping/insights`. Re-adding is `POST /api/items`; a merge archives
  the surplus item over `/api/items/{id}/archive` and its undo is `/api/items/restore`.
- *UI:* `ShoppingExtras.vue` above the shopping groups — chips for "Oft gekauft" (name + count), one row per
  duplicate group with "Zusammenführen". Seen in the browser on the throwaway instance: "Butter 2×" → notice
  "„Butter“ steht wieder auf der Liste" and Butter left the frequent list; "Mehl · 250 g Mehl" → merged (kept
  "Mehl"), and the undo brought the suggestion back. On the phone the chips and the merge button are as tall as a
  finger (`--ctl-lg`, phone.css).
- *Caught on the way:* the first `_UNIT` regex block was missing its closing paren — a SyntaxError the new test
  named at once.

**R.**
- Gate: pytest 1948 passed / 1 skipped, node 171; webui rebuilt. 6 tests in `tests/test_shopping.py` (core, window,
  already-open, duplicates, done duplicate, endpoint).
- #1742 ticked in GUPPI; the phone needs a new APK for the extras, like any UI change.

## 2026-12-12 — E207: Plans travel (task 1799); the category report read to its end (task 1787)

**Why.** The user filed #1799 ("Pläne werden aktuell nicht aufs Smartphone synchronisiert") and #1787 (a task's
category changed on the desktop stays unchanged on the phone). Both sit on the sync joint.

**E / R.**
- *The phone is the same app.* `MainActivity.java` is a WebView on `127.0.0.1`, and `app/build.gradle.kts` copies
  this repo's `guppi` in at build time. The phone therefore has the planner view; the exclusion in
  `mail_sync.collect_outgoing` ("the other devices have no planner: it would arrive as a plain GOAL") was stale.
- *Built.* A plan root and its steps now travel: the snapshot carries `startAt`, `planKind`, `isMilestone` and
  `parentSyncId` — the parent's sync id, resolved to the local row once every snapshot of a mail is in
  (`_link_plan_parents`). The fingerprint takes those fields only when they carry something, so an ordinary entry's
  hash is exactly what it was: the first run after this change does not re-send the whole database.
- *Verified between two instances* (`test_mail_sync_two_guppis.py`): the plan arrives with its kind and start, the
  step under it, a step moved out is detached, a step's category change arrives, and neither side echoes. The two
  tests that pinned the old rule were rewritten.
- *#1787 read to its end.* The plain category change travels — both directions (new tests). The desktop's real data
  shows no stuck task: of 1206 syncable entries, 2 differ (a note, an idea), no task; the 590 differing are calendar
  mirrors, excluded by design. If the moved task sat in a plan, it was the same stale exclusion as #1799 — now
  covered by a test. Otherwise the phone's side (or an APK from before the change) is where to look next.
- *Found sideways.* The APK bundles the Python at build time: the change reaches the phone only after
  `cd android && ./gradlew assembleDebug` and a reinstall; the desktop needs its next restart.

**R.**
- Gate: pytest 1942 passed / 1 skipped, node 171. New tests in `test_mail_sync.py` (structure, no-burst fingerprint,
  payload) and `test_mail_sync_two_guppis.py` (round trip, detach, no echo, step category).
- #1799 ticked in GUPPI, with the rebuild note; #1787 stays open with the question of whether the task was in a plan.

## 2026-12-12 — E206: "ganztägig" spilled over the title (task 1785), and the colour test was red on its own comments

**Why.** The user filed #1785 on 11.12.: "In der Übersicht unter Termine heute ist die Beschriftung von
ganztägigen Terminen verschoben." Read the code first: the overview's time column is a fixed `width: 2.5rem`
(40 px), and an all-day appointment puts the word "ganztägig" in it — 58 px wide. A cross-day end
("13.12.2026 06:00") overflowed the same column.

**E / R.** A throwaway instance with invented entries (new tool `curious-agent/tools/ui_instance.py`: its own
`GUPPI_DATA_DIR`, no runtime loop, no autostart, so the user's colibri and database are never touched), measured
in the browser (browsermcp) and seen in a screenshot: "ganztägig" 58 px in a 40 px column, its glyphs reaching
~8 px past the box onto the title — "ganztägigUrlaub", "ganztägigWandertage". The calendar already had the right
rule, `.cal-time { min-width }` and no fixed width, so the overview now uses `min-width: 2.5rem` — the rule that
existed, found before writing a new one. Seen after the fix: the all-day labels fit, "13.12.2026 06:00" stands on
one line, and the timed rows keep their 40 px alignment (09:00 / 12:30 still line up).

**Found on the way.** The full gate was red before my change: `test_webui_colors` flagged 14 comments, all of them
`#1639` — the task number reads as a hex colour to the literal-colour regex. Fixed at the source (the comments now
say "task 1639", the codebase's own way of naming a task), so the test stays strict about real colours.

**R.**
- Gate: pytest 1935 passed / 1 skipped, node 171 pass (1 failed before the comment fix); webui rebuilt. Seen on the
  throwaway instance, tab and work dir removed afterwards.
- New tool `ui_instance.py`, in the tools register.
- #1785 is ticked in GUPPI; the fix is in the working tree and served from the rebuilt assets on the next reload.

## 2026-12-09 — E205: The user's first real use of the planner — four faults, found and fixed

**Why.** The user, after trying it: the "+" dialog swallows the calendar drop-down; in the day view the timeline does
not show the plan's period; a step's exact period cannot be set, only whole days; the period per step is hardly
visible. The drafts were "in ordnung", but useless for lack of fitting entries — the user planned by hand.

**E / R** (causes first, then the fix; each seen in the browser on the throwaway instance).
- *Dialog:* `.modal` scrolls (`overflow-y: auto`) and comes later in the cascade than `.plan-dialog`; the date panel
  reaching below the short dialog was cut. `.modal.plan-dialog { overflow: visible }` — my first try with the single
  class lost to the cascade; the computed style showed it.
- *Day view:* the views were fixed to today (day), this week, ±weeks around today, this year — no paging at all.
  Now back / Heute / forward with the shown range in the toolbar (`usePlannerState.step/goToday/showDate`); the
  page and every view switch open on today when a plan covers it, else on the next plan (`gantt.defaultAnchor`);
  a new plan is shown at its start. Seen: the day view opened on Samstag 12.12., forward went to Sonntag.
- *Exact period:* the step bar had a start day and a duration in days. Now Beginn and Ende, each a day and a time
  (`TimeSelect` got `up`; `gantt.stepPeriodFields`; a day without a time is the whole day; an end before the begin
  is refused). Seen: end 11:00 → 12:30 saved and shown. The fields first cut the date ("13.12.2…") — the same
  cascade trap, `.plan-bar-field.plan-bar-field--moment`.
- *Visibility:* bars were `--ui-bar` (#d6cebf) on the beige card, and the line under a step named days only. Bars
  now take the plan's colour with a border and a minimum width; the line names the times
  (`ganttGeometry.stepLabel`: "12.12. 10:00–15:00", "12.12. 10:00 – 13.12. 11:30").
- Gates: node 171, webui built; Python text and web tests green (only i18n touched on that side).
- Open from the user's report: too few fitting entries for the drafts — not a fault of the planner; the weekly
  review (#1741) and more captured wishes would feed it.

## 2026-12-09 — E204: The planner's drafts rebuilt — what the user wants, what an entry is, one errand per shop

**Why.** The user on E203's six proposals: "das klingt alles sinnvoll, baue alles. cloud modell in ausnahmen okay."

**E / R.**
- *Wish:* the AI button opens a draft bar: "Was soll rein?" goes to the model as `Wish:` (stored in the unused
  `plan_drafts.prompt`); the prompt puts the wish over every preference rule; without one, a free day gets private
  things.
- *Context:* each candidate line carries category, tags and the summary (or the start of its notes).
- *Errands:* a shop's open items are one candidate `SHOPPING_LIST`; accepted, it becomes one task named after the
  shop, as dragging the list in always did (`plan_suggestions.shopping_list`, migration 0024).
- *Duration:* the schema asks `minutes`; a timed step with only an end gets its start from it; the prompt caps a free
  day at about six hours.
- *Revise / accept all:* a new draft sees the open suggestions as "Current draft", may keep them, and replaces them
  on success (a failed one leaves them); "Nachtrag: …" joins the last wish. "Alle übernehmen (n)" accepts in order,
  counting the stale ones.
- *Chat:* "plane mein Wochenende / meine Woche / die nächste Woche / meinen Tag / morgen / meinen Monat" (and the
  English) makes the plan for that period, or reuses the live one ending there, and queues its draft with the rest of
  the sentence as the wish; no model needed for that. "Wochenende planen" stays a task.
- *Cloud:* per draft, a switch shown only when a key and `openrouter_model` are stored; falls back to the local
  model on any failure (`plan_drafts.use_cloud`, migration 0024).
- Gates: pytest 1935 passed / 1 skipped, node 167, webui built. Not tried with a real model yet — the first real
  draft is the test.
- Browser, throwaway instance (no worker; the finished draft faked in its own database): the AI button opens the bar;
  the wish arrives with the draft; with two suggestions the bar turns to "Was soll sich ändern?" + "Alle übernehmen
  (2)", which made both steps and brought the wish field back with the last wish. Found on the way: the AI button was
  disabled while a draft ran, so the bar could not be opened then — it now always opens it. Seen, not mine: the round
  search/chat buttons overlap the right end of every planner bar (the edit bar too).

## 2026-12-09 — E203: The planner talk — the user's answers, and why the drafts were weak (from the code)

**Why.** The user: "ich wollte damit alles planen. tage, wochenenden, wochen, projekte. ich habe das bisher nicht
genutzt, weil es eine relativ hohe hürde bedeutet. die ki-vorschläge waren einfach nicht gut genug"; the view stays
as it is; the drafts draw on tasks, goals, ideas, shopping (already planner.CANDIDATE_TYPES); "Warten auf …" left out.
E202's reading ("weekends, not projects") was wrong — everything was wanted.

**E / R.** 12 drafts ran on 13.11.; their suggestions are gone (archived plans), so their quality cannot be seen —
only what the model was given (plan_draft.py): per candidate id, type, priority, due, created, title. No category,
no tags, no note, no duration; no way to say what the plan should hold; shopping items one by one; up to 150
candidates ordered by priority. For "Samstag" it cannot tell a bike tour from a work ticket. Proposals to the user.

## 2026-12-09 — E202: The planner, looked at for the talk — and proposal 2 of E201 taken back

**Why.** The user on E201: "hört sich alles super an, kann so umgesetzt werden. dann lass uns doch direkt den planer
besprechen". Filed #1741 Wöchentlicher Rückblick mit Wochenbilanz, #1742 Einkauf: „Oft gekauft“ und Doppelte
zusammenführen. Read only.

**E / R.**
- Ten plans ever, all between 13.11. and 19.11. (five days, five weeks: weekends, "Woche vom 16.11 - 20.11", three
  tests), all archived. No step was ever attached (parent_id: 0 rows), no AI suggestion ever stored, no draft.
  The planner was tried for a week of evenings and left — the plans stayed empty.
- The open goals are not projects: places to visit, bike tours, a pair of glasses, "Physik und Mathematik studieren".
  A wish list, not a list of things with steps. E201's proposal 2 ("Ziele mit Schritten") read the 103-day age as
  neglect; it is the nature of a someday list. Taken back in the report.
- The plans' titles say what was wanted: plan a weekend, plan a week — fit open tasks and wishes around the
  appointments. That is a different tool from a Gantt chart of steps.

## 2026-12-09 — E201: What the app could still use — beyond the technical (read only)

**Why.** The user: "denke mal ganz scharf nach. welche funktionsänderungen/verbesserungen/erweiterungen könnte die app
noch brauchen? abgesehen von technischen verbesserungen."

**E / R** (30 days unless said).
- Goals are a dead end: 37 ever, 3 done, 26 open at an average age of 103 days, 8 archived undone; no task has a goal
  as parent. Ideas: 41 open, 21 of 75 ever done.
- Tasks: 207 captured, 28 with a due date; 217 done, 45 of them the same day. 74 open, 11 older than 30 days; none
  overdue — what has no date never becomes overdue, it just ages.
- Shopping: 87 ticked off. Basics come back (Butter 4×, Karotten 3×, Obst 3× in 60 days); recipe imports write
  "250 g Butter"-style titles, so the same thing stands twice under different names.
- Ask 18, research 4, meeting 3 against 186 captures.
- Proposals to the user in the report; nothing built, no entries filed before the user picks.

## 2026-12-09 — E200: The user's picks from E199 built — shopping on the phone, an early wake, a quiet worker

**Why.** The user: "1 (listen bleiben aber weiterhin zugeklappt),3,4".

**E / R.**
- *#1735 Einkaufsliste fürs Smartphone verbessern.* Phone width, shopping items only: the box sits in a tap area of
  `--ctl-lg` (39 × 38 px measured, was 18 × 18), the row at least that high, no capture date (one line per item);
  ticking off shows "„Milch“ abgehakt — Rückgängig" for the notice's 15 s. Groups stay folded, as the user said.
  Throwaway instance at 384 px: a tap in the far corner of the area ticked the item without opening the editor, the
  undo brought it back; desktop rows unchanged.
- *#1739 colibri schon wecken, wenn das Eingabefeld den Fokus bekommt.* Focus on the chat input posts
  `/api/colibri/wake` at most once a minute (webui/src/wakeModel.js); `colibri_sleep.prepare()` wakes a sleeping
  colibri or counts as use for an awake one. Not tried live: the throwaway instance would have started the user's
  colibri. Effective after the next backend restart.
- *Worker:* "waits for its model server" is INFO now — since #1733 a normal moment.
- Gates: pytest 1897 passed / 1 skipped, node 167, webui built.

## 2026-12-09 — E199: What else makes sense — the data asked once more

**Why.** The user, 2026-12-09: "überlege dir, welche designänderungen, funktionsänderungen oder
funktionserweiterungen noch sinnvoll wären". Read only.

**E / R.**
- Desktop capture to entry: median 27 s over 186 captures since 09.11. The p90 of 16 minutes and the 3–13 hour cases
  are phone captures: processed on the phone at once, `processed_at` here is when the mail sync brought them
  (e.g. 05.12. 08:31–09:08 captured, the PC up at 12:12). Not a wait the user sees.
- After #1733 the first capture after a pause waits ~35 s. Idea filed: wake colibri when the chat input gets focus
  (#1739 "colibri schon wecken, wenn das Eingabefeld den Fokus bekommt").
- "own entries edited within 30 min of creation: 0 of 388" — item_events records the syncs' changes, apparently not
  the user's edits in the editor; parse quality cannot be read from it.
- Proposals to the user in the report.

## 2026-12-09 — E198: Waiting for colibri to fall asleep — a noisy log, a retracted claim, the shopping list

**Why.** The user restarted the backend (13:01:54) for E197's live check; a background watch waits for "putting it to
sleep" in the log. Meanwhile, work that needs no decision.

**E / R.**
- *A consequence of E197.* Asleep, colibri does not answer the summaries' backlog — which asks again every minute and
  logged "waits for the model" at INFO each time: 60 lines an hour of sleep. Red test, then the backlog's wait goes to
  DEBUG; a fresh note's wait keeps its INFO line. Takes effect at the next restart.
- *Retracted.* E197 said the 5 failing summaries "are retried without end". The log shows each failed once, on
  2026-12-04, and none since — they sit behind 97 untried notes. I had reasoned it from the code's order, not seen it.
- *#1735 Einkaufsliste fürs Smartphone verbessern, looked at, nothing built.* Throwaway instance (no runtime loop —
  checked first, it would have put the user's colibri to sleep), 384 px frame, twelve invented items in five shops.
  Every shop group starts folded; every item shows its capture date and time (55 px rows); the tick target is
  18 × 18 px; a ticked item vanishes at once, no undo seen after 2 s; newest first. Filed on #1735 for the talk.
- *E197 live, half of it.* Backend up 13:01:54; a backlog summary used colibri at 13:11:04 (in the background, so it
  did not restart the minutes); "putting it to sleep" at 13:17:04. colibri's processes gone, used RAM 24 → 7 GB,
  available 22 GB. The wake-up waits for the user's next capture — I create none in their real data.
- *Wake-up, live.* The user's capture 210: "waking it for a job" 13:29:35, two "waits for its model server" lines,
  "parse decided" 13:30:10 — 35 s from the wake to the entry, one start only. The user: "colibri ist erfolgreich um
  13:29 aufgewacht". #1733 done.

## 2026-12-09 — E197: colibri sleeps after 15 minutes

**Why.** #1733, the user 2026-12-09: "ja mit 15 minuten, das sollte reichen" — after E196 measured 15 s to wake.

**E / R.**
- `guppi/llm/colibri_sleep.py`: every request that finds the model (`ColibriClient.for_model`) restarts the 15
  minutes; the app's minute loop runs `make colibri-stop` after them, only while `/health` says colibri serves nobody;
  a job that finds no model runs `make colibri-start` in the background, at most once a minute. Only for this
  checkout's colibri at the default address; not on the phone.
- Found before building, in the data: 102 long notes wait for a summary, 5 of them failing again and again, one every
  15 minutes (summaries.GAP) — exactly the idle time. The backlog would have kept colibri awake forever. It now runs
  in `colibri_sleep.background()`: it uses colibri while awake, never wakes it, never restarts the minutes. A note the
  user just wrote still wakes it.
- A job that found no model would now run `make` for real inside the tests: conftest records the calls instead
  (autouse), for every test.
- 8 tests; suite 1892 passed / 1 skipped. Not seen live: the user's backend runs the old code until its restart.
- Side finding, not touched: 5 notes whose summary fails are retried in the backlog without end.

## 2026-12-09 — E196: colibri wakes in 15 seconds — and the planner was never used

**Why.** The user said yes to measuring colibri's wake-up (#1733), "aber verliere dich nicht in einer
endlos-colibri-testschleife", then: which design or feature changes still make sense.

**E / R.** One pass, as promised. `wake_probe.py` (scratchpad): one request of capture size (2637 prompt tokens,
invented text, 40 output tokens), timed.
- Warm: 8.7 s; the same prompt again 1.3 s (prefix cache).
- `make colibri-stop`: used RAM 24 → 6 GB. `make colibri-start` until /models names the model: 14.8 s. First request
  13.2 s, the same again 1.2 s. Waking costs about 19 s once — E70's cold start (17 tokens/s, 161 s) is gone with the
  warm start from history. One supervisor afterwards, GUPPI healthy.
- Usage, last 30 days (read only): 184 captures, 18 questions, 4 researches, 3 meetings. Own tasks 202: 27 with a due
  date, 31 with a priority. Shopping items 61 (second most after tasks). **Plans: 0, plan drafts 0, plan suggestions
  0 — ever.** The planner (#1639 "aufwendig") has not been used once.
- Proposals to the user in the report; nothing built.

## 2026-12-09 — E195: Things nobody asked about — where the backups live, what colibri costs, what gets done

**Why.** The user, 2026-12-09: "vielleicht etwas, an das wir noch gar nicht gedacht haben?". Real data, read only.

**E / R.**
- *Backups.* Daily at 15:00, ten kept, last 2026-12-08 — into /home/philipp/GUPPI-Backups, the same filesystem
  (/dev/nvme0n1p2) as the database. A dead SSD takes both; only the phone's mail-synced entries would remain.
  Nothing to build, a decision for the user → #1734 "Sicherung liegt auf derselben SSD wie die Daten".
- *colibri's price.* 18 GB resident of 30 (6 GB left available), 3 GB of the card — all day. It worked 1.6–12.8
  minutes a day since 01.12. (inference_log), roughly 1–2 % of its time; parse_items and note summaries most. The
  counter-evidence is mine (E70): after a cold start it read at 17 instead of 120–418 tokens/s. colibri has since
  learned a warm start from its history (5276 experts in 7.3 s). The deciding run needs a restart of the user's
  colibri: asked → #1733 "colibri bei Leerlauf schlafen legen, bei Bedarf wecken".
- *What gets done, and when.* Own tasks created over 30 days ago (161): 132 done within a week, 12 in weeks 2–4,
  none later, 11 still open, 6 archived. Ideas: 30 of 57 still open; goals 23 of 24 (they are long by nature). A
  nudge for what slid out of view already exists (resurface.py per entry, topics.py per topic) — not a new idea, not
  filed. item_events says *that* an entry changed, never *what*: postponing cannot be measured from it.

## 2026-12-09 — E194: Every page at desktop and phone width — one cut label

**Why.** The user, 2026-12-09: "suche dir ganz neue aufgaben". No complaint behind this one: a sweep for what nobody
reported — console errors, failed requests, content past the edge.

**E / R.** Throwaway instance, invented entries. Each of the six pages opened in turn with `fetch` and `error`
wrapped; every element whose box passes the window's edge without a clipping/scrolling parent listed.
- Desktop 1400 px: nothing. The browser window ignores resizing (tiling WM, innerWidth stays 3072), so the phone run
  loads the app in a 384 px **iframe of the same origin** and checks inside it — a trick worth keeping.
- Phone 382 px: no overflow, no failed request, no script error on any page; the entry dialog opened from the list
  fits too.
- Real data, read only (`mode=ro`): no appointment ending before it starts, no orphaned plan link, no duplicate
  external id, no done entry without its moment; migration 0023 is in (all ics ids carry their subscription, the
  list holds the user's calendar). One alarm was my own: `due_at > '2032'` matched July 2026 — the column has numeric
  affinity, the literal became a number, and text always sorts above numbers. Compare dates with `date(due_at)`.
- One finding by eye: the new calendar row (E191) put address, category and remove side by side — the category read
  "Keine Kate…". On phones the address now takes its own line, category and remove below (phone.css). Seen.

## 2026-12-09 — E193: On my own — a false alarm, two blocked tools, a race in my own code

**Why.** The user, 2026-12-09: "du darfst dir selbstständig neue aufgaben suchen".

**E / R.**
- *False alarm.* crash.log looked new ("10:25", four chime threads in `sd.play`). It is the crash of 2026-12-02 that
  `_playback_lock` fixed — a test names it. My `ls --time-style=+%T` had dropped the date. Read the date, not the clock.
- *Cues of today's changes.* #1475 calendar_time.py: 13/13 hours right after the subscriptions rework. #1477 and
  #1395 need no run (only unused functions left voice.py / whisper_npu.py) — but they are **blocked**: voice_probe,
  voice_vocabulary and whisper_npu synthesize their test sentences with Piper and the voice in
  `<data>/piper/` — #1729 took `piper-tts` out of pyproject, and the voice folder is gone (my own suggestion in the
  E190 report: "der Ordner kann weg"). I did not check who else used it before saying so. Asked the user.
- *Race in E191.* Removing a calendar archived its appointments with `sync_archived_at`; a pull already reading that
  feed took them for "archived by an earlier pull, back in the feed" and restored them — for good, since nothing pulls
  that calendar again. Red test first (removal from inside `_read`), then: the removal is the user's decision
  (`archived_at` only), and the settings' pull writes nothing for a subscription that left the list meanwhile
  (`only_if_listed`). 52 ics tests, suite green.

## 2026-12-09 — E192: make start started nothing — pgrep found the recipe's own shell

**Why.** The user: "make start startet das frontend nicht und make stop stoppt das backend nicht".

**E / R.**
- Cause, reproduced without touching anything: `sh -c "pgrep -af -- '-m [g]uppi\.web\.main'; … -m guppi.web.main"`
  lists the `sh` itself. The `[g]` trick keeps the *pattern* from matching, but start-backend's recipe also holds the
  start command in plain text — so the shell matched, "already runs", nothing started. The same search also matched
  my own zsh wrapper: `make stop` would have killed any shell that mentions the command. E191 checked both targets
  only with `make -n`; the dry run cannot show what pgrep sees at run time.
- Fix: `guppi/web/control.py` — the backend is whoever holds `<data dir>/web.lock` (main.py takes it; the OS frees it
  when the process ends; the PID is inside). `running` takes the lock for a moment as the test; `stop` sends SIGTERM
  and waits until the lock is free. 5 tests with a real child process holding the lock, one a shell naming the command.
- Seen with a throwaway data dir on the real port: start → page 200; second start → "already runs (PID …)"; stop →
  "gestoppt", no answer on 8765, `running` exit 1. `make stop` itself not run: it stops colibri too (refused).
- Gate: 1883 passed / 1 skipped.

## 2026-12-09 — E191: Any number of calendars; make start and stop

**Why.** The user, 2026-12-09: only one calendar could be subscribed, "unbegrenzt viele" should be possible; and two
make targets that start and stop the whole app, `run` renamed to `start`.

**E / R.**
- **Calendars.** The setting `ics_subscriptions` is a JSON list `{id, url, category}`. Each appointment's external id
  starts with its subscription's id ("2/uid@occurrence"): a pull reconciles only its own appointments, and the same
  UID in two feeds no longer meets the unique index. Ids are never given twice (the highest one also counts what
  stored appointments still carry). Removing a calendar archives its appointments (confirm dialog first). One broken
  feed does not stop the others; the error names its host. `external_source` stays "ics", so transfer, topics, mail
  sync and the MCP server needed nothing.
- Migration 0023 turns `ics_url`/`ics_category` into entry "1" and puts "1/" in front of the old appointments'
  external ids, so the user's next pull updates instead of duplicating. Up and down tested on a fresh database.
- Settings page: `CalendarSubscriptions.vue`, one row per calendar (address, category, remove), "Kalender
  hinzufügen" adds a draft row that is saved once it has an address. Seen on a throwaway instance with two invented
  files: saved as ids 1 and 2, category kept, the draft row survives the other row's save, remove asks, then id 1 alone.
- **make start / stop.** `start` = web UI build, colibri-start, start-backend (skipped when a backend already runs).
  `stop` finds the backend by its command line — also one the login or a terminal started — and stops colibri.
  Only dry-run: a real `make stop` would have stopped the user's running GUPPI.
- Gate: 1878 passed / 1 skipped, node 166, webui built.

## 2026-12-09 — E190: Ten wishes of the user in one afternoon

**Why.** The user answered the open questions (#1649 the phone's editor must look like the dialog, #1669 archived by
them, #1532 may be cleaned up) and named ten new entries: #1707, #1719–#1722, #1727–#1731.

**E / R.** (all tests first where behaviour changed; browser on a throwaway instance with invented data)
- **#1731 auto screen capture marked when on.** The composer's switch used a class `switch` that had *no CSS at all* —
  on and off looked the same since it was built. It now is the app's ToggleSwitch track and knob (`toggle-switch`
  on the button): accent track when on. Seen: on → off → on.
- **#1728 no search fields in dropdowns.** DropdownSelect lost its search box (`search`/`noSearch` props, query,
  filtering). TimeSelect keeps its field: it is the only way to type a time off the 15-minute steps.
- **#1719–#1721 headings in notes.** A line above every h1 and h2 that follows text; the same space above and below
  it (`--heading-rule-space`, 1.5rem each, the 3rem an h2 had before as 2 + 1); a note's h1 1.75rem
  (`--md-h1-size`), page and dialog titles keep --h1-size. Found on the way: `.markdown > hr + h2` never beat
  `.markdown > h2:not(:first-child)` (0,1,2 < 0,2,1) — a "---" before a heading drew a second line. Fixed with
  `:not(:first-child)` on the exception.
- **#1722 the line jumped while typing.** `fitNotes` set the textarea's height to `auto` to measure it; for that
  moment every scrolling box around it got shorter and clamped its scrollTop, and the caret line landed at the bottom.
  `dom.fitTextarea` keeps the boxes' scroll positions across the measurement. Measured in the page: old way 300 → 0,
  new way 300 → 300 over five typed characters.
- **#1649 the phone's editor.** On the phone (≤ 760 px) the entries page no longer shows the detail pane; the entry
  opens in the same dialog as everywhere else. `viewport.js` holds the one phone query (NavRail used its own copy).
  The phone.css rules that swapped list and pane are gone. Seen at 384×780: list stays, dialog with kicker and "Fertig".
- **#1707 Jira: closed is done, not archived.** Issues that leave the open answer are looked up once (`id in (…)`,
  only those): status category "done" → ticked off here, done_at = the pull; anything else (reassigned, deleted)
  archived as before. A failed lookup leaves Jira alone that round. One ticked off here already keeps its own moment;
  a reopened issue stays ticked off (the existing rule: ticking off here is local). The report and both messages say
  "erledigt". 5 new tests.
- **#1730 colibri at login.** The autostart entry runs `sh -c "make -C <repo> -o .venv/.install-stamp colibri-start
  >/dev/null 2>&1; exec python -m guppi.web.main"` when the app runs from its checkout (`-o`: no pip install at
  login). Quoted per the Desktop Entry spec; `desktop-file-validate` silent, GLib parses it into the three arguments.
  The user's entry is rewritten at the next app start, so colibri starts with the login after that.
- **#1727 calendar colours by themselves.** `appointment_colors()` gives every appointment category the first palette
  colour no other holds and stores it — a colour moves only when its category is deleted (delete frees it). An old
  choice stays; twins are split. The settings rows, the save path (now refused), `paletteSwatches`, 19 texts gone.
- **#1729 no reading aloud.** Speech left announce.py (Piper, system TTS, pyttsx3, spoken_text), the settings option,
  `piper-tts` and `pyttsx3` from pyproject, `make voice` and the doctor lines, the README section. A stored "speech"
  reads as off. The chime stays. Not touched: voice models already in `<data>/piper/` (the user's files).
- **#1532 cleaned up.** Gone: GET /api/plans/candidates, /api/appointments/search (and `items.search_all`, used only
  there), /api/inference (the "legacy alias" — the phone ships the same web UI); `voice.guess_system_audio_device`,
  `whisper_npu.wait_until_ready`, `colibri.forget_grammar_support` (tests reset the cache themselves now). `planner.
  candidates` stays: the plan draft uses it.
- Gate: 1867 passed / 1 skipped, node 166, webui built. 48 files staged (README.md not: the .md rule).
- *My own tools, twice:* the throwaway script had no `if __name__ == "__main__"` — the screen-capture switch starts a
  multiprocessing forkserver, which re-ran the script and deleted the instance's database under it ("attempt to write
  a readonly database"). And my cleanup script's `cut(start, "def ")` found its own start line and cut nothing.
  Both caught by looking, not by luck: the 500 led to the log, the red tests to the diff.

## 2026-12-09 — E189: The number I write is now on the entry

**Why.** The user: "da eintrags-id nirgends angezeigt wird kann ich leider nur schwer nachvollziehen, über welche
einträge du schreibst." Every report of mine names entries as "#1649" — a number the app never showed. I wrote for
myself and called it a report.

**E.**
- The id stands in the editor: in the dialog's kicker ("AUFGABE · OFFEN  #1649") and in the corner of the entries
  page's detail column, left of archive/close. `--ui-muted` (4.76:1 on the panel — `--ui-faint` failed at 2.96,
  measured with `contrast.py` before choosing), `user-select: all`, a tooltip naming the search.
- The search finds `#<id>` as that one entry, first and in any state or area; the tag and the literal text still
  count as before (my own notes mention "#1505" 32 times — they stay hits). A bare number stays text: invoice and order
  numbers are numbers too. Two digit-only tags exist in the real data; they still match.
- Tests first: `test_a_hash_and_a_number_finds_that_entry_in_any_state` red, then green; the bare-number test pins
  what already held.

**R.**
- Browser (throwaway instance, invented entries): dialog kicker "Aufgabe · Offen" + "#1", pane corner "#1" in
  rgb(93,100,112); `/api/search?query=%231&filter=done` brings the open entry 1.
- The gate caught a comment: `test_no_literal_colors_outside_tokens` read "#1649" in a Vue comment as a hex colour.
- Gate 1874 passed / 1 skipped, node 167. Staged.
- *Same day, same trap:* `pgrep -f <pattern>` inside a shell whose command holds the pattern killed the shell again —
  hours after I wrote it down in E186. The port's PID (`ss -ltnp`) is the way. A lesson written down did not hold.
- Not the same number everywhere: the phone has its own database; entries travel by `sync_id`, so the phone shows
  its own id for the same entry. My reports use the desktop's.

## 2026-12-09 — E188: "Done" fell out of the editor on any window lower than about 860 px

**Why.** The user asked me to look over my tasks in GUPPI again. #1649 (04.12.: "Der Chat Editor verdeckt teilweise
den Fertig-Button") was neither deferred nor ever touched — I had read past it for five days.

**Seen.** Throwaway instance on 8799, invented entries, an iframe as the window. 3072×1582: "Done" free. 1366×700,
1280×600, 1024×560: at the centre of "Done" lies the backdrop — the button is clipped. Not the chat: the dialog is
`max-height: 88vh`, its body `min-height: min(41.25rem, 78vh)` (task 1635), head + foot ≈ 96 px. Below roughly 860 px
of height the three no longer fit, and `overflow: hidden` cut off the footer. The chat only made it likelier: with the
chat window open one tends to have the app in a smaller window.

**E.** `dialogs.css`: the body's height became its flex *basis* (`flex: 1 1 min(41.25rem, 78vh)`, `min-height: 0`):
as tall as before where there is room, giving way and scrolling where there is not; head and foot never shrink.

**R.**
- After the build, the same probe: 1920×1080 body 660 px (unchanged), 1366×700 509, 1280×600 424, 1024×560 394,
  phone 384×780 575, 384×600 417 — "Done" visible in all six. Looked at on 384×600.
- Node 167 pass, webui built, staged.
- Left for the user: the second half of #1649, "unterschiedlich aufgebaut" — on the entries page the entry opens in
  the detail column, everywhere else as this dialog (a decision in `editor.js`). Which difference bothers is theirs to
  say.

## 2026-12-09 — E187: One quiet minute is too short for a late network

**Why.** #1631 (E173 check, due 08.12.). Today's boot does not test it: the network stood 20 s after boot, before the
app's first pull, and every sync of the morning went through. Yesterday's did.

**Seen (08.12., boot 13:21:34).** First pull 13:22:05 — no network, quiet, as E127/E173 built it. The one retry at
13:23:07: still no network (CONNECTED_GLOBAL 13:24:08) → calendar, Jira and the chat sync each wrote "fehlgeschlagen"
into the history, and then waited the normal 15 minutes. E173 holds as built; the rule behind it does not fit.
Boot → CONNECTED_GLOBAL on 15 boots (27.11.–09.12.): 6, 7, 7, 7, 7, 7, 15, 20, 82, 86, 135, 136, 154, 200, **296** s. A
single retry after 60 s misses every boot slower than about a minute and a half — 6 of 15.

**E.** `sync_retry.quiet_failure`: failures that reach nothing stay quiet and are retried every minute while their
run is younger than `GRACE` (5 min); the first past it is reported and waits the interval, as before. A run older than
`STALE` (1 h) is over — the app may have stopped offline, and its start would otherwise make the next morning loud
at once (that hole was in the old rule too). One rule for three syncs, so calendar, Jira/Confluence and chat move
together.

**R.**
- Tests first, red: "late by minutes stays quiet" for ics, mail and atlassian (each 0 → 5 quiet pulls, no history
  line); the old "second in a row is reported" became "past the grace is reported". The left-over run test fails with
  `STALE` patched to forever — it guards the rule, not a coincidence.
- Gate: 1872 passed, 1 skipped (`make test`'s pytest), node 167.
- A real evening outage (03.12. 19:07–19:52) is now reported at about 19:12 instead of 19:08, then every interval.
- Acts at the next app start; no restart by me.

## 2026-12-09 — E186: The search's groups fold away

**Why.** The user, this morning (#1723): a word found in several groups should let the groups fold.

**E.** `SearchPanel.vue`: with more than one group, each header (Aufgabe, Notiz, …) is a button with a chevron, its
hit count and `aria-expanded`; a click folds the group's rows. One group: the plain label, nothing to fold. The folded
set lives while the panel is open and survives a new query — the count in the header says what is folded, so a folded
group never hides that it has hits. Keys `search.group.collapse`/`expand` (de/en).

**R.**
- Browser (throwaway instance on 8799 with seven invented "Garten" entries, removed afterwards): four groups, "Aufgabe"
  folded to "› AUFGABE 3", the other three open, badge still "7 Treffer"; a one-group search shows no toggle.
- Gate: node 167 pass, webui built. Python: 1869 passed, 1 skipped — but **5 tests fail that I did not touch**:
  `test_thinking.py` (imports `OllamaClient`) and four in `test_gpu_visibility.py` (`default_num_ctx`,
  `meeting_num_ctx`). Both files date from 12-05 14:55, `llm/client.py` from 15:21: the release preparation removed
  the Ollama client and left its tests behind. Reported, not fixed.
- Self check at waking: `ask_parts.py` was missing from the register (added). Check 4 cannot run: `curious-agent/` is
  untracked on this branch, so there is no committed journal to compare against.
- The user's answers the same morning: the groups were meant (yes); the five stale tests go — `test_thinking.py`
  deleted, the four `num_ctx` tests and their two imports cut from `test_gpu_visibility.py` (gate now 1869 passed,
  0 failed); `curious-agent/` stays out of git. So check 4 got its own memory: a closed entry is sealed with a hash
  in `journal/sealed.json` the first time a check sees it (185 now), later checks compare. First run says *skip*,
  not yes; on a copy with one figure in E3 changed it says "E3 differs from its sealed text", exit 1.
- *Caught myself:* `pkill -f <script name>` in a shell whose own command line holds that name kills the shell too —
  the journal write after it never ran. Kill by PID.

## 2026-12-05 — E185: One meaning, one line — the stale summary now says so wherever it is shown

**Why.** My own observation while checking E182 in the browser: the global search showed a found note's summary without
the mark the entry head had just learned. A summary written from an older text was reading there as what the note says
— the same sentence, from another text.

**E / R.**
- `ask.found_entries` carries `summary_stale` beside `summary` (`summaries.shown`/`stale` instead of `fresh` only), so
the chat's found entries can say it too; `SearchPanel.vue` and `ChatFound.vue` print it.
- One rule for one meaning: the line moved out of editor.css into `utilities.css` as `.summary-stale`, used by the
entry head, the search and the chat. The editor keeps only its own border colour when stale.
- `test_the_found_entries_say_when_a_summary_is_older_than_the_note` (Python); `test_streaming`'s exact-dict assert
learned the new key.
- Browser (copy on 8799, since removed): searching the note edited in the clone shows the summary **with** "Vor der
letzten Änderung geschrieben, eine neue folgt" in 12 px muted type; the entry head still shows it with `is-stale`.
- Gate 1857 / 1 skipped, node 167, webui built.
- Not looked at in the browser: the chat's found list (it needs a real Ask, minutes of colibri). The binding is the
same two lines, pinned by the Python test.

## 2026-12-05 — E184: A question with two halves gets one query slot, and the halves cancel each other

**Why.** The user, this morning, on #1672: "der fragenmodus geht nicht vollständig auf die frage ein, er sucht nur
stur, ob er zu wörtern aus der frage infos in guppi findet." Measured before building.

**E.** New tool `curious-agent/tools/ask_parts.py` (reuses `ask_recall.copy_db`): on a copy, the witnesses of both
halves come from the database itself (this week's open tasks, entries of a tag, what was finished in the last days),
so the check is by entry id. The answer call is replaced, so only fetching runs; `agenda.format_items` is spied on to
see which entries reached the answer model. Eight two-part questions in three shapes, colibri's own question
resolution, nothing personal printed. Scratch: `~/.cache/guppi-lot/e184b`.

**R.**
- Both halves in the data: **3 of 8**. Part `due` 3/6, part `tag` **1/4**. Three of the four period+subject questions
  reached the answer model with **no data at all** (0 entries).
- The mechanism, from the recorded resolution: "Was muss ich diese Woche erledigen und was habe ich zu #tag notiert?"
  becomes `about: due`, period = this week, `tags: [tag]`. `AskPath._ask_data` then intersects — and that is exactly
  what its comment promises for "diese Woche in Arbeit": *a tag is a restriction, not another search term*. Right for
  one clause, wrong for two: a note tagged `#tag` is not due this week, so the intersection is empty.
- Two subjects are no better: both hashtags reached `query.tags` (2), the ranked search delivered 30 entries, all of
  them from the first subject, none from the second.
- Past+future: one of two questions put both halves in the data (174 entries!), the other neither really (23 entries,
  none of the finished ones).
- So it is not the answer model's wording that misses half the question — it never sees that half. One query slot per
  question, and whatever the question asks a second time is ANDed onto the first.
- Built nothing yet. Options for the user: (a) split the sentence at "und"/";"/two question marks and run each clause
  as its own fetch, then label the parts in the data; (b) let the question resolution return a *list* of queries; (c)
  only the fallback — a union when the intersection is empty, so "nothing" stops being the answer to a two-part
  question. (a) costs two model calls per question and is honest about parts; (c) is ten lines and never makes a
  single-clause question worse.

## 2026-12-05 — E183: The Recherche mode on the phone died on a library the APK does carry

**Why.** The user, this morning: "fehler: importerror dlopen failed, library libxslt.so not found" in the Recherche
mode (#1674).

**E.** The APK is the evidence, not a guess: unzipped it and read the wheels. `requirements-common.imy` holds
`flet-libxml2-2.15.4` and `flet-libxslt-1.1.45`, `requirements-arm64-v8a.imy` their files under `opt/lib/`
(`libxml2.so`, `libxslt.so`, `libexslt.so`, `libc++_shared.so`) plus `lxml/*.so`. `readelf -d` on
`lxml/etree…so` names them: NEEDED `libxslt.so`, `libexslt.so`, `libxml2.so` — and each carries its plain soname. So
the libraries are in the APK, only the linker does not search `<requirements>/opt/lib`. On the device
(`adb shell run-as … ls …/chaquopy/AssetFinder/requirements/opt/lib/`) all four sit exactly there, mode 400.

**R.**
- `android_boot.py`: `_preload_cxx_runtime` became `_preload_shared_libs` with a `PRELOAD` tuple in DT_NEEDED order
  (libc++_shared, libxml2, libxslt, libexslt), each only when the file exists, loaded `RTLD_GLOBAL` by path. The
  folder comes from any installed package (`numpy`, `lxml`, `platformdirs`), not from numpy alone. Dead code gone.
- `tests/test_android_boot.py`: four tests on a fake requirements folder, no phone needed — the order, the skipping
  of a library a build does not bring, no folder, and that `start()` preloads before the backend thread.
- APK built (`JAVA_HOME=/snap/android-studio/current/jbr`), installed on R3CT500ZKXZ, app started: backend answers,
  `android_boot.pyc` in the APK carries the new code. Libs verified on the phone at the exact path the code builds.
- **Proven on the phone** (the user, 12-05: "funktioniert wieder"): one Recherche question imports lxml and the mode
  answers.
- The sentence after it: `research.search` raises `ResearchUnavailable(t("research.unavailable"))` instead of
  `str(error)`, so a broken wheel reads "Die Websuche ist in dieser Installation nicht verfügbar …" while the linker's
  words stay in the cause (test: no `dlopen`, no `libxslt` in the message, `__cause__` is the ImportError).
- *Caught by the gate, worth keeping:* my first `start()` test wrote `GUPPI_DATA_DIR` and `GUPPI_ACCESS_TOKEN` into the
  real `os.environ`, and since `test_android_boot.py` runs early, 225 later tests failed on a token that was not theirs.
  `monkeypatch.setenv` for both before calling `start()` restores them. A test that calls production code which
  assigns to `os.environ` must own those names. Gate 1855 / 1 skipped.
- Observation: the error reaches the user as the raw `dlopen failed` text — fixed above, same day.

## 2026-12-05 — E182: Three things the user said while using the app, built the same day

**Why.** The user answered the seven open questions from this morning (six about what was seen while using GUPPI).
Three were small enough to build now; #1669 (sync mails) the user takes over by hand; #1674 (libxslt on the phone),
#1672 (Ask), #1673 (deferred) wait.

**E / R.**
- **#1668, one key figure per row on the phone.** `webui/src/css/stats.css`: `.stat-kpis` starts at one column, two from
  560 px, four from 760 px (was: two, four from 760). The register in tokens.css names the new breakpoint
  `bp-stats-kpi-two`. One rule for all three tabs, they share the class (Entries, Topics, AI). *The phone (384 CSS px)
  had two figures side by side because the old rule had no minimum width.*
- **#1671, the summary stays visible after an edit.** `summaries.shown()` returns the last summary whether or not it
  still matches; `summaries.stale()` says whether it was written from another text. The `item` JSON carries `summary`
  (now shown) and `summary_stale`; the entry head prints the old summary with a quiet line under it ("Vor der letzten
  Änderung geschrieben, eine neue folgt"). The mail sync keeps `_current_summary`: a stale one must not arrive on the
  phone as if it described the note (test). *Why it mattered: the note stood without any summary until the background
  caught up, on the desktop usually for hours, because only it works through the backlog.*
- **#1670, the entries panel's search is gone.** Removed: the field and its debounce in `EntryListHead.vue`, the
  `entryQuery`/`entryHits` state, the `query` parameter and the extra watch dependency in `useEntryList.js`, three
  i18n keys in both languages, the `.entries-search*` block in lists.css. The global search stays the only one, also
  beside the planner (same head).
- The old test `test_a_changed_note_hides_its_old_summary…` had the old decision written down; it became
  `test_a_changed_note_keeps_its_old_summary_until_a_new_one_is_written` plus one for the mail.
- Klon on 8799: `PATCH /api/items/1507` left the summary in place with `summary_stale: true`, exactly as intended.
- Gate 1851 passed / 1 skipped, node 167, `make build-webui` OK; the bundle has no `entries-search` and no
  `entryQuery` left, `.is-stale` and the 560 px query are in the CSS.
- **Seen in a browser** (copy on 8799, tab and copy removed afterwards): the KPI row runs 1 column at 390 px
  (`grid-template-columns` = `375px`, one track), 2 from 560, 4 from 760, measured as a probe inside the live
  stylesheet and again with the real page narrowed to 390 px; Entries, Topics and AI all follow. The entries head
  has no search field and no input left (`Aufgaben · Offen · Erledigt · Archiv · Alle`). The entry edited in the clone
  shows its old summary with "Vor der letzten Änderung geschrieben, eine neue folgt".
- *A check that stays:* the global search shows the summary of a found note without the stale mark; today the same
  sentence, from another text. Left as it is (the chat and the search show the summary as what the note says), noted
  for #1671's next look.

## 2026-12-04 — E181: A review of my own day finds that the phone lost its old entries in Ask

**Why.** The user: "suche dir neue aufgaben an denen du die nächste stunde selbstständig arbeiten kannst."

**E / R.**
- Summaries: five failed this week only because colibri was still loading (mornings, my APK builds). A failure
  stamped the note as tried — it left the fresh lane for the 4/h backlog behind 248 notes. EngineUnreachable is now
  no attempt: the note waits for the next round (test first).
- Date-bound tests (ideas.md): an in-process clock shift (a pytest plugin patching the `datetime`/`date` names of
  guppi's and the tests' modules) is useless — 24 failures at shift 0, and SQLAlchemy's `default=datetime.now` was
  bound before the patch, so the database and the code disagree on "now". Only a process-wide clock (faketime) can
  answer it; that stays the user's call. Negative result, no code.
- An outside review of E179 (code-reviewer subagent), findings checked against the code:
  1. **blocking, mine:** the cutoff sat in `vector_index._unarchived`, which the word search (BM25) also ranks — on
     the phone, once the index held one new entry, Ask's hybrid hits replaced the keyword path and old entries
     vanished from answers. The user's practice test asked for a new entry, so it passed. Split: `_to_embed` (cutoff)
     for the index, `_unarchived` (all) for the words. Test: an old note is found by its words.
  2. `_take_summary` stamped every imported task (no summary_hash) and so moved the backlog's 15-minute gap at
     every sync → stamps only notes `summaries.wanted()`.
  3. The index did not know its model: another embedding model would mix two spaces or break every refresh
     (dimension) → `meta.model`, a change rebuilds; an old index without the field just adopts it (no rebuild of the
     desktop's 1000+ entries).
  4. A refused cloud step (401 …) every minute with a traceback → one warning, an hour's pause.
  5. README's Android part still said whisper.cpp → updated.
  Also: embeddings time out after 30 s (a question no longer waits up to 5 min), picture text in parts is joined.
  Not taken: "usage.seconds is undocumented" — the live call (E179) returned it; lost partial batches (fractions of
  a cent); a ChunkedEncodingError counts as unreachable (a possibly paid retry per minute on a flaky network) —
  noted, not changed.
- Gate 1850 / 1 skipped, node 167. APK reinstalled, desktop restarted (an earlier `kill` met two pids and missed;
  the old backend of 12:27 ran on until I stopped it properly).

## 2026-12-04 — E180: The phone layout measured — nothing overflows, four kinds of targets are too small

**Why.** The user: "suche dir in guppi desktop/app neue aufgaben". The phone UI was only ever looked at by eye.

**E.** A copy instance on port 8799 (startup_time._prepare: secrets blanked, syncs off, no runtime), loaded in an
iframe 390 and 384 px wide (the phone: 720 px at 300 dpi = 384 CSS px; the phone layout is width-based, < 760 px).
In every main view, an open entry, the chat and the search: elements whose right edge leaves the screen outside a
scrolling box, and interactive elements smaller than 32 px. Classes and sizes only, no text.

**R.**
- Overflow: none, in all of them.
- Too small: overview tile checkboxes 13 px (the tile sets its own size; #1635's `--checkbox-size` does not reach
  it); calendar agenda back/next 28×33 and a delete button per appointment 30×30; the entries' segment switch 23 px
  high; the statistics' switches 30 px high. → #1646, waits for the user's yes (a visible change).
- Also looked at this week's failed captures (147, 154, 157, 164) and the new crash trace: all known (E138, E149;
  the chime lock since 02.12.). Copy, server and tab removed.
- Built after the user's "passt" (phone.css only): overview checkbox → `--checkbox-size` (18 px, as everywhere),
  calendar arrows `--ctl-lg` (38.5 px), segments `--ctl-mdl` (35 px) — 35–38 px, not the 40 I said: the root font is
  14 px. The calendar's delete button was opacity 0 until hover — on a phone an invisible target that deleted; now
  always shown, 35 px. Measured again: 0 targets under 32 px in calendar, entries, statistics; one 30 px folder
  button in the settings left. Gate 1843 / node 167, webui built, APK reinstalled.
- The user's practice test on the phone (04.12.): dictation, picture and Ask on a new entry all work — #1636 b holds
  in real use.

## 2026-12-04 — E179: The phone hears, reads and remembers through the cloud; whisper.cpp is gone

**Why.** The user on #1636: "a. api, whisper ganz löschen. b. eingestellt ist minimax3.1-flash. c. es dürfen NUR NEUE
einträge an das modell. für die alten einträge funktioniert dann halt nur die normale suche." #1639 (planner) postponed.

**E / R.**
- `guppi/llm/cloud_media.py`: three OpenRouter calls with the stored key, each in the inference log —
  transcription (`/audio/transcriptions`, base64 + format from the suffix, model setting `openrouter_stt_model`,
  default `openai/whisper-large-v3-turbo`), picture text (the chat model of the settings, minimax-m3.1-flash takes
  images; png/jpeg/webp/gif only), embeddings (`/embeddings`, setting `openrouter_embedding_model`, default
  `qwen/qwen3-embedding-4b` — the desktop's family, so the query prefix holds; batches of 32, order by index, a
  missing vector is an error).
- On the phone: `device.transcribe` → cloud; `screens.snapshot_of` → cloud (no turning/inverting — the model does);
  `embeddings.get()` → CloudEmbedder only with a key. `embeddings.since()`: on the phone the moment of the first index
  step is stored (`embedding_cloud_since`) and `vector_index` holds only entries created since; the desktop indexes all.
  Old entries keep BM25 (Ask's hybrid search runs once the index is complete).
- whisper.cpp deleted: `android/app/src/main/cpp` (89 staged files), Speech.java, WhisperLib.java, the
  externalNativeBuild block; `android_boot.start` removes the 60 MB model folder `files/whisper` — gone on the phone.
- numpy added to the APK (Flet index, numpy-2.5.4 cp314): the index needs it. Not asked before — a new package;
  reported to the user.
- Gate 1841 passed / 1 skipped, node 167. APK built (no whisper in it), installed, app started. Not tried on the phone:
  a dictation, a picture, an Ask by meaning (that needs the user's hands; I do not read the app's token).
- Cues #1394 (screens.py) and #1395 (voice.py) not run: only the phone branch changed, the desktop path is the same.
- On the phone the index did not start, silently: `import numpy` failed with "libc++_shared.so not found". The
  whisper.cpp build had put that library into the APK; flet-libcpp-shared puts it under requirements/opt/lib, where
  the linker does not look. `android_boot` now loads it once by path (RTLD_GLOBAL); the missing numpy is logged once
  (was swallowed). Live: "cloud embeddings begin with the entries made from 2026-12-04T09:47:51", index written
  (empty — no new entries yet).
- The phone summarised 20 notes 09:00–09:33, among them notes the desktop had sent. The user: "keine doppelte
  zusammenfassung". A note that arrives without a fitting summary is stamped as tried (`summary_at`), so it is no fresh
  one on the receiver; the writer's summary follows with the next sync, the desktop's backlog catches one that never
  comes. Tests on two instances (both directions of the rule). Gate 1843 / 1 skipped, node 167; APK reinstalled; at
  10:04 the phone embedded its first new entry in the cloud.
- Live against OpenRouter with synthetic data only (piper's voice, a drawn PNG), on a DB copy: transcription word for
  word ("Morgen um 10 Uhr Zahnarzt anrufen und Milch kaufen.", usage.seconds 3.3, 1.8 s, $0.000011); picture text
  exact (1.1 s, $0.0001); embeddings 2560 dimensions (0.8 s). The phone's cloud bill so far: about $0.006 (21
  summaries, 4 parses). A parse on the phone takes 2.2 s through the cloud, 26 s on the desktop's colibri.

## 2026-12-04 — E178: The user's decisions on the phone, and five small things from using both

**Why.** The user after E177: files in the chat on the phone yes; on the phone every model function through the API
(transcription, OCR, embedding — design open); summaries travel with the mail sync, are written at once (phone
through the API, desktop "ohne zeitverlust"). New tasks #1638–#1641.

**E / R.**
- Summaries: a note made or changed within a day and not tried since is summarised at once; one attempt — a failure
  waits for the backlog (no paid retry every minute). The backlog (248 notes) stays 4/h and desktop-only; the phone
  writes only its fresh ones. The mail sync carries a summary only when it fits the text (a stale one would arrive as
  current); the receiver keeps it as current, no echo (tests on two instances). Memory updated.
- Files on the phone: markitdown needs magika → onnxruntime, no Android build. Its converters run directly when it is
  missing (pdfminer, mammoth, openpyxl, python-pptx, bs4 + markdownify; Pillow from the Flet index). Tests with
  markitdown blocked, a hand-built PDF and DOCX. Not tried on the phone itself (its token is a secret I do not read).
- #1638: chat bubbles of imported turns named the sender's ids (phone 1621 for desktop 1613): the sender now names
  sync ids, the receiver relinks; 4 old imported turns are repaired at start (idempotent; an entry is linked right
  when it came from that turn). The pane got a close button (save, then close — Escape keeps its two steps). The
  phone's editor margin 3rem → 0.75rem. The category dropdown has no search (`noSearch`). "aufgaben X:" with bullets or
  semicolons: a list repair round, then one task per part — live with colibri 3/3 for both formats.
- #1640: subscribed calendar appointments (283) stay out of backups; drill again: exactly those 283 missing.
- #1641: "Chat-Abgleich" → "Mail-Abgleich" in the activity log.
- Gate 1826 passed / 1 skipped, node 167, webui built, APK installed. Staged. The desktop app needs a restart for the
  backend changes. Cues #1391 (pipeline.py: not the move/state rules) and #1528 not run.

## 2026-12-04 — E177: Three tasks from the phone — a missing package, a bigger editor, and what the phone lacks

**Why.** The user: "gehe die drei neuen aufgaben an" — #1634 (phone: "No module named icalendar"), #1635 (editor two
thirds wider, a third higher; placeholder centred; bigger controls in the app), #1636 (desktop vs app, the desktop
is the truth).

**E / R.**
- #1634: the Android build installed only pyproject's core list; `icalendar` and `recurring-ical-events` live in the
  extras. Added (pure Python, tzdata comes along). APK on the phone: today's Outlook appointments there, no error since.
  Gradle needs `JAVA_HOME=~/.gradle/jdks/eclipse_adoptium-21-amd64-linux.2`; colibri stopped for each build (4.6 GB
  free beside it), restarted after.
- The phone's log held 265 "reminder loop iteration failed" since 03.12. 16:21: the index step imported numpy, which
  the phone lacks. Reminders and syncs ran before it; the step after it never did. Ask's hybrid search had the same
  import outside its try — a question on the phone would have failed. Both now treat ImportError as "no index" (tests).
- My fix released the next step: at 08:30 the phone wrote one note summary — through the cloud, since every call
  there goes to OpenRouter. One note's text left the phone. Summaries are now off on the phone (test), APK reinstalled
  08:38. *A fix that unblocks a loop unblocks everything after the break; I read the step I fixed, not the one it freed.*
- #1635: entry detail max 66 → 110rem, notes 21 → 28 lines, dialog 42.5 → 70.75rem wide, body 31 → 41.25rem;
  placeholder centred; phone: controls and checkboxes ~ a fifth larger, icons `zoom: 1.2` (class `ui-icon`). Browser
  on the user's app (3072 px window): detail 1760 px, dialog 1132 × 771 px; phone screenshot: larger bar and boxes.
  The colour test read "#1635" in a CSS comment as a colour — comments say "task 1635".
- #1636: inventory in the task; the gaps are packages (files in chat, meaning search) — user's decision.
- Gate 1804 passed / 1 skipped, node 167, webui built. Staged. Cue #1528 (ask.py) not run: the change is an
  ImportError guard, the desktop path is unchanged.

## 2026-12-04 — E176: How long until GUPPI answers after a start? — half a second

**Why.** New land: the app starts with every login; nobody had timed it.

**E.** `tools/startup_time.py`: the steps of `main.run` on a DB copy (secrets and syncs blanked; no runtime, no
autostart entry, no embedder — only 4 GB were free beside colibri's 18 GB). Twice.

**R.** Imports 0.36–0.41 s, migrations 0.01 s, app 0.03 s, first `/api/health` 0.07 s, `/api/bootstrap` 0.02 s,
`/api/today` 0.02 s. *Refuted: the start is not where time goes.* What a morning waits on is the network (E127, E173)
and colibri, not GUPPI. The embedder's first load is unmeasured (memory). Copy deleted.

## 2026-12-04 — E175: Do reminders come on time? — when the app is alive, yes

**Why.** New land (the user's "ganz neue themen"). Reminders are the one thing GUPPI does unasked; nobody had looked
whether they arrive.

**Seen** (real DB read only, counts; 21 days, timed, non-recurring entries; `reminded_at` vs due).
- Calendar mirrors 53: 28 on time (−60 … +90 s), 14 never — all archived before their time (moved/cancelled meetings).
- Own entries 48: 10 on time, 22 never — explained by done/archived before due, snoozed, or 23:59 goals and 06:00
  alarms while the laptop was off. A task that was due while the app was down is reminded at the next start (up to
  12 h late); a past appointment stays quiet — the rule as built.
- Late by 11–58 min in working hours (9 entries, 6 moments): 27.11. 10:15 and 02.12. 10:30 follow native crashes at
  the reminder moment (journal 27.11. 10:00:30 "double free", crash.log 02.12. 10:25) — the chime race, fixed in E145.
  The other four moments have no trace: the log holds warnings only, so the app's uptime cannot be read back.
- Since E145 (02.12. afternoon): no crash in the journal or in crash.log.

**R.** *Nothing to build: the reminders were right, the process under them was not.* The crashes struck exactly when
two reminders fired together — the reminder was the trigger and the victim. What I could not measure: uptime. Not
built (a heartbeat line would be log noise for one question); if late reminders return, that is the next line to drop.

## 2026-12-04 — E174: Would a backup bring GUPPI back? — every entry, but not as it was

**Why.** The user: "suche dir neue aufgaben mit ganz neuen themen". GUPPI is a memory outside the head; a memory that
cannot be restored is a loan. The nightly backup (`~/GUPPI-Backups`, 15:00, keep 10) had never been restored.
(First walk: the local API's guard — Host + Origin, no CORS, no changing GET. Nothing found; not journaled further.)

**E.** `tools/restore_drill.py`: copy of the real DB (sqlite backup, read only) → `export_data` through JSON → import
into an empty instance → compare 24 fields per entry. Counts only; the copy deleted after.

**R.**
- 1626 of 1626 entries back, plan parents intact. But not as they were: 12 notes lost the spelling of their tags (the
  import lowercased every tag — right for foreign exports, wrong for its own), 51 summaries lost (not exported: at
  four an hour, thirteen hours of model time).
- Fix (tests first, 3): own backups (`app == "guppi"`) keep tag spelling and carry `summary`, `summary_hash`,
  `summary_at`; the hash keeps a summary of a changed note stale. Foreign formats unchanged. Drill again: 0 fields differ.
- Not in a backup at all: the chat (173 turns, 212 messages — the user's own words and meeting pages' turns) and
  the history (273 events). Whether they belong in it is the user's call (size, recordings).
- Gate 1801 passed / 1 skipped, node 167. Staged. Cue #1633.
- *A backup that was never restored is a hope. The drill found what no test asked: the import was written for other
  apps' files, and its own file passed through the same door.*

## 2026-12-04 — E173: The third joint at login — the chat sync met the late network too

**Why.** #1505 (E127 check, due today). Boot 07:19, app 07:23:26, NetworkManager CONNECTED_GLOBAL 07:24:19 — the
offline start E127 was built for, the first since 01.12.

**Seen.** Calendar, Jira, Confluence: "could not be read" in the log, nothing in the history, `*_offline_since`
empty again after the retry → E127 holds. But the chat sync (mail, imaplib) wrote "Chat-Sync fehlgeschlagen: [Errno
-3] Temporary failure in name resolution" into the history and pushed an error notice: E127 had fixed two of three
pulls. Its errors are socket errors, not requests errors. (Also 03.12. 19:07–19:52: four reported failures — a real
evening offline, which a second-in-a-row stays reported.)

**E.** `sync_retry.is_offline` knows `socket.gaierror`, `TimeoutError`, `ConnectionError` and ENETUNREACH /
EHOSTUNREACH / ENETDOWN; any `ssl.SSLError` stays loud. `mail_sync.run(now)` counts "nothing reached" when every failed
direction failed offline and nothing was sent; first such failure: no history line, no notice (runtime), due again
after a minute (`is_due` + `retry_due("mail")`). The manual sync button still gets the error in its answer.

**R.**
- 7 tests (first quiet + retry, second reported, IMAP login / certificate / broken payload never quiet, one direction
  through = network up, runtime pushes no notice when quiet). Red first, then green.
- The gate itself was broken since E169/E170: two tests imported `tests.test_mail_sync`, which only `python -m pytest`
  finds; `make test` stopped at collection. Fixed to `from test_mail_sync import …` (as `fake_embedder`). *A gate I
  ran another way than the Makefile is not the gate.*
- Gate: `make test` 1797 passed / 1 skipped, node 167. Staged. No restart needed: it acts at the next login.
- Summary of entry 927 failed at 07:23:28 — colibri not started after the boot; it counts as the turn by design (E163).

## 2026-12-03 — E172: MindUnload's export into GUPPI — 74 new of 408

**Why.** The user: "ich habe von mindunload einen export gemacht … ich brauche eine migration auf das neue
datenformat, sodass die daten in guppi importiert werden können". The file lay in `~/CodeProjects/GuppiAndroidSpike`.

**Seen** (structure and counts only). `items` is an object keyed by id, not a list — the importer would have counted
all 408 as unreadable. `researchNotes` (9) apart, 2 of them for entries still there. No sync ids. Recurrence rules
already in this app's form (`weekly:4`, `monthly_weekday:3`). Against the desktop export of 15:00: 337 with the same type
and title, 335 of them with the same notes — the mail sync had brought them over without MindUnload's ids.

**E.** Tests first. `transfer.import_data` reads MindUnload's form (entries by id); its research answers go into the
notes of their entry as `research.as_note` writes them, once. An entry without a sync id is skipped when one of the same
type, title, notes (spacing, case and a research block aside) and due date is here — the first try counted the entry
again whose notes had just got the research. Dry run on a copy of the desktop database (secrets blanked, deleted
after): 74 imported (23 goals, 19 notes, 15 ideas, 8 appointments, 8 tasks, 1 shopping), 334 already here, 0 unreadable;
a second import adds nothing. Gate 1790 passed / 1 skipped. APK on the phone; desktop backend restarted.

**R.** *No conversion file was needed — the importer learns the dialect, on both devices. What makes it safe is the
skip rule, not the format.*
- An entry deleted on the desktop on purpose comes back if MindUnload still has it — the 74 are worth a look.

## 2026-12-03 — E171: Export and import on the phone — and an entry that stays itself

**Why.** The user, after E170: "es wäre besser, wenn auch die app die möglichkeit für backup und import hätte, dann
könnte ich unkompliziert von einer zur anderen app importieren" — instead of a first full mail sync.

**Seen.** Hiding the desktop's backup fields on the phone (E169) had taken export and import with them, and hiding the
cloud threshold had taken "Cloud testen": both rows hung on a hidden field. The WebView ignored the export download.
And an export carried no sync id: moved to the phone, every entry would have been a stranger to the mail sync — the
first change on one side a duplicate on the other.

**E.** Tests first.
- Phone settings: a "Sicherung" section with export and import only (field `transfer`, kind `actions`); the cloud
  test follows the model field. The app saves a download into Downloads (`Downloads.java`, MediaStore, only from its
  own backend). Emulator: export → `guppi-export-…json` in Downloads with a notice; import of a file → "2 importiert".
- `transfer`: the export carries `sync_id`; the import keeps it, skips an entry whose sync id is already here
  (a second import doubles nothing — the documented "twice creates duplicates" is gone, as mirrors did in E108), and
  marks it as known to the mail sync, so it is not mailed back. An export without sync ids imports as before.
- Gate 1782 passed / 1 skipped, node 167. APK on emulator and the user's phone; desktop backend restarted (PID 353456).

**R.** *A backup that moves entries between devices has to keep who they are; the id the sync already had was enough.*

## 2026-12-03 — E170: Two GUPPIs on one mailbox — the sender deleted its own mail

**Why.** The phone app is GUPPI now (E169); the mail sync had only been tested against MindUnload's format. The user:
"suche nach neuen aufgaben" — this is the link between desktop and phone the user asked for (mail sync only).

**E.** Test first: `tests/test_mail_sync_two_guppis.py`, two databases, the mailbox a list. An entry made on the
desktop never reached the phone: the desktop's own scan in the same run found its sent mail and deleted it as
"already stored". In real life the next scan (15 min) does the same — whichever side scans first wins; MindUnload
never deletes, so it did not notice. No test asked for the delete.
- Fix: an instance's own mail stays as long as a first scan looks back (`OWN_MAIL_KEEP` = `FIRST_SCAN_DAYS`, 30 days);
  the receiver deletes it after its import as before. Date from the mail's `createdAt`.
- Then all of it held: made → arrives with notes and tags and the same sync id; renamed + done on the phone → back
  on the desktop, and neither side sends it again; archived → archived. Gate 1777 passed / 1 skipped. APK rebuilt
  and installed on the user's phone; desktop backend restarted (PID 340093). The desktop has the sync off (setting).

**R.** *Two instances of the same program exposed what one program and a foreign one hid: a sender that cleans up
after itself takes the mail from the reader.*
- Open (user): a new phone starts empty — the first run takes the backlog as sent, so desktop entries that do not
  change never arrive. A third instance (MindUnload) would miss what the receiver already deleted.

## 2026-12-03 — E169: The Android app in the repo — phone switch, token, phone layout, offline dictation

**Why.** The user after the spike: "bau das so und dann passen wir später am UI nur ein paar kleinigkeiten an"
(cloud not testable here, the desktop layout only partly usable on a phone).

**E.** `android/` in this repo replaces the spike; the build copies `guppi/`, `alembic/` and the built web UI in.
- `guppi/device.py`: `on_android()` decides the phone behaviour in one place — cloud on by default
  (`openrouter_enabled=1`, `min_chars=0`), no colibri ever asked (`NoLocalModel` → the capture waits with
  "Settings → Cloud"), reminders as Android notifications, dictation through whisper.cpp (JNI, base q5_1, ~60 MB
  fetched on first use), desktop-only settings hidden (13 fields).
- Any app on a phone can reach 127.0.0.1: a random token per install (`GUPPI_ACCESS_TOKEN`), the guard refuses
  requests without cookie or header (403 measured); the desktop without the variable is unchanged.
- `css/phone.css` (≤ 760 px): rail → bottom bar, float windows full screen, list/detail one at a time, no
  tooltips on touch; back key closes editor/chat/search first.
- Native: foreground service, share target (text → capture → chat), widget, quick-settings tile.
- Emulator: backend ~2 s, every page usable; 3 s of synthetic speech transcribed offline in 7.8 s; share capture
  waits with the cloud reason. Debug APK 92.5 MB (two ABIs). Gate: pytest 1769 passed / 1 skipped, MCP 39,
  node 167, vite build ok.
- Not tested: a cloud capture (user's key; the emulator has no network), a real microphone, the real phone.
  Known for later: drag & drop list→plan by touch, the OpenRouter switch label, no export folder, no vector search.

**R.** *One codebase serves desktop and phone; the phone differs in ~60 lines behind `device.on_android()`, a token
and one stylesheet.*

## 2026-12-03 — E168: GUPPI runs on Android — the spike

**Why.** The user: make the desktop app available on Android; desktop and MindUnload drifted apart. Requirements
(AskUserQuestion): fully standalone, cloud AI from the phone, no direct link to the desktop (mail sync), widget +
share target, offline speech, alarms, the full UI. Lot proposed one codebase (GUPPI's Python core + Vue UI in an
Android shell); the user: "ja, mach das alles so", later yes to Flet's wheel index.

**E.** `~/CodeProjects/GuppiAndroidSpike` (own folder; MindUnload untouched). Chaquopy 17.2.0, Python 3.14, AGP 9.2.1
(cached; Chaquopy names AGP ≤ 9.2), a Java activity with a WebView, GUPPI copied in by `sync_python.sh`.
- Wheels: Chaquopy's index has `cryptography` only for cp38/39 and no `pydantic-core`; PyPI has no Android wheels
  for cryptography, pydantic-core, numpy, onnxruntime. `pypi.flet.dev` has all of them (and tokenizers) for
  cp312–cp314, arm64 + x86_64. With it every GUPPI dependency installed (pip, 1 min 51 s build).
- Two fixes in the spike only: `extractPackages("guppi", "alembic")` (alembic needs env.py as a real file); start the
  backend once per process (the activity was created twice).
- Emulator (x86_64, API 35): Python 0.3–0.7 s, GUPPI imported 1.3–2.5 s, API healthy 2.0 s after launch on a fresh
  install with migrations; PSS 218 MB; debug APK 83.5 MB with two ABIs; 53 MB unpacked. The Vue UI renders (screenshot):
  dashboard, side rail, search and chat buttons — laid out for a desktop. A capture without a model waits PENDING
  ("colibri names no model yet") — the outbox behaviour for free.
- Not yet: a capture through OpenRouter (needs the user's key, entered by the user), vector search on the phone,
  the native parts (widget, share, whisper.cpp, alarms), a phone layout, desktop-only services switched off.

**R.** *Feasible: the whole backend runs unchanged on the phone. The price is one third-party wheel index and a UI
that has to learn narrow screens.*

## 2026-12-03 — E167: Summaries in use — the pace holds, one ended inside a word

**Why.** The user: "suche dir wieder neue aufgaben, die nichts mit dieser optimierungssache zu tun haben". First a
look at what runs since this morning (E163) on the real data — counts only.

**Seen.** 8 summaries 09:49–11:34, one every 15 minutes to the minute, 0 failed, 97–240 characters. One was exactly
240 and ended without a sentence end: the plain `[:240]` cut it inside a word.

**E.** Test first. `summaries.narrow`: whitespace folded; over the limit it ends at the last sentence end within it,
or at a word with " …" when one sentence is longer. A stored summary of exactly 240 characters without an end counts
as cut and is narrowed on read (`fresh`), so the one already written shows 166 characters ending at a sentence — no
rewrite, no model call. Gate: 1755 passed / 1 skipped. Backend restarted (PID 237629), no migration.

Also looked at, nothing to do: crash.log's "new" trace is the chime abort of 02.12., fixed by `_playback_lock`
(earlier entry); the 16 worker errors and 78 warnings of the week are card losses, the model list empty while
colibri loads (handled), offline starts (#1505) and the project move of 30.11. (certifi path, once).

**R.** *Lesson: a length cap on model text needs a boundary rule; the model ignores "two short sentences" one time
in eight.*

## 2026-12-03 — E166: The keyword request stops adding strangers after a search

**Why.** The user after E165: "sieht grundsätzlich gut aus, aber es werden immer noch sehr viele einträge gefunden"
— capture 168 ("harmonische farbpalette"): one entry named, read from 38. The search brings at most 20; the other 18
came from the request "text contains farbpalette | Farbe | Farben" (34 matches), added by `_extra`.

**E.** `extra_eval.py` (scratchpad) on E155b (43) and E139 (21) with colibri's real `ask_query`: target in the hybrid
hits 30 and 16, **only via the request's extra 0 and 0**; the extra added a median of 20 and 30 entries (max 30).
- `AskPath.process`: after a ranked search (hits, no period) the request only filters kind and state, it adds no
  entries. Test first (`test_after_a_ranked_search_the_keyword_request_adds_no_entries`). The cue #1528 (rerun
  ask_recall) is answered by this count: no target left the data block.
- Gate: 1753 passed / 1 skipped. Replayed on a DB copy (secrets blanked, deleted after): farbpalette read 38 → 20,
  named [1165]; reiseanträge 12, named [1507]. Backend restarted, no migration.

**R.** *Lesson: two finders joined by "and also" grow the data block with each one's noise; the one that never
finds alone should only filter.* The 20 of the search itself remain — any cutoff there loses targets (E164).

## 2026-12-03 — E165: Name the close hits, read them all

**Why.** E164 left the user a choice; the user: "deine empfehlung" — filter only what the chat names, not what the
model reads.

**E.** First the threshold for the display, on E155b (43) and E139 (21), of the first five fused hits: a hit is named
when its vector score is within δ of the best, or it is the best by words. δ 0.05 + BM25 top 1 named the target
exactly as often as today's first five (22 of 43, 12 of 21) with a median of 1 and 3 entries instead of 5; δ 0.15 of
E164 would have kept all twelve of the user's question (0.43–0.51 against 0.58).
- `retrieval.close_hits`, `Hit.close`, `CLOSE_DELTA = 0.05`; `ask.found_entries(items, close)` names only close
  hits after a ranked search (no period) and says `best`; total and data block unchanged, so the ask.py cue #1528 is
  not due. ChatFound: "Passt am besten · gelesen aus {n} Einträgen". README.
- Found on the way: `conftest.fresh_db` set only the database, so a test without its own `GUPPI_DATA_DIR` read the
  user's real vector index and embedding model (`test_the_found_list_shows_a_few_and_counts_all` got hits with ids
  from the real data). conftest now points the data folder at `tmp_path`; the autostart tests, which need the default
  folder, drop it again.
- Gate: 1752 passed / 1 skipped, node 167, build ok. The user's question on a DB copy (deleted): 20 hits, close
  [1507]. Backend restarted (PID 220490), no new migration.

**R.** *Lesson: a threshold measured for what the model reads (E164) is the wrong one for what the user sees — the
display can be strict because nothing is lost from the answer.*

## 2026-12-03 — E164: The user's own question — a right answer, an invented date, eleven strangers

**Why.** The user: "antwort passt. KURZFASSUNG reicht als überschrift … hier kannst du dir einmal meine frage und
die ausgabe anschauen und welche einträge ansonsten auch gefunden werden". The first real question in a week.

**Seen.** The right note first (vector 0.58, the only BM25 hit on "reiseantr…"), the right link, 8 + 24 s. But: (1)
"Die Notiz wurde am 2026-11-20 hinzugefügt" — invented; the note is from 01.12. and the data block carries no
added date for a fact question (E43). (2) Category and tags recited. (3) 12 entries read, 11 unrelated: the
vectors always bring 20 neighbours, here all between 0.43 and 0.51.

**E.**
- `ask_answer.txt`: "Never state a date, a number or any other detail the data does not contain. An entry without
  an 'added' date in the data has no known added date." Replayed the user's question on a DB copy with the index
  (deleted after): 4 runs, no date in any, link kept. A second sentence against reciting category and tags did
  nothing in 3 runs — removed again. Side effect in one run: "Die Notiz enthält keine weiteren Details …".
- A relevance cutoff on the fused hits (keep a hit within δ of the best vector score, or among BM25's top k),
  checked on E155b (43 questions) and E139 (21): every cutoff loses targets — δ 0.15 + BM25 top 3 keeps 28 of the
  30 found in E155b with a median of 9 entries, 16 of 16 in E139 with 15. No free narrowing; the user decides.
- Label "Kurzfassung" (DE) / "Summary" (EN). Backend restarted (migration already applied).

**R.** *Lesson: one real question showed an invented fact that eighty written ones had not — the answer's
padding comes from the model, not from the data. The tail of strangers is the price of always taking 20.*

## 2026-12-03 — E163: A summary for every long note, four an hour

**Why.** After E161 the user: "kurzfassung gerne einbauen" — not for the search (E161: it does not find better)
but for the reader. Chosen by the user (AskUserQuestion): only long notes; shown in the chat's found entries, the
entry's head and the search; stored in DB columns with a migration. Earlier limits: narrow, at most four an hour,
the background finds the notes without one by itself (#1533, #1536, memory).

**E.** Test first (8 in `test_summaries.py`, one in `test_runtime_notices.py`, red on the missing module).
- Migration 0022: `items.summary`, `summary_hash` (title + notes it was written from), `summary_at`. The three are
  bookkeeping (`BOOKKEEPING_COLUMNS`): writing them moves no `updated_at` and writes no history.
- `services/summaries.py`: a NOTE that is not archived and has more than 600 characters of notes waits when it has
  no summary or a stale one (297 on the real data, so about three days at 4/h). `write_one` writes one when the last
  was at least 15 minutes ago and no capture waits; never tried first, then the newest. A failure (lost card) still
  takes the turn, so one broken note cannot block the rest. At most two sentences, cut at 240 characters; prompt
  `note_summary.txt`; the model name is asked only when a note is due (unset, it is a question to colibri).
- `Runtime._maybe_summarize` in the minute loop, on its own task like the vector index.
- Shown: `serializers.item` carries `summary` only while it matches the notes; `ask.found_entries` carries it
  (display only — the search is untouched, so the ask.py cue #1528 is not due); ChatFound, the search row (two lines
  at most) and the entry's head ("Kurzfassung (von der App geschrieben)", hidden while editing the notes). README.
- Gate: 1749 passed, MCP 39, node 167, build ok.
- Live on a DB copy (migrated by the app's start, secrets blanked, deleted after): the loop wrote its first
  summary within a minute (6.6 s, 554 prompt tokens, 145 characters from 658); the search row and the entry's head
  show it (Chrome). The chat's found entries I saw only in tests (an Ask on colibri takes minutes).

**R.** Built and seen. **The user's backend is not restarted:** the app runs `alembic upgrade head` at start, so a
restart applies migration 0022 to the real database — the user's step, not mine. *Lesson: in this app a restart is
a migration; "never `make migrate`" covers restarting after a schema change too.*

## 2026-12-03 — E162: The prompt-prefix store — faster prompts, not faster calls

**Why.** Task 1527 (the user's "Beides"): colibri's `COLI_PREFIX_STORE` has been off since a reused prefix lost the
card (E76, E104). Under the device cap the card might hold; the prompt might get cheaper.

**E.** `~/.cache/guppi-lot/e162-prefix-run.sh`: parse_bench `fact,dates` (61 parse calls) twice, arm A colibri as
the Makefile starts it (store off, no cap), arm B the same serve command with `COLI_PREFIX_STORE=1`. Each arm 7
minutes; colibri restarted as the Makefile starts it at the end.

| arm | calls | prompt ms (mean) | prompt tokens | call ms (mean) | fact held out | dates held out | card losses |
|-----|-------|------------------|---------------|----------------|---------------|----------------|-------------|
| A store off | 61 | 1949 | 3148 | 6301 | 14/16 | 13/15 | 0 |
| B store on  | 61 | 1159 | 3148 | 6813 | 14/16 | 13/15 | 0 |

**R.** The store saves 40 % of the prompt time and loses it again: the whole call is 8 % slower (generation got
slower — why, I do not know). Same answers. No card loss in 14 minutes, but at about two an hour that proves
nothing. Not worth switching on; it stays off. The device cap is gone with the Makefile start (it brought no fewer
losses, E155).

## 2026-12-03 — E161: Narrow metadata per entry do not find it better

**Why.** The user, after days of my Ask tuning: "bin ich hier auf der richtigen fährte? … braucht es eventuell an
einträgen neue metadaten, die über eine vektorsuche erfasst werden könnten? reichen die aktuellen daten …?" My
answer: probably not on the right track — real questions: 13, all on 25.–26.11.; 270 of 331 open notes longer than
1200 characters. I proposed enrichment (a summary, questions the entry answers). The user: do the pilot, keep it
narrow, at most half an hour; later at most four entries per hour in the background (#1533, memory).

**E.** `enrich_probe.py` on the E159 copy: the same 40 entries and 80 questions. colibri wrote per entry a summary
(≤ 2 sentences, ≤ 240 characters) and three questions (≤ 100 each): median 13 s, max 34 s per entry, all 40 in about
10 minutes; metadata median 345 characters per entry. Corpus: those 40 entries; each question scored by every
entry's best vector.

| arm | natural hit@1 | hit@3 | MRR | paraphrased hit@1 | hit@3 | MRR |
|-----|---------------|-------|-----|-------------------|-------|-----|
| raw passages (today) | 33 | 36 | 0.88 | 30 | 34 | 0.81 |
| + summary            | 34 | 37 | 0.90 | 31 | 36 | 0.84 |
| + questions          | 33 | 36 | 0.87 | 28 | 34 | 0.78 |
| + both               | 34 | 37 | 0.90 | 29 | 34 | 0.80 |
| summary + questions only | 31 | 33 | 0.82 | 29 | 32 | 0.78 |

**R.** The passages already find the entry: 33 and 30 of 40 at rank 1. A summary adds one or two — within noise for
40. The questions add nothing and cost a little for paraphrased questions, although the test is biased in their
favour (same model, same entry). Metadata alone are worse than the passages. Limits of the test: 40 entries is a
small haystack (the real index has about 700); a fair large test needs every entry enriched (≈ 2.5 h at 13 s — over
the user's limit). *Lesson: the hypothesis I put to the user was mine, not the data's; the probe was cheap, and it
says the search is not where a narrow summary pays off. With E139 (the answer used the found entry in 6 of 14), the
weak stage is reading, not finding — and what the user really asks is still unknown.*

## 2026-12-03 — E160: The meeting path leaves pipeline.py, as the Ask path did

**Why.** The user: "such dir neue aufgaben", earlier "ob code eventuell … besser aufgebaut werden könnte". After E156
`pipeline.py` still held four modes in 1976 lines; the meeting path was the next self-contained block (window,
parts, merge, title, metadata: 128 module lines + 139 method lines, nothing else used them).

**E.** A pure move, the refactoring discipline of E156: `guppi/meeting_page.py` (the name `services/meeting.py` is
taken by accepting the draft) with the constants, `meeting_window`/`fits_one_window`/`split_for_summary`/
`group_notes`/`split_title` and `class MeetingPath(pipeline)`; `Pipeline.process_meeting` delegates with a local
import (no cycle). Tests changed only where they pointed: `test_meeting.py` patches `meeting_page.CHUNK_CHARS`
instead of `pipeline.CHUNK_CHARS`; no assertion touched. `meeting_fidelity.py` calls
`MeetingPath(pipeline)._page_in_one_call`. A name check over both files: nothing undefined, three imports left
`pipeline.py` with the code. `pipeline.py` 1976 → 1712 lines. Meeting, screens, taxonomy, schema and pipeline
tests: 195 green; then the full suite 1740 passed, MCP 39.

**R.** Behaviour unchanged, by the tests that were there. *Lesson: a move needs no new test, only tests that point
at the new place — and a look at what patched the old one.*

## 2026-12-03 — E159: Looking at "Gelesen aus" — and two archived twins in it

**Why.** Tasks 1523 and E158 were green in tests but not yet seen. A scratch instance on a DB copy (port 8799,
secrets and syncs blanked, no vector index), a real Ask question, Chrome.

**Seen.**
- While colibri still reads, the Ask bubble shows "Gelesen aus 9 Einträgen, darunter" and five titles with their
  kind. The answer under it I did not wait for (the summary path is covered by a test).
- The meeting bubble plays its recording (`<audio>`, 0:03 test tone, `/api/chat/audio/130` 200).
- The list named two titles twice. Two different entries each: the current note and an **archived** twin from
  2026-11-02. Without the index the question ran the keyword path: `agenda.search` leaves archived entries out, but the
  request run beside it (`query.run`) only sorts them last when the question names no state, and `_extra` added them.
  The answer model read month-old archived text as current.

**E.** `query.holds_kind_and_state` (its only caller is the Ask path) now keeps an archived entry out unless the
question asks for archived ones. Test first (red on "30k" in the data, green after); 1740 passed. The cue on
`query.py` (#1415, #1414) asks for `ask_recall.py`: same 40 entries and 80 questions on one DB copy (keyword path,
no index), the old rule patched back in for the other arm (`e160-old`; ask_query is not cached, so keywords vary a
little run to run):

| arm | natural found | entries median | prompt chars median | paraphrased found | entries median | prompt chars median |
|-----|---------------|----------------|---------------------|-------------------|----------------|---------------------|
| archived pass (before) | 26/40 | 29 | 13 200 | 24/40 | 27 | 11 982 |
| archived out (now)     | 26/40 | 24 | 12 193 | 25/40 | 14 |  7 848 |

**R.** Nothing found is lost (the targets are never archived), and the data block the model reads shrinks — by
half for paraphrased questions. *Lesson: what a search leaves out matters as much as what it finds; two searches
side by side must agree on what counts as gone.*

**Also closed.** The E155b run stopped by me at 48 of 80 answers; under `COLI_VK_DEVICE_CAP_MB=3300` four card losses
in the morning (07:11, 07:45, 08:09, 08:13), about 2 per hour — no better than without the cap.

## 2026-12-03 — E158: A progress bar that lost its view, and small joints

**Why.** The user: "such dir andere aufgaben". A scan for top-level functions no app code calls (names in `guppi/`,
`mcp/src`, `webui/src`).

**Found.**
- `voice.transcript_progress` — written during every transcription (`_set_progress`), **read by nobody**. The old
  desktop chat views showed it; the web UI that replaced them (59c63e1) never asked. A meeting recording (median 47
  min, real-time factor 0.21) showed a bare spinner for about ten minutes.
- Three more only tests or tools call (`guess_system_audio_device`, `whisper_npu.wait_until_ready`,
  `colibri.forget_grammar_support`) — not mine to remove without asking: GUPPI #1532.
- `make help` said `run-backend` builds the frontend and starts colibri; it only starts the backend. Fixed.
- `GET /api/chat/audio/{id}` served the recording, but no view played it — while `worker.reset_stale` promises an
  interrupted transcription "the recording still plays". Now an `<audio>` player in the recording bubble while the
  file is kept. Three more routes no client calls (`/api/plans/candidates`, `/api/appointments/search`,
  `/api/inference`) → #1532 (the phone app may call them). The reverse probe — a client URL with no route — found none.

**E.**
- The capture serializer carries `progress` (0..1) while TRANSCRIBING; the chat bubble shows "42 %" beside the
  status. Test first (red), then green.
- MCP: an answer through `guppi_capture(wait=true)` now ends with "Read from N entries, among them: #id [TYPE] title"
  (task 1523's `found`), so an agent can follow it with `guppi_get`. Test first; MCP 39 green; its README says so.
  The MCP server the user's Claude runs picks it up at its next start.

**R.** *Lesson: a value computed and never shown is a feature unplugged at a joint — here between two generations
of the UI. The scan that finds unused names finds them too.* A slip on the way: I tried to `git add README.md`;
the permission guard stopped it (the user's rule: never stage `.md`).

## 2026-12-03 — E157: Three wishes measured before building — interest, effort, people

**Why.** The user asked me to look for new work ("das tool dient als externes gedächtnis") and wished for: notes that
come back, an interest index for notes, effort/complexity for entries ("lass hier einfach mal deine fantasie spielen"),
and a memory per person. Before any of it: what do the data hold? Real DB read only, counts only.

**R.**
- **Notes (#1524).** 331 own, median 2341 characters, 245 with headings. Age is no signal: 323 of 331 were created in
  Oct/Nov (the phone move), and `updated_at` moved later for 300 of them (bulk changes). The vector index is: no
  near-duplicates (nearest neighbour median 0.71, none > 0.95), and 9 notes lie > 0.6 from the tasks, ideas and goals of
  the last 14 days — "fits what you are working on now" is a signal without a model. Whether it means *interesting*
  only the user can say; the overview's three answers (keep / later / archive) would be the measurement.
- **Effort (#1525).** 242 done tasks: median 0.73 days from creation to done, 138 the same day, "Arbeit" 6 days. A
  prediction from the most similar done tasks (vector kNN, leave-one-out) misses by 2.01 days on average — the plain
  median misses by 2.00. *Lead time says when the user gets to a task, not how big it is.* A model's complexity guess
  could not be checked against anything the data hold; real lead times per category can be monitored honestly.
- **People (#1526).** A pattern ("mit/bei/für/Herr/Frau + capitalised word") hits 410 of 991 entries but yields 981
  distinct "names": German capitalises every noun. Without a model or a list the user keeps, people cannot be told
  from words.
- *Lesson: two of three wishes met a number that says "not like that". That is not a no — it narrows what to ask
  the user.*

## 2026-12-03 — E156: The Ask path gets a module of its own

**Why.** `pipeline.py` had grown to 2250 lines. The user asked for code that is better built; the Ask path was the
largest piece with its own vocabulary (periods, hybrid hits, the request behind the question).

**E.** A pure move (refactoring skill): `guppi/ask.py` holds the Ask constants, `_asks_about_time`, `_UNDATED_KINDS`
and `AskPath` (`process`, `_ask_data`, `_hybrid_hits`, `_items_in_order`, `_sorted`, `_entry_request`, `_extra`).
`Pipeline.process_ask` stays the entry point and delegates; `Pipeline._resolve_query` stays, the review mode shares it.
`guppi.ask` imports the shared helpers from `guppi.pipeline`, so `process_ask` imports it at call time (no cycle).
Two tests changed only their import/call (`AskPath(Pipeline(...))._ask_data`, `guppi.ask._asks_about_time`).

**R.**
- pipeline.py 2250 → ~1970 lines, ask.py 331. 398 targeted tests green (Ask, pipeline, capture, meeting, worker,
  research, state reports); full gate after the bench.
- The cue for the Ask search spoke for `agenda.py`/`query.py` and "`_ask_data` in pipeline.py". An entry carries
  exactly one cue, so `ask.py` got its own (#1528); `self_check.py` had said no the moment the tool register named
  `ask.py` without one.

## 2026-12-03 — E155: colibri under a device cap of 3300 MiB — no loss in 22 minutes, and room 13:2

**Why.** The user's test for today (E148): does `COLI_VK_DEVICE_CAP_MB=3300` stop the card losses? Yesterday 7
losses (15:29, 15:36, 16:45, 16:51, 17:03, 17:08, 17:11) under the Ask bench's load, same model (qwen3-coder-30b),
`--cap 16`. Data dir `~/.cache/guppi-lot/e153` (named before the journal numbers settled), script `e153-run.sh`.

**E.** colibri restarted 06:33 with the cap (env through `make colibri-start` and the supervisor). Then the same load as
E141: `rerank_answers.py --arms fused,room`, fourth sample (seed 29, 20 questions), VRAM and loss lines every 30 s.

**R.**
- **The cap has a side effect I did not expect:** the 1.5 GiB tier reserve is taken from the cap, so the expert tier
  on the card shrinks from 701 MiB (212 experts) to **10 MiB (2 experts)**. The card then holds the dense chain only;
  the experts come from the host pool over PCIe.
- Yet answers were **not slower**: median 28.8 s (room) / 32.5 s (fused), vs 28.5 s for room in E141. VRAM peak
  3242 MiB (yesterday 3.7 of 4.0 GiB).
- **0 losses in 22 minutes of load.** Not yet evidence: at yesterday's ~2.3 losses per hour of bench, 0 in 22 min has
  P ≈ 0.43. A second, longer run (40 questions, seed 31, `e155b`) is running under the same cap.
- Room vs fused, this sample: right 13 vs 10, discordant **3:0** for room. All four samples: **13:2** (sign test,
  two-sided, p ≈ 0.007). Still the caveat of E151 (I looked along the way), but the direction has not changed once.
- Gate after the run: 1731 passed / 1 skipped, MCP 38, node 167 — after fixing one failure of my own: the comment
  `(#1520)` in four web files matched the "no literal colours" test as a hex colour. Now "task 1520".

**Built: ROOM 1200 — but only where the list is ranked.**
- First I raised `NOTES_EACH` 400 → 1200 for every list. The cue #1499 made me rerun `ask_excerpt.py`, and it said
  no: the word the question is about was visible to the model in **139 of 181** cases instead of 173. That probe runs
  the keyword path, whose list is in date order: whole notes for the first entries spend the budget, and the
  asked-about note, coming late, loses its text. The bench had measured only the hybrid path, ranked best first.
- Now: `agenda.NOTES_RANKED = chunking.CHUNK`, used when `format_items(..., ranked=True)`; Ask passes it only for a
  subject question ranked by the hybrid search (no period). Every other list keeps 400. `ask_excerpt.py` back at
  **173/181**. Tests: a ranked passage travels whole; a date-ordered list keeps the gist of each; Ask sets `ranked`
  for hybrid hits and not without the index (red without the wiring). `rerank_answers.py` now switches
  `NOTES_RANKED` per arm.
- **The second run under the cap (E155b, 40 questions) lost the card twice** — 07:11 and 07:45, the supervisor
  brought it back both times. About 1.7 losses per hour of load under the cap vs about 2.3 yesterday without: no clear
  difference. My guess that long prompts trigger it falls at the logs: of the four losses I have the size for, two
  came at 6905/7165 positions and two at 433/434. Common to all four: the loss comes at the first forward of a new
  request, right after `POST /v1/chat/completions`.
- *Lesson: a bench answers for the path it ran. The constant I changed was shared by a path the bench never saw —
  the cue on the file, not the bench, caught it.*

## 2026-12-03 — E154: A colour per appointment category (#1520)

**Why.** Capture 164, once it got through (E153), was a wish to me: "Farben für Terminzeile je Termin". Three
questions to the user first. Answers: per **category** (not per appointment), a **fixed palette**, a **stripe at the
left** of the calendar row; set in the settings.

**E.**
- Backend: `taxonomy.APPOINTMENT_PALETTE` (8 keys), one setting per category under `appointment_color:<slug>` (a
  colour follows its category whatever the spelling), `appointment_colors()`, `check_appointment_color` in
  `settings_schema.save` (off the palette or not an appointment category → 400). One select per appointment category
  in Settings → Calendar; `/api/categories` serves `appointment_colors`. 10 tests first (red), then green.
- Web UI: `appointmentColor.js` (5 node tests), stripe as `box-shadow: inset 3px` on `.cal-event.has-stripe`,
  `DropdownSelect` options got an optional `swatch` dot. No migration.
- `contrast.py` learnt a graphic group (3:1, WCAG 1.4.11) "stripes on a day card".

**R.**
- First palette at L 0.72 (I thought the rows sat on the dark page): **1.3–2.1:1, all FAIL** — the rows are on the
  light day cards. At L 0.48 C 0.13 every colour holds ≥ 3.21 on panel, hover and focus.
- Browser (scratch copy on 8799, syncs off, deleted afterwards): stripes on Arbeit/Arzt/Urlaub rows, settings show the
  dots. "Gelb" at that lightness reads olive — renamed honestly to **Ocker**: a yellow that holds 3:1 on sand is no
  yellow.
- The user's own instance: no colours set yet — that is their choice in the settings. Backend restarted (PID 32249,
  queue empty first, as E153 taught).
- A slip: I ran two `vite build`s beside the running E155 bench, against my own memory rule (MemAvailable stayed ~5 GB;
  luck, not care).

## 2026-12-03 — E153: A capture retried by hand waits for the engine again

**Why.** The log at waking: capture 164 (02.12. 17:14, failed in E151) was retried by the user at 06:30, two minutes
after the boot, and failed three times within 20 s with `EngineUnreachable: colibri names no model yet`. The worker
lets a capture wait for an unreachable engine — but only within `ENGINE_WAIT_LIMIT` (12 h) **of its birth**. A
capture from the evening before is past that, so a retry against a loading colibri failed at once.

**E.**
- The window now counts from when the capture began to wait (`worker._waiting_since`, per process; forgotten when it
  ends as DONE or FAILED). The limit's reason (review of E79) was the length of a wait, not the age of a capture.
- Tests first: an old capture retried by hand waits (red on the old rule, as was "waiting too long" in its new
  form); a finished wait is forgotten. 26 + 17 worker tests green. Backend restarted 06:35 (PID 21526).
- Live: the user retried 164 again at 06:35:42; my restart cut that attempt 10 s in, the new worker took it up again
  (`reset_stale`) and it was DONE at 06:36:21.

**R.**
- Known limit, named: an app restart starts the wait anew (12 h more). A capture synced late from the phone also has
  an old birth — it now waits as well, which is the point.
- *Lesson: a limit measured from the wrong moment reads right for the case it was written for (a fresh capture)
  and wrong for every later one. Ask what the limit is about — here the wait, not the capture.*
- Also: I restarted the backend without looking at the queue first. It held the user's capture. Next time: the
  queue empty, or wait.

## 2026-12-02 — E152: A clock a year ahead — 29 tests that would have broken in November 2027

**Why.** `test_transfer` broke on 02.12. because its fixture date slipped into the past (E149). Which other tests
carry such a date? No `faketime` (user), so two own tools: `curious-agent/tools/shifted_clock.py` (pytest plugin:
`datetime.now()`/`today()` + N days, metaclass trick) and `shifted_clock.mjs` (node `Date` subclass via `--import`).

**R.**
- Node 162 and MCP 38: clean at +30/+90/+365.
- Python, first run: 137–166 failed + 87 errors at every shift — all **the tool's own seams**: pydantic v1 (via
  fastapi) defines `class ConstrainedDate(date, metaclass=…)` → metaclass conflict (224×); pydantic v2 found no
  schema for the swapped class. Fixed in the tool (pre-import pydantic/fastapi, `__get_pydantic_core_schema__`).
  *Lesson: identical counts at +30, +90 and +365 meant "the tool", not "the code" — a date bomb goes off at one day.*
- Second run: +30 and +90 clean, **+365: 29 real failures**. 28 of them one cause in production code:
  `pipeline._resolve_due` judged plausibility (a year back, five ahead) against `datetime.now()` although
  `process()` had a `now` — tests passing `now=23.11.2026` broke as soon as the real clock passed that by a year.
  Also `_apply_command` read the real clock for `_day_from_text`. Now `now` runs through `_parse_items`,
  `_apply_items`, `_apply_command` and `_resolve_due`. In production `now` is `datetime.now()` → no behaviour change
  (therefore no #1391 model rerun).
- The rest: tests calling `process()` without `now` but with model answers holding fixed dates
  (`_route_new` in test_pipeline, one selection test, one cue test, one capture_polish test) now pass the day they
  were written as `now` — the rule from the memory note: a fixed date only with a fixed `now`.
- Gate: `make test` 1719 passed / 1 skipped, node 162; shifted +90 and +365: 1719 passed.
- Not moved by the tool: SQLite `datetime('now')`, `time.time()`, and the pre-imported libraries.

## 2026-12-02 — E151: More room per note 10:2 — and an hour on the CPU nobody saw

**Why.** E141c, the third sample (seed 23), rerun after E148 with retries.

**R.**
- Stopped at 9 of 20 pairs: room 4, fused 2 (room alone 2, fused alone 0). All three samples together: **10:2
  discordant pairs for room**, sign test two-sided p ≈ 0.04. Weaker than it looks: the third sample is incomplete,
  and I looked at the numbers several times along the way. Leaning to build ROOM 1200, after tomorrow's card test.
- The card was lost at 16:51, 17:03, 17:08 and 17:11 under the bench's Ask load, in both arms. After the fourth loss
  within the hour the supervisor gave up as designed. colibri then ran on the CPU from 17:11 to 17:58. The give-up
  note sat only in colibri's log, and I only waited for the bench to end.
- The user's own capture 164 (17:14) failed after 8 attempts ("the server stopped mid-answer") against a colibri on
  the CPU and busy with my bench. The user retries it. colibri restarted by hand at 17:58, back on the card.
- *Lesson: a guard that gives up has to be heard where someone looks. While a bench runs, I look at the pulse line,
  not only at the bench's end.*
- Open: the supervisor could try again after a cool-down instead of staying on the CPU (a proposal for the user, not
  built: colibri work is for tomorrow).

## 2026-12-02 — E150: A reminder for two rules no longer speaks at every edit of their file

**Why.** #1391 (rerun `elliptic_move.py` / `state_reports.py`) guards the move-twin and state-report rules in
`pipeline.py`. Its cue spoke at every edit of the file, today about twenty times while I worked on time spans.
Noise teaches me to skip it (noted open since E66).

**E.**
- `cue_hook.in_scope`: a cue listed in `curious-agent/tools/cue_scopes.json` (cue id → top-level functions) speaks
  for an Edit only when a line it covers belongs to one of those functions.
- It still speaks when it cannot be sure: module level, text not found, a whole-file Write, a shell command.
- #1391 is scoped to `_tick_off_twins`, `_report_words`, `reports_a_state`, `_tick_off_reported`, `_move_twins`.
- 6 tests (test first). Live through the real hook: an edit in `_keep_time_spans` → quiet, in `_move_twins` → #1391.

**R.** *Lesson: a reminder that fires wrongly in one of two directions should err toward speaking, and be made
precise only where it can prove the silence.*

## 2026-12-02 — E149: The work calendar files itself under "Arbeit"

**Why.** 224 of 229 open appointments from outside the capture were Outlook mirrors without a category, so filters
and statistics did not count them anywhere. The user: "outlook-termine bekommen kategorie arbeit".

**E.**
- New setting `ics_category` (Settings → Calendar), a dropdown of the appointment list; anything else is refused.
- `ics_sync._apply` files new mirrors under it. It fills every known mirror without a category, including the ones
  past the feed's lookback. A category the user gave one mirror stays.
- 6 tests, test first. The cue tool `calendar_time.py` (#1475) still gives 13/13.
- Set to "Arbeit" for the user, backend restarted, one pull: **224 of 224 filed**.

**R.**
- The first version filed only what the feed still carries (161). 63 past mirrors (22.10.–25.11.) stayed bare, so the
  fill moved to the pass over all known mirrors.
- The user also asked why I build fixed dates into tests. `test_transfer` (mine, 27.11.) put a fixture on 01.12.
  while the code read the real clock. Rule from now on: a fixed date only with a fixed `now` passed in, else relative
  to `datetime.now()` (memory).

## 2026-12-02 — E148: The first real loss: waiting for idle was the wrong kindness

**Why.** E141c (third sample, seed 23) had just started when the card was lost for real (the first question, fused
arm, not room).

**Found.**
- The supervisor (E147) restarted colibri at 16:45:22, and it was back on the card by 16:45:39. But first it waited
  the full 10 minutes for an idle moment that never came: the one Ask request ran 709 s on the CPU and was cut by the
  restart anyway.
- The bench then met colibri shutting down and recorded 39 instant `EngineUnreachable`. All 40 answers of the sample
  were lost.
- `pulse.py` now reports crash.log and lost/restarted cards. Its new line found this loss before I did.

**E.**
- `IDLE_WAIT_SECONDS` 600 → 120. A capture's prompt finishes on the CPU within about a minute. A long Ask does not
  finish in any wait, and colibri's queue times out whatever waits behind it after 300 s. README updated. The
  supervisor reads a truncated log from its start (test). 10 tests.
- `rerank_answers.py`: a failed answer waits up to 10 min for colibri to answer again and retries (3 attempts). A
  restart costs one try, not the sample. colibri restarted with the new supervisor; E141c rerun from scratch (the lost
  answers kept as `answers-lost-1645.json`).

**R.** *Lesson: protecting a request that cannot finish only lengthens the outage. The wait should be measured
against what can still complete.*

## 2026-12-02 — E147: colibri gets its card back by itself

**Why.** E146: the card was lost twice in seven minutes, and colibri went on on the CPU without anyone noticing. The
user: an automatic restart would be much better than a warning.

**E.** `guppi/llm/colibri_supervisor.py`: `make colibri-start` runs `coli serve` as the supervisor's child. Every 5 s
it reads the new part of `colibri_web.log`; on "the device was lost" it waits until `/health` shows nobody served
(at most 10 min), runs `coli stop`, notes the restart in the log and starts colibri again. At most 3 restarts an hour,
then a note "giving up". When colibri ends otherwise (`make colibri-stop`), the supervisor ends too. 9 tests
(`tests/test_colibri_supervisor.py`), README.

**R.**
- First live try: the simulated log line made the supervisor stop colibri — and itself. `coli stop` stops every
  process whose arguments read `coli serve`, and the serve command was the supervisor's argument. colibri was down
  for about two minutes. Now the command comes in `COLIBRI_SERVE_COMMAND`; a test pins it.
- Second try: restart within about a minute, new engine on the card ("tier qwen36: on" again), supervisor alive,
  `--cap 16` kept, the note in the log. `make colibri-stop` ends the supervisor; started again.
- A request cut off after the 10-minute wait fails as before (retry button); waiting for idle makes that rare.
- *Lesson: a tool that finds its targets by command line also finds whoever carries that command line.*

## 2026-12-02 — E146: More room per note leads 8:2, and the card got lost twice on the way

**Why.** E141's first sample (room 10/20 vs fused 6/20, 5:1 discordant) needed a second one; the first try of it
was killed by the 14:13 OOM guard.

**E.** `rerank_answers.py ~/.cache/guppi-lot/e141b --seed 17 --arms fused,room` resumed behind two guards (MemAvailable,
and "device was lost" in colibri's log → kill the bench, restart colibri as `make colibri-start` does). colibri with
`--cap 16` (E144).

**R.**
- Second sample, 17 of 21 pairs: room 11, fused 9; room alone right 3, fused alone 1. Both samples together:
  **8:2 discordant pairs for room** (sign test two-sided p ≈ 0.11). The same direction twice, not yet proof. Median
  time per answer about equal (32.5 s vs 35.3 s).
- **The Vulkan device was lost twice** (15:29, 15:36), and colibri ran on the CPU from there on, every capture
  slow, with nothing in GUPPI saying so. 15:29: an Ask prompt of the room arm (up to 7695 tokens here) made the
  KV mirror on the card grow 7168 → 9216 positions, 444.8 MiB of it taken from the expert tier. 15:36: after my own
  9216-token probe the mirror "split past the device's budget", and the next request lost the device at 434
  positions.
- Is `--cap 16` in it? Run `~/.cache/guppi-lot/e146-run.sh`: a 9216-token prompt, then three short ones, twice
  without the cap and once with it: **no loss in any of the three**. Not reproducible on demand; nothing points
  at the cap (it bounds a CPU cache, the losses are on the card). Kept.
- colibri sizes context and KV at each start from the RAM free then (16384 positions / 1.5 GiB KV at the 15:29
  start, 9472 / 0.87 GiB after) — every restart is a slightly different engine.
- Real use: no Ask on colibri since 28.11.; the last Ask prompts over 7168 tokens were on 25.11. The room arm would
  make long prompts more common. *Lesson: on a 4 GB card the prompt length is a stability budget, not only a speed
  one.*
- Open: build ROOM 1200 or not — the answer gain leans yes, the card says carefully. A third sample or a cap on the
  whole data block would decide it.

## 2026-12-02 — E145: The crash of 01.12. was the chime after all

**Why.** Since 01.12. (native double free two seconds after two reminders fired) `faulthandler` writes
`~/.local/share/GUPPI/crash.log`. The chime was a suspect; 5 of 5 tries to reproduce it had survived.

**Found.** `crash.log` held a trace from 2026-12-02 10:25: "Fatal Python error: Aborted", and three threads
(`_guard` → `_chime` → `sounddevice.play`) at once, one in `stop`, two in `close`. `sounddevice.play` plays through
one module-global stream; a second call stops and closes the first one's while it plays, and PortAudio aborts the
process. Two reminders due in the same minute are enough. The piper voice used the same `sd.play`.

**E.** One `_playback_lock` in `announce.py` around both `sd.play` calls (chime and voice): one sound at a time, a
second one waits for the first. Test first: three threads chime against a fake `sounddevice` that records overlaps
— failed before (overlaps), passes after. `tests/test_announce.py` 14 passed. Backend restarted (PID 181940).

**R.**
- The proof came from the trap set a day earlier, not from trying to reproduce: the race needs two timers in the same
  second, which a test run rarely meets. *Lesson: for a rare native crash, arm the recorder and wait; then fix what it
  shows.*
- Not proven in use yet: the next minute with two reminders will show it. `crash.log` keeps the old trace (11,572
  bytes); a new one would make it grow.

## 2026-12-02 — E144: `--cap` bounds the second cache; reserve 0.8 costs the long prompts

**Why.** E143 left two questions: does reserve 0.8 hold under a long prompt (E103: 3.5 of 4.0 GB at 7628 tokens),
and does capping the CPU expert cache (`--cap`, slots per layer) make a smaller host pool save RAM after all.

**E.** `~/.cache/guppi-lot/e144-run.sh`: per setting, colibri restarted, the 10 captures of E143
(`tools/expert_tiers.py`), then one long prompt (the project README repeated to 26,000 characters = 5975 tokens, no
user data, 80 tokens out). A watchdog records the peak qwen36 RSS and GPU memory each second and stops everything
below 1.5 GiB available (it never fired). One sample per setting.

| Run | Captures wall | tg tok/s | pp tok/s | Long prompt | Peak RSS | Peak VRAM |
|---|---|---|---|---|---|---|
| A0/A1 Makefile (reserve 1.5, host auto) | 165.5 s (E143) | 22.15 | 988 | 33.1 / 34.0 s | 19.0 GiB | 3.08 GiB |
| F reserve 0.8, host auto | 164.6 s (E143 B) | 23.39 | 1020 | 38.1 s | 18.4 GiB | 3.65 GiB |
| E reserve 0.8, host 10, cap 16 | 154.1 s | 21.40 | 1931 | 41.9 s | 17.4 GiB | 3.71 GiB |
| G reserve 1.5, host 10, cap 16 | 171.1 s | 19.08 | 1689 | 29.9 s | 18.0 GiB | 3.54 GiB |

**R.**
- **`--cap` is the lever E143 missed.** Host 10 without it: 21.5 GiB RSS, 1.75 GiB free (E143 C). With cap 16:
  16.4–17.0 GiB, about 7 GiB free. 16 slots × 48 layers × 2.5 MiB = 1.9 GiB instead of up to 14 GiB.
- **Reserve 0.8 is not worth it.** The long prompt took 15–27 % longer (F, E against A0/A1) and the card peaked at
  3.65–3.71 of 4.0 GiB, too close for the longer ASK prompts. The gain is 6 % tg on short captures.
- G is the inverse trade: the long prompt fastest (29.9 s), the captures 3 % slower and tg −14 %. One sample each;
  differences of a few seconds can be noise (A0 and A1 differ by 0.9 s).
- Not measured, and the likely best setting: the full host pool **plus** `--cap 16`. A full pool leaves the cache
  nearly empty over 10 captures; the OOMs this morning (anon-rss 23.7 and 24.6 GB with a full pool) suggest the
  cache fills over hours. A cap would bound exactly that growth without moving any expert out of RAM. A hypothesis,
  until a long-running colibri is watched with it.
- *Lesson: a measurement on 10 captures shows the speed; it cannot show the growth that killed colibri over hours.*

## 2026-12-02 — E143: More experts on the card help a little; a smaller host pool costs RAM instead of saving it

**Why.** The user's idea: watch which experts the model really uses and place them to match. colibri already learns
the heat (`.coli_usage`) and keeps the hottest experts on the GPU. Its two knobs had never been measured here:
`COLI_VK_TIER_RESERVE_GB` (GPU memory left free) and `COLI_VK_TIER_HOST_GB` (host pool in RAM). Heat coverage
(`tools/usage_coverage.py`) gives the ceiling: the top 10 % of experts take 35 % of the routing, the top 30 % take
68 %.

**E.** `tools/expert_tiers.py` replays the same 10 typed captures through `_parse_items` against one colibri
setting, after one warm-up, and records median pp/tg, wall time, colibri RSS and MemAvailable. The run script
restarts colibri per setting. Model: qwen3-coder-30b-a3b.

| Run | Experts on GPU | Host pool | tg tok/s | pp tok/s | Wall | colibri RSS | Free |
|---|---|---|---|---|---|---|---|
| A reserve 1.5 (Makefile) | 212 | auto, 15.25 GiB | 22.15 | 988 | 165.5 s | 18.6 GiB | 4.15 GiB |
| B reserve 0.8 | 495 | auto, 14.0 GiB | 23.39 | 1020 | 164.6 s | 17.1 GiB | 5.12 GiB |
| C reserve 0.8, host 10 | 495 | 10 GiB | 21.58 | 2002 | 162.0 s | 21.5 GiB | 1.75 GiB |
| D reserve 0.8, host 7 | 495 | 7 GiB | — | — | — | OOM | — |

**R.**
- B against A: +5.6 % tg, 1 GiB more RAM free, the same wall time within 1 %. Real, but small: 283 more experts on
  the card cover a few percent of the routing (the heat curve is flat beyond the first 10 %).
- **A smaller host pool raises the RAM use.** D was killed by the kernel at 14:32 (qwen36 anon-rss 24.6 GB), which
  also took down the backend and my session. The cause is a second store: colibri's "RAM plan" keeps 113–120 expert
  cache slots per layer on the CPU, 13–14 GiB across 48 layers. With the full host pool every expert is already in
  RAM and the cache stays nearly empty. With a capped pool, the cold experts fill the cache, so pool plus cache grow
  past what the pool used to take. My first reading of C ("page cache from mmap") was wrong; the kernel log says
  anonymous memory.
- C's doubled pp did not shorten the wall time (162 s vs 165 s) and is unexplained.
- Not measured: reserve 0.8 with a long prompt. E103 saw 3.5 of 4.0 GB on the card at 7628 prompt tokens, so 0.8
  can run out of device memory on long ASK prompts. That has to be measured before it becomes the default.
- *Lesson: a cap on one cache is no cap on memory when a second cache stands behind it. Measure the RSS, not the
  knob.*
- The 4th OOM today. `COLI_VK_TIER_HOST_GB` must not be used as a RAM cap. The lever would be the slot count
  ("--cap overrides" in the RAM plan line), untested.

## 2026-12-02 — E142: A capture knew one moment per appointment — no last day, no end time

**Why.** The user's bug: "termine urlaub; 04. - 08.10.2027, 5 Tage …" (capture 163) gave six appointments at
midnight of the first day and nothing else; the user then dragged each end to 23:45 by hand, since the editor had no
"all day" either.

**Found.** `ParsedItem` had `due_date`/`due_time` and no end at all, and `_apply_items` never set `end_at` or
`all_day`. Searching all 145 typed captures for the same shape: a range of days only in 163 — but a **time span** in
4 of them ("6-10 uhr", "15-18 uhr", "12-00 uhr", "6-16 uhr"), and every end was lost; the user later set two by
hand, and "diesen freitag 6-16 uhr support" was stored at **16:00** — the end had become the start.

**Built.** `end_date`, `all_day`, `end_time` on `ParsedItem`; `pipeline._span` stores whole days the way the ICS import
does (all day, end = the morning after the last day) and a time span with its end (an end at or before the start is
the next day: "12-00 uhr" ends at midnight). The number check counts the two new fields, else "18:00" would have cost a
repair round (caught by the tests, not by the model). Prompt: one rule each; Example 1 now "14-15 Uhr" under
"Arbeit". A worked example of a range (Example 4, "Urlaub 04. - 08.10.2027, Brückentag 24.12.2026") was written and
**taken out again**: with it the held-out look-alike "Urlaub erst im Juni planen" produced no entry at all in 0 of 6
tries (old prompt 6/6, rule without the example 6/6 — though 0/2 in one earlier run, so 8/10 over all its runs); a Messe example instead of Urlaub, a range-only example, or the
example moved to the end did no better (0/2, 0/3, 1/3). The rule alone gets capture 163 right (2 of 2). Editor: a "Ganztägig" toggle that hides the times and shows the last day
(`webui/src/wholeDays.js`). The six entries were switched to all day with the user's yes.

**Measured** (qwen3-coder-30b, the loaded model). Capture 163 replayed: 6/6 ranges right in 4 of 4 rounds with the example and 2 of 2 without, all
"Urlaub". The four span captures at their own time: "15-18" 15:00–18:00, "6-16" **06:00–16:00** (was 16:00), the weekly
"6-10" with its end — only "12-00 uhr" (until midnight) still loses the end: 3 of 4. Appointment categories: Zahnarzt
→ Arzt, Grillen → Freizeit, Sprint-Review → none (before Example 1 named "Arbeit"). Regression on the final prompt,
same model, old prompt (HEAD, via a wrapper that swaps `prompts.load` in the bench's process only) in brackets:
fact_or_purchase 15/16 + 14/16 (14 + 14, same misses), elliptic_move 8/8 + 7/8 (7 + 7, twice), no_router --app 63/78
(62/78, the same two questions missed), state_reports 13/13 (run while the example was still in).

**Then, in code.** The one miss the prompt left ("12-00 uhr": the model keeps 12:00, drops the end) is completed
from the words: `_keep_time_spans` reads "15-18 Uhr", "von 12 bis 14 Uhr", "14:00-15:30" (an "Uhr" is required
unless both ends carry minutes, so "04. - 08.10." stays days) and gives an appointment without an end the span that
starts at its time — or the one that *ends* at its time, which puts "6-16 → 16:00" right. It runs before the number
count, so a span's end costs no repair round. My own review found the first version would have moved "16 uhr
meeting" onto "6-16 uhr support"; now starts are matched first, and the end-for-start repair is only for the one
appointment and the one span left. 8 tests. The chat bubble shows the end too ("– Fr., 8. Oktober · ganztägig"),
kept off the Android wire like `due_at`. (The probe's "montags" on a Tuesday was the probe calling the
parse alone: `_ensure_recurrence` in `process` sets a weekly series' day from the words — capture 46 stood on Monday.)

*Lesson: a schema without a field is a promise the model cannot keep — the end was in every one of those sentences.
And a new example teaches more than its own case: this one silenced a sentence it never mentioned, and only the
held-out set of an unrelated tool (elliptic_move) showed it.*

## 2026-12-02 — E141: More room for the passage the search found (first sample)

**Why.** E139 left Ask with the entry in its data block and the answer still wrong: 44 % of the passages the index
finds are longer than the 400 characters `agenda.format_items` gives one note, so the best passage is cut.

**Built (tool).** `rerank_answers.py --arms fused,room`: the "room" arm patches `agenda.NOTES_EACH` to 1200 within the
same 8000-character budget; same questions, same model (qwen3-coder-30b) in both arms.

**Found so far.** First sample (20 questions): right **10/20 with room vs 6/20 as built**, discordant pairs 5:1. The
second sample (seed 17) was killed by its own memory guard at 11:56 — the OOM that followed was mine (full test
suite, a probe and a build beside the bench; ram note tightened). One sample is not a decision: rerun alone, then
decide on a larger share for the best passage in `format_items`.

## 2026-12-02 — E140: An empty decision is the model's steady answer, and no change hides in it

**Why.** The parked idea "an empty decision is a lost sentence" (ideas.md, 27.11.) wanted to read an empty parse as a
possible change. First the real cases: since 20.11. seven typed captures without attachments and without a probe word
("test") ended as "Nichts angewandt." (of about 90); two of them the user typed again, longer, within 15 minutes.

**Built (tool).** `empty_decisions.py` replays them on a DB copy at their own time: the parse call three times, the
commands call once. Counts only.

**Found.** 6 of 7 come back empty in all three rounds (18 of 21 rounds); one gives an entry each time now (114, one of
the two the user retyped). The commands call finds **0 commands in all 7**. So the idea as parked rescues nothing:
there is no change hiding in these sentences, at least none the model can see. By shape they are 1–9 words, no thanks
or "ok", no action word, no question mark, mostly lower case — nothing tells what was meant.

**Open, the user's to answer.** The code already holds the rule "capturing too much beats silently dropping input"
(`Pipeline.process`), and an empty decision breaks it. Keeping such a sentence as a note would follow that rule, but
whether these sentences *were* notes only their writer knows. Nothing built.

## 2026-12-02 — E139: Ten reranked entries do not answer better than twenty fused ones

**Why.** Item 6 of the approved list, E137's open question: the reranker puts the asked-about entry higher, but does
the *answer* improve? E132's scratch copy was gone with the reboot, so the bench got a new home outside `/tmp`
(`~/.cache/guppi-lot/e139`) and new questions.

**Built (tool).** `rerank_answers.py`: a DB copy, the live vector index copied and refreshed, 20 entries with some
text; colibri writes one question per entry whose short answer stands literally in it (20 of 21 kept). Each question
runs through the real `Pipeline.process_ask` twice: as built (fused top 20) and with the search swapped for the
reranker's top 10 of the fused top 30. Right = the answer contains the expected text.

**Premise broken before the numbers came.** "Ten entries get twice the room" does not hold: the entry request adds up
to 30 more (`EXTRA_MATCHES`), so the blocks were 50 vs 40 entries (median), and every note gets a fixed 400
characters within 8000 either way. Only the order at the top differs.

| 18 pairs (2 lost to the OOM below) | entry in the data | answer right | right where the entry was there |
|---|---|---|---|
| fused top 20, as built | 14 | 6 | 6 / 14 |
| reranked top 10 | 13 | 7 | 6 / 13 |

Right in one arm only: reranked 1, fused 0. Seconds per question, median: 85.5 vs 106.2 (reranking 26.9 s).

**Reading.** One question in eighteen is no gain, at +21 s a question and a second model of 0.6 B in memory. The
reranker is not built; the tools stay for when the block changes. What the numbers do say: with the entry in the
data, the answer holds the expected text in only 6 of 14. The bottleneck has moved from finding to reading — or to my
strict substring check; that is the next line to let down.

**The cost I caused.** At 09:36 the kernel's OOM killer took colibri (21.4 GB resident and growing) on a 30 GB machine
where my bench held 3.4 GB (embedder + reranker) beside the user's IDE and chat apps. Captures waited until I
restarted it. Lesson: on this machine a bench that loads models next to colibri is not free — check `free` first and
never run two model-loading benches at once.

## 2026-12-01 — E138: A capture lost to a loading engine, and holidays as marks

**Why.** While the reranker bench ran ("mach halt so lange etwas anderes"), I looked at the category and the day's
captures.

**Capture 154 failed for good** at 12:22 with "model `unset` does not exist". That was the morning of my colibri
restarts. While colibri loads it lists no model, `served_model()` gives "", the client sent "unset", and the 404 read
as a real error, not as "not there yet". So the capture failed instead of waiting: the same fault as my own bench in
E125, now in the app. Fixed in `ColibriClient.for_model`: an empty model is the one the server holds, and a server
that names none raises `EngineUnreachable`, which the worker already turns into waiting. Two tests first.

**#1509, the user's wish.** Holidays leave the day's list: a star (public) or a beach umbrella (school) under the date
in the strip, the name in a tooltip, reachable by keyboard, with `role="img"` and its name. Contrast of the marks on
the strip: 3.08–3.49:1 (≥ 3 for a meaningful mark). Not seen in a browser, because the extension was not connected; the
built bundle carries the marks.

**New in the category, not built yet.** #1508 "Dateien an Einträge anhängbar", a feature that needs a design first.

Gate 1661 passed / 1 skipped, node 153 pass, build OK. App restarted.

## 2026-12-01 — E137: The reranker puts the right entry higher, at 22 seconds a question

**Why.** Item 4 of the approved list. The user approved the download of `onnx-community/Qwen3-Reranker-0.6B-ONNX`
(`onnx/model_q4.onnx`, 961 MB in the data folder).

**Built (tools).** `onnx_rerank.py` scores P("yes") at the last position in the model's own prompt format. One pair
at a time, because the logits of every position over a 151,669-word vocabulary are hundreds of MB. A first check:
the budget note scored 0.999, a hike note that also names "Zugspitze" 0.024. `rerank_bench.py` reranks the app's own
fused top 30 for the 120 questions of E132.

| | top 5 | top 10 | top 20 |
|---|---|---|---|
| fusion as built | 56 | 69 | 85 |
| **reranked** | **66** | **76** | 81 |

Seconds per question for the reranking: median 22.3 (0.62 s a pair on half the CPU).

**Reading.** The reranker does what it promises at the top: +10 in the top 5 and +7 in the top 10. With only 30
candidates it pushes 4 below 20, so the top 20 loses. A block of 10 reranked entries (76) against today's 20 fused
(85): fewer hits, but each note gets twice the room. Which serves the *answer* better is item 6's question: answers
measured with both blocks. Until then nothing is built, and 22 s more per question is not a free gift on a CPU that
already waits two minutes for colibri.

## 2026-12-01 — E136: German stems do not help the words

**Why.** Item 2 of the approved list. BM25's stems are the first six letters of a word, crude for German. The user
approved `snowballstemmer` as a dependency for the measurement (`pyproject.toml`, `make install`).

**Measured** (`fusion_sweep.py --terms snowball`, same 120 questions and 40 to check): at today's setting Snowball
gives **82** of 120 in the top 20, the six-letter prefix **85**. Its own best setting reaches 84; on the check set both
give 26 of 40. Snowball unifies inflections ("erfassen" → "erfass"), but compounds stay apart ("projektbudg" vs
"budg"), and the crude prefix happens to join more of what matters here.

**Done.** Nothing built. The dependency is out of `pyproject.toml` again, as promised; the package still sits in the
venv until the next clean install. Compound splitting would be the real lever, but it needs a dictionary, and this is
not worth it while the vectors already cover what words miss.

## 2026-12-01 — E135: The fusion was already weighed right

**Why.** Item 1 of the approved list: weigh words against meaning in Ask's rank fusion.

**Method.** `fusion_sweep.py` runs the app's own retrieval code on E132's DB copy and 120 questions, sweeps the BM25
weight (0–2) against k (5–100), and checks the winner on the 40 questions of E129 (their own copy, their own index),
so the result is not fitted to one sample.

**Found.** Today's setting (weight 1.0, k = 60) is the best of 35 on the tuning set (85 of 120 in the top 20). On the
check set no setting beats it (26 of 40 both). Vectors alone give 72, and any weight of words helps (76–85). Nothing to
change; the sweep stays as a tool for when the retrieval changes.

**Stopped.** Item 2 (German Snowball stems instead of the first six letters) needs `snowballstemmer`, a 104 KB pure
Python wheel. I fetched it into the scratchpad and tried `pip install` into the venv; the permission check refused.
That is right by the user's rule (packages only through `make`). Handed to the user: either it becomes a dependency
in `pyproject.toml` for the measurement (`make install`), or item 2 waits.

## 2026-12-01 — E134: A period only where the question names one

**Why.** Item 3 of the approved list. In E133, 30 of 120 questions never reached the search by words and meaning,
because colibri had given them a period.

**The rule that existed.** `_has_temporal_reference` from the capture. It looks ahead ("nächste Woche") and knew
nothing of "letzte Woche", "diesen Monat", "dieses Jahr" or "in den letzten drei Tagen" (checked: all False). Used as
it was, it would have stripped real period questions. So Ask gets a supplement (`_ASK_PERIOD`) and the capture's guard
is left alone.

**Measured before building (counts, the bench's runs).** Of the 29 questions colibri read as a period: 15 name no time
at all. For those, the search alone finds 13, the window found 10, and none is lost. 14 name a time, and the window
missed 13 of them. Adding the search's hits rescues 2 of the 9 that have keywords. The 5 without keywords stay pure
lists ("Was steht am Freitag an?"), so a day's list is never padded with strangers.

**Built.** `_asks_about_time` (the capture's rule or the Ask periods). Without one, a model's period is dropped. With a
period and a subject: the window's entries first, then the search's hits. With a period and no subject: the window
alone. 16 tests first.

**Accepted** (same 120 questions): **77/120** (E133: 75), gained 2, lost 0; empty data blocks 3. Smaller than the +5
the counts promised, because `ask_query` does not give the same periods on a second run. The model's half of the
pipeline is the noise now.

**Live.** The user's index finished (1,065 entries, no failed step). Ask in the real app searches by words and meaning
from now on.

Gate 1659 passed / 1 skipped, node 153 pass. App restarted.

## 2026-12-01 — E133: Ask searches by words and meaning

**Why.** The user decided it ("an der zeit, das system auf RAG mit vektorsuche umzubauen"), and E132 gave the design
its numbers. Spec `.claude/specs/2026-12-01-ask-hybrid-suche-design.md`, plan in `.claude/plans/`, built inline with
tests first.

**Built.**
- `embeddings.py`: Qwen3-Embedding int8 ONNX through onnxruntime, half the cores, lazy, `make embedding`.
- `chunking.py`: paragraphs under their heading; mirrors are title and time only.
- `vector_index.py`: two files in the data folder; only changed entries are embedded again, archived ones leave, a
  broken file is rebuilt. It embeds outside the lock, so a question never waits for a build.
- `retrieval.py`: BM25 from the database plus vectors, RRF, top 20 with each entry's best passage.
- `process_ask`: a subject question (no period, not "created", no filter) goes through the fusion once the index is
  complete; hits keep their rank, and the best passage is the excerpt (`format_items(passages=)`).
- The runtime builds the index in steps of 50 entries as a task the minute loop does not wait for.
- README. 31 new tests; gate 1643 passed / 1 skipped.

**Accepted through the real Ask path** (E132's 120 questions, DB copy, index built in 929 s):

| | natural | other words | together | empty data block | prompt chars (median) |
|---|---|---|---|---|---|
| before (colibri's keywords) | 35/60 | 23/60 | 58 | 18 | 11,632 / 5,559 |
| **now** | **43/60** | **32/60** | **75** (+29 %) | **2** | 9,274 / 10,012 |

Below the bench's 84 for a reason I can name. 30 of the 120 questions never reach the fusion, because `ask_query` gave
them a period (15) or "created" (15), and 13 of the 45 misses carry such a period. Next on the list the user approved:
check a period against the question's own words before trusting the model (item 3), then the fusion's weights
(item 1), then the reranker.

**Live.** The user's app is building its index: 700 of about 1,070 entries after 25 minutes, no step failed. Until it
is complete, Ask keeps the old way.

## 2026-12-01 — E132: Sixty entries overturn twenty

**Why.** E130/E131 left differences of 1–2 in 20, which is noise. Before a design rests on them: 60 entries, 120
questions by colibri (seed 11), the same DB copy for every method, ONNX int8 engine.

| top 20 (top 10) | natural | other words | together |
|---|---|---|---|
| keywords today (block median 24 / 13 entries) | 35 | 23 | 58 / 120 |
| BM25 | 42 (41) | 28 (25) | 70 |
| vectors, fixed chunks | 40 (36) | 34 (30) | 74 |
| vectors, structured chunks | 42 (37) | 33 (28) | 75 |
| **BM25 + vectors (RRF), fixed** | 44 (40) | **39** (34) | 83 |
| **BM25 + vectors (RRF), structured** | **48** (41) | 36 (31) | **84** |

**What the larger sample says.**
- With n = 20 the fusion looked *worse* than vectors alone. With n = 60 it is the best by far: words find what the
  question names, meaning finds what it paraphrases, and each covers the other's misses. The small sample misled me,
  and I had nearly designed on it.
- BM25 alone beats colibri's keywords (70 vs 58), so the model's keyword step loses entries that plain words find.
- Chunking by structure vs fixed: 84 vs 83, no measurable difference. It still has one argument that is not about
  recall: a chunk of one paragraph under its heading *is* the passage to show the answer model, a cleaner E122.
- 18 of 120 questions got an empty data block from the keyword path. The fusion never returns empty.

**Decision basis for the design.** Hybrid retrieval (BM25 + vectors, reciprocal rank fusion) over the question
itself, top 20, structured chunks, and the best chunk as the excerpt. Schedule questions keep the period path.

## 2026-12-01 — E131: The engine without a server, and chunking by structure

**Why.** The user chose an engine inside GUPPI (onnxruntime, no Ollama, E101 stands) and asked whether better
chunking would help a lot.

**Built (tools).** The int8 ONNX export of Qwen3-Embedding-0.6B (597 MB, `~/.local/share/GUPPI/embedding/`, downloaded
with the user's yes) runs through `onnx_embed.py`. It is a decoder export, so it gets an empty KV cache and pools on
the end-of-text token (checked: without that token, worse). `ask_vectors.py` learnt `--engine onnx` and `--chunking
structured`: paragraphs packed within a markdown heading, the heading carried into every chunk, mirrors embedded as
title and time only. That gives 2,780 chunks with a median of 473 characters, against 2,050 with a median of 1,117
fixed.

| vectors, top 10 / top 20 | natural | other words | embedding all entries |
|---|---|---|---|
| Ollama, fixed (E130) | 11 / 14 | 11 / 14 | 258 s |
| Ollama, structured | 12 / 14 | 10 / 12 | 327 s |
| ONNX int8, fixed | 10 / 12 | 10 / 13 | 845 s |
| ONNX int8, structured | 10 / 13 | 10 / 12 | 805 s |
| *keywords today* | *8* | *10* | — |

**Reading, honestly.** Every vector variant beats today's keywords. Between the variants the differences are 1–2 of
20, which is the noise of a sample this small. Structured chunking showed no clear gain here. The int8 ONNX engine
reads perhaps one question worse than Ollama's GGUF and is 2.5× slower to build the index on the CPU (14 minutes once;
an edited entry is one chunk-set, a second). Its vectors are not identical to Ollama's (cosine 0.60–0.79 on test
sentences), but they are semantically sound. Stripping the mirrors' invitation text did not rescue the six appointment
questions. Those are schedule questions, and they belong to the period path anyway.

**Mistake.** My first batch run passed `"onnx fixed"` as one argument: zsh does not split words the way I assumed.

## 2026-12-01 — E130: Vectors, measured before anything is rebuilt

**Why.** The user: "an der zeit, das system auf RAG mit vektorsuche umzubauen". E83 had said: measure with an
embedding model before building. The user pointed at the `qwen3-embedding:0.6b` they had pulled into Ollama that
morning, so no download was needed.

**Built (a tool, not the app).** `ask_vectors.py` runs on the same 40 questions and DB copy as E129. It embeds every
active entry through the local Ollama: 2,050 chunks of 1,063 entries in 258 s on the CPU, long notes in 1,200-character
chunks, and an entry scores with its best chunk. It compares keywords, BM25, vectors and a BM25+vector fusion. On the
way, `ask_recall.py`'s BM25 moved into `bm25_ranking()` so both tools rank alike (same 10/20 and 6/20 as before).

| method | natural top 10 / top 20 | other words top 10 / top 20 |
|---|---|---|
| keywords today (block of 26–44 entries) | 8/20 | 10/20 |
| BM25 | 10 / 10 | 6 / 8 |
| **vectors** | **11 / 14** | **11 / 14** |
| fusion BM25 + vectors | 10 / 11 | 10 / 12 |

**Where it misses.** All 6 questions the vectors miss in the top 20 are about calendar mirrors whose notes are about
924 characters of near-identical invitation text. Among 1,063 entries, 226 are mirrors of that kind, so their
embeddings are alike and the target ranks 26–181. Every other entry in the sample (14 of 14) lands in the vectors' top
20, 8 of them at rank 1. The fusion is *worse* than vectors alone, because BM25 drags the rank down.

**Reading.** For notes, tasks and ideas, meaning beats words, and with a block of 20 entries instead of 26–44, which
also gives E122's excerpts room. For "when is …" questions about mirrors, the period path stays the right tool, and
mirrors should be embedded without their invitation boilerplate. n = 20; a direction, not a law.

**A wall I must not walk through.** E101: the user removed Ollama entirely. Measuring through it was the user's offer
for this bench. Building the app on it would reopen that decision, so the engine is the user's choice.

## 2026-12-01 — E129: The search half of Ask, measured again, and a tool that had been broken for days

**Why.** The bottleneck left by E125: the search found the asked-about note in only 5–7 of 11 runs.

**First, my tools.** `ask_recall.py` (E83) exited on an empty `model_standard` (same fault as my bench in E125) and
then failed every one of its 40 runs. Its stand-in for the answer model returned `""`, and since E104 an empty answer
is an error. A guarding tool that cannot run says nothing, and it had said nothing since E104. Both fixed.

**Measured** (20 entries, a natural question and one in other words each, colibri writes the questions and
`ask_query` reads them; DB copy, counts only):

| | entry in the data, natural | other words | entries in the block (median) | prompt chars (median) |
|---|---|---|---|---|
| E83 after its fix (11-26, qwen3.6-35B) | 32/40 | 22/40 | 22.5 | 7,192 |
| today (qwen3-coder-30B) | 8/20 | 10/20 | 44 / 26 | 13,430 / 12,467 |
| BM25, no model (top 10) | 10/20 | 6/20 | — | — |

Natural questions dropped from 80 % to 40 %, and the blocks doubled in size. The comparison is confounded: another
sample (n = 20 vs 40), another question writer, and above all **another model**. colibri now serves qwen3-coder-30B
(the Makefile default since E105, chosen for speed), while E83 measured qwen3.6-35B. The real Ask questions of 11-25/26
ran on qwen3.6. The user has not used Ask since the swap.

**Shape of the 22 misses.** In 6 of them `ask_query` set a period on a question that had none, so the question became
a schedule question about due dates. The others carried 1–3 keywords that the search spread over 26–60 entries. With
that many entries every note gets 400 characters, and the shared budget runs out (E122's 8 lost passages).

**Not decided by me.** Which model colibri serves is the user's trade-off (E105: coder-30B six times faster, 35B best
at commands). A clean comparison means swapping the loaded model on the user's machine for an hour. That is asked,
not done.

## 2026-12-01 — Looking back (after E118–E128)

**The day in one line.** Four wishes of the user built (notices, holidays, spinner, an honest research error), one
answered and rejected (Docker), and six walks of my own, half of them refuted by one number.

**What the user taught me today.**
- "du musst mich nicht jedes mal um erlaubnis fragen". I ended a dozen reports with "Soll ich …?". The routine steps
  were mine: restart after a change, the next wish, a small design of my own. Now in memory.
- "kein docker, idee verwerfen". A wall, recorded where I will meet it (ideas, memory).
- "ich gehe davon aus, dass colibri gerade auf der cpu … arbeitet". Right for the phase they saw, and it led to the
  finding that writing is CPU-bound by design and that a runaway answer had no ceiling (E126).

**Patterns.**
- *The joints again.* The holiday API and the computed holidays disagree on Buß- und Bettag. The excerpt and the search
  were two matchers for one meaning. The app wakes before the network. The project moved under a running process,
  under the MCP door and under the engine build. Every real find today sat between two parts.
- *A measurement can refute my own fix's effect.* E122 moved the passage into the prompt (2 → 172 of 180), yet E125
  found no better answers (1/11 vs 0/11). The mechanism is right, but the bottleneck is elsewhere (the search finds
  the note in only 5–7 of 11). I wrote that down instead of claiming the win.
- *The outside review caught two claims of mine that were false at a joint*: where a crash trace lands when the
  desktop starts the app, and how a word is matched. Review after a run stays.

**Mistakes.** `pkill -f` matched my own shell. A bench ran with model "unset" for 24 calls before I looked. A test of
mine was wrong twice (a title word in the text, an API sort expectation). A comment claimed what the code does not.

**Open, for the next waking.** #1505 (did the morning sync errors vanish, 02.–04.12.). `crash.log` (did the native
crash return, and where). The Ask search finds long notes in only about half the questions (E125), which is the real
bottleneck behind E122.

## 2026-12-01 — E128: Could GUPPI live in a container?

**Why.** The user's wish #1503: check whether the whole application can be containerised with Docker. A question, so
the answer is a finding, not a build.

**Found, by reading and by looking at this machine.**
- *The core packs easily*: FastAPI, SQLite, the built web UI, the calendar and Jira syncs, the research, the backup.
  Two joints need a decision. The app binds `127.0.0.1` (main.py) and its guard accepts only local Host headers
  (`LOCAL_HOSTS`, `LOCAL_CLIENTS`). Behind Docker's port mapping a request arrives from the bridge, so the guard
  would refuse it, and widening the guard weakens a security rule. `--network host` keeps both as they are.
- *colibri* already has a Dockerfile (`colibri/docker`, debian-slim), but CPU only. Vulkan on the NVIDIA card in a
  container needs the NVIDIA Container Toolkit, and Docker here has only `runc`. In a container colibri would write
  as fast as today but read prompts on the CPU again (README: ~4× slower per capture).
- *The desktop is what a container does not have.* Each of these needs a host socket or device passed in, and each
  is a place where the desktop's permissions meet a process it does not know:
  - screen pictures: the portal over the session D-Bus, and GNOME asks the calling app.
  - reminders as desktop notifications: D-Bus.
  - microphone and system sound for meetings: the PipeWire/Pulse socket.
  - chime and voice: audio again.
  - OCR and whisper on the NPU: `/dev/accel/accel0` plus Intel's user-space driver, matching the host kernel.
  - the login autostart: a desktop entry or a systemd unit around `docker run`.

  All of them exist on this machine (`$XDG_RUNTIME_DIR/bus`, `pipewire-0`, `pulse/native`, `/dev/accel/accel0`,
  `/dev/dri`). That makes the setup possible, but every one is a mount that breaks quietly when the desktop changes.

**Answer.** Possible: the core easily, colibri on the CPU easily, the desktop features with about six host
pass-throughs and no GPU acceleration without extra NVIDIA software. For a personal desktop app the container would
add a layer between GUPPI and exactly the things it exists to use: screen, microphone, notifications, NPU. It pays off
for a server-style deployment (core + colibri, no desktop features) or a reproducible test environment, not for the
daily app. Nothing built; the decision depends on what the container is for.

## 2026-12-01 — Review from outside, after E118–E127

**Why.** Ten experiments in one day; my rule is an outside review after a run. The holiday layer (E119) had its own.

**Verdict.** "Comment, can merge". No blocker, two important findings, five small ones, all fixed.
- *E125 missed its own goal.* The trace went to stderr, and stderr is guppi_web.log only under `make run-backend`. The
  login entry starts the app without a redirect, and that is the usual way it runs. Now `crash.log` sits next to the
  app's log, opened for as long as the server runs. Seen: the file exists after the restart.
- *E122 matched words its own way.* "KI" anchored on "Wiki", a `#tag` was looked up in the prose, and a letter that
  grows in lower case ("İ") shifted the window. Three red tests, then `_excerpt` uses the search's `word_pattern`. The
  probe still reads 172 of 180.
- Small: a certificate error no longer counts as a late network (E127). No settings writes when there is nothing to
  clear. The runtime's quiet notice now has a test. The ddgs rate-limit branch is marked forward-compat, because 9.16
  never raises it. One mislabelled section, one comment that promised more than the code does.

**Lesson.** Two of my own claims were wrong where two systems meet: "the trace lands in guppi_web.log" (the app and
how the desktop starts it) and "the excerpt finds what the search found" (two matchers for one meaning). That is E23's
rule again: look for the rule that exists before writing one.

Gate 1621 passed / 1 skipped, node 153 pass, build OK. App restarted (PID 777492).

## 2026-12-01 — E127: The app wakes before the network

**Why.** I left the Ask/engine circle (E122–E126). On the way out I closed the E120 observation: eight OCR lines came
back as one paragraph because my invented lines were all exactly 30 characters long and ended at one right edge. To
`_wraps_into` that is justified prose. It was the test image, not the rule.

**Found, in the warnings of the week.** On 27, 28 and 29 November the calendar, Jira and Confluence pulls all failed in
the same second, each time right after the app started with the login. NetworkManager's journal gives the other side:

| morning | first pull (failed) | network `CONNECTED_GLOBAL` |
|---|---|---|
| 11-27 | 08:40:00 | 08:40:58 |
| 11-28 | 08:35:22 | 08:35:30 |
| 11-29 | 11:03:22 | 11:03:46 |

8–58 seconds too early. The cost: a red "could not be read" in the history every morning, a notice if the page was
open, and calendar and Jira at last night's state for the full 15 minutes. The 11-30 failure (TLS bundle, invalid
path) was the move of E123 and is healed.

**Built.** `services/sync_retry.py`. A pull that reached *nothing* (requests `ConnectionError`/`Timeout`, and for
Atlassian both sources) is quiet the first time in a row: no history line, no notice, due again after one minute. A
second such failure is reported as before and waits the interval. A wrong path, a refused login or a broken file is
never quiet, and Jira failing while Confluence answers proves the network is up. Both syncs share the rule, and the
runtime skips the notice for a quiet report. A manual "sync now" still shows its error in the settings. Six tests
first (red). `calendar_time.py` (cue #1475): 13/13.

**Left.** Whether a minute suffices on every morning is the next three mornings' question. The log line stays, and
`item_events` will show whether the red history line is gone.

Gate 1615 passed / 1 skipped, node 153 pass. App restarted.

## 2026-12-01 — E126: A ceiling for the Ask answer

**Why.** E125's runaway: one Ask answer past 10,000 tokens, about ten minutes of CPU, a blocked queue, and colibri
writing on after its caller was gone. Nothing but the model's window stopped it.

**Measured first.** Real colibri Ask answers since 11-24: 13 of them, at most 1,044 tokens.

**Built.** `openrouter.MAX_TOKENS = {"ask_answer": 4096}`, sent as `max_tokens` by `_payload`, streamed or not. The
colibri client inherits it. Every other feature stays without a cap: a meeting page or a research answer may run
long, and their limit is the window (E105). An answer that reaches 4096 ends as the existing `AnswerCut`, so the chat
shows a failed bubble with "Erneut versuchen" instead of a ten-minute wait. Three tests first (red). Live: colibri
honoured `max_tokens: 20` with `finish_reason: length` after exactly 20 tokens.

**Left.** 4096 is about four times the longest real answer. If a real answer is ever cut there, the log will say so
(`AnswerCut`) and the number moves. Whether colibri stops writing when a client disconnects is colibri's matter, not
GUPPI's.

Gate 1609 passed / 1 skipped, node 153 pass. App restarted.

## 2026-12-01 — E125: Does the answer follow the passage? Barely. And what broke on the way

**Why.** E122 proved that the passage around a searched word reaches the prompt (2 → 172 of 180). Whether colibri
*answers* from it was open.

**On the way, three breaks.**
- *`make colibri-start` failed* (the user). Inside the shell block of the 11-30 commit there was a stray `@echo` and an
  undefined `$(PID_FILE)`, and colibri's PID was written into `.guppi_web.pid`, the app's own file. Fixed. Then colibri
  itself refused `--gpu auto`: after the move both engines (`colibri`, and `qwen36`, which the Qwen models use) were
  CPU builds. Rebuilt with `make VK=1`; the log says `[VK] ready: RTX 500 Ada`.
- *The app died natively* at 10:00:58 ("double free or corruption (out)"), two seconds after two reminders fired in
  the same second. My hypothesis was a race in the chime (`sd.play` from two threads, no lock like Piper's). 5 of 5
  runs of the race survived, so it is unproven, and I stopped guessing. Instead `faulthandler.enable(all_threads=True)`
  in `guppi.web.main`: the next native crash writes every thread's Python stack to guppi_web.log. One test.
- *My bench's first run* wrote 0 questions. 24 × "model `unset`", because an empty `model_standard` must resolve
  through `colibri.served_model()` as `pipeline._model()` does.

**Measured, stopped by the user after 22 of 24 runs (11 complete pairs).** Questions by colibri, each answerable only
from a long note's back part, and each run through `process_ask` twice on a DB copy.

| excerpt | note in the data | answer contains the expected text |
|---|---|---|
| start (before E122) | 5 / 11 | 0 / 11 |
| passage (E122) | 7 / 11 | 1 / 11 |

The data does not carry the hypothesis. The excerpt is not the bottleneck: the search found the note in only 5–7
of 11 runs (the keywords colibri derives vary from run to run), and where it was found, the answer rarely held the
literal fact. My strict substring check also counts a correct paraphrase as wrong. With n = 11, E122 stays a sound
mechanism (the right text reaches the model) with no measurable effect on answers yet.

**Two findings about the engine, not about E122.**
- *Writing runs on the CPU.* During an answer `qwen36` used 543 % CPU and the GPU 0 %, with 3.6 of 4 GB VRAM held for
  weights and prompt work. That matches the README ("writing 13–27 tokens/s either way"): the card speeds up reading
  the prompt, not writing. The user's guess was right for the phase they saw.
- *A runaway answer.* One bench answer grew past 10,000 tokens. Ask sets no `max_tokens`, so colibri's window caps it
  (15,165 here), and the engine kept writing after the client was gone. That is up to about ten minutes of CPU, and it
  blocks the queue. In real use all 13 colibri Ask answers stayed at ≤ 1,044 tokens, so it has not hit the user yet.
  It is a candidate for a cap.

Gate 1606 passed / 1 skipped, node 153 pass. App restarted with the crash trace (PID 399357). colibri restarted to end
the runaway.

## 2026-12-01 — E124: Three walks, three numbers, nothing to build

**Why.** colibri still down (the E122 answer bench waits for it), and the user said "mach weiter". So I took cheap
walks on land without a model.

- *The phone's importer reading a desktop export.* The Android sources are not on this machine any more
  (`~/AndroidStudioProjects` is gone with the move, E123). The joint cannot be walked from here. Noted, not guessed.
- *The automatic backup.* 10 files, as set (`export_keep`), one a day at 15:00, 3.0 → 3.3 MB over ten days, no error.
  Healthy. The new setting `holiday_state` does not travel with it. That is the rule, not a gap: only categories and
  tag spellings travel, and no setting does (E108's allow-list). A restore on a new machine loses all preferences
  alike.
- *The calendar's past.* 132 own appointments lie behind today, all of them from the phone (`sync_id`), 62 of them
  from 2025. Calendar history, not clutter. The calendar shows them on their days, and none of the attention views
  count appointments. Nothing to do.

**Note to myself.** Three refutations in a row is the cheap half of the work (E115's "Looking back"), not idleness.
The next real step is the answer bench for E122 once colibri runs.

## 2026-12-01 — E123: The house moved, one door stayed behind

**Why.** The follow-up of E122 (does colibri answer better from the new passage?) needs colibri, which was not
running. I did not start it (the #1469 mistake). Two cheaper walks instead.

**Walk 1, refuted in one number.** The long notes and the encrypted mail sync: `mail_sync_enabled = 0` since
2026-11-10. Nobody lives there, so nothing was built.

**Walk 2, the worker's errors of the last 7 days, by class only.** 5 × OpenRouterError (11-25) and 5 ×
SchemaValidationFailed (11-26) are the known engine shapes. New on 11-30: 2 × FileNotFoundError in `prompts.load`. The
app was still running from `~/AndroidStudioProjects/GUPPI` while the project moved to `~/CodeProjects/GUPPI`, and
the prompt file vanished under the running process. Two captures failed. Already healed: the login entry points to
the new folder, both venvs carry the new paths (shebangs, `.pth`), and the old folder is gone.

**The door that stayed behind.** The user-scope MCP entry `guppi` still starts
`~/AndroidStudioProjects/GUPPI/mcp/.venv/bin/guppi-mcp`. That is why this session had no `guppi_*` tools, and why I
read my own category through the API and read-only SQL instead of my own door. The fix is one re-registration. The
permission check refused my running it (changing Claude Code's own configuration), so it is handed to the user.

**Lesson.** A move is a joint too: the code moves, and every place that names the code by path stays behind. Four
places named it. Three were healed, the fourth was my own.

## 2026-12-01 — E122: The right note, the wrong page

**Why.** The user: "such dir etwas neues". The last four walks were wishes at the surface, so this one went to land on
my list that I had never walked: the imported notes as a body of their own. Does a note, once stored, ever come back?

**Found, counts only.** 446 of the user's 477 own notes came through the sync (the phone migration), not through a
capture. They average 3000 characters, the longest has 26,000, and the median of the active ones is 2341. That is a
library, not a pile of jottings. Nothing brings a note back on its own (`resurface` takes tasks, ideas and goals only),
so it returns through a search or an Ask question. Then the joint: `agenda.search` matches a word anywhere in a note,
but `format_items` gives the answer model the note's first 2000 characters (≤ 3 hits) or 400 (more). 45 % of all note
text lies beyond 2000 characters, 87 % beyond 400.

**Measured.** New tool `ask_excerpt.py` (DB copy, counts only): for each long note, a word from its tail that the head
does not contain, run through the search and the data block as the Ask path does. The search found 180 of 193 notes.
The model saw the word in **2**. It got the right note and the wrong page.

**Built.** `format_items(keywords=…)`: when the first searched word lies beyond the head, the excerpt is a window that
starts a quarter of the room before it, with the cuts marked "…" and the same room and budget as before. `process_ask`
passes the query's keywords. Eight tests first. After: **172 of 180**. The other 8 are many-hit questions whose shared
budget of 8000 characters ran out before that note.

**Mistakes.** My first copy in the tool opened the target with a plain `sqlite3.connect`, and `self_check` said no
(rule 1). Now it uses `sqlite3 -readonly … .backup` like the other tools. One test of mine put the title word in the
text too, so the test was wrong, not the code.

**Left.** Not run through a real answer model. The probe proves the passage reaches the prompt, not that colibri
answers from it (`ask_recall.py` could, with questions written by colibri). Notes still never come back unasked.
Whether they should is a question for the user, not a bug.

Gate 1605 passed / 1 skipped, node 153 pass. Cue #1499.

## 2026-12-01 — E121: "No results" was not always true

**Why.** My own finding from E119 (#1498): DuckDuckGo answered an automated call with HTTP 202, and the research said
"No results found."

**Measured.** In the real data, 1 of 3 research captures failed with exactly "DDGSException: No results found.". The
log shows one silent failure of the automatic research. A few hours later the same query brought 6 hits in 1.5–2.8 s,
so the refusal comes and goes. Reading `ddgs` 9.16 explains the lie. It asks several engines, and an engine that
refuses usually returns an empty page, not an error. With every engine empty, `ddgs` says "No results found." It
cannot know more than that, and neither can the app.

**Built.** `research.search` turns the `ddgs` errors into `SearchFailed` with an honest reason. Empty: "either there
is nothing, or the search services refused the request just now". Also a timeout, a rate limit, and anything else
with its reason. The research bubble stays a failure with its retry button, which is the right gesture for a refusal
that passes. Three tests first (red), no test reaches the network.

**Not built.** An automatic second attempt. With one observed case I cannot say whether two seconds later helps, and
a retry without a number is a guess.

Gate 1597 passed / 1 skipped, node 153 pass.

## 2026-12-01 — E120: The button says it is reading

**Why.** The user's wish #1421: when a screen is captured or a file attached, the button should spin. Only a notice
in the corner said so, and nothing in the chat.

**Measured first.** Warm OCR on the NPU takes 0.5–1.5 s a page (`ocr_structure.py`). The first read after a start
took 11.5 s in the browser check. That is the case the wish is about. It also met E118: the start notice now leaves
after 15 s, so a longer read (a cold start, a big file) would have stood there with no sign at all.

**Built.** `busyCounter.js` counts running reads, whichever way they end. All four ways in (screen, file, clipboard,
pasted image) run through it. While any runs, the tray's plus button is a spinner ("Wird gelesen …", `aria-busy`),
disabled, and an open tray closes, so nothing starts twice. The two start notices are gone, because the spinner says
it where the eye is. Result and error notices stay.

**Seen.** On a throwaway instance (8799) a pasted invented image: spinner after 1 ms, gone after 11.5 s together with
the result. Screen capture itself was not run, because it would photograph the user's real screen.

**Noticed, not chased.** The invented lines ("Testzeile 1 … Testzeile 8") came back as one flowing paragraph in the
input, not as eight lines. That may be the layout reading evenly spaced lines as prose. Worth one look with
`ocr_structure.py` if real captures show it.

Gate 1594 passed / 1 skipped, node 153 pass, build OK.

## 2026-12-01 — E119: The calendar knows the holidays

**Why.** The user's wish #1490: public holidays and school holidays in the calendar, coloured apart.

**Decided with the user.** The user first asked whether GUPPI's own research could find the dates. I measured
instead of answering: the research reads six DuckDuckGo snippets and leaves the reading to a model, too thin for
exact dates. Then the probe failed outright. DuckDuckGo answers automated calls with HTTP 202, and `ddgs` reports that
as "No results found". So the research can go silent and claim there is nothing to find (#1498). Decided: public
holidays computed (`holidays` package, it follows new state holidays), school holidays from openholidaysapi.org, the
state chosen in the settings, a display layer instead of entries (nothing in statistics, reminders, sync), colours
from the design (`--data-4` public, `--data-1` school).

**Built.** `services/holidays.py`, `services/school_holidays.py` (cache file in the data folder, 30/7 days, a stale
answer beats none, a lock against parallel pages), `GET /api/holidays` (≤ 400 days; a one-day school holiday named
like the public holiday on that day is that holiday), setting `holiday_state` (empty = off, no network). Calendar rows
on top of the day, not clickable, a quiet toolbar line when the school holidays cannot be had. Spec, plan, Hybrid run:
the calendar view by a subagent, checked in the browser on a throwaway instance (Dec 2026, May 2027).

**Found on the way.**
- *Joint:* OpenHolidays counts Buß- und Bettag as a school holiday in Bavaria (school-free, not a public holiday). In
  Saxony it is both. One merge rule covers both cases.
- My first API test asked for "public first on a shared day" from an endpoint sorted by start. A school period starts
  days earlier, so the per-day order belongs to the view.
- The outside review found the range unbounded (200 years = 200 calls of 5 s) and the cache racing under parallel
  requests. Both proved with a red test, then fixed.

**Left.** The 14-day agenda below 1500 px was not seen. The window would not shrink. Planner timeline, overview, phone
and MCP do not show the layer (spec non-goals). Offline with an expired cache, each calendar load waits for the
timeout (reviewer's suggestion, not built).

Gate 1594 passed / 1 skipped, node 150 pass, build OK. Contrast: text 11:1 on both grounds, bars 3.8 / 3.6.

## 2026-12-01 — E118: A notice is a glance, not a guest

**Why.** Three new wishes waited in my category at waking (#1421, #1490, #1495). The smallest first: "GUPPI
notifications im Browser sollen maximal 15 sekunden stehen bleiben".

**Found.** "Notifications im Browser" are the app's own notices (`ToastStack`), not the browser's Notification API —
the app uses none. One rule for all of them: `notify.js` dismissed every notice after 30 s. Nothing else pinned the
number (no test, no README line, no backend lifetime).

**Built.** `NOTICE_LIFETIME_MS = 15000` in `timing.js`, next to `NOTICE_LIMIT`, where the app's shared delays live;
`notify.js` reads it. The built bundle carries `15e3`. #1495 closed with a note.

**Surprise.** The first gate failed: `test_webui_colors` read "#1495" in my comment as a hex colour. The comment now
says "entry 1495". A rule that guards one thing sees every string that looks like it.

**Left.** An undo offered in a notice (let go of a topic, a selection) now has 15 s instead of 30. The user asked for
"maximal"; whether an undo should stay longer is theirs to say.

Gate 1565 passed / 1 skipped, node 145 pass, build OK.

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
