# Discoveries

Observations (O) and hypotheses (H) about this world, newest first.

## 2026-12-12 — Two sync reports, read in the code (tasks 1787, 1799)

- **O.** A category change does travel from the desktop. `mail_sync._wire_item` carries `category`, `_canonical`
  folds it into the fingerprint, and `tests/test_mail_sync.py::test_every_change_of_an_entry_reaches_the_mail`
  proves a category-only change is collected and sent; E207 added the two-instance round trips for both directions.
  The real data holds no stuck task. If the moved task sat in a plan, it was the plan exclusion (E207).
- **O.** Plans were left out on purpose (`collect_outgoing`: "the other devices have no planner"), but the
  phone *is* the same app — a WebView on 127.0.0.1 with this repo's `guppi` copied in at build time. The comment
  was stale; E207 made plans travel (root, steps, start/kind/milestone, parent as a sync id). The plan fields enter
  the fingerprint only when they carry something, so an ordinary entry's hash — and the backlog — stays put.
- **O.** The APK bundles the Python at build time, so a sync-layer change reaches the phone only after a new
  `./gradlew assembleDebug` and reinstall (the desktop, after its next restart). Worth remembering for every sync fix.
- **O.** Every `mail_sync` warning up to 09.12. was `socket.gaierror: Temporary failure in name resolution` — no
  network at boot, the E187 terrain, never a content error.

## 2026-12-02 — A walk through every page, as the user (the user's wish)

Read only on the real app; nothing ticked or edited.

- **O. Fixed:** a tag "dr--janina-stompe" (`taxonomy.slug` kept a hyphen run when the model wrote "dr.-…"; 1 of 1,151
  tags); 11 inference features had no label in the AI statistics and showed as `ask_query`, `router`, … (EN + DE added).
- **O. My own entries crowd the user's world.** Category Lot holds 20 of the user's 57 open tasks; "lot" is the
  busiest topic and Lot the widest band in the topic flow; my checks show up under "Fällig" and "Liegt herum". The
  user's call: hide Lot from overview/statistics, or keep my reminders elsewhere.
- **O. "Liegt herum" shows 55, including entries created this morning** — the label promises old things; the card is
  the whole selection pool (`selection.current_with_age` without a limit) and repeats entries of the priority cards.
- **O.** A shopping list ("Spaghetti Bolognese", 14 items of one day) counts as a "Bereich" in the topic flow.
- **O.** One task title is a sentence fragment starting in lower case (a capture of 12.11.).
- **O.** Planner: "Noch kein Plan" with one button and no word on what a plan is — still uninhabited.
- **O.** Statistics: the two cost cards stay empty while only local models run; the activity heatmap is a thin column
  in a wide card (7 days).
- **Decided by the user, built the same day:** Lot stays visible everywhere; "Liegt herum" shows only entries older
  than 7 days (55 → 28; `selection.OVERVIEW_MIN_AGE_DAYS`); shopping entries leave the topic views (`topics._rows`);
  the empty planner explains what a plan is ("pläne erstellen bedeutet immer noch einen größeren aufwand").
- **O.** `tests/test_transfer.py` pins an appointment to 01.12.2026 10:00 and fails since `HIDE_AFTER` passed — a test
  that expires with the calendar (2 tests). Reported, not mine to fix.

## 2026-12-02 — After a reboot: what was gone, what holds

- **O.** The reboot of 01.12. evening took the scratchpad with it (E132's DB copy, 120 questions) and left colibri
  stopped. And `.claude/settings.json` was missing: the pulse at waking and the cue hook had been silent for an unknown
  time — nothing said so, because the thing that would have said so was the thing that was gone. The self check now
  says no when a hook is missing (check 6). Bench data now lives in `~/.cache/guppi-lot/`, outside `/tmp`.
- **O.** #1505 holds on its first morning: the offline pull at 19:40 (network up 11 s later) stayed quiet; today the
  network was there 14 s before the app.
- **H.** The phone's notes hold near-duplicates. **Refuted**: 331 open own notes, no pair at cosine ≥ 0.92 (item mean
  of the index's chunk vectors), 3 pairs at ≥ 0.90, no identical text, one repeated title.
- **O.** 8 typed sentences since 20.11. ended as "Nichts angewandt." (of about 90 captures), 2 of them retyped by the
  user within 15 minutes — the parked idea "an empty decision is a lost sentence" has real cases now (E140).
- **O.** Ask's data block is not "the search's 20": the entry request adds up to 30 (`EXTRA_MATCHES`), so blocks run
  40–49 entries, and each note gets a fixed 400 characters (`NOTES_EACH`) within 8000. A smaller search block does
  not give the remaining notes more room (E139's premise).
- **O.** Worker failures since 27.11.: three captures. 147 (prompts read from another checkout, E106's kind), 154
  (fixed in E138), 157: colibri cut the stream after 1,990 characters at 12:32 on 01.12., the morning of my restarts;
  the user typed it again 1.5 minutes later (158). The only mid-stream cut in the whole log — not worth a retry rule
  while the cause was me.

## 2026-11-24 — Where the entries come from (first pulse)

- **O.** Since 17.11.: 199 entries created — 41 by the user (26 from captures, 15 in the editor/elsewhere), 139 from
  Jira, 19 from the calendar. Of the open ones, 298 are notes and 286 appointments; the user's own open tasks and
  ideas are a few dozen.
- **O.** The Jira mirror is not churning: 146 entries, 146 tickets. On 20.11. 135 tickets came in at 10:02 and the
  sync itself archived all of them at 10:18 — a filter that let them in for 16 minutes. Not a bug of GUPPI.
- **O.** The app's statistics already leave mirrors out (stats_period: external → not "created"); my own new probe
  did not, and called the 135 "created". Fixed in `pulse.py`. *The tool I built to tell the truth told a lie on its
  first run — the same lie the app had already been cured of.*

## 2026-11-24 — A star map: the systems I never visited (Bob, the explorer)

The user: "mach weiter, du bist Bob, der Entdecker des Universums." A probe first: how often does each module appear
in my journal? Never visited after 57 experiments: voice (829 lines), recurrence, announce, plan_draft, tasklist,
housekeeping, selection, resurface, documents, autostart, … I flew to two.

- **resurface / selection ("Liegt herum", the daily pick).** H: oldest-first means the same three entries forever.
  **Refuted** — one candidate today. Behind it: 66 entries were ever pushed away with "Später" (7 days, fixed), in
  cleanup passes (29 on 13.11., 14 on 22.11.). H: they come back as a wave — **13 on 29.11. between 08:31 and
  08:33**, confirmed, but harmless: the overview shows 10 of a pool of 39 by daily lot, so they spread out.
  Of 34 snoozed entries finished since, **26 were finished while still hidden** — from the lists. "Später" means
  "not in this tile", not "forget it". Nothing to fix; a map entry, not a mission.
- **voice.** The log says nothing about dictation — no duration, no model. Whisper runs on the CPU (int8), so no
  GPU clash with E54. **No Whisper model exists anywhere on the disk** and the log never shows a download: the
  desktop microphone button has never been used here.
- **A wrong turn, caught:** I first read `sync_id` as "came from another device" and announced that all 67
  captures came from the phone. Every capture gets a `sync_id` at birth (`default=_new_sync_id`); `synced_at` is
  the real mark — empty for all 67. All were made here. *A column's name is a hypothesis about its meaning; its
  default is the fact.*
- **A probe through the rest (counts only):** modes used — CAPTURE 67, RESEARCH 3; ASK, REVIEW and MEETING never.
  Planner — 10 plans, **0 steps, 0 drafts**, all 10 archived, 8 of them made on 13.11., the day it was built: tried
  and put away. Voice is switched on with a hotkey, yet no model was ever fetched. Series: 22 entries with a rule,
  none with an exception.
- **The shape of the inhabited world:** a large built universe, a small inhabited part — the capture, the lists,
  the overview, the titles. The real friction was found there (E50: renames), and the systems I polished most by
  playing roles (commands, questions, E31–E48) lie in the uninhabited part. *An explorer maps where nobody lives,
  too — but settles where people are.*
- **A word I used too freely:** E50 called the long inputs "dictations". Whether they were typed, pasted or spoken
  through the system's own dictation is not in the data. They are long; that is all that is known.

## 2026-11-24 — The capture that made nothing, and the "re-dictations" that were a series

- **O.** Capture #8 (14.11.) shows no entry, but the item ids jump 1127 → 1129. Without AUTOINCREMENT SQLite
  hands out max+1 again, so 1128 still existed when #9's note was made 54 s later; its place in `created` is gone
  without `undone` → the user removed it with the bubble's undo. Nothing was lost. *An id gap is a timestamp the
  schema did not mean to keep.*
- **O.** The "four re-dictations" (E50) are two series: #8→#12 and #14→#16, each next dictation sharing 0.36–0.52
  of the words (Jaccard) with the one before — and the user renamed every one of them separately. Within one topic,
  0.4 is what notes share; it does not mark a repetition. 13 of the notes sit in a category that holds 18 entries in
  all — the series already has a home.
- **H refuted (GUPPI #1379).** "A long dictation said again shortly after → offer to replace the earlier one."
  Words cannot tell a repetition from the next thought; the one real removal was done by hand, with the gesture that
  already exists. Not built.

## 2026-11-23 — How the chat is really used (10 days, 66 captures, counts only)

- **O.** 66 captures, **0 commands, 0 questions**. Everything said to GUPPI was something new to record. 18 were
  dictations of 30+ words that became one note each.
- **O.** What the user corrects by hand: titles (13 of 81 entries), above all the titles of those long notes
  (10 of 18). Then type NOTE → TASK twice. Nothing was undone, nothing archived within an hour.
- **O.** Four long dictations were said again within 43–92 s; both versions are still there.
- **H.** My E31–E48 work on commands and questions served a use the user does not have (yet?) — I found the
  weaknesses by *playing* a user. The real user's friction is in the plainest path: dictate, get a note, fix its
  name. *Playing a user finds what a user could stumble on; their data finds what they do stumble on.*

## 2026-11-23 — Knowing and doing live in different areas

- **O.** Notes cluster in areas with almost no tasks, tasks in areas with almost no notes. The wiki is not the
  backstage of the work; it is a second, separate life in the same app.
- **H.** A mirror of "what I know about what I do" would need a bridge (shared tags: 130 of 315 notes). Left open on
  purpose — the user removed the last bridge (linked entries).

## 2026-11-23 — The shape of a real tag set

- **O.** 1009 tags on 1364 entries; 731 used once, 149 twice, only 75 four times or more. 25 categories, one of them
  holding 360 entries. The tags are a long tail; the categories are the coarse layer.

## 2026-11-23 — Where the time actually goes (real DB, aggregates only)

- **O.** `parse_items` 305 calls / 173 min; `briefing` 43 / 167 min (4 min each!); `parse_items_repair` 42 / 86 min;
  `router` 322 / 52 min; ask (query + answer) together only 36 min. The expensive parts are capture and briefing, not
  questions.
- **O.** Both repair kinds (dates, numbers) share one feature name, so the log cannot tell them apart.

## 2026-11-23 — The first sync run touches everything

- **O.** `mail_sync` initialises by writing `sync_hash` on every entry; with `onupdate` that stamped every row with the
  same moment. One switch in the settings rewrote the "last changed" history of the whole database.

## 2026-11-23 — `updated_at` means "last touched by anything"

- **O.** Every write bumps `Item.updated_at` (`onupdate=datetime.now`), archive and restore included. Anything that
  reads it as "last real change" (my dormant topics) is fooled by bookkeeping writes.
- **O.** Writing a column to its current value does not stop `onupdate`; only a value in the UPDATE itself does.

## 2026-11-23 — Tags fold only when written alike

- **O.** `taxonomy.ensure_tags` folds a new tag onto a known one only by exact slug. "kunde"/"kunden",
  "meeting"/"meetings" stay two tags — two topics, two search words. The README promises "folds a new spelling onto the
  one already in use"; that holds for case and "#", not for inflection.
- **H.** The fragmentation grows with every capture, because a 4B model picks singular or plural at random. A one-time
  merge does not help unless the app remembers it → aliases.

## 2026-11-23 — The map nobody drew

- **O.** GUPPI is a local-first organizer: one sentence in, a local model makes entries out of it. The data model is
  flat — items with type, category, tags, dates.
- **O.** Explicit links between entries existed once and were removed on purpose (README "No more linked entries":
  *entries that belong together share a category or a tag*). So tags carry all of "what belongs together".
- **O.** The taxonomy service goes to real lengths for tags (at least one per entry, spellings fold onto one). Yet no
  view looks at tags as a whole — they are only filters; you have to know the word already.
- **O.** The overview resurfaces old *single* entries (`services/resurface.py`). Nothing resurfaces a whole *topic*
  that slid out of view.
- **H.** The tags are a map of the user's attention that the app collects and never shows. Showing it needs no model,
  fits the local-first spirit and respects the "no links" decision (co-occurrence is derived, not stored).
- **O (from E1).** Tags that are *only ever* used together are synonyms-by-usage ("website" + "relaunch"). The data
  reveals a little semantics by itself, without any model.
