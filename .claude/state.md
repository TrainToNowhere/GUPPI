# State — planner (2026-11-13)

Plan: `.claude/plans/2026-11-13-planner.md` (Hybrid). Spec: `.claude/specs/2026-11-13-planner-design.md`.

Done: all tasks 1–10. Gate: make test 807 passed / 1 skipped; make build-webui ok; browser check on a fresh data dir
(port 8799, stopped): rail position, row alignment, move/resize persisted, accept, detach, add, zoom, new-plan dialog,
real draft via worker.

Fixes found during verification:

- Gantt drag never saved: canvas was stretched (min-width 100%) while positions used --gantt-col → pointerPos wrong. Now
  all positions are percent of the canvas (gantt.css), columns stretch to fill.
- Gantt emitted `open` for suggestions (id collision risk) → only entries.
- Benchmark (gemma4:e4b) showed most steps without date → PlanStep.end_date required in the schema; prompt requires
  dates + milestone for YEAR/PROJECT. Result 23/29 → 27/29 checks.
- Toolbar chips wrapped → nowrap.

Notes for the user: SQLite FKs not enforced → planner.release () in items.delete_permanently; plan_draft imports private
pipeline._model; drafts for a week that is almost over get clamped to the period end; BENCHMARK-plan.md written in repo
root (like BENCHMARK-quick.md).

Review done (verdict: comment, no blocking). User chose "all": fixed 1 (export/import with parent remap), 2 (caps:
MAX_STEPS 50, title 500, notes 2000, prompt 2000, API max_length), 3 (one draft per plan → 409 DraftBusy; open
suggestions in prompt; prompt cleared on DONE), 4+5 (planner.update_item: one transaction, parent rules, plan period
kept, null is_milestone ignored, previous_due), 6 (quiet polling retry while drafting), 7 (_prune_kept), 8a (draft row
gone). 8b false positive (cycle unreachable from root). make test 823 passed, build ok, browser re-check ok.
BENCHMARK-plan.md deleted. Cross-plan re-parenting via PATCH deliberately allowed.

Next: finishing-a-development-branch (user decides commits; no git by agent).
