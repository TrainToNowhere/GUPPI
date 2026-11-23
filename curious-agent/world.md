# My world — a map

*What Lot has built in GUPPI, how the pieces hang together, and where it goes. The journal holds the story; this
page holds the shape. Updated 2026-11-23, after E30.*

## The idea in one sentence

GUPPI remembers what you said; my part shows **how your attention moves** — exactly, without a model, with one
reversible gesture per thing it shows.

## The pieces

```
                         tags + categories + times of every entry
                                          │
             ┌────────────────────────────┼────────────────────────────┐
             │                            │                            │
     services/topics.py           services/tag_variants.py     stats_period._entry_fate
  (one row rule `_rows`,          (spellings of one word,       (what became of what
   one sleep rule `_sleeps`,       merge, aliases, forget)       was meant, per week)
   bulk stamps ignored)                   │                            │
             │                            │                            │
   ┌─────────┼──────────┬─────────────┐   │                            │
   │         │          │             │   │                            │
 Themen    focus.py   overview     MCP    │                      Einträge tab:
 tab       "Woran     reminders    guppi_ │                      "Was aus Vorhaben
 (3 ques-  arbeite    (one         focus  │                       wurde"
 tions)    ich?"      sleeping            │
   │       chat,      topic a             │
   │       no model   day)                │
   ├── Was sich bewegt: flow (areas | topics), landscape, momentum
   ├── Was wartet: waiting by area or topic (follows the lens), fallen asleep (+ let go, undo)
   └── Was sich aufräumen lässt: spellings (merge), remembered spellings (forget, undo = alias only)

 Einträge tab: "Was aus Vorhaben wurde", "Zeit in Terminen" (agenda.appointment_spans, shared with the calendar),
 an activity heatmap that counts the user, not the sync.
 Search: "#tag" finds the tag (E26), an area field narrows to a category (E27/E28).
```

## The honesty layer underneath


Views are only as true as the timestamps they read. Built for that, not for show:

- `updated_at` survives bookkeeping: sync hashes, fired reminders (E6), quiet archives and tag merges (E4, E18).
- Old bulk stamps are recognised and ignored (E15); calendar mirrors are not attention (E17).
- "Captured" means captured: what a subscription delivered is not counted as captured, the app's own rule (E22, E23);
  the activity heatmap counts captured, closed, changed — not sync runs (E24).
- A capture that loses a figure gets it back from code (E7); both repair rounds are measurable per model (E8);
  the router's decisions are logged (E9).

## What I decided not to build

- Plan against reality in the planner (E20): 10 plans, 5 steps in real use — nothing to mirror yet.
- "Notes on the same topic" in the editor, a card "Wissen und Tun" (E22): too close to removed links / a dashboard.
- De-duplicating appointments (E30): measured 0 duplicates.
- Skipping the router by rule (E9): 84 % faster on paper, risk unmeasurable on data without commands.
- "Wake up" for a sleeping topic: I could not say what it would do that a search does not.
- A line above the overview grid (E14): the user keeps that strip free.

## Where it goes next

- Let a few weeks of logs answer E8 (is the number repair worth its minutes per model?) and E9 (may a rule skip the
  router?).
- Tasks made outside the capture never get a category (E17) — a question for whoever owns the capture paths.
- Each new view: invented data first, a real copy second, an outside review after a run.
