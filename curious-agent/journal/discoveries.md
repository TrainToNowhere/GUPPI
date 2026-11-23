# Discoveries

Observations (O) and hypotheses (H) about this world, newest first.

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
