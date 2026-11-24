# Discoveries

Observations (O) and hypotheses (H) about this world, newest first.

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
